@echo off
setlocal
cd /d "%~dp0"
title AI Test Case Migrator - Setup
echo ==========================================================
echo  AI Test Case Migrator - one-time setup
echo  Needs internet only for this setup. After that it runs offline.
echo ==========================================================
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo [FAIL] Python not found. Install Python 3.11 or newer from https://www.python.org/downloads/
  echo        Tick "Add python.exe to PATH" during the install, then run setup.bat again.
  pause
  exit /b 1
)
%PY% --version
echo.
echo [1/4] Creating the Python environment...
if not exist .venv\Scripts\activate.bat %PY% -m venv .venv
if not exist .venv\Scripts\activate.bat (
  echo [FAIL] Could not create the Python environment.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
echo [2/4] Installing Python packages...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo [FAIL] Package install failed. Check the internet connection and run setup.bat again.
  pause
  exit /b 1
)
echo [3/4] Checking Ollama...
where ollama >nul 2>nul
if errorlevel 1 (
  echo [FAIL] Ollama is not installed. Install it from https://ollama.com/download then run setup.bat again.
  pause
  exit /b 1
)
echo [4/4] Downloading the AI model qwen2.5:7b - about 4.7 GB, one time only...
ollama pull qwen2.5:7b
if errorlevel 1 (
  echo [FAIL] Model download failed. Open the Ollama app from the Start menu first, then run setup.bat again.
  pause
  exit /b 1
)
setx OLLAMA_NUM_PARALLEL 4 >nul
if not exist sample_data\ground_truth.json python tools\generate_sample_data.py
echo.
echo ==========================================================
echo  Setup complete.
echo  1. Quit Ollama once: right-click the llama icon near the clock - Quit Ollama.
echo     Then open Ollama again from the Start menu. This lets it work on 4 test cases at once.
echo  2. Double-click selftest.bat to check the AI.
echo  3. Double-click run.bat to start the app.
echo ==========================================================
pause
