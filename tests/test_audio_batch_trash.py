"""驗證全站音訊批次回收的 partial success、安全守門、復原與快取範圍。"""

from __future__ import annotations

import csv
import hashlib
import json
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from production_batches import ProductionBatchStore
from webui.app import create_app
from webui.csv_store import CsvStore
from webui.security import PathSecurity
from webui.trash import TrashManager


def _wav(path: Path, marker: bytes = b"\x00\x00") -> None:
    """建立合法短 WAV；marker 讓衝突案例可辨識內容。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        file.writeframes(marker * 160)


def _write_optional_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """寫入 take_selection 等非 CsvStore 管理的輔助表。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class _Scanner:
    """記錄角色級快取失效，不建立任何正式 cache 檔。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def invalidate_characters(self, character_ids: list[str] | tuple[str, ...]) -> None:
        """保存 service 指定的精確角色集合。"""
        self.calls.append(tuple(character_ids))

    def invalidate_cache(self) -> None:
        """全域失效在本功能不得被呼叫。"""
        raise AssertionError("批次音訊回收不得清除全域掃描快取")


class _Manager:
    """保存應寫入 errors.csv 的訊息，避免測試污染正式紀錄。"""

    def __init__(self) -> None:
        self.errors: list[str] = []

    def write_webui_error(self, message: str) -> None:
        """記錄模擬錯誤。"""
        self.errors.append(message)


def _client(
    root: Path,
    *,
    trash: TrashManager | None = None,
) -> tuple[TestClient, CsvStore, _Scanner, _Manager]:
    """建立三角色隔離資料與可觀察的 service 依賴。"""
    store = CsvStore(root)
    store.write(
        "voice_design",
        [
            {"voice_id": f"V{index}", "character_id": character, "voice_design_prompt": "p", "audition_text": "t", "audition_count": "1"}
            for index, character in enumerate(("A", "B", "C"), start=1)
        ],
    )
    store.write(
        "voice_selection",
        [
            {"character_id": character, "selected_candidate_path": "", "ref_text": "t", "language": "Chinese", "profile_id": f"{character}_PROFILE"}
            for character in ("A", "B", "C")
        ],
    )
    store.write("voice_profiles", [])
    store.write(
        "script",
        [
            {"line_id": f"L{index}", "character_id": character, "text": "台詞", "emotion": "平靜", "take_count": "1"}
            for index, character in enumerate(("A", "B", "C"), start=1)
        ],
    )
    scanner = _Scanner()
    manager = _Manager()
    guard = PathSecurity(root)
    app = create_app(
        store=store,
        scanner=scanner,  # type: ignore[arg-type]
        path_guard=guard,
        manager=manager,  # type: ignore[arg-type]
        trash_store=trash or TrashManager(root, path_guard=guard),
    )
    return TestClient(app), store, scanner, manager


def _sha256(path: Path) -> str:
    """計算測試保護檔的 SHA-256。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_batch_moves_all_valid_files_once_and_restore_invalidates_only_characters(
    tmp_path: Path,
) -> None:
    """合法候選與成品進同一 batch；核心表與生成 manifest 不變且可完整復原。"""
    client, store, scanner, _manager = _client(tmp_path)
    candidate = tmp_path / "out" / "voice_design_candidates" / "A" / "candidate.wav"
    production = tmp_path / "out" / "production" / "B" / "L2_B_take01.wav"
    _wav(candidate)
    _wav(production, b"\x01\x00")
    protected_files = [
        store.path(name)
        for name in ("voice_design", "voice_selection", "voice_profiles", "script")
    ]
    for name in ("voice_design_manifest.csv", "production_manifest.csv"):
        path = tmp_path / "logs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("stage,status\nseed,success\n", encoding="utf-8")
        protected_files.append(path)
    before = {path: _sha256(path) for path in protected_files}

    response = client.post(
        "/api/audio/trash/batch",
        json={"paths": [
            "out/voice_design_candidates/A/candidate.wav",
            "out/production/B/L2_B_take01.wav",
        ]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["moved"] == [
        "out/voice_design_candidates/A/candidate.wav",
        "out/production/B/L2_B_take01.wav",
    ]
    assert payload["skipped"] == []
    assert payload["batch_id"]
    assert payload["cache_invalidated"] is True
    assert scanner.calls == [("A", "B")]
    assert not candidate.exists() and not production.exists()
    manifest = json.loads(
        (tmp_path / "out" / "trash" / payload["batch_id"] / "trash_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["trigger"] == "webui_audio_batch"
    assert manifest["metadata"]["kind"] == "audio_batch"
    assert manifest["metadata"]["character_ids"] == ["A", "B"]
    assert len(manifest["files"]) == 2
    assert {path: _sha256(path) for path in protected_files} == before

    restored = client.post(f"/api/trash/{payload['batch_id']}/restore")
    assert restored.status_code == 200
    assert candidate.exists() and production.exists()
    assert scanner.calls == [("A", "B"), ("A", "B")]
    assert {path: _sha256(path) for path in protected_files} == before


def test_batch_partially_moves_valid_and_skips_profile_missing_selected_and_duplicate(
    tmp_path: Path,
) -> None:
    """逐項違規不得拖累合法檔；正式參考與已選 take 不提供無確認捷徑。"""
    client, store, scanner, _manager = _client(tmp_path)
    valid = tmp_path / "out" / "production" / "A" / "valid.wav"
    reference = tmp_path / "out" / "voice_design_candidates" / "B" / "reference.wav"
    selected = tmp_path / "out" / "production" / "C" / "selected.wav"
    _wav(valid)
    _wav(reference)
    _wav(selected)
    store.write(
        "voice_profiles",
        [{"character_id": "B", "profile_id": "B_PROFILE", "ref_audio_path": "out/voice_design_candidates/B/reference.wav", "ref_text": "逐字稿", "language": "Chinese", "engine": "qwen3_comfy"}],
    )
    _write_optional_csv(
        tmp_path / "data" / "take_selection.csv",
        [{"character_id": "C", "selected_take_path": "out/production/C/selected.wav"}],
    )

    response = client.post(
        "/api/audio/trash/batch",
        json={"paths": [
            "out/production/A/valid.wav",
            "out/production/A/valid.wav",
            "out/voice_design_candidates/B/reference.wav",
            "out/production/C/selected.wav",
            "out/production/C/missing.wav",
        ]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["moved"] == ["out/production/A/valid.wav"]
    assert [item["reason"] for item in payload["skipped"]] == [
        "duplicate",
        "profile_reference",
        "take_selected",
        "missing",
    ]
    assert not valid.exists()
    assert reference.exists() and selected.exists()
    assert scanner.calls == [("A",)]


def test_batch_rejects_unsafe_non_audio_trash_directory_and_absolute_paths(
    tmp_path: Path,
) -> None:
    """所有路徑類型都由後端重驗；全數違規時不建立空 batch。"""
    client, _store, scanner, _manager = _client(tmp_path)
    text = tmp_path / "out" / "production" / "A" / "note.txt"
    text.parent.mkdir(parents=True, exist_ok=True)
    text.write_text("not audio", encoding="utf-8")
    directory = tmp_path / "out" / "production" / "A" / "folder.wav"
    directory.mkdir(parents=True)
    trashed = tmp_path / "out" / "trash" / "manual" / "inside.wav"
    _wav(trashed)

    response = client.post(
        "/api/audio/trash/batch",
        json={"paths": [
            "../outside.wav",
            str(tmp_path / "out" / "production" / "A" / "absolute.wav"),
            "data/not-ref.wav",
            "out/production/A/note.txt",
            "out/production/A/folder.wav",
            "out/trash/manual/inside.wav",
        ]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["batch_id"] == ""
    assert payload["moved"] == []
    assert [item["reason"] for item in payload["skipped"]] == [
        "unsafe_path",
        "absolute_path",
        "unsafe_path",
        "unsupported_extension",
        "not_regular_file",
        "already_trash",
    ]
    assert scanner.calls == []
    assert not (tmp_path / "out" / "trash" / "audio_batch").exists()


def test_batch_rejects_symlink_even_when_target_stays_inside_project(tmp_path: Path) -> None:
    """指向白名單內檔案的 symlink 也不可藉批次 API 搬動。"""
    client, _store, scanner, _manager = _client(tmp_path)
    target = tmp_path / "out" / "production" / "A" / "target.wav"
    link = tmp_path / "out" / "production" / "A" / "link.wav"
    _wav(target)
    try:
        link.symlink_to(target)
    except OSError as error:
        pytest.skip(f"目前 Windows 權限不允許建立 symlink：{error}")

    response = client.post(
        "/api/audio/trash/batch",
        json={"paths": ["out/production/A/link.wav"]},
    )

    assert response.status_code == 200
    assert response.json()["skipped"][0]["reason"] == "symlink"
    assert link.is_symlink() and target.exists()
    assert scanner.calls == []


def test_open_replacement_protects_old_snapshot_and_successful_new_take(tmp_path: Path) -> None:
    """尚未關閉的取代交易，其 old snapshot 與新成功 take 都不可被旁路回收。"""
    client, _store, scanner, _manager = _client(tmp_path)
    old = tmp_path / "out" / "production" / "A" / "old.wav"
    new = tmp_path / "out" / "production" / "A" / "new.wav"
    _wav(old)
    _wav(new)
    ProductionBatchStore(tmp_path).create(
        {
            "batch_id": "PB_ACTIVE",
            "mode": "replace",
            "status": "replacement_incomplete",
            "line_id": "L1",
            "character_id": "A",
            "old_active_files": [{"path": "out/production/A/old.wav"}],
            "successful_new_paths": ["out/production/A/new.wav"],
            "takes": [{"take_number": 2, "status": "success", "output_path": "out/production/A/new.wav"}],
        }
    )

    response = client.post(
        "/api/audio/trash/batch",
        json={"paths": ["out/production/A/old.wav", "out/production/A/new.wav"]},
    )

    assert response.status_code == 200
    assert [item["reason"] for item in response.json()["skipped"]] == [
        "active_replacement",
        "active_replacement",
    ]
    assert old.exists() and new.exists()
    assert scanner.calls == []


def test_batch_move_failure_rolls_back_every_audio_and_logs_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """單一 trash transaction 中途失敗時，前面已搬動音檔也必須回原位。"""
    client, _store, scanner, manager = _client(tmp_path)
    first = tmp_path / "out" / "production" / "A" / "first.wav"
    second = tmp_path / "out" / "production" / "B" / "second.wav"
    _wav(first)
    _wav(second)
    import webui.trash as trash_module

    real_move = trash_module.shutil.move
    calls = 0

    def fail_second_forward(source: str, destination: str) -> str:
        """第二次正向搬動失敗；其後 rollback 搬動照常。"""
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated move failure")
        return str(real_move(source, destination))

    monkeypatch.setattr(trash_module.shutil, "move", fail_second_forward)
    response = client.post(
        "/api/audio/trash/batch",
        json={"paths": ["out/production/A/first.wav", "out/production/B/second.wav"]},
    )

    assert response.status_code == 500
    assert first.exists() and second.exists()
    assert scanner.calls == []
    assert manager.errors and "批次移至回收站失敗" in manager.errors[-1]


def test_restore_conflict_never_overwrites_new_file(tmp_path: Path) -> None:
    """原位出現新檔時，Undo 保留兩份並回報衝突。"""
    client, _store, _scanner, _manager = _client(tmp_path)
    path = tmp_path / "out" / "production" / "A" / "conflict.wav"
    _wav(path, b"\x01\x00")
    original_hash = _sha256(path)
    moved = client.post(
        "/api/audio/trash/batch",
        json={"paths": ["out/production/A/conflict.wav"]},
    ).json()
    _wav(path, b"\x02\x00")
    replacement_hash = _sha256(path)

    restored = client.post(f"/api/trash/{moved['batch_id']}/restore")

    assert restored.status_code == 200
    assert restored.json()["file_conflicts"][0]["path"] == "out/production/A/conflict.wav"
    assert _sha256(path) == replacement_hash != original_hash
    manifest = json.loads(
        (tmp_path / "out" / "trash" / moved["batch_id"] / "trash_manifest.json").read_text(encoding="utf-8")
    )
    trash_file = tmp_path / "out" / "trash" / manifest["files"][0]["trash_relative_path"]
    assert trash_file.exists() and _sha256(trash_file) == original_hash


@pytest.mark.parametrize(
    "payload",
    ({}, {"paths": []}, {"paths": "out/a.wav"}, {"paths": [1]}),
)
def test_batch_payload_shape_is_rejected_without_creating_trash(
    tmp_path: Path,
    payload: dict[str, object],
) -> None:
    """結構錯誤是 422，且不執行任何回收動作。"""
    client, _store, scanner, _manager = _client(tmp_path)

    response = client.post("/api/audio/trash/batch", json=payload)

    assert response.status_code == 422
    assert scanner.calls == []
    assert not (tmp_path / "out" / "trash").exists()
