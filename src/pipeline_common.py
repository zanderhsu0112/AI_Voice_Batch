'''集中兩階段批次生成共用的檔名清理、組字、穩定 seed 規則與成品落地檢查。'''

from __future__ import annotations

import hashlib
import re
import wave
from pathlib import Path
from typing import Any


class AudioTooLongError(RuntimeError):
    '''生成音訊超過階段時長上限（疑似生成雜音）時使用的管線層例外。'''


def move_temporary_audio_to_trash(temp_audio_path: Path, *, trigger: str) -> bool:
    '''把生成中的暫存音訊移入回收站；失敗時保留原檔，絕不直接刪除。'''
    path = Path(temp_audio_path).resolve()
    if not path.is_file():
        return False

    # 生成暫存檔固定位於 out 下；由該層反推出專案根目錄，測試隔離目錄也適用。
    out_dir = next((parent for parent in path.parents if parent.name.casefold() == 'out'), None)
    if out_dir is None:
        return False

    try:
        # 延後匯入可避免 trash 模組取用 safe_filename_part 時形成循環匯入。
        from webui.trash import TrashManager

        TrashManager(out_dir.parent).move_file_to_daily_batch(
            path,
            trigger=trigger,
            bucket='temporary_audio',
        )
    except Exception:
        # 清理失敗不可掩蓋原始生成錯誤；留在原位比違反不就地刪除紅線安全。
        return False
    return True


def finalize_engine_wav(temp_wav_path: Path, output_path: Path, max_duration_seconds: float) -> None:
    '''把引擎回傳的暫存 wav 檢查後原子搬到最終位置（管線層職責：時長檢查＋不覆蓋）。

    - 時長超過上限 → 清掉暫存並拋 AudioTooLongError（訊息與舊版逐字相同）。
    - 最終檔已存在 → 清掉暫存並拋 FileExistsError（不覆蓋紅線）。
    '''
    try:
        with wave.open(str(temp_wav_path), 'rb') as wav_file:
            duration = wav_file.getnframes() / wav_file.getframerate()
        if duration > max_duration_seconds:
            raise AudioTooLongError(f'音訊過長，疑似生成雜音：{duration:.2f}s > {max_duration_seconds:.2f}s')

        if output_path.exists():
            raise FileExistsError(f'目標 wav 已存在，停止覆蓋：{output_path}')
        # Windows 的 rename 在目標已存在時會失敗，保留不覆寫既有 wav 的最後一道防線。
        temp_wav_path.rename(output_path)
    except Exception:
        move_temporary_audio_to_trash(temp_wav_path, trigger='pipeline_finalize_error')
        raise


def safe_filename_part(value: str) -> str:
    '''把 CSV 欄位清理成可安全使用的 Windows 檔名片段。'''
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', '_', str(value).strip())
    return cleaned.strip('._') or 'unknown'


def build_voice_design_filename(row: dict[str, Any], candidate_number: int) -> str:
    '''依既有規則建立候選音色的固定檔名。'''
    voice_id = safe_filename_part(row['voice_id'])
    character_id = safe_filename_part(row['character_id'])
    sample_number = int(row.get('sample_number', 1))
    return f'{voice_id}_{character_id}_sample{sample_number:02d}_candidate{candidate_number:02d}.wav'


def build_voice_design_seed(row: dict[str, Any], candidate_number: int) -> int:
    '''依角色與候選編號產生與舊版完全相同的穩定 seed。'''
    seed_key = '|'.join(
        [
            str(row.get('voice_id', '')).strip(),
            str(row.get('character_id', '')).strip(),
            str(candidate_number),
        ]
    )
    seed_hex = hashlib.sha256(seed_key.encode('utf-8')).hexdigest()[:15]
    return int(seed_hex, 16)


def build_production_filename(line: dict[str, Any], take_number: int) -> str:
    '''依既有規則建立正式台詞 take 的固定檔名。'''
    line_id = safe_filename_part(line['line_id'])
    character_id = safe_filename_part(line['character_id'])
    emotion = safe_filename_part(line['emotion'])
    return f'{line_id}_{character_id}_{emotion}_take{take_number:02d}.wav'


def build_production_seed(
    line: dict[str, Any],
    profile: dict[str, Any],
    take_number: int,
) -> int:
    '''依台詞、profile 與 take 編號產生與舊版完全相同的穩定 seed。'''
    seed_key = '|'.join(
        [
            str(line.get('line_id', '')).strip(),
            str(line.get('character_id', '')).strip(),
            str(profile.get('profile_id', '')).strip(),
            str(take_number),
        ]
    )
    return int(hashlib.sha256(seed_key.encode('utf-8')).hexdigest()[:15], 16)


def build_clone_preview_seed(
    character_id: str,
    profile_id: str,
    text: str,
) -> int:
    '''依角色、profile 與試聽句建立可重現的克隆試聽 seed。'''
    seed_key = '|'.join(
        [
            'clone_preview',
            str(character_id).strip(),
            str(profile_id).strip(),
            str(text).strip(),
        ]
    )
    return int(hashlib.sha256(seed_key.encode('utf-8')).hexdigest()[:15], 16)
