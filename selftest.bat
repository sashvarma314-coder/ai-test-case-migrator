@echo off
cd /d "%~dp0"
title AI Test Case Migrator - Self-test
if not exist .venv\Scripts\activate.bat (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python tools\selftest.py
pause
