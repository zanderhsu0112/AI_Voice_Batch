'''D3 單檔回收 API、引用守門與當日彙整測試。'''

from __future__ import annotations

import csv
import json
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.security import PathSecurity
from webui.trash import TrashManager


def _wav(path: Path) -> None:
    '''建立足以通過路徑與雜湊檢查的短 wav。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        file.writeframes(b'\x00\x00' * 160)


def _write_optional_csv(path: Path, rows: list[dict[str, str]]) -> None:
    '''以 UTF-8 BOM 寫入非 CsvStore 管理的輔助 CSV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0])
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _client(root: Path) -> tuple[TestClient, CsvStore]:
    '''建立隔離的 API 與四張核心 CSV。'''
    store = CsvStore(root)
    store.write(
        'voice_design',
        [{'voice_id': 'V1', 'character_id': 'A', 'voice_design_prompt': 'p', 'audition_text': 't', 'audition_count': '1'}],
    )
    store.write(
        'voice_selection',
        [{'character_id': 'A', 'selected_candidate_path': '', 'ref_text': 't', 'language': 'Chinese', 'profile_id': 'A_PROFILE'}],
    )
    store.write('voice_profiles', [])
    store.write(
        'script',
        [{'line_id': 'L1', 'character_id': 'A', 'text': '台詞', 'emotion': '平靜', 'take_count': '1'}],
    )
    guard = PathSecurity(root)
    app = create_app(
        store=store,
        path_guard=guard,
        trash_store=TrashManager(root, path_guard=guard),
    )
    return TestClient(app), store


def test_single_files_share_daily_batch_and_restore(tmp_path: Path) -> None:
    '''同日單檔共用 batch，undo 可逐檔回原位。'''
    client, _store = _client(tmp_path)
    first = tmp_path / 'out' / 'production' / 'A' / 'L1_A_x_take01.wav'
    second = tmp_path / 'out' / 'production' / 'A' / 'L1_A_x_take02.wav'
    _wav(first)
    _wav(second)

    one = client.post('/api/audio/trash', json={'path': 'out/production/A/L1_A_x_take01.wav'})
    two = client.post('/api/audio/trash', json={'path': 'out/production/A/L1_A_x_take02.wav'})

    assert one.status_code == 200
    assert two.status_code == 200
    assert one.json()['batch_id'] == two.json()['batch_id']
    assert not first.exists() and not second.exists()
    manifest_path = tmp_path / 'out' / 'trash' / one.json()['batch_id'] / 'trash_manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    assert manifest['action_type'] == 'files'
    assert manifest['metadata']['aggregation_date']
    assert len(manifest['files']) == 2

    restored_one = client.post(
        f"/api/trash/{one.json()['batch_id']}/restore",
        json={'paths': ['out/production/A/L1_A_x_take01.wav']},
    )
    assert restored_one.status_code == 200
    assert first.exists() and not second.exists()
    restored_all = client.post(f"/api/trash/{one.json()['batch_id']}/restore")
    assert restored_all.status_code == 200
    assert first.exists() and second.exists()


def test_profile_reference_is_blocked(tmp_path: Path) -> None:
    '''任何 profile 正引用的音檔都不可單獨刪除。'''
    client, store = _client(tmp_path)
    reference = tmp_path / 'out' / 'voice_design_candidates' / 'A' / 'ref.wav'
    _wav(reference)
    store.write(
        'voice_profiles',
        [{'character_id': 'A', 'profile_id': 'A_PROFILE', 'ref_audio_path': 'out/voice_design_candidates/A/ref.wav', 'ref_text': '逐字稿', 'language': 'Chinese', 'engine': 'qwen3_comfy'}],
    )

    response = client.post('/api/audio/trash', json={'path': 'out/voice_design_candidates/A/ref.wav'})

    assert response.status_code == 409
    assert response.json()['code'] == 'profile_ref'
    assert response.json()['characters'] == ['A']
    assert reference.exists()


def test_take_selection_requires_explicit_retry(tmp_path: Path) -> None:
    '''take_selection 命中時先警告，明確重送後才移入回收站。'''
    client, _store = _client(tmp_path)
    take = tmp_path / 'out' / 'production' / 'A' / 'L1_A_x_take01.wav'
    _wav(take)
    _write_optional_csv(
        tmp_path / 'data' / 'take_selection.csv',
        [{'character_id': 'A', 'selected_take_path': 'out/production/A/L1_A_x_take01.wav'}],
    )

    warning = client.post('/api/audio/trash', json={'path': str(take)})
    assert take.exists() is True
    accepted = client.post(
        '/api/audio/trash',
        json={'path': str(take), 'confirm_selected': True},
    )

    assert warning.status_code == 409
    assert warning.json()['requires_confirmation'] is True
    assert take.exists() is False
    assert accepted.status_code == 200
    assert accepted.json()['in_take_selection'] is True
