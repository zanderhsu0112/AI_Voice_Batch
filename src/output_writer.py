"""集中處理引擎暫存 WAV 的驗證、不覆寫落地與失敗回收。"""

from __future__ import annotations

from pathlib import Path

from audio_validation import AudioTooLongError, validate_wav_duration


def move_temporary_audio_to_trash(
    temp_audio_path: Path,
    *,
    trigger: str,
) -> bool:
    """把生成暫存音訊移入回收站；失敗時保留原檔。"""
    path = Path(temp_audio_path).resolve()
    if not path.is_file():
        return False

    # 生成暫存檔固定位於 out 下；測試隔離目錄也沿用相同規則。
    out_dir = next(
        (
            parent
            for parent in path.parents
            if parent.name.casefold() == "out"
        ),
        None,
    )
    if out_dir is None:
        return False

    try:
        # 延後匯入，避免 TrashManager 反向使用檔名工具時循環匯入。
        from webui.trash import TrashManager

        TrashManager(out_dir.parent).move_file_to_daily_batch(
            path,
            trigger=trigger,
            bucket="temporary_audio",
        )
    except Exception:
        return False
    return True


def finalize_engine_wav(
    temp_wav_path: Path,
    output_path: Path,
    max_duration_seconds: float,
) -> None:
    """驗證暫存 WAV 後以 rename 落地，任何失敗都先移入回收站。"""
    try:
        validate_wav_duration(
            temp_wav_path,
            max_duration_seconds,
        )
        if output_path.exists():
            raise FileExistsError(
                f"目標 wav 已存在，停止覆蓋：{output_path}"
            )
        # Windows rename 在目標存在時會失敗，保留最後一道不覆寫防線。
        temp_wav_path.rename(output_path)
    except Exception:
        move_temporary_audio_to_trash(
            temp_wav_path,
            trigger="pipeline_finalize_error",
        )
        raise
