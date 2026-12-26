"""火山方舟 Responses API 客户端：SSE 流式解析 + Function Calling。"""
import json
import logging
from typing import AsyncIterator

import httpx

from app import config

logger = logging.getLogger(__name__)


class ArkError(RuntimeError):
    """火山方舟接口异常。"""


class ArkClient:
    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            timeout = httpx.Timeout(
                config.settings.request_timeout, connect=15.0, write=30.0, pool=15.0
            )
            self._client = httpx.AsyncClient(timeout=timeout)
        return self._client

    async def stream_response(
        self,
        input_items: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncIterator[dict]:
        """调用 /responses 并逐条产出事件。

        产出的事件：
        - {"type": "text_delta", "delta": str}
        - {"type": "completed", "response": dict}
        """
        settings = config.settings
        if not settings.ark_api_key:
            raise ArkError("未配置 ARK_API_KEY，请在 .env 中填写火山方舟 API Key")

        url = f"{settings.ark_base_url}/responses"
        payload: dict = {
            "model": settings.ark_model,
            "input": input_items,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        headers = {
            "Authorization": f"Bearer {settings.ark_api_key}",
            "Content-Type": "application/json",
        }

        client = self._get_client()
        try:
            async with client.stream("POST", url, json=payload, headers=headers) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", errors="ignore")
                    raise ArkError(f"火山方舟接口错误 {response.status_code}: {body[:800]}")

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError:
                        logger.debug("忽略无法解析的 SSE 数据：%s", data_str[:200])
                        continue

                    event_type = event.get("type")
                    if event_type == "response.output_text.delta":
                        delta = event.get("delta") or ""
                        if delta:
                            yield {"type": "text_delta", "delta": delta}
                    elif event_type == "response.completed":
                        yield {"type": "completed", "response": event.get("response") or {}}
                    elif event_type in {"response.failed", "error"}:
                        detail = (
                            (event.get("response") or {}).get("error")
                            or event.get("error")
                            or event
                        )
                        if isinstance(detail, dict):
                            code = detail.get("code") or ""
                            message = detail.get("message") or ""
                        else:
                            code, message = "", str(detail)
                        if code == "ToolNotOpen":
                            raise ArkError(
                                "当前方舟账号未开通「联网搜索」插件，请关闭联网开关重试，"
                                "或到火山方舟控制台开通后使用"
                            )
                        raise ArkError(f"模型响应失败：{message or '未知错误'}")
        except httpx.HTTPError as exc:
            raise ArkError(f"无法连接火山方舟服务：{exc}") from exc


ark_client = ArkClient()
