@echo off
cd /d "%~dp0"
python src\run_pipeline.py apply-selection
pause
