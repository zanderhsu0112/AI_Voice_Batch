'''驗證紀錄 API 的白名單、伺服器端分頁、篩選與排序。'''

import csv
import time
from pathlib import Path

from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.trash import TrashManager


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
            'output_path': f'out/production/A/{index:03d}.wav',
        }
        for index in range(30)
    ]
    # 建立仍存在的音訊，避免把這個純分頁案例誤判為已清空歷史。
    output_dir = tmp_path / 'out' / 'production' / 'A'
    output_dir.mkdir(parents=True, exist_ok=True)
    for index in range(30):
        (output_dir / f'{index:03d}.wav').write_bytes(b'RIFF-active')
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


def test_logs_api_hides_cleared_rows_before_total_and_pagination(tmp_path: Path) -> None:
    '''已清空音訊必須先排除，再計算紀錄總數與分頁。'''
    output_dir = tmp_path / 'out' / 'production' / 'A'
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        'active': output_dir / 'active.wav',
        'cleared': output_dir / 'cleared.wav',
        'trash': output_dir / 'trash.wav',
    }
    for path in paths.values():
        path.write_bytes(b'RIFF-state')
    rows = [
        {
            'created_at': f'2026-07-15T12:0{index}:00',
            'character_id': 'A',
            'status': 'generated',
            'output_path': path.relative_to(tmp_path).as_posix(),
        }
        for index, path in enumerate(paths.values())
    ]
    _write_log(tmp_path / 'logs' / 'production_manifest.csv', rows)
    manager = TrashManager(tmp_path)
    cleared_batch = manager.move_to_trash(
        [paths['cleared']], action_type='files', safe_name='cleared',
    )
    manager.move_to_trash(
        [paths['trash']], action_type='files', safe_name='trash',
    )
    manager.purge_batch(cleared_batch['batch_id'])

    payload = _client(tmp_path).get(
        '/api/logs/production_manifest',
        params={
            'offset': 1,
            'limit': 1,
            'sort_by': 'created_at',
            'sort_dir': 'asc',
        },
    ).json()

    assert payload['total'] == 2
    assert len(payload['rows']) == 1
    assert payload['rows'][0]['output_path'].endswith('/trash.wav')
    assert payload['rows'][0]['_file_state'] == 'trash'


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


def test_errors_can_filter_by_line_id_and_voice_id(tmp_path: Path) -> None:
    '''U1.4：errors 需支援 line_id 與 voice_id 篩選，供列上就地錯誤查詢。'''
    rows = [
        {
            'created_at': '2026-07-15T14:00:00', 'stage': 'production',
            'line_id': 'S01_001', 'character_id': 'AKI', 'error': 'take 失敗',
        },
        {
            'created_at': '2026-07-15T14:01:00', 'stage': 'production',
            'line_id': 'S01_002', 'character_id': 'AKI', 'error': '另一句失敗',
        },
        {
            # errors.csv 的 voice_design 錯誤沿用 line_id 欄位存 voice_id。
            'created_at': '2026-07-15T14:02:00', 'stage': 'voice_design',
            'line_id': 'V01', 'character_id': '獅鷲獸', 'error': '候選失敗',
        },
    ]
    _write_log(tmp_path / 'logs' / 'errors.csv', rows)
    client = _client(tmp_path)

    by_line = client.get('/api/logs/errors', params={'line_id': 'S01_001'}).json()
    assert by_line['total'] == 1
    assert by_line['rows'][0]['error'] == 'take 失敗'

    by_voice = client.get('/api/logs/errors', params={'voice_id': 'V01'}).json()
    assert by_voice['total'] == 1
    assert by_voice['rows'][0]['error'] == '候選失敗'


def test_manifest_voice_id_filter_uses_native_column(tmp_path: Path) -> None:
    '''voice_design_manifest 具原生 voice_id 欄位時，voice_id 篩選要用它。'''
    rows = [
        {'created_at': '2026-07-15T14:00:00', 'voice_id': '1', 'character_id': '甲', 'status': 'generated'},
        {'created_at': '2026-07-15T14:01:00', 'voice_id': '2', 'character_id': '乙', 'status': 'generated'},
    ]
    _write_log(tmp_path / 'logs' / 'voice_design_manifest.csv', rows)

    payload = _client(tmp_path).get(
        '/api/logs/voice_design_manifest', params={'voice_id': '2'},
    ).json()
    assert payload['total'] == 1
    assert payload['rows'][0]['character_id'] == '乙'


def test_logs_api_rejects_unknown_name_and_caps_limit(tmp_path: Path) -> None:
    '''未知檔名不得形成任意路徑，超大分頁亦由 Query 驗證拒絕。'''
    client = _client(tmp_path)

    assert client.get('/api/logs/private').status_code == 404
    assert client.get('/api/logs/errors?limit=501').status_code == 422
