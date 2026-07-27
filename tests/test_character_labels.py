'''驗證角色顯示名稱只影響展示層，並可隨完整角色刪除安全還原。'''

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.trash import TrashManager


def _sha256(path: Path) -> str:
    '''計算檔案雜湊，確認改名不會觸碰核心流程資料。'''
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _client(tmp_path: Path) -> tuple[TestClient, CsvStore]:
    '''建立只有角色 A 的隔離 API client。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {
                'voice_id': '1',
                'character_id': 'A',
                'voice_design_prompt': '自然',
                'audition_text': '測試',
                'audition_count': '1',
            }
        ],
    )
    store.write(
        'voice_selection',
        [
            {
                'character_id': 'A',
                'selected_candidate_path': '',
                'ref_text': '測試',
                'language': 'Chinese',
                'profile_id': 'A_PROFILE',
            }
        ],
    )
    store.write('voice_profiles', [])
    store.write(
        'script',
        [
            {
                'line_id': 'S01',
                'character_id': 'A',
                'text': '正式台詞',
                'emotion': '',
                'take_count': '1',
            }
        ],
    )
    manager = JobManager(tmp_path)
    trash = TrashManager(tmp_path)
    client = TestClient(
        create_app(
            store=store,
            scanner=AudioScanner(tmp_path),
            path_guard=PathSecurity(tmp_path),
            manager=manager,
            trash_store=trash,
            comfy_input_dir=tmp_path / 'comfy-input',
        )
    )
    return client, store


def test_display_name_create_update_and_core_data_unchanged(tmp_path: Path) -> None:
    '''新增與更新顯示名稱時，四張核心 CSV 必須逐位元保持不變。'''
    client, store = _client(tmp_path)
    core_tables = ('voice_design', 'voice_selection', 'voice_profiles', 'script')
    before = {name: _sha256(store.path(name)) for name in core_tables}

    assert client.get('/api/character-labels').json() == {'rows': [], 'labels': {}}
    created = client.put(
        '/api/character/A/display-name',
        json={'display_name': '艾莉絲'},
    )

    assert created.status_code == 200
    assert created.json()['created'] is True
    assert created.json()['display_name'] == '艾莉絲'
    labels = client.get('/api/character-labels').json()
    assert labels['labels'] == {'A': '艾莉絲'}
    assert labels['rows'][0]['updated_at']

    updated = client.put(
        '/api/character/A/display-name',
        json={'display_name': '艾莉絲（成年）'},
    )

    assert updated.status_code == 200
    assert updated.json()['created'] is False
    assert len(list(store.backup_dir.glob('character_labels.*.csv'))) == 1
    assert {name: _sha256(store.path(name)) for name in core_tables} == before


def test_display_name_validation_and_unknown_character(tmp_path: Path) -> None:
    '''空白、控制字元與不存在角色都不得建立顯示名稱。'''
    client, store = _client(tmp_path)

    empty = client.put('/api/character/A/display-name', json={'display_name': '   '})
    hidden = client.put('/api/character/A/display-name', json={'display_name': '名稱\n換行'})
    missing = client.put('/api/character/Z/display-name', json={'display_name': '不存在'})

    assert empty.status_code == 422
    assert hidden.status_code == 422
    assert missing.status_code == 404
    assert not store.path('character_labels').exists()


def test_duplicate_display_name_is_rejected_case_insensitively(tmp_path: Path) -> None:
    '''不同角色不得使用大小寫等價的同一顯示名稱。'''
    client, store = _client(tmp_path)
    rows = store.read('script')
    rows.append(
        {
            'line_id': 'S02',
            'character_id': 'B',
            'text': '另一句',
            'emotion': '',
            'take_count': '1',
        }
    )
    store.write('script', rows)

    assert client.put(
        '/api/character/A/display-name',
        json={'display_name': 'Alice'},
    ).status_code == 200
    duplicate = client.put(
        '/api/character/B/display-name',
        json={'display_name': 'alice'},
    )

    assert duplicate.status_code == 422
    assert client.get('/api/character-labels').json()['labels'] == {'A': 'Alice'}


def test_full_delete_and_restore_include_display_name(tmp_path: Path) -> None:
    '''完整角色刪除會把名稱列放入同一回收批次，還原時一併回復。'''
    client, store = _client(tmp_path)
    assert client.put(
        '/api/character/A/display-name',
        json={'display_name': '艾莉絲'},
    ).status_code == 200

    deleted = client.post('/api/character/A/delete', json={})

    assert deleted.status_code == 200
    assert deleted.json()['removed_csv_rows'] == 4
    assert store.read('character_labels') == []

    restored = client.post(f"/api/trash/{deleted.json()['batch_id']}/restore")

    assert restored.status_code == 200
    assert store.read('character_labels')[0]['display_name'] == '艾莉絲'
