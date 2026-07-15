'''驗證音訊白名單、路徑穿越防護與 HTTP Range 串流。'''

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app, parse_byte_range
from webui.security import PathSecurity


def _client_with_audio(tmp_path: Path) -> tuple[TestClient, Path]:
    '''建立隔離的白名單根目錄與測試音檔。'''
    for name in ('out', 'data', 'logs'):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    audio_path = tmp_path / 'out' / 'sample.wav'
    audio_path.write_bytes(b'0123456789abcdef')
    return TestClient(create_app(path_guard=PathSecurity(tmp_path))), audio_path


def test_audio_full_response_and_range_variants(tmp_path: Path) -> None:
    '''完整回應與三種合法 Range 都應回傳精確位元組。'''
    client, _ = _client_with_audio(tmp_path)

    full = client.get('/api/audio', params={'path': 'out/sample.wav'})
    assert full.status_code == 200
    assert full.content == b'0123456789abcdef'
    assert full.headers['accept-ranges'] == 'bytes'
    assert full.headers['content-length'] == '16'

    middle = client.get(
        '/api/audio',
        params={'path': 'out/sample.wav'},
        headers={'Range': 'bytes=2-5'},
    )
    assert middle.status_code == 206
    assert middle.content == b'2345'
    assert middle.headers['content-range'] == 'bytes 2-5/16'

    open_end = client.get(
        '/api/audio',
        params={'path': 'out/sample.wav'},
        headers={'Range': 'bytes=10-'},
    )
    assert open_end.status_code == 206
    assert open_end.content == b'abcdef'

    suffix = client.get(
        '/api/audio',
        params={'path': 'out/sample.wav'},
        headers={'Range': 'bytes=-4'},
    )
    assert suffix.status_code == 206
    assert suffix.content == b'cdef'


def test_audio_rejects_invalid_range(tmp_path: Path) -> None:
    '''超出檔案範圍或多段 Range 應回 416。'''
    client, _ = _client_with_audio(tmp_path)

    for value in ('bytes=99-', 'bytes=0-1,4-5', 'items=0-2'):
        response = client.get(
            '/api/audio',
            params={'path': 'out/sample.wav'},
            headers={'Range': value},
        )
        assert response.status_code == 416
        assert response.headers['content-range'] == 'bytes */16'


def test_audio_rejects_traversal_outside_and_non_audio(tmp_path: Path) -> None:
    '''路徑穿越、白名單外檔案及非音訊副檔名一律回 400。'''
    client, _ = _client_with_audio(tmp_path)
    outside = tmp_path.parent / 'outside.wav'
    outside.write_bytes(b'outside')
    (tmp_path / 'data' / 'table.csv').write_text('a,b\n', encoding='utf-8')

    paths = (
        '../outside.wav',
        '..\\outside.wav',
        str(outside.resolve()),
        'data/table.csv',
        'out/missing.wav',
    )
    for path in paths:
        response = client.get('/api/audio', params={'path': path})
        assert response.status_code == 400


def test_parse_byte_range_clamps_end() -> None:
    '''Range 結尾超過檔案大小時應依 HTTP 慣例縮到檔尾。'''
    assert parse_byte_range('bytes=5-99', 16) == (5, 15)

