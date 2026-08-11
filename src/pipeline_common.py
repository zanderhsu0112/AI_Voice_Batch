'''集中兩階段批次生成共用的檔名清理、組字、穩定 seed 規則與成品落地檢查。'''

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from audio_validation import AudioTooLongError
from output_writer import (
    finalize_engine_wav,
    move_temporary_audio_to_trash,
)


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
    batch_salt: str = '',
) -> int:
    '''建立 Production seed；普通 CLI 無 salt 時與舊版逐位元相同。'''
    parts = [
        str(line.get('line_id', '')).strip(),
        str(line.get('character_id', '')).strip(),
        str(profile.get('profile_id', '')).strip(),
        str(take_number),
    ]
    if str(batch_salt or '').strip():
        # 只有 WebUI 明確互動批次加入 salt，確保同句同音色得到新的表演變化。
        parts.append(str(batch_salt).strip())
    seed_key = '|'.join(parts)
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
