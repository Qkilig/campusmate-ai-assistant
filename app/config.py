"""全局配置：统一从 .env 读取，代码中禁止硬编码密钥。"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

# 必须在导入 sentence-transformers / huggingface_hub 之前设置镜像
os.environ.setdefault("HF_ENDPOINT", os.getenv("HF_ENDPOINT") or "https://hf-mirror.com")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class Settings:
    """应用配置，全部来自环境变量 / .env。"""

    # 火山方舟
    ark_api_key: str = os.getenv("ARK_API_KEY", "")
    ark_base_url: str = os.getenv(
        "ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"
    ).rstrip("/")
    ark_model: str = os.getenv("ARK_MODEL", "deepseek-v4-1-flash-economy-261017")

    # 本地 Embedding
    embed_model: str = os.getenv("EMBED_MODEL", "BAAI/bge-small-zh-v1.5")
    embed_device: str = os.getenv("EMBED_DEVICE", "cpu")
    embed_batch_size: int = _int("EMBED_BATCH_SIZE", 32)

    # RAG 参数
    top_k: int = _int("TOP_K", 4)
    chunk_size: int = _int("CHUNK_SIZE", 250)
    chunk_overlap: int = _int("CHUNK_OVERLAP", 40)

    # 对话参数
    history_rounds: int = _int("HISTORY_ROUNDS", 3)
    max_tool_rounds: int = _int("MAX_TOOL_ROUNDS", 5)
    request_timeout: int = _int("REQUEST_TIMEOUT", 300)

    # 服务
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = _int("PORT", 8000)

    # 目录
    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    kb_dir: Path = BASE_DIR / "data" / "knowledge_base"
    uploads_dir: Path = BASE_DIR / "data" / "uploads"
    notes_dir: Path = BASE_DIR / "data" / "notes"
    index_dir: Path = BASE_DIR / "data" / "index"
    logs_dir: Path = BASE_DIR / "logs"

    def ensure_dirs(self) -> None:
        for path in (
            self.uploads_dir,
            self.notes_dir,
            self.index_dir,
            self.logs_dir,
            self.kb_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
