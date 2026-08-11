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
import webui.trash as trash_module
from pipeline_common import build_production_filename, build_production_seed
from production_batches import ProductionBatchStateError, ProductionBatchStore
from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.services.production_batches import (
    ProductionBatchRequestError,
    ProductionBatchService,
)
from webui.services.production_replacement import (
    ProductionReplacementError,
    finalize_replacement,
)
from webui.trash import TrashManager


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

    def current(self) -> dict[str, object]:
        """提供 replacement cancel 所需的既有 job snapshot 契約。"""
        return {"id": "", "state": "idle", "batch_id": ""}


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


def test_batch_lifecycle_detach_restore_and_doctor_never_overwrite_conflicts(
    tmp_path: Path,
) -> None:
    """已關閉批次可隨角色回收，開放批次阻擋且復原不覆寫同 ID 異內容。"""
    store = ProductionBatchStore(tmp_path)
    closed = store.create(
        {
            "batch_id": "PB_CLOSED",
            "line_id": "L001",
            "character_id": "AKI",
            "mode": "append",
            "status": "append_completed",
        }
    )
    store.create(
        {
            "batch_id": "PB_OPEN",
            "line_id": "L002",
            "character_id": "B",
            "mode": "replace",
            "status": "replacement_incomplete",
        }
    )

    assert store.doctor({"AKI", "B"})["status"] == "pass"
    with pytest.raises(ProductionBatchStateError):
        store.detach_character("B")

    detached = store.detach_character("AKI")
    assert detached == [closed]
    assert store.list(character_id="AKI") == []
    restored = store.restore_records(detached)
    assert restored["restored"] == ["PB_CLOSED"]
    assert store.restore_records(detached)["already_present"] == ["PB_CLOSED"]

    conflicting = [{**detached[0], "status": "cancelled"}]
    conflict_report = store.restore_records(conflicting)
    assert conflict_report["conflicts"] == ["PB_CLOSED"]
    assert store.get("PB_CLOSED")["status"] == "append_completed"
    orphan_report = store.doctor({"B"})
    assert orphan_report["status"] == "warn"
    assert any(
        issue["code"] == "batch_character_orphan"
        and issue["batch_id"] == "PB_CLOSED"
        for issue in orphan_report["issues"]
    )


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


async def _start_replace_fixture(
    root: Path,
    manager: _FakeManager,
    monkeypatch: pytest.MonkeyPatch,
    *,
    requested_count: int = 3,
) -> tuple[CsvStore, ProductionBatchStore, dict[str, object], list[Path]]:
    """建立含 Take 2/5/6/7/8 的 replacement snapshot，但不啟動真子程序。"""
    store = _prepare_csv(root)
    line = _line()
    old_paths = [_active_take(root, line, number) for number in (2, 5, 6, 7, 8)]
    monkeypatch.setattr(run_pipeline, "active_engine_name", lambda: "qwen3_comfy")
    started = await ProductionBatchService(store=store, manager=manager).start_replace(
        {
            "mode": "replace_batch",
            "line_id": "L001",
            "character_id": "AKI",
            "requested_count": requested_count,
        }
    )
    return store, ProductionBatchStore(root), started.batch, old_paths


def _record_replacement_results(
    root: Path,
    batch_store: ProductionBatchStore,
    batch: dict[str, object],
    *,
    successful_numbers: set[int],
) -> dict[str, object]:
    """依 reservation 建立隔離新 WAV，並把其餘項目記為生成失敗。"""
    batch_id = str(batch["batch_id"])
    batch_store.mark_running(batch_id)
    for item in batch["takes"]:
        number = int(item["take_number"])
        path = root / str(item["output_path"])
        if number in successful_numbers:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"new-{number}".encode("ascii"))
            batch_store.record_take_success(
                batch_id,
                number,
                str(item["output_path"]),
                int(item["seed"]),
            )
        else:
            batch_store.record_take_failure(batch_id, number, "模擬生成失敗")
    return batch_store.finish_generation(batch_id)


