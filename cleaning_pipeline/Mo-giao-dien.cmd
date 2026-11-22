@echo off
setlocal
set "APP_PYTHON=%~dp0..\.venv\Scripts\pythonw.exe"
if not exist "%APP_PYTHON%" (
    echo Missing Python environment. See cleaning_pipeline\README.md.
    pause
    exit /b 1
)
start "" "%APP_PYTHON%" -B "%~dp0gui.py"
