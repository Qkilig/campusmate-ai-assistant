"""Agent 工具：6 个自定义工具（由模型决定是否调用）+ 方舟内置联网搜索。"""
import ast
import json
import logging
import math
import operator as op
import re
import urllib.parse
import urllib.request
from datetime import datetime

from app import config
from app.rag.store import store

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 工具 Schema（Responses API function tools）
# ---------------------------------------------------------------------------
TOOL_DEFINITIONS: list[dict] = [
    {
        "type": "function",
        "name": "search_knowledge_base",
        "description": "检索明德大学校园知识库，返回与问题最相关的片段及来源文件名。当预检索内容不足或问题涉及多个子话题时使用。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词或问题，尽量具体"}
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "calculator",
        "description": "执行算术表达式计算，支持 + - * / // % **、括号，以及 sqrt/log/exp/sin/cos/tan/abs/round 等函数。",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "要计算的表达式，例如：(8000-500)*0.03 或 sqrt(2)",
                }
            },
            "required": ["expression"],
        },
    },
    {
        "type": "function",
        "name": "get_current_time",
        "description": "获取当前日期、星期和时间（北京时间）。",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "get_weather",
        "description": "查询指定城市的实时天气与当日温度范围。",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "城市名称，例如：北京、上海、广州"}
            },
            "required": ["city"],
        },
    },
    {
        "type": "function",
        "name": "save_note",
        "description": "把用户需要记录的内容保存为本地笔记文件。",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "笔记标题（简短）"},
                "content": {"type": "string", "description": "笔记正文内容"},
            },
            "required": ["title", "content"],
        },
    },
    {
        "type": "function",
        "name": "list_notes",
        "description": "列出本地已保存的笔记文件。",
        "parameters": {"type": "object", "properties": {}},
    },
]

WEB_SEARCH_TOOL = {"type": "web_search", "max_keyword": 3}

TOOL_NAMES = {
    "search_knowledge_base": "知识库检索",
    "calculator": "计算器",
    "get_current_time": "当前时间",
    "get_weather": "天气查询",
    "save_note": "保存笔记",
    "list_notes": "查看笔记",
    "web_search": "联网搜索",
}


def build_tools(include_web_search: bool = False) -> list[dict]:
    tools = list(TOOL_DEFINITIONS)
    if include_web_search:
        tools.append(dict(WEB_SEARCH_TOOL))
    return tools


# ---------------------------------------------------------------------------
# 工具实现
# ---------------------------------------------------------------------------
_ALLOWED_BINOPS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.FloorDiv: op.floordiv,
    ast.Mod: op.mod,
    ast.Pow: op.pow,
}
_ALLOWED_UNARY = {ast.UAdd: op.pos, ast.USub: op.neg}
_ALLOWED_FUNCS = {
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "abs": abs,
    "round": round,
    "max": max,
    "min": min,
}
_ALLOWED_NAMES = {"pi": math.pi, "e": math.e}


def _safe_eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise ValueError("仅支持数字常量")
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left, right = _safe_eval(node.left), _safe_eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise ValueError("指数过大，已拒绝计算")
        return _ALLOWED_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_safe_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func = _ALLOWED_FUNCS.get(node.func.id)
        if func is None:
            raise ValueError(f"不允许的函数：{node.func.id}")
        if node.keywords:
            raise ValueError("不支持关键字参数")
        return func(*[_safe_eval(arg) for arg in node.args])
    if isinstance(node, ast.Name) and node.id in _ALLOWED_NAMES:
        return _ALLOWED_NAMES[node.id]
    raise ValueError("表达式包含不允许的语法")


def _tool_kb_search(query: str) -> str:
    results = store.search(query, config.settings.top_k)
    if not results:
        return "知识库中没有检索到相关内容。"
    parts = []
    for index, result in enumerate(results, start=1):
        parts.append(
            f"[{index}] 来源：{result['filename']}（相似度 {result['score']:.3f}）\n"
            f"{result['text'][:600]}"
        )
    return "\n\n".join(parts)


def _tool_calculator(expression: str) -> str:
    expression = expression.strip()
    if not expression:
        raise ValueError("表达式为空")
    if len(expression) > 200:
        raise ValueError("表达式过长")
    tree = ast.parse(expression, mode="eval")
    value = _safe_eval(tree)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{expression} = {value}"


def _tool_current_time() -> str:
    now = datetime.now()
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    return now.strftime(f"%Y年%m月%d日 {weekdays[now.weekday()]} %H:%M:%S（本地时间）")


def _tool_weather(city: str) -> str:
    city = city.strip() or "北京"
    url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1&lang=zh"
    request = urllib.request.Request(url, headers={"User-Agent": "CampusMate/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8", errors="ignore"))
    except Exception as exc:
        return f"天气服务暂不可用（{exc}），请稍后重试或换一种方式查询。"

    current = (data.get("current_condition") or [{}])[0]
    description_list = current.get("lang_zh") or current.get("weatherDesc") or [{}]
    description = description_list[0].get("value", "未知")
    today = (data.get("weather") or [{}])[0]
    return (
        f"{city}当前天气：{description}，气温 {current.get('temp_C', '?')}°C，"
        f"体感 {current.get('FeelsLikeC', '?')}°C，湿度 {current.get('humidity', '?')}%。"
        f"今日 {today.get('mintempC', '?')}°C ~ {today.get('maxtempC', '?')}°C。"
    )


def _tool_save_note(title: str, content: str) -> str:
    config.settings.ensure_dirs()
    safe_title = re.sub(r"[^\w\u4e00-\u9fff\- ]", "", title).strip()[:40] or "note"
    content = content.strip()[:5000]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = config.settings.notes_dir / f"{timestamp}_{safe_title}.md"
    path.write_text(f"# {title.strip()}\n\n{content}\n", encoding="utf-8")
    return f"已保存笔记：{path.name}"


def _tool_list_notes() -> str:
    config.settings.ensure_dirs()
    files = sorted(config.settings.notes_dir.glob("*.md"), reverse=True)
    if not files:
        return "当前没有已保存的笔记。"
    lines = []
    for path in files[:20]:
        first_line = ""
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip():
                first_line = line.strip()
                break
        lines.append(f"- {path.name}：{first_line[:60]}")
    return "\n".join(lines)


def execute_tool(name: str, arguments: dict) -> str:
    """执行工具并返回观察结果（字符串）。异常信息也会作为观察结果交给模型。"""
    logger.info("工具调用：%s 参数=%s", name, arguments)
    try:
        if name == "search_knowledge_base":
            result = _tool_kb_search(str(arguments.get("query", "")))
        elif name == "calculator":
            result = _tool_calculator(str(arguments.get("expression", "")))
        elif name == "get_current_time":
            result = _tool_current_time()
        elif name == "get_weather":
            result = _tool_weather(str(arguments.get("city", "")))
        elif name == "save_note":
            result = _tool_save_note(
                str(arguments.get("title", "笔记")), str(arguments.get("content", ""))
            )
        elif name == "list_notes":
            result = _tool_list_notes()
        else:
            result = f"未知工具：{name}"
    except Exception as exc:
        logger.warning("工具 %s 执行失败：%s", name, exc)
        result = f"工具执行失败：{exc}"
    logger.info("工具结果：%s -> %s", name, result[:300].replace("\n", " "))
    return result
