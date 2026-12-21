@echo off
title AI Test Case Migrator - Recovery
if not exist "%~dp0tools\recovery.ps1" (
  echo  ERROR: tools\recovery.ps1 is missing. Extract the whole zip again.
  pause
  exit /b 1
)
copy /y "%~dp0tools\recovery.ps1" "%TEMP%\aitm-recovery.ps1" >nul
cd /d "%TEMP%"
start "AI Test Case Migrator - Recovery" /D "%TEMP%" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%TEMP%\aitm-recovery.ps1" -ProjectDir "%~dp0."
exit
