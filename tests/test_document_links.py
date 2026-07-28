'''Markdown 相對連結完整性測試。'''

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote


ROOT_DIR = Path(__file__).resolve().parents[1]
LINK_PATTERN = re.compile(r'(?<!!)\[[^\]]+\]\(([^)]+)\)')
EXTERNAL_PREFIXES = ('http://', 'https://', 'mailto:', 'app://')


def _markdown_files() -> list[Path]:
    '''取得 tracked 與本次新增的 Markdown，不走無權限暫存目錄。'''
    result = subprocess.run(
        [
            'git',
            'ls-files',
            '-z',
            '--cached',
            '--others',
            '--exclude-standard',
            '--',
            '*.md',
        ],
        cwd=ROOT_DIR,
        capture_output=True,
        check=True,
    )
    paths = []
    for raw in result.stdout.split(b'\0'):
        if not raw:
            continue
        path = ROOT_DIR / raw.decode('utf-8')
        if path.is_file():
            paths.append(path)
    return sorted(paths)


def _link_target(raw: str) -> str:
    '''移除 Markdown title、尖括號、query 與頁內 anchor。'''
    value = raw.strip()
    if value.startswith('<') and '>' in value:
        value = value[1:value.index('>')]
    elif ' ' in value:
        value = value.split(' ', 1)[0]
    value = unquote(value)
    return value.split('#', 1)[0].split('?', 1)[0]


def test_markdown_relative_links_exist() -> None:
    '''所有本機 Markdown 顯式連結都必須指向現存檔案或目錄。'''
    broken: list[str] = []
    for document in _markdown_files():
        content = document.read_text(encoding='utf-8')
        for match in LINK_PATTERN.finditer(content):
            raw = match.group(1).strip()
            if not raw or raw.startswith('#') or raw.startswith(EXTERNAL_PREFIXES):
                continue
            target = _link_target(raw)
            if not target:
                continue
            if re.match(r'^[A-Za-z]:[\\/]', target):
                broken.append(
                    f'{document.relative_to(ROOT_DIR).as_posix()}: '
                    f'不得使用機器絕對路徑 {raw}'
                )
                continue
            resolved = (
                ROOT_DIR / target.lstrip('/')
                if target.startswith('/')
                else document.parent / target
            )
            if not resolved.exists():
                broken.append(
                    f'{document.relative_to(ROOT_DIR).as_posix()}: {raw}'
                )

    assert broken == [], 'Markdown 斷鏈：\n' + '\n'.join(broken)
