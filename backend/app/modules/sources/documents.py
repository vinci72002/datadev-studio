from io import BytesIO
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .schemas import MAX_FILE_BYTES, MAX_TEXT_LENGTH

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_document(extension: str, data: bytes) -> str:
    try:
        if extension == ".pdf":
            text = extract_pdf(data)
        elif extension == ".docx":
            text = extract_docx(data)
        else:
            text = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("文本文档须使用 UTF-8 编码。") from exc
    except (PyPdfError, BadZipFile, KeyError, ParseError, DefusedXmlException, OSError, RuntimeError) as exc:
        raise ValueError("无法读取该文档，请检查文件格式或加密设置。") from exc

    if not text.strip() or "\x00" in text:
        raise ValueError("文档没有可用文字。扫描版 PDF 需要先转换为可搜索文本。")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError("提取后的文档超过 250,000 字符。")
    return text


def extract_pdf(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("请先解除 PDF 密码保护。")
    if len(reader.pages) > 100:
        raise ValueError("PDF 不能超过 100 页。")

    pages = []
    size = 0
    for page in reader.pages:
        text = page.extract_text() or ""
        size += len(text)
        if size > MAX_TEXT_LENGTH:
            raise ValueError("提取后的文档超过 250,000 字符。")
        pages.append(text)
    return "\n\n".join(pages)


def extract_docx(data: bytes) -> str:
    with ZipFile(BytesIO(data)) as archive:
        entry = archive.getinfo("word/document.xml")
        if entry.file_size > MAX_FILE_BYTES:
            raise ValueError("DOCX 正文解压后超过 5 MiB。")
        root = fromstring(archive.read(entry))
    paragraphs = []
    for paragraph in root.iter(WORD + "p"):
        pieces = []
        for node in paragraph.iter():
            if node.tag == WORD + "t":
                pieces.append(node.text or "")
            elif node.tag == WORD + "tab":
                pieces.append("\t")
            elif node.tag in (WORD + "br", WORD + "cr"):
                pieces.append("\n")
        paragraphs.append("".join(pieces))
    return "\n".join(paragraphs)
