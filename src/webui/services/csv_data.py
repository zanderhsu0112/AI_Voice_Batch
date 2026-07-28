from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


def script_emotion_options(root_dir: Path) -> list[str]:
    """從 production manifest 依出現順序整理常用情緒。"""
    manifest = root_dir / 'logs' / 'production_manifest.csv'
    if not manifest.exists():
        return []
    try:
        with manifest.open('r', encoding='utf-8-sig', newline='') as file:
            rows = csv.DictReader(file)
            emotions: list[str] = []
            for row in rows:
                emotion = str(row.get('emotion', '') or '').strip()
                if emotion and emotion not in emotions:
                    emotions.append(emotion)
            return emotions
    except (OSError, csv.Error):
        return []

def profile_path_metadata(root_dir: Path, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """整理角色檔案每列 reference wav 的解析路徑與存在性。"""
    metadata: list[dict[str, Any]] = []
    for row in rows:
        raw_path = str(row.get('ref_audio_path', '') or '').strip()
        path = Path(raw_path)
        resolved = path if path.is_absolute() else root_dir / path
        metadata.append(
            {
                'path': raw_path,
                'resolved_path': str(resolved.resolve()) if raw_path else '',
                'exists': bool(raw_path) and resolved.exists() and resolved.is_file(),
            }
        )
    return metadata
