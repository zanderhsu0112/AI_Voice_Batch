from __future__ import annotations

from pathlib import Path

from webui.csv_store import CsvStore
from webui.projects import project_character_ids


def normalized_project_path(root_dir: Path, value: str) -> str:
    '''把專案內路徑正規化成不分大小寫的相對鍵，供引用守門比對。'''
    raw = str(value or '').strip()
    if not raw:
        return ''
    candidate = Path(raw)
    resolved = (candidate if candidate.is_absolute() else Path(root_dir) / candidate).resolve()
    try:
        return resolved.relative_to(Path(root_dir).resolve()).as_posix().casefold()
    except ValueError:
        return resolved.as_posix().casefold()

def character_ids_from_store(store: CsvStore) -> list[str]:
    '''從核心角色資料表收集技術 ID，並展開音色設計表的留空沿用規則。'''
    return project_character_ids(store.root_dir)

def read_character_labels(store: CsvStore) -> list[dict[str, str]]:
    '''讀取可選的角色顯示名稱表；尚未建立時視為沒有自訂名稱。'''
    try:
        return store.read('character_labels')
    except FileNotFoundError:
        return []
