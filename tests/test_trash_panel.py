'''D4 回收站列表、永久刪除、清空與自動清理測試。'''

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.security import PathSecurity
from webui.settings import SettingsStore
from webui.trash import TrashManager


def _services(root: Path) -> tuple[TrashManager, SettingsStore, TestClient]:
    '''建立共用隔離服務並掛到 FastAPI。'''
    for relative in ('out', 'data/ref_audio', 'logs'):
        (root / relative).mkdir(parents=True, exist_ok=True)
    guard = PathSecurity(root)
    trash = TrashManager(root, path_guard=guard)
    settings = SettingsStore(root)
    client = TestClient(
        create_app(
            store=CsvStore(root),
            path_guard=guard,
            trash_store=trash,
            config_store=settings,
        )
    )
    return trash, settings, client


def _trash_audio(root: Path, trash: TrashManager, name: str = 'one.wav') -> dict:
    '''建立音檔並移入獨立 files batch。'''
    source = root / 'out' / 'production' / 'A' / name
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b'RIFF-audio-' + name.encode('ascii'))
    return trash.move_to_trash([source], action_type='files', safe_name=name)


def test_list_reports_batches_details_and_total_size(tmp_path: Path) -> None:
    '''列表需含時間、動作、筆數、大小與來源路徑，總容量等於 batch 加總。'''
    trash, _settings, client = _services(tmp_path)
    manifest = _trash_audio(tmp_path, trash)

    response = client.get('/api/trash')

    assert response.status_code == 200
    payload = response.json()
    assert payload['batch_count'] == 1
    assert payload['total_size'] > 0
    item = payload['batches'][0]
    assert item['batch_id'] == manifest['batch_id']
    assert item['action_type'] == 'files'
    assert item['file_count'] == 1
    assert item['item_count'] == 1
    assert item['files'][0]['source_path'].endswith('/one.wav')
    assert item['size'] == payload['total_size']


def test_purge_and_clear_require_confirmation_tokens(tmp_path: Path) -> None:
    '''永久刪除與清空 API 必須拒絕缺少 UI 雙重確認的請求。'''
    trash, _settings, client = _services(tmp_path)
    first = _trash_audio(tmp_path, trash, 'one.wav')
    second = _trash_audio(tmp_path, trash, 'two.wav')

    refused = client.post(f"/api/trash/{first['batch_id']}/purge", json={})
    purged = client.post(
        f"/api/trash/{first['batch_id']}/purge",
        json={'confirmation': '永久刪除'},
    )

    assert refused.status_code == 422
    assert purged.status_code == 200
    assert not (trash.trash_root / first['batch_id']).exists()
    assert (trash.trash_root / second['batch_id']).exists()
    assert client.post('/api/trash/clear', json={'confirmation': 'yes'}).status_code == 422
    cleared = client.post('/api/trash/clear', json={'confirmation': '清空'})
    assert cleared.status_code == 200
    assert cleared.json()['removed_count'] == 1
    assert client.get('/api/trash').json()['batch_count'] == 0


def test_startup_cleanup_respects_persisted_disabled_and_enabled_setting(tmp_path: Path) -> None:
    '''預設關閉不清檔；啟用後，啟動流程會清除超過保留天數的 batch。'''
    trash, settings, _client = _services(tmp_path)
    manifest = _trash_audio(tmp_path, trash)
    manifest_path = trash.trash_root / manifest['batch_id'] / 'trash_manifest.json'
    payload = json.loads(manifest_path.read_text(encoding='utf-8'))
    payload['created_at'] = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')

    guard = PathSecurity(tmp_path)
    disabled_app = create_app(
        store=CsvStore(tmp_path),
        path_guard=guard,
        trash_store=trash,
        config_store=settings,
    )
    with TestClient(disabled_app):
        pass
    assert (trash.trash_root / manifest['batch_id']).exists()

    settings.write({'trash_auto_cleanup': {'enabled': True, 'days': 3}})
    enabled_app = create_app(
        store=CsvStore(tmp_path),
        path_guard=guard,
        trash_store=trash,
        config_store=settings,
    )
    with TestClient(enabled_app):
        pass
    assert not (trash.trash_root / manifest['batch_id']).exists()
