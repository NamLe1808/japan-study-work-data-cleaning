@echo off
setlocal
if exist "%~dp0..\.venv\Scripts\python.exe" (
    "%~dp0..\.venv\Scripts\python.exe" -B "%~dp0cai_ai.py"
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python -B "%~dp0cai_ai.py"
    ) else (
        py -3 -B "%~dp0cai_ai.py"
    )
)
set "SETUP_RESULT=%ERRORLEVEL%"
pause
exit /b %SETUP_RESULT%
