@echo off
setlocal
set "APP_PYTHON=%~dp0..\.venv\Scripts\pythonw.exe"
if exist "%APP_PYTHON%" (
    start "" "%APP_PYTHON%" -B "%~dp0gui.py"
    exit /b 0
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -B "%~dp0gui.py"
) else (
    python -B "%~dp0gui.py"
)
if errorlevel 1 pause
