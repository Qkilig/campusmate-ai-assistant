"""知识库服务：导入、删除、重建、统计。"""
import logging
import re
from pathlib import Path

from app import config
from app.rag.loader import SUPPORTED_SUFFIXES, load_document, load_directory
from app.rag.store import store

logger = logging.getLogger(__name__)


def _safe_filename(filename: str) -> str:
    name = Path(filename or "").name
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip()
    return name or "upload.txt"


class KBService:
    """面向 API 的知识库操作封装。"""

    def _collect_documents(self) -> list[dict]:
        documents: list[dict] = []
        for folder, source in (
            (config.settings.kb_dir, "builtin"),
            (config.settings.uploads_dir, "upload"),
        ):
            for doc in load_directory(folder):
                documents.append(
                    {"filename": doc["filename"], "source": source, "text": doc["text"]}
                )
        return documents

    def ensure_ready(self) -> dict:
        stats = store.stats()
        if stats["chunks"] == 0:
            logger.info("向量索引为空，开始首次入库…")
            stats = self.rebuild_all()
        return stats

    def rebuild_all(self) -> dict:
        documents = self._collect_documents()
        if not documents:
            logger.warning("知识库目录为空：%s", config.settings.kb_dir)
        stats = store.rebuild(documents)
        logger.info("知识库重建完成：%s", stats)
        return stats

    def add_upload(self, filename: str, data: bytes) -> dict:
        filename = _safe_filename(filename)
        suffix = Path(filename).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise ValueError("仅支持 txt / md / pdf / docx 文件")
        if not data:
            raise ValueError("文件内容为空")
        config.settings.ensure_dirs()
        path = config.settings.uploads_dir / filename
        path.write_bytes(data)
        try:
            text = load_document(path)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        result = store.add_documents(
            [{"filename": filename, "source": "upload", "text": text}]
        )
        return {"filename": filename, "chars": len(text), **result}

    def delete_document(self, doc_id: str) -> dict:
        target = next(
            (doc for doc in store.list_documents() if doc["doc_id"] == doc_id), None
        )
        if target is None or not store.remove_document(doc_id):
            raise KeyError("文档不存在")
        # 上传来源的文档同时删除源文件，避免重建索引时又被导入
        if target["source"] == "upload":
            (config.settings.uploads_dir / target["filename"]).unlink(missing_ok=True)
        return store.stats()

    def stats(self) -> dict:
        return store.stats()

    def list_documents(self) -> list[dict]:
        return store.list_documents()


kb_service = KBService()
