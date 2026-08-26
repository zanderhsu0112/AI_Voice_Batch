'''機器設定 API（/api/app-config）測試（v1.2 P4）。'''

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import app_config  # noqa: E402
from app_config import load_app_config  # noqa: E402
from webui.app import create_app  # noqa: E402
from webui.csv_store import CsvStore  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    '''隔離的 API client：config 檔指向暫存路徑，且測後還原全域單例。'''
    config_path = tmp_path / 'config' / 'app_config.json'
    monkeypatch.setattr(app_config, '_app_config', load_app_config(config_path, environ={}))
    store = CsvStore(tmp_path)
    return TestClient(create_app(store, machine_config_path=config_path))


def test_get_reports_defaults_and_missing_file(client: TestClient) -> None:
    '''尚未建檔時：全部內建預設、config_exists=false、file 為空。'''
    payload = client.get('/api/app-config').json()

    assert payload['config_exists'] is False
    assert payload['file'] == {}
    entries = {entry['key']: entry for entry in payload['entries']}
    assert entries['comfy.server'] == {'key': 'comfy.server', 'value': 'auto', 'source': 'default'}
    assert entries['comfy.ref_upload_mode']['value'] == 'http'


def test_put_writes_file_and_reloads(client: TestClient, tmp_path: Path) -> None:
    '''PUT 合法設定：寫入檔案、來源層變為 config、GET 反映新值。'''
    body = {
        'comfy': {'server': '192.168.1.9:8188', 'probe_hosts': ['192.168.1.9:8188'],
                  'ref_upload_mode': 'copy', 'input_dir': str(tmp_path / 'input')},
        'generation': {'max_new_tokens': None},
    }

    response = client.put('/api/app-config', json=body)

    assert response.status_code == 200
    payload = response.json()
    assert payload['config_exists'] is True
    entries = {entry['key']: entry for entry in payload['entries']}
    assert entries['comfy.server'] == {'key': 'comfy.server', 'value': '192.168.1.9:8188', 'source': 'config'}
    assert entries['comfy.ref_upload_mode']['value'] == 'copy'
    # null 值 fallback 回內建預設。
    assert entries['generation.max_new_tokens'] == {'key': 'generation.max_new_tokens', 'value': 'auto', 'source': 'default'}
    # 檔案確實落盤且為合法 JSON。
    saved = json.loads((tmp_path / 'config' / 'app_config.json').read_text(encoding='utf-8'))
    assert saved['comfy']['server'] == '192.168.1.9:8188'


def test_put_invalid_value_returns_422_and_keeps_file(client: TestClient, tmp_path: Path) -> None:
    '''PUT 不合法值：回 422 中文訊息、檔案不落盤。'''
    response = client.put('/api/app-config', json={'comfy': {'ref_upload_mode': 'ftp'}})

    assert response.status_code == 422
    assert 'http' in response.json()['message']
    assert not (tmp_path / 'config' / 'app_config.json').exists()


def test_test_endpoint_reports_failure_when_unreachable(client: TestClient) -> None:
    '''測試端點：ComfyUI 不可達時回 ok=false 與失敗項目。'''
    client.put('/api/app-config', json={'comfy': {'server': '127.0.0.1:65499', 'probe_hosts': ['127.0.0.1:65499']}})

    payload = client.post('/api/app-config/test', json={}).json()

    assert payload['ok'] is False
    assert any(item['status'] == 'fail' for item in payload['items'])


def test_test_endpoint_round_trip_with_fake_comfy(client: TestClient, tmp_path: Path) -> None:
    '''測試端點：以假 ComfyUI（非預設埠）驗證連線＋http round-trip 全綠。'''
    import threading
    from http.server import ThreadingHTTPServer

    from test_ref_upload import _FakeComfyHandler

    handler = type('Handler', (_FakeComfyHandler,), {'input_dir': tmp_path / 'remote_input', 'upload_count': 0})

    class _StatsHandler(handler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith('/system_stats'):
                body = json.dumps({'system': {}}).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    server = ThreadingHTTPServer(('127.0.0.1', 0), _StatsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        address = f'127.0.0.1:{server.server_address[1]}'
        client.put('/api/app-config', json={'comfy': {'server': address, 'probe_hosts': [address]}})

        payload = client.post('/api/app-config/test', json={}).json()

        assert payload['ok'] is True, payload
        messages = ' / '.join(item['message'] for item in payload['items'])
        assert address in messages
        assert 'round-trip' in messages
    finally:
        server.shutdown()
        thread.join(timeout=5)
