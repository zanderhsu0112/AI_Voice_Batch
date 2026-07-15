'''驗證紀錄 API 的白名單、伺服器端分頁、篩選與排序。'''

import csv
import time
from pathlib import Path

from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore


def _write_log(path: Path, rows: list[dict[str, str]]) -> None:
    '''以正式紀錄相同的 UTF-8 BOM 格式建立隔離測試檔。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _client(root: Path) -> TestClient:
    '''建立使用隔離專案根目錄的測試用戶端。'''
    return TestClient(create_app(store=CsvStore(root)))


def test_logs_api_paginates_filters_and_sorts(tmp_path: Path) -> None:
    '''角色、狀態、關鍵字應在伺服器端套用後才切分頁。'''
    rows = [
        {
            'created_at': f'2026-07-15T12:{index:02d}:00',
            'character_id': '甲' if index % 2 == 0 else '乙',
            'status': 'generated' if index % 3 else 'skipped_exists',
            'output_path': f'out/{index:03d}.wav',
        }
        for index in range(30)
    ]
    _write_log(tmp_path / 'logs' / 'production_manifest.csv', rows)

    response = _client(tmp_path).get(
        '/api/logs/production_manifest',
        params={
            'offset': 0, 'limit': 4, 'character_id': '甲',
            'status': 'generated', 'q': 'out/',
            'sort_by': 'created_at', 'sort_dir': 'desc',
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['total'] == 10
    assert len(payload['rows']) == 4
    assert all(row['character_id'] == '甲' for row in payload['rows'])
    assert all(row['status'] == 'generated' for row in payload['rows'])
    assert payload['rows'][0]['created_at'] > payload['rows'][-1]['created_at']


def test_errors_first_page_is_fast_and_traceback_is_complete(tmp_path: Path) -> None:
    '''160KB 以上 errors.csv 的首屏應小於一秒且 traceback 不可截斷。'''
    traceback = 'Traceback：' + ('詳細錯誤內容' * 30)
    rows = [
        {
            'created_at': f'2026-07-15T13:{index % 60:02d}:00',
            'stage': 'production',
            'character_id': '測試角色' if index % 2 == 0 else '其他角色',
            'error': f'失敗 {index}',
            'traceback': traceback,
        }
        for index in range(600)
    ]
    path = tmp_path / 'logs' / 'errors.csv'
    _write_log(path, rows)
    assert path.stat().st_size > 160 * 1024

    started = time.perf_counter()
    response = _client(tmp_path).get(
        '/api/logs/errors',
        params={'limit': 25, 'character_id': '測試角色'},
    )
    elapsed = time.perf_counter() - started

    assert response.status_code == 200
    assert elapsed < 1.0
    payload = response.json()
    assert payload['total'] == 300
    assert len(payload['rows']) == 25
    assert payload['rows'][0]['traceback'] == traceback


def test_logs_api_rejects_unknown_name_and_caps_limit(tmp_path: Path) -> None:
    '''未知檔名不得形成任意路徑，超大分頁亦由 Query 驗證拒絕。'''
    client = _client(tmp_path)

    assert client.get('/api/logs/private').status_code == 404
    assert client.get('/api/logs/errors?limit=501').status_code == 422
