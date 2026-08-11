"""驗證互動式 Production batch 的持久化、配置、seed 與部分成功語意。"""

from __future__ import annotations

import copy
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

import batch_generate_from_profile as production
import run_pipeline
from pipeline_common import build_production_filename, build_production_seed
from production_batches import ProductionBatchStateError, ProductionBatchStore
from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.services.production_batches import ProductionBatchService


def _line(line_id: str = "L001") -> dict[str, str]:
    """建立最小合法台詞列。"""
    return {
        "line_id": line_id,
        "character_id": "AKI",
        "text": "這是一句測試台詞。",
        "emotion": "平靜",
        "take_count": "2",
    }


def _profile() -> dict[str, str]:
    """建立固定正式音色列。"""
    return {
        "character_id": "AKI",
        "profile_id": "AKI_PROFILE_001",
        "ref_audio_path": "data/ref_audio/AKI.wav",
        "ref_text": "參考文字",
        "language": "Chinese",
        "engine": "qwen3_comfy",
        "ref_source": "candidate",
    }


def _prepare_csv(root: Path, *, lines: list[dict[str, str]] | None = None) -> CsvStore:
    """寫入隔離的 script、profile 與唯讀使用的參考音檔。"""
    store = CsvStore(root)
    store.write("script", lines or [_line()])
    store.write("voice_profiles", [_profile()])
    reference = root / "data" / "ref_audio" / "AKI.wav"
    reference.parent.mkdir(parents=True, exist_ok=True)
    reference.write_bytes(b"reference")
    return store


def _active_take(root: Path, line: dict[str, str], take_number: int) -> Path:
    """建立不會被 batch 改動的既有 active take fixture。"""
    path = root / "out" / "production" / "AKI" / build_production_filename(line, take_number)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"old-{take_number}".encode("ascii"))
    return path


class _FakeManager:
    """只捕捉 JobManager options，不啟動真實子程序。"""

    def __init__(self) -> None:
        self.options: dict[str, object] = {}
        self.errors: list[str] = []

    async def start(
        self,
        job_type: str,
        server: str,
        character_id: str,
        options: dict[str, object],
    ) -> dict[str, object]:
        """模擬成功啟動並保存完整 scope。"""
        self.options = dict(options)
        return {
            "id": "JOB1",
            "type": job_type,
            "state": "running",
            "character_id": character_id,
            "server": server,
        }

    def write_webui_error(self, message: str) -> None:
        """保存 API 非預期錯誤供斷言。"""
        self.errors.append(message)


def test_append_batch_reserves_fresh_takes_without_mutating_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """再生成只建立 reservation；CSV、reference 與舊 takes 必須逐位元不變。"""
    store = _prepare_csv(tmp_path)
    line = _line()
    old_two = _active_take(tmp_path, line, 2)
    old_five = _active_take(tmp_path, line, 5)
    tracked = [store.path("script"), store.path("voice_profiles"), tmp_path / _profile()["ref_audio_path"], old_two, old_five]
    before = {path: path.read_bytes() for path in tracked}
    manager = _FakeManager()
    monkeypatch.setattr(run_pipeline, "active_engine_name", lambda: "qwen3_comfy")

    started = asyncio.run(
        ProductionBatchService(store=store, manager=manager).start_append(
            {
                "mode": "append_batch",
                "line_id": "L001",
                "character_id": "AKI",
                "requested_count": 3,
            }
        )
    )

    assert started.batch["reserved_take_numbers"] == [6, 7, 8]
    assert started.batch["requested_count"] == 3
    assert started.batch["old_active_files"] == []
    assert manager.options["batch_id"] == started.batch["batch_id"]
    assert manager.options["generation_mode"] == "append_batch"
    assert all(path.read_bytes() == before[path] for path in tracked)
    first = started.batch["takes"][0]
    assert first["seed"] == build_production_seed(line, _profile(), 6, started.batch["batch_id"])
    assert first["seed"] != build_production_seed(line, _profile(), 6)


def test_batch_store_is_atomic_backed_up_and_rejects_same_line_conflict(tmp_path: Path) -> None:
    """state 每次 mutation 皆原子落檔並備份；開放批次不可撞同一 line。"""
    store = ProductionBatchStore(tmp_path, backup_limit=3)
    first = store.create(
        {
            "batch_id": "PB_FIRST",
            "line_id": "L001",
            "mode": "append",
            "status": "queued",
            "requested_count": 1,
            "reserved_take_numbers": [1],
            "takes": [{"take_number": 1, "status": "reserved"}],
        }
    )
    assert first["batch_id"] == "PB_FIRST"
    with pytest.raises(ProductionBatchStateError):
        store.create(
            {
                "batch_id": "PB_SECOND",
                "line_id": "L001",
                "mode": "append",
                "status": "queued",
            }
        )

    store.cancel("PB_FIRST", reason="測試取消")
    second = store.create(
        {
            "batch_id": "PB_SECOND",
            "line_id": "L001",
            "mode": "append",
            "status": "queued",
        }
    )
    assert second["batch_id"] != first["batch_id"]
    assert list((tmp_path / "data" / "backups").glob("production_batches_*.json"))
    assert not list((tmp_path / "data").glob(".production_batches.json.*.tmp"))


