@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Execute instalar.ps1 primeiro. Consulte README.md.
    pause
    exit /b 1
)
start "PC CONTROL" ".venv\Scripts\pythonw.exe" "%~dp0run.py"
