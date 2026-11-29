@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Project Python environment missing: .venv\Scripts\python.exe
  exit /b 1
)
".venv\Scripts\python.exe" -u "scripts\start_local.py"
exit /b %errorlevel%
