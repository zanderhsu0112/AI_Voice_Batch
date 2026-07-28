"""凍結 Phase 6 決定保留的相容層與開發範本契約。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

from engines.base import EngineError
from engines.registry import create_engine
from webui.csv_store import CsvStore


def test_character_labels_remains_a_supported_csv_schema(
    tmp_path: Path,
) -> None:
    """顯示名稱仍是現行資料，不得誤判成可移除的舊 alias。"""
    store = CsvStore(tmp_path)
    schema = store.schema("character_labels")
    assert schema.columns == (
        "character_id",
        "display_name",
        "updated_at",
    )


def test_stub_api_engine_is_documented_but_not_runtime_registered() -> None:
    """Stub 保留為範本，但 registry 不得把未實作引擎當成可用。"""
    guide = (
        ROOT_DIR / "docs" / "ADDING_ENGINES.md"
    ).read_text(encoding="utf-8")
    assert "src/engines/stub_api_engine.py" in guide
    with pytest.raises(EngineError, match="type 不支援"):
        create_engine(
            "stub_api",
            {"type": "stub_api"},
            "127.0.0.1:8188",
        )


def test_legacy_hashes_keep_mapping_to_current_workspaces() -> None:
    """舊 bookmark 仍能進入現行三工作區或工具抽屜。"""
    source = (
        ROOT_DIR / "webui" / "static" / "js" / "overview.js"
    ).read_text(encoding="utf-8")
    expected = {
        '"dashboard": "overview"',
        '"voice-design": "voices"',
        '"audition": "voices"',
        '"profiles": "voices"',
        '"script": "lines"',
        '"production": "lines"',
        '"logs": "drawer:logs"',
        '"tools": "drawer:connection"',
    }
    assert all(mapping in source for mapping in expected)


def test_retired_v1_v2_entrypoints_stay_out_of_current_source() -> None:
    """舊程式由 Git 歷史取回，不可重新混入現行執行目錄。"""
    retired = {
        "batch_generate.py",
        "batch_generate_comfy.py",
        "run_batch_generate.bat",
    }
    assert not any(
        (ROOT_DIR / "src" / filename).exists()
        or (ROOT_DIR / filename).exists()
        for filename in retired
    )
