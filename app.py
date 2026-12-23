"""Web server: serves the UI in static/ and a small JSON API."""
import json
import os
import threading
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import config
from rag import chat
from rag.ingest import SUPPORTED, load_chunks
from rag.store import HybridStore

HOST = "127.0.0.1"
PORT = int(os.getenv("RAG_PORT", "8600"))
MAX_BYTES = 50 * 1024 * 1024
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Document Chatbot", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_store = None
lock = threading.RLock()


def get_store():
    global _store
    with lock:
        if _store is None:
            _store = HybridStore()
        return _store


def from_this_app(x_app: str = Header(default="")):
    """Other websites cannot send this header, so they cannot change your data."""
    if x_app != "rag-chatbot":
        raise HTTPException(403, "Request not allowed.")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status():
    try:
        with urllib.request.urlopen(f"{config.OLLAMA_URL}/api/tags", timeout=3) as reply:
            names = {m["name"] for m in json.load(reply)["models"]}
    except Exception:
        return {"ready": False, "message": "Ollama is not running", "model": config.LLM_MODEL}
    missing = [m for m in (config.LLM_MODEL, config.EMBED_MODEL)
               if m not in names and f"{m}:latest" not in names]
    message = f"Model not downloaded: {', '.join(missing)}" if missing else "Ready"
    return {"ready": not missing, "message": message, "model": config.LLM_MODEL}


@app.get("/api/documents")
def documents():
    with lock:
        counts = {}
        for doc in get_store().docs.values():
            name = doc.metadata["source"]
            counts[name] = counts.get(name, 0) + 1
    return {"documents": [{"name": n, "chunks": counts[n]} for n in sorted(counts)],
            "types": list(SUPPORTED)}


@app.post("/api/documents", dependencies=[Depends(from_this_app)])
def add_document(file: UploadFile = File(...)):
    name = Path(file.filename or "").name
    if not name.lower().endswith(SUPPORTED):
        raise HTTPException(400, "This file type is not supported.")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 50 MB.")
    try:
        chunks = load_chunks(name, data)
    except Exception as error:
        raise HTTPException(400, f"Could not read this file: {error}")
    if not chunks:
        raise HTTPException(400, "No text was found in this file.")
    try:
        with lock:
            get_store().add(name, chunks)
    except Exception as error:
        raise HTTPException(503, f"Could not index the file. Is Ollama running? {error}")
    return {"name": name, "chunks": len(chunks)}


@app.delete("/api/documents", dependencies=[Depends(from_this_app)])
def delete_document(name: str):
    with lock:
        get_store().delete(name)
    return {"deleted": name}


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = []
    keyword_weight: float = Field(0.5, ge=0, le=1)


@app.post("/api/chat", dependencies=[Depends(from_this_app)])
def ask(body: Question):
    """Stream one JSON object per line: sources, then tokens, then done or error."""
    def line(**event):
        return json.dumps(event) + "\n"

    def events():
        try:
            history = [(t.role, t.content) for t in body.history[-6:]]
            model = chat.llm()
            query = chat.standalone_query(model, body.question, history)
            with lock:
                docs = get_store().search(query, keyword_weight=body.keyword_weight)
            if not docs:
                yield line(type="error", message="Add a document first.")
                return
            yield line(type="sources", sources=[
                {**d.metadata, "text": d.page_content} for d in docs])
            for token in chat.stream_answer(model, body.question, docs, history):
                yield line(type="token", text=token)
            yield line(type="done")
        except Exception as error:
            yield line(type="error",
                       message=f"No answer. Check that Ollama is running. {error}")

    return StreamingResponse(events(), media_type="application/x-ndjson")


if __name__ == "__main__":
    if not os.getenv("RAG_NO_BROWSER"):
        threading.Timer(2.0, webbrowser.open, [f"http://localhost:{PORT}"]).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
