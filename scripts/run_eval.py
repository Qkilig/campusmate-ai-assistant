"""RAG 检索自测：5 个测试问题，输出命中来源与相似度。

用法：
    python scripts/run_eval.py
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.rag.store import store  # noqa: E402
from app.services.kb_service import kb_service  # noqa: E402

# (问题, 是否应命中知识库)
QUESTIONS = [
    ("图书馆周六开放到几点？", True),
    ("国家奖学金的申请条件和金额？", True),
    ("宿舍空调坏了怎么报修？", True),
    ("补考和重修有什么规定？", True),
    ("学校游泳馆年卡多少钱？", False),
]


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    stats = kb_service.ensure_ready()
    print(f"知识库：{stats['documents']} 篇文档 / {stats['chunks']} 个切片\n")

    hit_count = 0
    for question, should_hit in QUESTIONS:
        results = store.search(question, config.settings.top_k)
        top = results[0] if results else None
        print(f"问题：{question}")
        print(f"  期望：{'命中知识库' if should_hit else '知识库无答案（应声明未找到依据）'}")
        for index, result in enumerate(results, start=1):
            snippet = result["text"][:42].replace("\n", " ")
            print(f"  [{index}] {result['filename']}  相似度 {result['score']:.3f}  {snippet}…")
        if not results:
            print("  （无检索结果）")
        elif should_hit:
            hit_count += 1
            print(f"  => Top-1 命中：{top['filename']}（{top['score']:.3f}）")
        else:
            print(f"  => Top-1 相似度 {top['score']:.3f}，需在回答中声明「知识库中未找到依据」")
        print()

    print(f"检索命中：{hit_count}/{sum(1 for _, expect in QUESTIONS if expect)} 个应命中问题")


if __name__ == "__main__":
    main()
