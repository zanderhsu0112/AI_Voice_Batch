'''驗證 Web UI 靜態資產只能從專案內建目錄載入。'''

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app


def test_static_mount_is_local_and_rejects_parent_traversal() -> None:
    '''靜態掛載必須存在，且不得讀取 webui/static 以外的檔案。'''
    client = TestClient(create_app())
    static_routes = [route for route in client.app.routes if route.name == 'static']

    assert len(static_routes) == 1
    assert static_routes[0].path == '/static'
    assert client.get('/static/not-found.css').status_code == 404
    assert client.get('/static/%2e%2e/index.html').status_code == 404
