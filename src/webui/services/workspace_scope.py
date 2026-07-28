from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from webui.csv_store import CsvStore
from webui.projects import ProjectStore, project_character_ids


class WorkspaceScopeError(ValueError):
    """表示工作區範圍格式無效或引用不存在的角色／專案。"""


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


def validate_generation_scope(
    job_type: str,
    raw_character_ids: Any,
    valid_character_ids: Iterable[str],
) -> list[str]:
    """驗證既有 jobs API 的角色清單，維持原錯誤文案與順序。"""
    if (
        job_type not in {"voice_design", "production"}
        or not isinstance(raw_character_ids, list)
        or not all(isinstance(item, str) for item in raw_character_ids)
    ):
        raise WorkspaceScopeError(
            "character_ids 只可用於兩階段生成，且必須是字串陣列"
        )
    scoped_characters = list(
        dict.fromkeys(
            item.strip()
            for item in raw_character_ids
            if item.strip()
        )
    )
    valid_characters = set(valid_character_ids)
    unknown_characters = [
        character
        for character in scoped_characters
        if character not in valid_characters
    ]
    if not scoped_characters:
        raise WorkspaceScopeError("目前範圍沒有可生成的角色")
    if unknown_characters:
        raise WorkspaceScopeError(
            f'找不到角色：{"、".join(unknown_characters)}'
        )
    return scoped_characters


def resolve_workspace_scope(
    *,
    store: CsvStore,
    projects: ProjectStore,
    scope: str,
    project_id: str = "",
    character_id: str = "",
) -> list[str]:
    """解析 all／unassigned／project／character 成技術角色 ID 清單。"""
    characters = character_ids_from_store(store)
    valid_by_key = {
        item.casefold(): item
        for item in characters
    }
    normalized_scope = str(scope or "").strip().casefold()
    if normalized_scope == "all":
        return characters
    if normalized_scope == "character":
        target = str(character_id or "").strip()
        resolved = valid_by_key.get(target.casefold())
        if resolved is None:
            raise WorkspaceScopeError(f"找不到角色：{target}")
        return [resolved]

    payload = projects.read()
    membership = {
        str(item).casefold(): project["project_id"]
        for project in payload["projects"]
        for item in project["character_ids"]
    }
    if normalized_scope == "unassigned":
        return [
            item
            for item in characters
            if item.casefold() not in membership
        ]
    if normalized_scope == "project":
        target_project = next(
            (
                project
                for project in payload["projects"]
                if project["project_id"] == str(project_id or "").strip()
            ),
            None,
        )
        if target_project is None:
            raise WorkspaceScopeError(
                f"找不到專案：{str(project_id or '').strip()}"
            )
        return [
            valid_by_key[item.casefold()]
            for item in target_project["character_ids"]
            if item.casefold() in valid_by_key
        ]
    raise WorkspaceScopeError(f"不支援的工作區範圍：{scope}")