def test_normal_seed_is_byte_compatible_and_batch_salt_changes_seed() -> None:
    """未傳 salt 的 CLI seed 維持既有演算法；互動批次則得到新表演 seed。"""
    line = _line()
    profile = _profile()
    legacy = build_production_seed(line, profile, 9)

    assert legacy == build_production_seed(line, profile, 9, "")
    assert legacy != build_production_seed(line, profile, 9, "PB_NEW")
    assert build_production_seed(line, profile, 9, "PB_NEW") == build_production_seed(
        line,
        profile,
        9,
        "PB_NEW",
    )


def test_job_command_and_snapshot_include_batch_identity(tmp_path: Path) -> None:
    """互動批次只以新增旗標進入既有 production 子程序。"""
    manager = JobManager(tmp_path)
    command = manager._default_command(
        "production",
        "127.0.0.1:8188",
        {"character_ids": ["AKI"], "batch_id": "PB_SAFE"},
    )

    assert command[-4:] == ["--batch-id", "PB_SAFE", "--server", "127.0.0.1:8188"]
    assert command.count("--batch-id") == 1


def test_generate_interactive_batch_keeps_partial_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第二個 take 失敗時，第一個 WAV 留在 active，batch 收斂為 append_partial。"""
    line = _line()
    profile = _profile()
    store = ProductionBatchStore(tmp_path)
    takes = []
    for number in (6, 7):
        output = tmp_path / "out" / "production" / "AKI" / build_production_filename(line, number)
        takes.append(
            {
                "take_number": number,
                "output_path": output.relative_to(tmp_path).as_posix(),
                "seed": 1000 + number,
                "status": "reserved",
            }
        )
    batch = store.create(
        {
            "batch_id": "PB_PARTIAL",
            "line_id": "L001",
            "character_id": "AKI",
            "mode": "append",
            "status": "queued",
            "engine": "qwen3_comfy",
            "requested_count": 2,
            "reserved_take_numbers": [6, 7],
            "takes": takes,
            "line_snapshot": copy.deepcopy(line),
            "profile_snapshot": copy.deepcopy(profile),
        }
    )
    monkeypatch.setattr(production, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(production, "OUT_DIR", tmp_path / "out" / "production")
    monkeypatch.setattr(production, "ERRORS_CSV", tmp_path / "logs" / "errors.csv")
    failures: list[int] = []

    def fake_generate_take(
        engine: object,
        current_line: dict[str, object],
        current_profile: dict[str, object],
        take_number: int,
        *,
        seed: int | None = None,
        allow_skip_existing: bool = True,
    ) -> str:
        """建立第一個 fixture WAV，第二個固定模擬引擎失敗。"""
        assert seed == 1000 + take_number
        assert allow_skip_existing is False
        if take_number == 7:
            raise RuntimeError("模擬生成失敗")
        output = production.build_output_path(current_line, take_number)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"new-six")
        return "generated"

    monkeypatch.setattr(production, "generate_take", fake_generate_take)
    monkeypatch.setattr(
        production,
        "write_error",
        lambda _line, _profile, take, _path, _error: failures.append(int(take)),
    )

    class FakeEngine:
        """只提供 batch 驗證所需的引擎名稱。"""

        name = "qwen3_comfy"

    production.generate_interactive_batch(
        FakeEngine(),
        store,
        batch,
        [dict(line)],
        [dict(profile)],
        progress_json=False,
    )

    final = store.get("PB_PARTIAL")
    assert final["status"] == "append_partial"
    assert final["successful_new_count"] == 1
    assert final["failed_take_numbers"] == [7]
    assert (tmp_path / takes[0]["output_path"]).read_bytes() == b"new-six"
    assert not (tmp_path / takes[1]["output_path"]).exists()
    assert failures == [7]


def test_production_batch_api_returns_persisted_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REST 建立與查詢端點回傳同一 batch identity，並使用 202 表示已啟動。"""
    store = _prepare_csv(tmp_path)
    _active_take(tmp_path, _line(), 1)
    manager = _FakeManager()
    monkeypatch.setattr(run_pipeline, "active_engine_name", lambda: "qwen3_comfy")
    client = TestClient(create_app(store=store, manager=manager))

    response = client.post(
        "/api/production/batches",
        json={
            "mode": "append_batch",
            "line_id": "L001",
            "character_id": "AKI",
            "requested_count": 2,
        },
    )
    assert response.status_code == 202
    batch = response.json()["batch"]
    listed = client.get("/api/production/batches", params={"line_id": "L001"})
    assert listed.status_code == 200
    assert [item["batch_id"] for item in listed.json()["batches"]] == [batch["batch_id"]]
