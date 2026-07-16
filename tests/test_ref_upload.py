'''階段② reference 上傳雙模式測試（v1.2 P2）。

以執行緒內的迷你 HTTP 伺服器模擬「遠端」ComfyUI（非預設埠），
驗證 http 模式上傳 round-trip、同名同大小不重傳、同名不同大小報錯，
以及 copy 模式與現況逐位元一致的回歸。
'''

from __future__ import annotations

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import app_config  # noqa: E402
import batch_generate_from_profile as production  # noqa: E402
from app_config import load_app_config  # noqa: E402
from comfy_client import ComfyUIError, get_input_file_size, upload_input_file  # noqa: E402


class _FakeComfyHandler(BaseHTTPRequestHandler):
    '''模擬 ComfyUI 的 /view(input) 與 /upload/image 兩個端點。'''

    input_dir: Path
    upload_count = 0

    def log_message(self, *args) -> None:  # noqa: D102 - 靜音測試輸出
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != '/view':
            self.send_error(404)
            return
        query = parse_qs(parsed.query)
        filename = (query.get('filename') or [''])[0]
        target = type(self).input_dir / filename
        if not filename or not target.exists():
            self.send_error(404)
            return
        data = target.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != '/upload/image':
            self.send_error(404)
            return
        length = int(self.headers.get('Content-Length', '0'))
        body = self.rfile.read(length)
        content_type = self.headers.get('Content-Type', '')
        boundary = content_type.split('boundary=', 1)[-1].encode('utf-8')
        # 取第一個 part：標頭與內容以空行分隔，結尾是 \r\n--boundary
        part = body.split(b'--' + boundary, 2)[1]
        headers_blob, payload = part.split(b'\r\n\r\n', 1)
        payload = payload.rsplit(b'\r\n', 1)[0]
        match = re.search(rb'filename="([^"]*)"', headers_blob)
        filename = match.group(1).decode('utf-8') if match else ''
        type(self).input_dir.mkdir(parents=True, exist_ok=True)
        (type(self).input_dir / filename).write_bytes(payload)
        type(self).upload_count += 1
        response = json.dumps({'name': filename, 'subfolder': '', 'type': 'input'}).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(response)))
        self.end_headers()
        self.wfile.write(response)


@pytest.fixture()
def fake_comfy(tmp_path: Path):
    '''啟動假 ComfyUI（隨機非預設埠），回傳 (server 位址, input 目錄, handler 類別)。'''
    input_dir = tmp_path / 'remote_input'
    handler = type('Handler', (_FakeComfyHandler,), {'input_dir': input_dir, 'upload_count': 0})
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'127.0.0.1:{server.server_address[1]}', input_dir, handler
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _use_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **env: str) -> None:
    '''把全域設定單例換成隔離載入結果，避免吃到本機 config 或環境變數。'''
    monkeypatch.setattr(
        app_config, '_app_config',
        load_app_config(tmp_path / 'no_config.json', environ=env),
    )


def _profile(tmp_path: Path, data: bytes = b'RIFF-fake-wav-bytes') -> dict[str, str]:
    '''建立指向暫存 wav 的 profile 列。'''
    source = tmp_path / 'ref_source.wav'
    source.write_bytes(data)
    return {'character_id': 'AKI', 'profile_id': 'AKI_PROFILE_001', 'ref_audio_path': str(source)}


def test_http_upload_round_trip_and_skip(fake_comfy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''http 模式：上傳後從 /view 讀回位元一致；同名同大小重跑不重傳。'''
    server, input_dir, handler = fake_comfy
    _use_defaults(monkeypatch, tmp_path)
    profile = _profile(tmp_path)
    source_bytes = Path(profile['ref_audio_path']).read_bytes()

    name_first = production.upload_ref_audio_via_http(profile, server)

    assert (input_dir / name_first).read_bytes() == source_bytes
    assert handler.upload_count == 1
    # /view 讀回比對（round-trip）。
    assert get_input_file_size(server, name_first) == len(source_bytes)

    name_second = production.upload_ref_audio_via_http(profile, server)

    assert name_second == name_first
    assert handler.upload_count == 1, '同名同大小必須沿用、不得重傳'


def test_http_upload_conflict_size_mismatch_raises(fake_comfy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''http 模式：input 已有同名但大小不同的檔案時報錯、不覆蓋。'''
    server, input_dir, _handler = fake_comfy
    _use_defaults(monkeypatch, tmp_path)
    profile = _profile(tmp_path)
    source = Path(profile['ref_audio_path'])
    expected_name = production.build_ref_input_name(source, profile)
    input_dir.mkdir(parents=True, exist_ok=True)
    (input_dir / expected_name).write_bytes(b'different-length-content!')

    with pytest.raises(FileExistsError):
        production.upload_ref_audio_via_http(profile, server)

    assert (input_dir / expected_name).read_bytes() == b'different-length-content!', '既有檔案不得被覆蓋'


def test_upload_rejects_server_side_rename(fake_comfy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''ComfyUI 若因重名把檔案改名，必須報錯而不是默默用錯 reference。'''
    server, _input_dir, handler = fake_comfy
    _use_defaults(monkeypatch, tmp_path)

    def renamed_post(self) -> None:  # noqa: ANN001
        response = json.dumps({'name': 'renamed (1).wav', 'subfolder': '', 'type': 'input'}).encode('utf-8')
        length = int(self.headers.get('Content-Length', '0'))
        self.rfile.read(length)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    handler.do_POST = renamed_post

    with pytest.raises(ComfyUIError):
        upload_input_file(server, 'expected.wav', b'data')


def test_copy_mode_regression_bit_identical(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''copy 模式：行為與 v1.1 完全相同——複製逐位元一致、重跑沿用、大小不同報錯。'''
    input_dir = tmp_path / 'local_input'
    _use_defaults(
        monkeypatch, tmp_path,
        AVB_COMFY_REF_UPLOAD_MODE='copy',
        AVB_COMFY_INPUT_DIR=str(input_dir),
    )
    profile = _profile(tmp_path)
    source = Path(profile['ref_audio_path'])

    name = production.prepare_ref_audio(profile, '127.0.0.1:65500')

    target = input_dir / name
    assert target.read_bytes() == source.read_bytes()
    first_mtime = target.stat().st_mtime_ns

    assert production.prepare_ref_audio(profile, '127.0.0.1:65500') == name
    assert target.stat().st_mtime_ns == first_mtime, '重跑必須沿用既有檔、不得重寫'

    target.write_bytes(b'tampered')
    with pytest.raises(FileExistsError):
        production.prepare_ref_audio(profile, '127.0.0.1:65500')


def test_prepare_ref_audio_uses_http_mode_by_default(fake_comfy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''預設（http）模式下 prepare_ref_audio 走上傳端點，不寫本機 input 目錄。'''
    server, input_dir, handler = fake_comfy
    local_input = tmp_path / 'local_input_should_stay_empty'
    _use_defaults(monkeypatch, tmp_path, AVB_COMFY_INPUT_DIR=str(local_input))
    profile = _profile(tmp_path)

    name = production.prepare_ref_audio(profile, server)

    assert (input_dir / name).exists()
    assert handler.upload_count == 1
    assert not local_input.exists(), 'http 模式不得動本機 input 目錄'
