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

if not defined ENV_READY if exist "%~dp0.venv\Scripts\activate.bat" (
    call "%~dp0.venv\Scripts\activate.bat"
    set "ENV_READY=1"
)

if not defined ENV_READY (
    echo [ERROR] No Python environment found for the Web UI.
    echo Option A: install Anaconda/Miniconda and create the qwen3-tts env.
    echo Option B: create a local venv with system Python:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install fastapi "uvicorn[standard]" soundfile websocket-client
    echo Then run run_webui.bat again.
    pause
    exit /b 1
)

python -c "import fastapi, uvicorn, websockets" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] fastapi, uvicorn or websockets is missing from qwen3-tts.
    echo Run: pip install -r requirements.txt
    pause
    exit /b 1
)

rem Optional local settings; this file is excluded from Git.
if exist "%~dp0config\local_env.bat" call "%~dp0config\local_env.bat"

if exist "%~dp0index-tts\.venv\Scripts\python.exe" set "AVB_QWEN_START_SCRIPT=%~dp0start_indextts.ps1"
python src\ensure_qwen_server.py
if errorlevel 1 (
    echo [WARNING] Qwen3-TTS startup failed. See logs\errors.csv for details.
)
python src\webui_app.py %*
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] Web UI failed to start. Review the message above and retry.
    pause
)
exit /b %EXIT_CODE%
