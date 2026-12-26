"""向量库：FAISS（不可用时降级为 numpy 余弦检索）+ 元数据持久化。"""
import hashlib
import json
import logging
import threading

import numpy as np

from app import config
from app.rag.chunker import split_text
from app.rag.embedder import embedder

try:  # pragma: no cover - 环境差异
    import faiss

    FAISS_AVAILABLE = True
except Exception:  # pragma: no cover
    faiss = None
    FAISS_AVAILABLE = False

logger = logging.getLogger(__name__)

META_FILE = config.settings.index_dir / "chunks.json"
EMB_FILE = config.settings.index_dir / "embeddings.npy"
INDEX_FILE = config.settings.index_dir / "index.faiss"


def _doc_id(source: str, filename: str) -> str:
    return hashlib.md5(f"{source}:{filename}".encode("utf-8")).hexdigest()[:12]


class VectorStore:
    """进程内单例：切片元数据与向量一一对应，写入后立即持久化。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: list[dict] = []
        self._embeddings = np.zeros((0, 0), dtype="float32")
        self._index = None
        self._loaded = False

    # ---------- 持久化 ----------
    def _save(self) -> None:
        config.settings.ensure_dirs()
        META_FILE.write_text(
            json.dumps(self._records, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        np.save(EMB_FILE, self._embeddings)
        if FAISS_AVAILABLE and self._index is not None:
            # 用序列化 + Python 文件写入，避免 FAISS C++ 层在中文路径下打开文件失败
            with open(INDEX_FILE, "wb") as handle:
                np.save(handle, faiss.serialize_index(self._index))

    def _load(self) -> None:
        if self._loaded:
            return
        config.settings.ensure_dirs()
        if META_FILE.exists() and EMB_FILE.exists():
            try:
                self._records = json.loads(META_FILE.read_text(encoding="utf-8"))
                self._embeddings = np.load(EMB_FILE).astype("float32")
            except Exception:
                logger.exception("索引加载失败，将使用空索引")
                self._records = []
                self._embeddings = np.zeros((0, 0), dtype="float32")
        self._load_or_build_index()
        self._loaded = True

    def _load_or_build_index(self) -> None:
        self._index = None
        if not FAISS_AVAILABLE or not self._records:
            return
        try:
            if INDEX_FILE.exists():
                with open(INDEX_FILE, "rb") as handle:
                    index = faiss.deserialize_index(np.load(handle))
                if index.ntotal == len(self._records) and index.d == self._embeddings.shape[1]:
                    self._index = index
                    return
        except Exception:
            logger.warning("FAISS 索引文件不可用，重新构建")
        self._build_index()

    def _build_index(self) -> None:
        self._index = None
        if not FAISS_AVAILABLE or not self._records:
            return
        index = faiss.IndexFlatIP(self._embeddings.shape[1])
        index.add(self._embeddings)
        self._index = index

    def _replace(self, records: list[dict]) -> None:
        """整体替换索引内容并持久化（数据量小，重建成本低且一致性好）。"""
        if records:
            vectors = embedder.encode_documents([record["text"] for record in records])
        else:
            vectors = np.zeros((0, 0), dtype="float32")
        self._records = records
        self._embeddings = vectors
        self._build_index()
        self._save()

    # ---------- 写入 ----------
    def rebuild(self, documents: list[dict]) -> dict:
        """全量重建。documents: [{filename, source, text}]。"""
        with self._lock:
            self._load()
            records: list[dict] = []
            for doc in documents:
                did = _doc_id(doc["source"], doc["filename"])
                chunks = split_text(doc["text"])
                for index, chunk in enumerate(chunks):
                    records.append(
                        {
                            "chunk_id": f"{did}-{index:03d}",
                            "doc_id": did,
                            "filename": doc["filename"],
                            "source": doc["source"],
                            "text": chunk,
                        }
                    )
            self._replace(records)
            logger.info(
                "索引重建完成：%d 篇文档 / %d 个切片（faiss=%s）",
                len({record["doc_id"] for record in records}),
                len(records),
                FAISS_AVAILABLE,
            )
            return self.stats()

    def add_documents(self, documents: list[dict]) -> dict:
        """增量入库（同名同来源文档会覆盖旧切片）。"""
        with self._lock:
            self._load()
            incoming_keys = {_doc_id(doc["source"], doc["filename"]) for doc in documents}
            kept = [record for record in self._records if record["doc_id"] not in incoming_keys]
            new_records: list[dict] = []
            for doc in documents:
                did = _doc_id(doc["source"], doc["filename"])
                for index, chunk in enumerate(split_text(doc["text"])):
                    new_records.append(
                        {
                            "chunk_id": f"{did}-{index:03d}",
                            "doc_id": did,
                            "filename": doc["filename"],
                            "source": doc["source"],
                            "text": chunk,
                        }
                    )
            self._replace(kept + new_records)
            logger.info("增量入库：%s，新增 %d 个切片", [d["filename"] for d in documents], len(new_records))
            return {"added_chunks": len(new_records), **self.stats()}

    def remove_document(self, doc_id: str) -> bool:
        with self._lock:
            self._load()
            kept = [record for record in self._records if record["doc_id"] != doc_id]
            if len(kept) == len(self._records):
                return False
            self._replace(kept)
            logger.info("删除文档：%s", doc_id)
            return True

    # ---------- 检索 ----------
    def search(self, query: str, k: int | None = None) -> list[dict]:
        with self._lock:
            self._load()
            k = min(k or config.settings.top_k, len(self._records))
            if k <= 0 or not query.strip():
                return []
            query_vector = embedder.encode_query(query)
            if self._index is not None and self._index.ntotal == len(self._records):
                scores, ids = self._index.search(query_vector, k)
                pairs = [
                    (int(idx), float(score))
                    for idx, score in zip(ids[0], scores[0])
                    if idx >= 0
                ]
            else:  # numpy 降级：向量已归一化，点积即余弦相似度
                similarities = self._embeddings @ query_vector[0]
                order = np.argsort(-similarities)[:k]
                pairs = [(int(idx), float(similarities[idx])) for idx in order]
            return [dict(self._records[idx], score=score) for idx, score in pairs]

    # ---------- 统计 ----------
    def stats(self) -> dict:
        with self._lock:
            self._load()
            return {
                "documents": len({record["doc_id"] for record in self._records}),
                "chunks": len(self._records),
                "faiss": FAISS_AVAILABLE,
            }

    def list_documents(self) -> list[dict]:
        with self._lock:
            self._load()
            grouped: dict[str, dict] = {}
            for record in self._records:
                item = grouped.setdefault(
                    record["doc_id"],
                    {
                        "doc_id": record["doc_id"],
                        "filename": record["filename"],
                        "source": record["source"],
                        "chunks": 0,
                        "chars": 0,
                    },
                )
                item["chunks"] += 1
                item["chars"] += len(record["text"])
            return list(grouped.values())


store = VectorStore()
