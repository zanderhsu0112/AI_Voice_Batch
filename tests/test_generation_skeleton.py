"""驗證 Phase 5 共用生成骨架不改既有 CSV 與進度協議。"""

from __future__ import annotations

import csv
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

import generation_runner
from manifest_writer import append_csv_row
from progress_events import report_item_progress


def test_manifest_writer_preserves_existing_header_order(
    tmp_path: Path,
) -> None:
    """舊 manifest 缺 additive 欄位時仍沿用原表頭，不造成列錯位。"""
    path = tmp_path / "logs" / "manifest.csv"
    append_csv_row(
        path,
        ["created_at", "status"],
        {"created_at": "A", "status": "generated"},
    )
    append_csv_row(
        path,
        ["created_at", "status", "engine"],
        {
            "created_at": "B",
            "status": "skipped_exists",
            "engine": "demo",
        },
    )

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    assert reader.fieldnames == ["created_at", "status"]
    assert rows == [
        {"created_at": "A", "status": "generated"},
        {"created_at": "B", "status": "skipped_exists"},
    ]


def test_runner_and_item_report_keep_event_order(monkeypatch) -> None:
    """run lifecycle 與 item 統計維持原事件順序和核心欄位。"""
    events: list[dict[str, object]] = []
    progress = generation_runner.create_progress(True, 2)

    def emitter(enabled: bool, event: str, **payload: object) -> None:
        """保存事件但不輸出到終端。"""
        assert enabled is True
        events.append({"event": event, **payload})

    monkeypatch.setattr(
        generation_runner,
        "register_execution_phase_hook",
        lambda progress, emitter: None,
    )
    monkeypatch.setattr(
        generation_runner,
        "clear_execution_phase_hook",
        lambda: None,
    )

    generation_runner.start_run(progress, emitter=emitter)
    report_item_progress(
        progress,
        character_id="A",
        output_path="out/a.wav",
        status="generated",
        emitter=emitter,
    )
    report_item_progress(
        progress,
        character_id="B",
        output_path="out/b.wav",
        status="skipped_exists",
        emitter=emitter,
    )
    generation_runner.finish_run(progress, emitter=emitter)

    assert events == [
        {"event": "run_start", "total": 2},
        {"event": "phase", "phase": "queued"},
        {
            "event": "item_done",
            "index": 1,
            "total": 2,
            "character_id": "A",
            "output_path": "out/a.wav",
            "status": "generated",
        },
        {
            "event": "item_done",
            "index": 2,
            "total": 2,
            "character_id": "B",
            "output_path": "out/b.wav",
            "status": "skipped_exists",
        },
        {
            "event": "run_summary",
            "generated": 1,
            "skipped": 1,
            "failed": 0,
        },
    ]
