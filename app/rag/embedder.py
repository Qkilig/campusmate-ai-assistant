"""本地 Embedding：bge-small-zh-v1.5，懒加载并归一化。"""
import logging
import threading

import numpy as np

from app import config

logger = logging.getLogger(__name__)


class Embedder:
    """封装 sentence-transformers，模型首次使用时才加载。"""

    def __init__(self) -> None:
        self._model = None
        self._lock = threading.Lock()

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    def _ensure_model(self):
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                logger.info("加载 Embedding 模型：%s（首次运行需下载，请耐心等待）", config.settings.embed_model)
                self._model = SentenceTransformer(
                    config.settings.embed_model, device=config.settings.embed_device
                )
                logger.info("Embedding 模型加载完成")
        return self._model

    def encode_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype="float32")
        model = self._ensure_model()
        vectors = model.encode(
            texts,
            batch_size=config.settings.embed_batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype="float32")

    def encode_query(self, text: str) -> np.ndarray:
        model = self._ensure_model()
        try:
            vector = model.encode(
                [text],
                prompt_name="query",
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        except Exception:
            vector = model.encode(
                [text], normalize_embeddings=True, show_progress_bar=False
            )
        return np.asarray(vector, dtype="float32")


embedder = Embedder()
