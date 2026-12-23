"""Turn files into text chunks: pypdf first, Tesseract OCR for scanned pages."""
import hashlib
import io
import os

import pypdfium2 as pdfium
import pytesseract
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from PIL import Image
from pypdf import PdfReader

import config

for _path in config.TESSERACT_PATHS:
    if _path and os.path.isfile(_path):
        pytesseract.pytesseract.tesseract_cmd = _path
        break

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
SUPPORTED = (".pdf", ".txt", ".md") + IMAGE_TYPES


def _ocr(image):
    return pytesseract.image_to_string(image, lang=config.OCR_LANG)


def _pdf_pages(data):
    reader = PdfReader(io.BytesIO(data))
    renderer = None
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        used_ocr = False
        if len(text.strip()) < config.OCR_MIN_CHARS:
            renderer = renderer or pdfium.PdfDocument(data)
            image = renderer[number - 1].render(scale=300 / 72).to_pil()
            scanned = _ocr(image)
            if len(scanned.strip()) > len(text.strip()):
                text, used_ocr = scanned, True
        yield number, text, used_ocr


def extract_pages(name, data):
    """Yield (page_number, text, used_ocr) for one file."""
    lower = name.lower()
    if lower.endswith(".pdf"):
        yield from _pdf_pages(data)
    elif lower.endswith(IMAGE_TYPES):
        yield 1, _ocr(Image.open(io.BytesIO(data))), True
    elif lower.endswith((".txt", ".md")):
        yield 1, data.decode("utf-8", errors="replace"), False
    else:
        raise ValueError(f"Unsupported file type: {name}")


def load_chunks(name, data):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP
    )
    file_hash = hashlib.sha256(data).hexdigest()[:16]
    chunks = []
    for page, text, used_ocr in extract_pages(name, data):
        for index, piece in enumerate(splitter.split_text(text)):
            chunks.append(Document(
                id=f"{name}:{file_hash}:{page}:{index}",
                page_content=piece,
                metadata={"source": name, "page": page, "ocr": used_ocr},
            ))
    return chunks
