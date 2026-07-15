@echo off
call conda activate qwen3-tts
cd /d D:\AI_Voice_Batch
python src\batch_generate.py
pause
