@echo off
cd /d "%~dp0"
title AI Test Case Migrator
if not exist .venv\Scripts\activate.bat (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python app.py
pause
