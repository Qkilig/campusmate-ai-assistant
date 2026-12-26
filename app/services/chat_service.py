"""对话编排：多轮会话 + RAG 预检索 + Agent 工具调用循环。"""
import asyncio
import json
import logging
import threading
import uuid

from app import config, prompts
from app.agent.tools import build_tools, execute_tool
from app.llm.ark_client import ark_client
from app.rag.store import store

logger = logging.getLogger(__name__)


class SessionStore:
    """内存会话：每个会话保留最近 N 轮 user/assistant 文本。"""

    def __init__(self) -> None:
        self._sessions: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def history(self, session_id: str) -> list[dict]:
        with self._lock:
            return list(self._sessions.get(session_id, []))

    def append(self, session_id: str, user_message: str, assistant_message: str) -> None:
        limit = max(2, config.settings.history_rounds * 2)
        with self._lock:
            messages = self._sessions.setdefault(session_id, [])
            messages.extend(
                [
                    {"role": "user", "content": user_message},
                    {"role": "assistant", "content": assistant_message},
                ]
            )
            self._sessions[session_id] = messages[-limit:]

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)


sessions = SessionStore()


def retrieve(query: str) -> list[dict]:
    """RAG 检索：返回 Top-K 片段并记录日志，便于核对是否真检索。"""
    results = store.search(query, config.settings.top_k)
    logger.info(
        "RAG 检索：query=%r 命中=%d 来源=%s",
        query,
        len(results),
        [(item["filename"], round(item["score"], 3)) for item in results],
    )
    return results


def _public_reference(result: dict) -> dict:
    text = result["text"]
    snippet = text[:140] + "…" if len(text) > 140 else text
    return {
        "doc_id": result["doc_id"],
        "filename": result["filename"],
        "source": result["source"],
        "score": round(float(result["score"]), 4),
        "snippet": snippet.replace("\n", " "),
    }


async def stream_chat(session_id: str, message: str, use_web_search: bool = False):
    """产出 SSE 事件（event/data），由路由层编码。"""
    message = message.strip()
    if not message:
        yield {"event": "error", "data": {"message": "请输入问题内容"}}
        return

    # 1) RAG 预检索（保证每轮都有参考片段展示）
    references = await asyncio.to_thread(retrieve, message)
    yield {
        "event": "references",
        "data": {"items": [_public_reference(item) for item in references]},
    }

    # 2) 组装多轮上下文
    input_items = [
        {"role": item["role"], "content": item["content"]}
        for item in sessions.history(session_id)
    ]
    input_items.append(
        {"role": "user", "content": prompts.compose_user_input(message, references)}
    )
    tools = build_tools(use_web_search)
    answer_parts: list[str] = []

    try:
        # 3) Agent 循环：模型决定是否调用工具，最多 MAX_TOOL_ROUNDS 轮
        for _ in range(config.settings.max_tool_rounds):
            completed = None
            async for event in ark_client.stream_response(input_items, tools):
                if event["type"] == "text_delta":
                    answer_parts.append(event["delta"])
                    yield {"event": "delta", "data": {"text": event["delta"]}}
                elif event["type"] == "completed":
                    completed = event["response"]
            if completed is None:
                raise RuntimeError("模型未返回完整响应，请重试")

            output = completed.get("output") or []

            # 内置联网搜索：由方舟服务端执行，仅做前端展示
            for item in output:
                if item.get("type") == "web_search_call":
                    call_id = item.get("id") or uuid.uuid4().hex
                    yield {
                        "event": "tool_call",
                        "data": {"id": call_id, "name": "web_search", "arguments": "{}"},
                    }
                    yield {
                        "event": "tool_result",
                        "data": {
                            "id": call_id,
                            "name": "web_search",
                            "result": "已执行联网搜索（火山方舟内置工具）",
                        },
                    }

            function_calls = [item for item in output if item.get("type") == "function_call"]
            if not function_calls:
                break

            # 先回填所有 function_call，再逐个执行并回填结果
            pending = []
            for item in function_calls:
                call_id = item.get("call_id") or uuid.uuid4().hex
                name = item.get("name") or ""
                arguments_raw = item.get("arguments") or "{}"
                pending.append(
                    {"call_id": call_id, "name": name, "arguments_raw": arguments_raw}
                )
                input_items.append(
                    {
                        "type": "function_call",
                        "call_id": call_id,
                        "name": name,
                        "arguments": arguments_raw,
                    }
                )

            for call in pending:
                yield {
                    "event": "tool_call",
                    "data": {
                        "id": call["call_id"],
                        "name": call["name"],
                        "arguments": call["arguments_raw"],
                    },
                }
                try:
                    arguments = json.loads(call["arguments_raw"]) if call["arguments_raw"].strip() else {}
                    if not isinstance(arguments, dict):
                        arguments = {}
                    result = await asyncio.to_thread(
                        execute_tool, call["name"], arguments
                    )
                except json.JSONDecodeError:
                    result = "工具参数解析失败，请检查模型输出"
                except Exception as exc:
                    result = f"工具执行失败：{exc}"
                yield {
                    "event": "tool_result",
                    "data": {
                        "id": call["call_id"],
                        "name": call["name"],
                        "result": result[:800],
                    },
                }
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": call["call_id"],
                        "output": result,
                    }
                )
        else:
            yield {
                "event": "error",
                "data": {"message": "已达到最大工具调用轮数，任务未完成"},
            }
            return

        answer = "".join(answer_parts).strip()
        if not answer:
            answer = "（模型未生成文本回答，请重试或换一种问法）"
            yield {"event": "delta", "data": {"text": answer}}

        sessions.append(session_id, message, answer)
        logger.info(
            "对话完成：session=%s 回答字符数=%d 参考片段=%d",
            session_id,
            len(answer),
            len(references),
        )
        yield {"event": "done", "data": {"answer": answer}}
    except Exception as exc:
        logger.exception("对话处理失败")
        yield {"event": "error", "data": {"message": str(exc)}}
