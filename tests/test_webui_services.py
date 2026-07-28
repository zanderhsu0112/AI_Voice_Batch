"""驗證 Phase 4 後端 service 邊界與工作區範圍解析。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

from webui.csv_store import CsvStore
from webui.projects import ProjectStore
from webui.services.workspace_scope import (
    WorkspaceScopeError,
    resolve_workspace_scope,
    validate_generation_scope,
)


def _workspace(tmp_path: Path) -> tuple[CsvStore, ProjectStore, str]:
    """建立涵蓋未分類、專案與單角色範圍的最小工作區。"""
    store = CsvStore(tmp_path)
    store.write(
        "script",
        [
            {
                "line_id": f"L{index}",
                "character_id": character_id,
                "text": "測試",
                "emotion": "",
                "take_count": "1",
            }
            for index, character_id in enumerate(("A", "B", "C"), start=1)
        ],
    )
    projects = ProjectStore(tmp_path)
    project = projects.create_project("目前專案")
    projects.move_character(
        "B",
        project["project_id"],
        valid_character_ids=("A", "B", "C"),
    )
    return store, projects, project["project_id"]


def test_workspace_scope_resolves_all_supported_modes(tmp_path: Path) -> None:
    """all／unassigned／project／character 都只回傳有效技術角色 ID。"""
    store, projects, project_id = _workspace(tmp_path)

    assert resolve_workspace_scope(
        store=store,
        projects=projects,
        scope="all",
    ) == ["A", "B", "C"]
    assert resolve_workspace_scope(
        store=store,
        projects=projects,
        scope="unassigned",
    ) == ["A", "C"]
    assert resolve_workspace_scope(
        store=store,
        projects=projects,
        scope="project",
        project_id=project_id,
    ) == ["B"]
    assert resolve_workspace_scope(
        store=store,
        projects=projects,
        scope="character",
        character_id="b",
    ) == ["B"]


def test_generation_scope_preserves_order_and_existing_errors() -> None:
    """顯式角色清單去重保序，並維持 jobs API 的既有錯誤文案。"""
    assert validate_generation_scope(
        "production",
        ["B", "A", "B"],
        ("A", "B"),
    ) == ["B", "A"]

    with pytest.raises(
        WorkspaceScopeError,
        match="character_ids 只可用於兩階段生成",
    ):
        validate_generation_scope("clone_preview", ["A"], ("A",))
    with pytest.raises(
        WorkspaceScopeError,
        match="目前範圍沒有可生成的角色",
    ):
        validate_generation_scope("production", [], ("A",))
    with pytest.raises(WorkspaceScopeError, match="找不到角色：UNKNOWN"):
        validate_generation_scope(
            "voice_design",
            ["UNKNOWN"],
            ("A",),
        )
