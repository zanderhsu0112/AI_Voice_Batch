@echo off
call conda activate qwen3-tts
cd /d "%~dp0"
python src\webui_app.py %*
if errorlevel 1 (
    echo.
    echo Web UI failed to start. See the message above.
    pause
)
