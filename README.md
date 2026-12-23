# Document chatbot (runs locally)

Ollama, LangChain, ChromaDB, BM25 hybrid search, pypdf, Tesseract OCR, FastAPI with a custom web UI.

## Run it
Double-click `Start-Chatbot.bat`. The first run installs packages and downloads models.
If something is missing it prints the command to install it:

    winget install Python.Python.3.12
    winget install Ollama.Ollama
    winget install UB-Mannheim.TesseractOCR

The app opens at http://localhost:8600. Add files in the library, then ask questions.

## How it works
1. `rag/ingest.py`: pypdf reads each page; pages with almost no text are OCR'd.
2. `rag/store.py`: ChromaDB vector search and BM25 keyword search, merged by rank.
3. `rag/chat.py`: follow-up questions are rewritten, then answered with citations.

## Web interface
`app.py` is the FastAPI server. `static/` holds the page (HTML, CSS, JavaScript; no build step).

## Settings
Edit `config.py`. A larger model (for example `llama3.1:8b`) answers better but needs
more memory. Set the `RAG_LLM_MODEL` environment variable to switch.
If you change the embedding model, delete the `data` folder and add the files again.
