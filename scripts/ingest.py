"""重建知识库索引。

用法：
    python scripts/ingest.py
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.services.kb_service import kb_service  # noqa: E402


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    config.settings.ensure_dirs()
    stats = kb_service.rebuild_all()
    print("=" * 56)
    print(f"知识库重建完成：{stats['documents']} 篇文档 / {stats['chunks']} 个切片")
    print(f"FAISS 可用：{stats['faiss']}")
    for doc in kb_service.list_documents():
        source = "内置" if doc["source"] == "builtin" else "上传"
        print(f"  - [{source}] {doc['filename']}（{doc['chunks']} 个切片）")
    print("=" * 56)


if __name__ == "__main__":
    main()
