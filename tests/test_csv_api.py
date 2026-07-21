'''驗證 Web UI CSV API 的回應與資料安全行為。'''

from __future__ import annotations

import sys
import shutil
from pathlib import Path

from fastapi.testclient import TestClient


# 測試直接匯入 src 下的既有執行模組，與 webui_app.py 的啟動方式一致。
ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.csv_store import CsvStore
from voice_design_rules import VOICE_DESCRIPTION_MAX_LENGTH


def _rows(text: str = '測試台詞') -> list[dict[str, str]]:
    '''建立合法的單列音色設計資料。'''
    return [
        {
            'voice_id': '1',
            'character_id': '測試角色',
            'voice_design_prompt': '自然、清楚',
            'audition_text': text,
            'audition_count': '1',
        }
    ]


def _client(tmp_path: Path) -> tuple[TestClient, CsvStore]:
    '''建立只會寫入 pytest 暫存目錄的 API client。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', _rows())
    return TestClient(create_app(store)), store


def test_get_csv_returns_schema_and_rows(tmp_path: Path) -> None:
    '''GET 必須回傳固定欄序與現有資料。'''
    client, _ = _client(tmp_path)

    response = client.get('/api/csv/voice_design')

    assert response.status_code == 200
    payload = response.json()
    assert payload['columns'] == [
        'voice_id',
        'character_id',
        'voice_design_prompt',
        'audition_text',
        'audition_count',
    ]
    assert payload['rows'] == _rows()
    assert payload['options']['voice_description_max_length'] == VOICE_DESCRIPTION_MAX_LENGTH


def test_put_voice_description_limit_matches_get_option(tmp_path: Path) -> None:
    '''前端取得的上限與 PUT 後端拒絕規則必須來自同一常數。'''
    client, store = _client(tmp_path)
    rows = _rows()
    rows[0]['voice_design_prompt'] = '🙂' * (VOICE_DESCRIPTION_MAX_LENGTH + 1)
    original = store.path('voice_design').read_bytes()

    response = client.put('/api/csv/voice_design', json={'rows': rows})

    assert response.status_code == 422
    issue = next(item for item in response.json()['errors'] if item['column'] == 'voice_design_prompt')
    assert str(VOICE_DESCRIPTION_MAX_LENGTH + 1) in issue['message']
    assert store.path('voice_design').read_bytes() == original


def test_unknown_csv_is_rejected(tmp_path: Path) -> None:
    '''路徑參數不得繞過資料表白名單。'''
    client, _ = _client(tmp_path)

    assert client.get('/api/csv/unknown').status_code == 404
    assert client.put('/api/csv/unknown', json={'rows': []}).status_code == 404


def test_put_validation_error_has_cell_details(tmp_path: Path) -> None:
    '''PUT 驗證失敗需回 422 與 row、column、message。'''
    client, store = _client(tmp_path)
    invalid = _rows()
    invalid[0]['audition_count'] = '0'
    original = store.path('voice_design').read_bytes()

    response = client.put('/api/csv/voice_design', json={'rows': invalid})

    assert response.status_code == 422
    issue = response.json()['errors'][0]
    assert set(issue) == {'row', 'column', 'message'}
    assert issue['row'] == 1
    assert issue['column'] == 'audition_count'
    assert store.path('voice_design').read_bytes() == original
    assert not list(store.backup_dir.glob('*.csv'))


def test_put_requires_rows_array(tmp_path: Path) -> None:
    '''PUT body 缺少 rows 陣列時需回可定位的 422。'''
    client, _ = _client(tmp_path)

    response = client.put('/api/csv/voice_design', json={})

    assert response.status_code == 422
    assert response.json()['errors'][0]['column'] == '__root__'


def test_put_writes_bom_and_creates_backup(tmp_path: Path) -> None:
    '''合法 PUT 必須備份舊檔、寫入 BOM 並可由 GET 讀回。'''
    client, store = _client(tmp_path)
    changed = _rows('已更新台詞')

    response = client.put('/api/csv/voice_design', json={'rows': changed})

    assert response.status_code == 200
    assert response.json()['saved'] == 1
    assert len(list(store.backup_dir.glob('voice_design.*.csv'))) == 1
    assert store.path('voice_design').read_bytes().startswith(b'\xef\xbb\xbf')
    assert client.get('/api/csv/voice_design').json()['rows'] == changed


def test_existing_voice_design_round_trip_changes_only_target(tmp_path: Path) -> None:
    '''以現有獅鷲獸三列驗證編輯往返只改指定儲存格。'''
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    shutil.copy2(ROOT_DIR / 'data' / 'voice_design.csv', data_dir / 'voice_design.csv')
    store = CsvStore(tmp_path)
    client = TestClient(create_app(store))
    original = client.get('/api/csv/voice_design').json()['rows']
    changed = [dict(row) for row in original]
    changed[1]['audition_text'] += '（往返測試）'

    response = client.put('/api/csv/voice_design', json={'rows': changed})

    assert response.status_code == 200
    actual = client.get('/api/csv/voice_design').json()['rows']
    assert actual == changed
    assert actual[0] == original[0]
    assert actual[2] == original[2]
    assert len(list(store.backup_dir.glob('voice_design.*.csv'))) == 1


def test_script_get_includes_manifest_emotion_options(tmp_path: Path) -> None:
    '''script GET 需依歷史 manifest 順序回傳不重複情緒。'''
    store = CsvStore(tmp_path)
    store.write(
        'script',
        [{'line_id': 'S01', 'character_id': 'A', 'text': '台詞', 'emotion': 'calm', 'take_count': '1'}],
    )
    log_dir = tmp_path / 'logs'
    log_dir.mkdir()
    (log_dir / 'production_manifest.csv').write_text(
        '\ufeffcreated_at,emotion\n1,serious\n2,nervous\n3,serious\n',
        encoding='utf-8',
    )

    response = TestClient(create_app(store)).get('/api/csv/script')

    assert response.status_code == 200
    assert response.json()['options']['emotion'] == ['serious', 'nervous']


def test_profiles_get_and_put_include_path_metadata(tmp_path: Path) -> None:
    '''profiles API 需逐列回報 reference wav 是否存在。'''
    store = CsvStore(tmp_path)
    ref_path = tmp_path / 'out' / 'reference.wav'
    ref_path.parent.mkdir()
    ref_path.write_bytes(b'RIFF')
    rows = [
        {
            'character_id': 'A',
            'profile_id': 'A_PROFILE',
            'ref_audio_path': 'out/reference.wav',
            'ref_text': '甲',
            'language': 'Chinese',
        },
        {
            'character_id': 'B',
            'profile_id': 'B_PROFILE',
            'ref_audio_path': 'out/missing.wav',
            'ref_text': '乙',
            'language': 'Chinese',
        },
    ]
    store.write('voice_profiles', rows)
    client = TestClient(create_app(store))

    response = client.get('/api/csv/voice_profiles')

    assert response.status_code == 200
    assert [item['exists'] for item in response.json()['row_meta']] == [True, False]
    put_response = client.put('/api/csv/voice_profiles', json={'rows': rows})
    assert [item['exists'] for item in put_response.json()['row_meta']] == [True, False]
