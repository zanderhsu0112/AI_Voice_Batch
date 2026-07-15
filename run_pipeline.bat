@echo off
cd /d "%~dp0"

if "%~1"=="" (
    echo.
    echo Qwen3-TTS pipeline
    echo.
    echo Usage:
    echo   run_pipeline.bat check
    echo   run_pipeline.bat voice-design
    echo   run_pipeline.bat apply-selection
    echo   run_pipeline.bat production
    echo   run_pipeline.bat review
    echo.
    echo After editing data\voice_design.csv, usually run:
    echo   run_pipeline.bat voice-design
    echo.
    pause
    exit /b 0
)

python src\run_pipeline.py %*
if errorlevel 1 (
    echo.
    echo Command failed. See the error above.
    pause
)
