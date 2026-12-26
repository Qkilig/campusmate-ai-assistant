"""文档解析：支持 txt / md / pdf / docx。"""
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown", ".pdf", ".docx"}


def _decode_bytes(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_document(path: Path) -> str:
    """读取单个文件并返回纯文本；不支持的类型抛出 ValueError。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"不支持的文件类型：{suffix or '无后缀'}")
    if not path.exists():
        raise FileNotFoundError(f"文件不存在：{path}")

    if suffix in {".txt", ".md", ".markdown"}:
        text = _decode_bytes(path.read_bytes())
    elif suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    else:  # .docx
        import docx

        document = docx.Document(str(path))
        parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        text = "\n".join(parts)

    text = _clean(text)
    if not text:
        raise ValueError(f"文档解析后没有可用文本：{path.name}")
    return text


def load_directory(directory: Path) -> list[dict]:
    """读取目录下所有受支持的文件。返回 [{filename, source, text}]。"""
    documents: list[dict] = []
    directory = Path(directory)
    if not directory.exists():
        return documents
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        try:
            text = load_document(path)
            documents.append({"filename": path.name, "text": text})
            logger.info("加载文档：%s（%d 字）", path.name, len(text))
        except Exception as exc:  # 单个文件失败不影响整体
            logger.warning("跳过文档 %s：%s", path.name, exc)
    return documents
