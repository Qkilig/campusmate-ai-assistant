"""FastAPI 应用入口：启动自检、API 挂载、静态页面。"""
import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import config
from app.api.routes import router as api_router
from app.services.kb_service import kb_service

settings = config.settings


def _setup_logging() -> None:
    settings.ensure_dirs()
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(formatter)
        root.addHandler(console)
    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        file_handler = logging.FileHandler(
            settings.logs_dir / "app.log", encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)


_setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("服务启动：检查知识库索引…")
    try:
        stats = await asyncio.to_thread(kb_service.ensure_ready)
        logger.info(
            "知识库就绪：文档 %s 篇 / 切片 %s 个（FAISS=%s）",
            stats["documents"],
            stats["chunks"],
            stats["faiss"],
        )
    except Exception:
        logger.exception("知识库初始化失败，请检查依赖安装与 Embedding 模型下载")
    if not settings.ark_api_key:
        logger.warning("未检测到 ARK_API_KEY，对话功能将不可用")
    yield


app = FastAPI(
    title="CampusMate 校园智能助手",
    description="基于火山方舟 LLM + RAG + 工具调用 Agent 的第四阶段项目",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router)

static_dir = settings.base_dir / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port)
