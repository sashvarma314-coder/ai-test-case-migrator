@echo off
title AI Test Case Migrator - Deep clean
echo.
echo  Starting the deep clean uninstaller...
echo  (It runs from a temporary copy, so the project folder can be deleted.)
echo.
if not exist "%~dp0tools\uninstall.ps1" (
  echo  ERROR: tools\uninstall.ps1 is missing. Extract the whole zip again.
  pause
  exit /b 1
)
copy /y "%~dp0tools\uninstall.ps1" "%TEMP%\aitm-uninstall.ps1" >nul
cd /d "%TEMP%"
start "AI Test Case Migrator - Deep clean" /D "%TEMP%" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%TEMP%\aitm-uninstall.ps1" -ProjectDir "%~dp0."
exit
