'''驗證台詞畫廊單檔下載的標頭、狀態碼與路徑安全。'''

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.security import PathSecurity
from webui.trash import TrashManager


def _client(tmp_path: Path) -> tuple[TestClient, PathSecurity, TrashManager]:
    '''建立隔離的下載 API、白名單資料夾與回收站。'''
    for name in ('out/production', 'out/voice_design_candidates', 'data/ref_audio', 'logs'):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    guard = PathSecurity(tmp_path)
    trash = TrashManager(tmp_path, path_guard=guard)
    app = create_app(path_guard=guard, trash_store=trash)
    return TestClient(app), guard, trash


def _audio(root: Path, relative: str, content: bytes = b'audio-bytes') -> Path:
    '''建立不需實際解碼、只供唯讀傳輸驗證的音訊測試檔。'''
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_download_preserves_unicode_filename_content_and_source(tmp_path: Path) -> None:
    '''中文、日文、空白及合法符號檔名應原樣回傳，且原檔內容與 mtime 不變。'''
    client, _guard, _trash = _client(tmp_path)
    filename = '中文_日本語 (demo)-take_01.wav'
    relative = f'out/production/角色 A/{filename}'
    source = _audio(tmp_path, relative, b'0123456789')
    before_mtime = source.stat().st_mtime_ns

    response = client.get('/api/audio/download', params={'path': relative})

    assert response.status_code == 200
    assert response.content == b'0123456789'
    assert response.headers['content-length'] == '10'
    assert response.headers['content-type'].startswith('audio/')
    assert response.headers['content-disposition'] == (
        f"attachment; filename*=utf-8''{quote(filename)}"
    )
    assert source.is_file()
    assert source.read_bytes() == b'0123456789'
    assert source.stat().st_mtime_ns == before_mtime


@pytest.mark.parametrize('suffix', ['.wav', '.flac', '.mp3', '.ogg', '.m4a', '.aac'])
def test_download_accepts_supported_audio_suffixes(tmp_path: Path, suffix: str) -> None:
    '''下載端點沿用專案音訊白名單，並保留每一種原始副檔名。'''
    client, _guard, _trash = _client(tmp_path)
    relative = f'out/production/A/sample{suffix}'
    _audio(tmp_path, relative, suffix.encode('ascii'))

    response = client.get('/api/audio/download', params={'path': relative})

    assert response.status_code == 200
    assert response.content == suffix.encode('ascii')
    assert f'filename="sample{suffix}"' in response.headers['content-disposition']


def test_download_reports_missing_and_trashed_files_separately(tmp_path: Path) -> None:
    '''一般缺檔回 404；仍在回收站的原路徑回 409 且不洩漏 trash 路徑。'''
    client, _guard, trash = _client(tmp_path)
    relative = 'out/production/A/moved.wav'

    missing = client.get('/api/audio/download', params={'path': relative})
    source = _audio(tmp_path, relative)
    trash.move_file_to_daily_batch(source)
    moved = client.get('/api/audio/download', params={'path': relative})

    assert missing.status_code == 404
    assert missing.json()['message'] == '音訊檔案已不存在'
    assert moved.status_code == 409
    assert '回收站' in moved.json()['message']
    assert 'trash' not in moved.text.casefold()


@pytest.mark.parametrize(
    ('value', 'status_code'),
    [
        ('', 400),
        ('../outside.wav', 400),
        ('..\\outside.wav', 400),
        ('C:\\Windows\\secret.wav', 400),
        ('out/voice_design_candidates/A/candidate.wav', 403),
        ('data/ref_audio/reference.wav', 403),
        ('out/production/A/notes.txt', 403),
    ],
)
def test_download_rejects_invalid_outside_and_non_audio_paths(
    tmp_path: Path,
    value: str,
    status_code: int,
) -> None:
    '''參數錯誤、畫廊外路徑與非音訊檔都不得被下載。'''
    client, _guard, _trash = _client(tmp_path)
    _audio(tmp_path, 'out/voice_design_candidates/A/candidate.wav')
    _audio(tmp_path, 'data/ref_audio/reference.wav')
    _audio(tmp_path, 'out/production/A/notes.txt')

    response = client.get('/api/audio/download', params={'path': value})

    assert response.status_code == status_code
    assert str(tmp_path) not in response.text


def test_download_rejects_absolute_path_even_inside_project(tmp_path: Path) -> None:
    '''即使完整路徑指向 production，也只能用掃描器提供的專案相對路徑。'''
    client, _guard, _trash = _client(tmp_path)
    source = _audio(tmp_path, 'out/production/A/inside.wav')

    response = client.get('/api/audio/download', params={'path': str(source.resolve())})

    assert response.status_code == 400
    assert str(tmp_path) not in response.text


def test_download_rejects_url_encoded_traversal(tmp_path: Path) -> None:
    '''FastAPI 解碼後的 URL encoded ../ 仍必須由相同參數守門攔截。'''
    client, _guard, _trash = _client(tmp_path)

    response = client.get('/api/audio/download?path=%2e%2e%2foutside.wav')

    assert response.status_code == 400
    assert '有效的畫廊相對路徑' in response.json()['message']


def test_download_rejects_symlink_that_leaves_production(tmp_path: Path) -> None:
    '''符號連結解析後若離開 production 根目錄，必須拒絕讀取。'''
    client, _guard, _trash = _client(tmp_path)
    outside = _audio(tmp_path, 'out/private.wav')
    link = tmp_path / 'out' / 'production' / 'A' / 'linked.wav'
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(outside)
    except OSError as error:
        pytest.skip(f'目前環境不允許建立符號連結：{error}')

    response = client.get(
        '/api/audio/download',
        params={'path': 'out/production/A/linked.wav'},
    )

    assert response.status_code == 403
    assert response.content != outside.read_bytes()


def test_download_maps_permission_error_to_403(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''檔案在回應前無法開啟時，回傳清楚的權限錯誤。'''
    client, _guard, _trash = _client(tmp_path)
    source = _audio(tmp_path, 'out/production/A/denied.wav')
    original_open = Path.open

    def denied_open(path: Path, *args: object, **kwargs: object):
        '''只模擬目標音檔拒絕讀取，不影響 errors.csv 寫入。'''
        if path == source.resolve():
            raise PermissionError('denied for test')
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', denied_open)
    response = client.get(
        '/api/audio/download',
        params={'path': 'out/production/A/denied.wav'},
    )

    assert response.status_code == 403
    assert response.json()['message'] == '沒有權限讀取這個音訊檔案'
    assert '台詞畫廊下載失敗' in (tmp_path / 'logs' / 'errors.csv').read_text(
        encoding='utf-8-sig'
    )


def test_download_maps_unexpected_os_error_to_500(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''未預期檔案系統錯誤回 500，詳細原因只寫 errors.csv。'''
    client, _guard, _trash = _client(tmp_path)
    source = _audio(tmp_path, 'out/production/A/broken.wav')
    source_key = os.path.normcase(str(source.resolve()))
    original_stat = Path.stat

    def broken_stat(path: Path, *args: object, **kwargs: object):
        '''只讓目標音檔 stat 失敗，避免影響測試框架與錯誤紀錄。'''
        if os.path.normcase(str(path)) == source_key:
            raise OSError('unexpected stat failure')
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'stat', broken_stat)
    response = client.get(
        '/api/audio/download',
        params={'path': 'out/production/A/broken.wav'},
    )

    assert response.status_code == 500
    assert 'unexpected stat failure' not in response.text
    errors = (tmp_path / 'logs' / 'errors.csv').read_text(encoding='utf-8-sig')
    assert 'unexpected stat failure' in errors
