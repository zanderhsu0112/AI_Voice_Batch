'''提供前端契約測試共用的 HTML、CSS 與 JavaScript 來源讀取器。'''

from __future__ import annotations

import re
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
WEBUI_DIR = ROOT_DIR / 'webui'
STATIC_DIR = WEBUI_DIR / 'static'
INDEX_HTML = WEBUI_DIR / 'index.html'

_STYLE_LINK_RE = re.compile(
    r'<link\b[^>]*\bhref=["\']/static/(css/[^"\']+\.css)["\'][^>]*>',
    re.IGNORECASE,
)
_SCRIPT_SRC_RE = re.compile(
    r'<script\b[^>]*\bsrc=["\']/static/(js/[^"\']+\.js)["\'][^>]*></script>',
    re.IGNORECASE,
)
_INLINE_STYLE_RE = re.compile(r'<style>(.*?)</style>', re.DOTALL)
_INLINE_SCRIPT_RE = re.compile(r'<script>(.*?)</script>', re.DOTALL)


def read_webui_html() -> str:
    '''讀取入口 HTML，不展開外部資產。'''
    return INDEX_HTML.read_text(encoding='utf-8')


def _read_external_assets(html: str, pattern: re.Pattern[str]) -> list[str]:
    '''依 HTML 宣告順序讀取專案內的靜態資產。'''
    return [
        (STATIC_DIR / relative_path).read_text(encoding='utf-8')
        for relative_path in pattern.findall(html)
    ]


def read_webui_css() -> str:
    '''讀取目前生效的 CSS；同時相容拆分前的內嵌樣式。'''
    html = read_webui_html()
    external = _read_external_assets(html, _STYLE_LINK_RE)
    if external:
        return ''.join(external)
    match = _INLINE_STYLE_RE.search(html)
    return match.group(1) if match else ''


def read_webui_js() -> str:
    '''讀取目前生效的 JavaScript；同時相容拆分前的內嵌腳本。'''
    html = read_webui_html()
    external = _read_external_assets(html, _SCRIPT_SRC_RE)
    if external:
        return ''.join(external)
    match = _INLINE_SCRIPT_RE.search(html)
    return match.group(1) if match else ''


def read_webui_source() -> str:
    '''合併入口與外部資產，供既有字串契約測試無痛沿用。'''
    html = read_webui_html()
    external = [
        *_read_external_assets(html, _STYLE_LINK_RE),
        *_read_external_assets(html, _SCRIPT_SRC_RE),
    ]
    return '\n'.join((html, *external))
