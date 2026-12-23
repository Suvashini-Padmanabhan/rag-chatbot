"""All settings in one place. Each can be overridden with an environment variable."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = Path(os.getenv("RAG_DB_DIR", BASE_DIR / "data" / "chroma"))

LLM_MODEL = os.getenv("RAG_LLM_MODEL", "llama3.2:3b")
EMBED_MODEL = os.getenv("RAG_EMBED_MODEL", "nomic-embed-text")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

# Graphics card layers used by Ollama. 0 = run on the processor, which avoids
# CUDA crashes with older NVIDIA drivers. Set RAG_NUM_GPU=-1 to use the card.
NUM_GPU = int(os.getenv("RAG_NUM_GPU", "0"))

CHUNK_SIZE = 1000       # characters
CHUNK_OVERLAP = 150
TOP_K = 5               # chunks sent to the model
CANDIDATES = 20         # chunks taken from each search before merging

OCR_LANG = os.getenv("RAG_OCR_LANG", "eng")
OCR_MIN_CHARS = 30      # a PDF page with less text than this is treated as scanned
TESSERACT_PATHS = [
    os.getenv("TESSERACT_CMD", ""),
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
]
