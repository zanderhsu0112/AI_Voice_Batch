from __future__ import annotations

from pathlib import Path

import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


# 專案根目錄與測試輸出位置。
ROOT_DIR = Path(__file__).resolve().parents[1]
MODEL_NAME = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
OUTPUT_PATH = ROOT_DIR / "out" / "test_one_line.wav"


# 使用官方 from_pretrained 寫法載入 Qwen3-TTS CustomVoice 模型。
def load_model() -> Qwen3TTSModel:
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32

    return Qwen3TTSModel.from_pretrained(
        MODEL_NAME,
        device_map=device,
        dtype=dtype,
    )


# 使用 Dylan speaker 生成一個固定測試句。
def generate_test_line() -> None:
    model = load_model()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    # 官方 CustomVoice 生成介面會回傳 wavs 與 sample rate。
    wavs, sr = model.generate_custom_voice(
        text="我們已經沒有退路了。",
        language="Chinese",
        speaker="Dylan",
        instruct="年輕男性，聲音冷靜，帶一點壓抑感，不要太誇張",
    )

    # 將第一個生成結果寫成 wav 檔。
    audio_data = wavs[0]
    channels = 1 if audio_data.ndim == 1 else int(audio_data.shape[1])
    # 排他建立輸出檔，即使繞過 Web 守門直接執行，也不會覆寫既有 wav。
    with sf.SoundFile(
        str(OUTPUT_PATH),
        mode='x',
        samplerate=sr,
        channels=channels,
        format='WAV',
    ) as wav_file:
        wav_file.write(audio_data)
    print(f"測試語音已輸出：{OUTPUT_PATH}")


if __name__ == "__main__":
    generate_test_line()
