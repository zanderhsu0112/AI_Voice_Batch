'''驗證 Web UI 靜態資產只能從專案內建目錄載入。'''

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from webui_source import (
    read_webui_css,
    read_webui_html,
    read_webui_js,
    read_webui_source,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app


CSS_ASSETS = (
    'core.css',
    'workspaces.css',
    'jobs-and-tables.css',
    'settings.css',
    'audio.css',
    'project-tree.css',
)
# Queue-Q4：新增待辦標記 chip 樣式後重新凍結。
ORIGINAL_CSS_SHA256 = '0dd7ecb9258c17abfb20b4fd6fb2e56db1350cfdb9c68b173f023b98203bce00'
JS_ASSETS = (
    'core.js',
    'audio-selection.js',
    'workspace-context.js',
    'jobs.js',
    'settings-tools.js',
    'csv-editor.js',
    'overview.js',
    'voice-design.js',
    'script-workspace.js',
    'gallery-downloads.js',
    'voice-workspace.js',
    'wizard.js',
)
# v1.5 L2＋Regen-P4＋AudioSelect-F01＋TakeResolve-F01＋TmpPrune-S5＋Queue-Q4：
# 保留自動時長、角色阻擋、pointer 多選、台詞回溯、測試工作區輪替與待辦佇列。
JS_BUNDLE_SHA256 = '9f309528e1356dacc84092adfd200385e3a70379d979d3e569d37a51ad04b006'


def test_static_mount_is_local_and_rejects_parent_traversal() -> None:
    '''靜態掛載必須存在，且不得讀取 webui/static 以外的檔案。'''
    client = TestClient(create_app())
    static_routes = [
        route
        for route in client.app.routes
        if getattr(route, 'name', None) == 'static'
    ]

    assert len(static_routes) == 1
    assert static_routes[0].path == '/static'
    assert client.get('/static/not-found.css').status_code == 404
    assert client.get('/static/%2e%2e/index.html').status_code == 404


def test_css_assets_preserve_original_bytes_order_and_local_delivery() -> None:
    '''CSS 僅按頂層區段搬移，串接後必須與原內嵌內容完全一致。'''
    html = read_webui_html()
    paths = tuple(
        re.findall(r'<link rel="stylesheet" href="/static/css/([^"]+\.css)">', html)
    )
    css = read_webui_css()

    assert paths == CSS_ASSETS
    assert '<style>' not in html
    assert hashlib.sha256(css.encode('utf-8')).hexdigest() == ORIGINAL_CSS_SHA256

    client = TestClient(create_app())
    for name in CSS_ASSETS:
        response = client.get(f'/static/css/{name}')
        assert response.status_code == 200
        assert response.headers['content-type'].startswith('text/css')


def test_js_assets_preserve_load_order_current_bundle_and_local_delivery() -> None:
    '''JavaScript 維持核准載入順序、目前 bundle 內容與同源本機交付。'''
    html = read_webui_html()
    paths = tuple(
        re.findall(r'<script src="/static/js/([^"]+\.js)"></script>', html)
    )
    javascript = read_webui_js()

    assert paths == JS_ASSETS
    assert re.search(r'<script(?![^>]*\bsrc=)', html) is None
    assert hashlib.sha256(javascript.encode('utf-8')).hexdigest() == JS_BUNDLE_SHA256
    assert 'type="module"' not in html

    client = TestClient(create_app())
    for name in JS_ASSETS:
        response = client.get(f'/static/js/{name}')
        assert response.status_code == 200
        assert response.headers['content-type'].startswith(
            ('text/javascript', 'application/javascript')
        )


def test_webui_preserves_dom_ids_named_functions_and_fetch_calls() -> None:
    '''DOM 與 JavaScript 可觀察符號數須維持目前核准契約。'''
    source = read_webui_source()
    javascript = read_webui_js()
    literal_ids = re.findall(r'\bid="([^"]+)"', source)
    duplicate_ids = {
        value for value in literal_ids if literal_ids.count(value) > 1
    }
    named_functions = re.findall(
        r'\bfunction\s+[A-Za-z_$][A-Za-z0-9_$]*\s*\(',
        javascript,
    )

    assert len(literal_ids) == 305
    assert len(set(literal_ids)) == 301
    assert duplicate_ids == {
        'wizard-progress-label',
        '${escapeAttr(project.project_id)}',
    }
    assert len(named_functions) == 351
    assert javascript.count('fetch(') == 77
