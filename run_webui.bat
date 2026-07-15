@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

rem 優先使用 PATH 內的 conda；一般桌面捷徑環境則尋找常見安裝位置。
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
    echo 找不到可用的 conda，無法啟用 qwen3-tts 環境。
    echo 請先從 Anaconda Prompt 執行：conda activate qwen3-tts
    echo 再回到專案目錄執行：run_webui.bat
    pause
    exit /b 1
)

python -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 (
    echo qwen3-tts 環境缺少 fastapi 或 uvicorn，請執行：pip install -r requirements.txt
    pause
    exit /b 1
)

python src\webui_app.py %*
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo Web UI 啟動失敗，請依上方訊息修正後重試。
    pause
)
exit /b %EXIT_CODE%
