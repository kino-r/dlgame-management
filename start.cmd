@echo off
setlocal
cd /d "%~dp0"
if not exist ".runtime\python.exe" (
  echo Run setup first: powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
  pause
  exit /b 1
)
".runtime\python.exe" -B "launcher\app.py"
if errorlevel 1 pause
