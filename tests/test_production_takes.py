"""驗證正式 take 以有效數量補缺，且成功編號永久遞增、不回填缺號。"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

from pipeline_common import build_production_filename, safe_filename_part
from production_takes import ProductionTakeIndex, clear_production_take_history_cache
import batch_generate_from_profile as production


def _line(take_count: int = 3) -> dict[str, str]:
    """建立單句合法 script row。"""
    return {
        "line_id": "L1",
        "character_id": "角色 A",
        "text": "測試台詞",
        "emotion": "calm",
        "take_count": str(take_count),
    }


def _active_take(root: Path, row: dict[str, str], number: int) -> Path:
    """建立檔名可辨識的 active take；內容不影響編號索引。"""
    path = (
        root
        / "out"
        / "production"
        / safe_filename_part(row["character_id"])
        / build_production_filename(row, number)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"take-{number}".encode("ascii"))
    return path


def _manifest(root: Path, rows: list[dict[str, str]]) -> None:
    """寫入最小 production manifest 歷史帳本。"""
    path = root / "logs" / "production_manifest.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["line_id", "take", "status"])
        writer.writeheader()
        writer.writerows(rows)
    clear_production_take_history_cache()


def _trash_take(root: Path, row: dict[str, str], number: int) -> None:
    """建立只含原始 production path 的 trash manifest 證據。"""
    batch = root / "out" / "trash" / "batch-1"
    batch.mkdir(parents=True, exist_ok=True)
    source = (
        Path("out")
        / "production"
        / "角色改名前的資料夾"
        / build_production_filename(row, number)
    ).as_posix()
    (batch / "trash_manifest.json").write_text(
        json.dumps(
            {
                "batch_id": "batch-1",
                "files": [{"source_relative_path": source, "status": "trashed"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_case_a_contiguous_target_is_complete(tmp_path: Path) -> None:
    """Case A：target 3、active 1/2/3 時不再生成。"""
    row = _line()
    for number in (1, 2, 3):
        _active_take(tmp_path, row, number)

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.active_take_numbers == (1, 2, 3)
    assert plan.active_count == 3
    assert plan.missing_count == 0
    assert plan.historical_max_take == 3
    assert plan.next_take_number == 4
    assert plan.planned_take_numbers == ()


def test_case_b_missing_low_slot_appends_take_four(tmp_path: Path) -> None:
    """Case B：active 2/3 只缺一個，必須接續 Take 4 而非重建 Take 1。"""
    row = _line()
    for number in (2, 3):
        _active_take(tmp_path, row, number)
    _manifest(
        tmp_path,
        [{"line_id": "L1", "take": str(number), "status": "generated_comfy"} for number in (1, 2, 3)],
    )

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.active_take_numbers == (2, 3)
    assert plan.missing_count == 1
    assert plan.planned_take_numbers == (4,)


def test_case_c_high_active_numbers_append_take_seven(tmp_path: Path) -> None:
    """Case C：target 3、active 5/6 時新增 Take 7。"""
    row = _line()
    for number in (5, 6):
        _active_take(tmp_path, row, number)

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.active_take_numbers == (5, 6)
    assert plan.historical_max_take == 6
    assert plan.planned_take_numbers == (7,)


def test_case_d_extra_active_takes_do_not_generate(tmp_path: Path) -> None:
    """Case D：active 已超過 target 時保留額外版本且 pending 為零。"""
    row = _line()
    for number in (5, 6, 7, 8):
        _active_take(tmp_path, row, number)

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.active_count == 4
    assert plan.missing_count == 0
    assert plan.planned_take_numbers == ()


def test_case_e_trash_high_water_is_not_reused(tmp_path: Path) -> None:
    """Case E：Take 9 已進 trash 時下一號仍為 Take 10。"""
    row = _line()
    for number in (5, 6):
        _active_take(tmp_path, row, number)
    _trash_take(tmp_path, row, 9)

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.historical_max_take == 9
    assert plan.planned_take_numbers == (10,)


def test_case_f_manifest_survives_cleared_trash(tmp_path: Path) -> None:
    """Case F：trash 已清空但 manifest 有 Take 9，下一號仍為 Take 10。"""
    row = _line()
    for number in (5, 6):
        _active_take(tmp_path, row, number)
    _manifest(
        tmp_path,
        [{"line_id": "L1", "take": "9", "status": "generated_comfy"}],
    )

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.historical_max_take == 9
    assert plan.planned_take_numbers == (10,)


def test_open_batch_reservation_participates_in_high_water(tmp_path: Path) -> None:
    """尚在執行或待補完的 reservation 不可被另一輪生成重用。"""
    row = _line()
    _active_take(tmp_path, row, 5)
    state_path = tmp_path / "data" / "production_batches.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps(
            {
                "version": 1,
                "batches": [
                    {
                        "batch_id": "B1",
                        "line_id": "L1",
                        "status": "replacement_incomplete",
                        "reserved_take_numbers": [6, 7, 8],
                    },
                    {
                        "batch_id": "B0",
                        "line_id": "L1",
                        "status": "cancelled",
                        "reserved_take_numbers": [99],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.historical_max_take == 8
    assert plan.planned_take_numbers == (9, 10)


def test_malformed_and_duplicate_evidence_do_not_create_slots(tmp_path: Path) -> None:
    """壞檔名略過；同一 active／manifest take 證據只算一個有效版本。"""
    row = _line(take_count=2)
    first = _active_take(tmp_path, row, 4)
    first.with_name(first.name.replace("take04", "take4")).write_bytes(b"duplicate")
    first.with_name("L1_broken.wav").write_bytes(b"broken")
    _manifest(
        tmp_path,
        [
            {"line_id": "L1", "take": "4", "status": "generated_comfy"},
            {"line_id": "L1", "take": "04", "status": "skipped_exists"},
            {"line_id": "L1", "take": "500", "status": "failed"},
            {"line_id": "L1", "take": "bad", "status": "generated_comfy"},
        ],
    )

    plan = ProductionTakeIndex(tmp_path, [row]).line_plan(row)

    assert plan.active_take_numbers == (4,)
    assert plan.active_count == 1
    assert plan.historical_max_take == 4
    assert plan.planned_take_numbers == (5,)


def test_cli_line_generation_uses_shared_active_deficit_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI 生成核心與 Web plan 共用 helper，不會重建已移除的低號 take。"""
    row = _line()
    for number in (5, 6):
        _active_take(tmp_path, row, number)
    _manifest(
        tmp_path,
        [{"line_id": "L1", "take": "6", "status": "generated_comfy"}],
    )
    captured: list[int] = []
    monkeypatch.setattr(production, "OUT_DIR", tmp_path / "out" / "production")
    monkeypatch.setattr(
        production,
        "generate_take",
        lambda engine, line, profile, take_number: captured.append(take_number) or "generated",
    )

    production.generate_line(
        object(),
        [{"character_id": "角色 A", "profile_id": "P1"}],
        row,
    )

    assert captured == [7]
