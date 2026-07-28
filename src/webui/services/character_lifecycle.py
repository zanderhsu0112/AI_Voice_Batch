from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from pipeline_common import safe_filename_part

from webui.csv_store import CsvStore
from webui.security import AUDIO_SUFFIXES
from webui.services.workspace_scope import normalized_project_path


def read_optional_csv(path: Path) -> list[dict[str, str]]:
    '''讀取可能不存在的輔助 CSV；空檔或缺檔視為沒有引用。'''
    if not path.is_file():
        return []
    with path.open('r', encoding='utf-8-sig', newline='') as file:
        return [dict(row) for row in csv.DictReader(file)]

def single_audio_dependencies(
    root_dir: Path,
    audio_path: Path,
    store: CsvStore,
) -> dict[str, Any]:
    '''檢查單檔是否為 profile 參考音檔或已列入 take_selection。'''
    target_key = normalized_project_path(root_dir, str(audio_path))
    profile_characters = [
        str(row.get('character_id') or '').strip()
        for row in store.read('voice_profiles')
        if normalized_project_path(root_dir, str(row.get('ref_audio_path') or '')) == target_key
    ]
    selection_rows = read_optional_csv(Path(root_dir) / 'data' / 'take_selection.csv')
    selected = any(
        normalized_project_path(
            root_dir,
            str(
                row.get('selected_take_path', '')
                or row.get('selected_path', '')
                or row.get('output_path', '')
            ),
        ) == target_key
        for row in selection_rows
    )
    return {'profile_characters': profile_characters, 'in_take_selection': selected}

def collect_character_delete_files(
    root_dir: Path,
    character_id: str,
    scopes: dict[str, bool],
    impact: dict[str, Any],
) -> list[Path]:
    '''依刪除範圍蒐集角色音檔；只列檔案，不在此函式搬移或刪除。'''
    root = Path(root_dir).resolve()
    safe_character = safe_filename_part(character_id)
    files: set[Path] = set()

    def add_audio_tree(directory: Path) -> None:
        '''加入資料夾內所有非 Comfy 暫存音訊。'''
        if not directory.exists() or not directory.is_dir():
            return
        for path in directory.rglob('*'):
            if (
                path.is_file()
                and path.suffix.lower() in AUDIO_SUFFIXES
                and '__comfy_tmp' not in path.name
            ):
                files.add(path.resolve())

    candidate_dirs = {
        root / 'out' / 'voice_design_candidates' / character_id,
        root / 'out' / 'voice_design_candidates' / safe_character,
    }
    if scopes.get('candidates'):
        for directory in candidate_dirs:
            add_audio_tree(directory)

    production_names: set[str] = set()
    if scopes.get('production'):
        production_dirs = {
            root / 'out' / 'production' / character_id,
            root / 'out' / 'production' / safe_character,
        }
        for directory in production_dirs:
            add_audio_tree(directory)
            if directory.exists():
                production_names.update(
                    path.name.casefold()
                    for path in directory.rglob('*.wav')
                    if path.is_file()
                )
        final_root = root / 'out' / 'final'
        for directory in {final_root / character_id, final_root / safe_character}:
            add_audio_tree(directory)
        if final_root.exists():
            for path in final_root.rglob('*.wav'):
                if path.is_file() and path.name.casefold() in production_names:
                    files.add(path.resolve())

    ref = impact.get('ref_audio') or {}
    if scopes.get('ref_and_profile') and ref.get('source') == 'upload':
        raw_path = str(ref.get('path') or '').strip()
        if raw_path:
            candidate = Path(raw_path)
            resolved = candidate if candidate.is_absolute() else root / candidate
            if resolved.is_file():
                files.add(resolved.resolve())
    return sorted(files, key=lambda path: path.as_posix().casefold())
