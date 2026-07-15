@echo off
setlocal
cd /d "%~dp0"

rem Keep this launcher ASCII-only so cmd.exe can parse it on every code page.
set "ENV_READY="
where conda >nul 2>&1
if not errorlevel 1 (
    call conda activate qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)

if not defined ENV_READY if exist "%LOCALAPPDATA%\anaconda3\Scripts\activate.bat" (
    call "%LOCALAPPDATA%\anaconda3\Scripts\activate.bat" qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)
if not defined ENV_READY if exist "%LOCALAPPDATA%\miniconda3\Scripts\activate.bat" (
    call "%LOCALAPPDATA%\miniconda3\Scripts\activate.bat" qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)
if not defined ENV_READY if exist "%USERPROFILE%\anaconda3\Scripts\activate.bat" (
    call "%USERPROFILE%\anaconda3\Scripts\activate.bat" qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)
if not defined ENV_READY if exist "%USERPROFILE%\miniconda3\Scripts\activate.bat" (
    call "%USERPROFILE%\miniconda3\Scripts\activate.bat" qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)
if not defined ENV_READY if exist "%ProgramData%\anaconda3\Scripts\activate.bat" (
    call "%ProgramData%\anaconda3\Scripts\activate.bat" qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)
if not defined ENV_READY if exist "%ProgramData%\miniconda3\Scripts\activate.bat" (
    call "%ProgramData%\miniconda3\Scripts\activate.bat" qwen3-tts
    if not errorlevel 1 set "ENV_READY=1"
)

if not defined ENV_READY (
    echo [ERROR] Conda or the qwen3-tts environment was not found.
    echo Open Anaconda Prompt and run: conda activate qwen3-tts
    echo Then return to this project and run: run_webui.bat
    pause
    exit /b 1
)

python -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] fastapi or uvicorn is missing from qwen3-tts.
    echo Run: pip install -r requirements.txt
    pause
    exit /b 1
)

python src\webui_app.py %*
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] Web UI failed to start. Review the message above and retry.
    pause
)
exit /b %EXIT_CODE%
