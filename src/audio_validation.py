"""集中驗證生成音訊時長、可讀 header 與播放中繼資料。"""

from __future__ import annotations

import hashlib
import wave
from pathlib import Path
from typing import Any

import soundfile


class AudioTooLongError(RuntimeError):
    """生成音訊超過階段上限時使用的管線層例外。"""


def validate_wav_duration(
    path: Path,
    max_duration_seconds: float,
) -> float:
    """讀取 WAV header 並維持既有超時錯誤文案。"""
    with wave.open(str(path), "rb") as wav_file:
        duration = wav_file.getnframes() / wav_file.getframerate()
    if duration > max_duration_seconds:
        raise AudioTooLongError(
            "音訊過長，疑似生成雜音："
            f"{duration:.2f}s > {max_duration_seconds:.2f}s"
        )
    return duration


def readable_audio_metadata(path: Path) -> dict[str, Any]:
    """讀取 soundfile header 並分段計算真實內容 SHA-256。"""
    info = soundfile.info(str(path))
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    sha256 = digest.hexdigest()
    return {
        "name": path.name,
        "duration": round(float(info.duration), 4),
        "sample_rate": int(info.samplerate),
        "channels": int(info.channels),
        "frames": int(info.frames),
        "sha256": sha256,
        "hash12": sha256[:12],
    }
