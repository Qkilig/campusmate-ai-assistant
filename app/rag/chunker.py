"""中文友好的文本切分：按句子聚合，带重叠。"""
import re

from app import config

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*")


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for paragraph in text.split("\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        for part in _SENTENCE_SPLIT.split(paragraph):
            part = part.strip()
            if part:
                sentences.append(part)
    return sentences


def split_text(
    text: str,
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> list[str]:
    """把长文本切成若干 chunk。

    - 按句子聚合，尽量不截断句子；
    - 超过 chunk_size 的单句会硬切；
    - 相邻 chunk 之间有约 overlap 字的重叠，保证检索上下文连续。
    """
    chunk_size = chunk_size or config.settings.chunk_size
    overlap = overlap if overlap is not None else config.settings.chunk_overlap
    overlap = max(0, min(overlap, chunk_size // 2))

    text = _normalize(text)
    if not text:
        return []
    sentences = _split_sentences(text)

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sentence in sentences:
        # 超长单句：先把当前缓冲输出，再滑动窗口硬切
        if len(sentence) > chunk_size:
            if current:
                chunks.append("".join(current))
                current, current_len = [], 0
            step = max(chunk_size - overlap, 1)
            for start in range(0, len(sentence), step):
                piece = sentence[start : start + chunk_size].strip()
                if piece:
                    chunks.append(piece)
                if start + chunk_size >= len(sentence):
                    break
            continue

        if current_len + len(sentence) <= chunk_size:
            current.append(sentence)
            current_len += len(sentence)
            continue

        # 放不下：输出当前块，并从尾部取若干句作为重叠
        if current:
            chunks.append("".join(current))
        tail: list[str] = []
        tail_len = 0
        for prev in reversed(current):
            if tail_len + len(prev) > overlap:
                break
            tail.insert(0, prev)
            tail_len += len(prev)
        current = tail + [sentence]
        current_len = tail_len + len(sentence)

    if current:
        chunks.append("".join(current))
    return [chunk.strip() for chunk in chunks if chunk.strip()]
