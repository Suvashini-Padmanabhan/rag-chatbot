@echo off
setlocal
cd /d "%~dp0"

set "PY="
for %%P in ("py -3.12" "py -3.11" "py -3.13" "py -3.10" "python" "%USERPROFILE%\anaconda3\python.exe") do (
  if not defined PY call :trypython %%P
)
if not defined PY (
  echo Python 3.10 to 3.13 was not found. Install it with:
  echo     winget install Python.Python.3.12
  goto :fail
)

set "OLLAMA=ollama"
where ollama >nul 2>nul || set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
"%OLLAMA%" --version >nul 2>nul
if errorlevel 1 (
  echo Ollama was not found. Install it with:
  echo     winget install Ollama.Ollama
  goto :fail
)

if not exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" if not exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" (
  where tesseract >nul 2>nul || (
    echo NOTE: Tesseract was not found. Scanned pages and images will not work until you run:
    echo     winget install UB-Mannheim.TesseractOCR
  )
)

if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" goto :fail
echo Installing packages (slow the first time)...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto :fail

rem Run a separate processor-only Ollama on port 11435, which avoids CUDA driver crashes.
rem To use the graphics card instead, set RAG_NUM_GPU=-1.
if not "%RAG_NUM_GPU%"=="-1" (
  set "CUDA_VISIBLE_DEVICES=-1"
  set "OLLAMA_VULKAN=0"
  set "OLLAMA_HOST=127.0.0.1:11435"
  set "OLLAMA_URL=http://127.0.0.1:11435"
)
"%OLLAMA%" list >nul 2>nul
if errorlevel 1 (
  start "Ollama" /min "%OLLAMA%" serve
  timeout /t 5 /nobreak >nul
)
if not defined RAG_LLM_MODEL set "RAG_LLM_MODEL=llama3.2:3b"
if not defined RAG_EMBED_MODEL set "RAG_EMBED_MODEL=nomic-embed-text"
echo Downloading models if needed (about 2.3 GB the first time)...
"%OLLAMA%" pull %RAG_LLM_MODEL%
if errorlevel 1 goto :fail
"%OLLAMA%" pull %RAG_EMBED_MODEL%
if errorlevel 1 goto :fail

echo Starting at http://localhost:8600  -  close this window to stop.
".venv\Scripts\python.exe" app.py
pause
exit /b 0

:trypython
%~1 -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=%~1"
exit /b 0

:fail
echo.
echo Setup stopped. See the message above.
pause
exit /b 1