def test_complete_replace_moves_exact_snapshot_to_one_trash_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """完整成功後 active 只剩 Take 9～11，舊 2/5/6/7/8 同批進回收站。"""
    manager = _FakeManager()
    store, batch_store, batch, old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    assert batch["reserved_take_numbers"] == [9, 10, 11]
    assert [item["take_number"] for item in batch["old_active_files"]] == [2, 5, 6, 7, 8]
    finished = _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10, 11},
    )
    assert finished["status"] == "replacing"

    final = finalize_replacement(
        tmp_path,
        str(batch["batch_id"]),
        trash_manager=TrashManager(tmp_path),
        batch_store=batch_store,
    )

    assert final["status"] == "replaced"
    assert all(not path.exists() for path in old_paths)
    new_paths = [tmp_path / str(item["output_path"]) for item in batch["takes"]]
    assert all(path.is_file() for path in new_paths)
    trash = TrashManager(tmp_path).list_batches()["batches"]
    replacement_batches = [item for item in trash if item["batch_id"] == final["trash_batch_id"]]
    assert len(replacement_batches) == 1
    assert replacement_batches[0]["file_count"] == 5
    assert {item["source_path"] for item in replacement_batches[0]["files"]} == {
        path.relative_to(tmp_path).as_posix() for path in old_paths
    }
    assert store.path("script").is_file()


def test_partial_replace_preserves_old_and_successful_new_takes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """9、10 成功而 11 失敗時，舊 snapshot 完全不動並可於 restart 後辨識。"""
    manager = _FakeManager()
    _store, batch_store, batch, old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    final = _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10},
    )

    assert final["status"] == "replacement_incomplete"
    assert final["successful_new_count"] == 2
    assert final["failed_take_numbers"] == [11]
    assert all(path.is_file() for path in old_paths)
    assert (tmp_path / str(batch["takes"][0]["output_path"])).is_file()
    assert (tmp_path / str(batch["takes"][1]["output_path"])).is_file()
    assert not (tmp_path / str(batch["takes"][2]["output_path"])).exists()
    assert ProductionBatchStore(tmp_path).get(str(batch["batch_id"]))["status"] == "replacement_incomplete"
    assert TrashManager(tmp_path).list_batches()["batch_count"] == 0


def test_complete_replacement_reuses_same_failed_reservation_and_seed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """補完只重試 Take 11，batch identity 與建立時 seed 不變。"""
    manager = _FakeManager()
    store, batch_store, batch, _old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10},
    )
    original_seed = int(batch["takes"][2]["seed"])

    started = asyncio.run(
        ProductionBatchService(
            store=store,
            manager=manager,
            batch_store=batch_store,
        ).complete_replacement(str(batch["batch_id"]), {})
    )

    assert started.batch["batch_id"] == batch["batch_id"]
    assert manager.options["batch_id"] == batch["batch_id"]
    assert manager.options["generation_mode"] == "complete_replacement"
    assert manager.options["requested_count"] == 1
    assert started.batch["takes"][2]["take_number"] == 11
    assert started.batch["takes"][2]["seed"] == original_seed


def test_cancel_replacement_keeps_old_and_successful_new_takes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """取消 incomplete replacement 只關閉 state，不改 take_count、舊檔或成功新檔。"""
    manager = _FakeManager()
    store, batch_store, batch, old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10},
    )
    script_before = store.path("script").read_bytes()
    service = ProductionBatchService(
        store=store,
        manager=manager,
        batch_store=batch_store,
    )

    cancelled = service.cancel_replacement(str(batch["batch_id"]))

    assert cancelled["status"] == "cancelled"
    assert all(path.is_file() for path in old_paths)
    assert all((tmp_path / str(item["output_path"])).is_file() for item in batch["takes"][:2])
    assert store.path("script").read_bytes() == script_before


def test_replacement_trash_failure_rolls_back_all_old_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第二個舊檔移動失敗時，第一個必須搬回；state 不可標成 replaced。"""
    manager = _FakeManager()
    _store, batch_store, batch, old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10, 11},
    )
    real_move = trash_module.shutil.move
    failed_once = False

    def flaky_move(source: str, destination: str) -> str:
        """只在第二個舊 take 第一次前進移動時拋錯，允許 rollback 正常執行。"""
        nonlocal failed_once
        source_path = Path(source)
        if source_path == old_paths[1] and not failed_once:
            failed_once = True
            raise OSError("模擬 trash move 失敗")
        return real_move(source, destination)

    monkeypatch.setattr(trash_module.shutil, "move", flaky_move)
    with pytest.raises(ProductionReplacementError):
        finalize_replacement(
            tmp_path,
            str(batch["batch_id"]),
            trash_manager=TrashManager(tmp_path),
            batch_store=batch_store,
        )

    assert all(path.is_file() for path in old_paths)
    assert batch_store.get(str(batch["batch_id"]))["status"] == "replacement_incomplete"
    assert batch_store.get(str(batch["batch_id"]))["trash_batch_id"] == ""


def test_changed_old_snapshot_blocks_replacement_before_any_move(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """舊檔內容在 transaction 期間變更時，全部 snapshot 留在 active 並阻斷完成。"""
    manager = _FakeManager()
    _store, batch_store, batch, old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10, 11},
    )
    changed_snapshot = [dict(item) for item in batch["old_active_files"]]
    changed_snapshot[2]["sha256"] = "0" * 64
    batch_store.update(
        str(batch["batch_id"]),
        {"old_active_files": changed_snapshot},
        allowed_statuses={"replacing"},
    )

    with pytest.raises(ProductionReplacementError):
        finalize_replacement(
            tmp_path,
            str(batch["batch_id"]),
            batch_store=batch_store,
        )

    assert all(path.is_file() for path in old_paths)
    assert batch_store.get(str(batch["batch_id"]))["status"] == "replacement_incomplete"


def test_replacement_undo_restores_old_and_keeps_new_takes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Undo 沿用 trash restore：舊 takes 回原位，新 Takes 9～11 全部保留。"""
    manager = _FakeManager()
    store, batch_store, batch, old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    _record_replacement_results(
        tmp_path,
        batch_store,
        batch,
        successful_numbers={9, 10, 11},
    )
    finalize_replacement(
        tmp_path,
        str(batch["batch_id"]),
        batch_store=batch_store,
    )
    service = ProductionBatchService(
        store=store,
        manager=manager,
        batch_store=batch_store,
        trash_manager=TrashManager(tmp_path),
    )

    undone = service.undo_replacement(str(batch["batch_id"]))

    assert undone["complete"] is True
    assert undone["batch"]["status"] == "replaced_undone"
    assert all(path.is_file() for path in old_paths)
    assert all((tmp_path / str(item["output_path"])).is_file() for item in batch["takes"])


def test_open_replacement_blocks_second_batch_on_same_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同一 line 的 replace active 時，第二個 replace 或 append 都被 state store 阻擋。"""
    manager = _FakeManager()
    store, _batch_store, _batch, _old_paths = asyncio.run(
        _start_replace_fixture(tmp_path, manager, monkeypatch)
    )
    service = ProductionBatchService(store=store, manager=manager)
    payload = {
        "line_id": "L001",
        "character_id": "AKI",
        "requested_count": 1,
    }

    with pytest.raises(ProductionBatchRequestError):
        asyncio.run(service.start_replace({**payload, "mode": "replace_batch"}))
    with pytest.raises(ProductionBatchRequestError):
        asyncio.run(service.start_append({**payload, "mode": "append_batch"}))


def test_replace_api_dispatch_and_cancel_keep_snapshot_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REST mode=replace_batch 建立 snapshot；取消 route 只關 state，不搬任何舊 WAV。"""
    store = _prepare_csv(tmp_path)
    old_paths = [_active_take(tmp_path, _line(), number) for number in (2, 5)]
    manager = _FakeManager()
    monkeypatch.setattr(run_pipeline, "active_engine_name", lambda: "qwen3_comfy")
    client = TestClient(
        create_app(
            store=store,
            manager=manager,
            trash_store=TrashManager(tmp_path),
        )
    )

    started = client.post(
        "/api/production/batches",
        json={
            "mode": "replace_batch",
            "line_id": "L001",
            "character_id": "AKI",
            "requested_count": 2,
        },
    )
    assert started.status_code == 202
    batch = started.json()["batch"]
    cancelled = client.post(f"/api/production/batches/{batch['batch_id']}/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["batch"]["status"] == "cancelled"
    assert all(path.is_file() for path in old_paths)
    assert TrashManager(tmp_path).list_batches()["batch_count"] == 0
