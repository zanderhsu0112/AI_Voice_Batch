'''產生系統清理 Phase 1 所需的唯讀檔案與引用盤點報告。'''

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import os
import re
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_REPORT_DIR = ROOT_DIR / 'reports' / 'cleanup_inventory'

AUDIO_SUFFIXES = {'.wav', '.flac', '.mp3', '.m4a', '.ogg', '.aac'}
TEXT_SUFFIXES = {
    '.bat',
    '.css',
    '.csv',
    '.html',
    '.ini',
    '.js',
    '.json',
    '.jsonc',
    '.md',
    '.mjs',
    '.ps1',
    '.py',
    '.toml',
    '.ts',
    '.tsx',
    '.txt',
    '.yaml',
    '.yml',
}
GENERATED_DIR_NAMES = {
    '__pycache__',
    '.pytest_cache',
    '.mypy_cache',
    '.ruff_cache',
    '.coverage',
    'htmlcov',
}
MACHINE_DIR_NAMES = {'.idea', '.vscode', '.venv', 'node_modules'}


def normalized_path(path: Path) -> str:
    '''把路徑轉為相對根目錄的正斜線格式。'''
    return path.relative_to(ROOT_DIR).as_posix()


def run_git_paths(arguments: list[str]) -> tuple[set[str], str]:
    '''執行回傳 NUL 分隔路徑的 Git 查詢，保留無權目錄警告。'''
    result = subprocess.run(
        ['git', *arguments],
        cwd=ROOT_DIR,
        capture_output=True,
        check=False,
    )
    paths = {
        item.decode('utf-8', errors='surrogateescape').replace('\\', '/')
        for item in result.stdout.split(b'\0')
        if item
    }
    warning = result.stderr.decode('utf-8', errors='replace').strip()
    return paths, warning


def git_status_map() -> tuple[dict[str, str], str]:
    '''讀取逐檔 porcelain 狀態；rename 以新路徑為主。'''
    result = subprocess.run(
        ['git', 'status', '--porcelain=v1', '-z', '--untracked-files=all'],
        cwd=ROOT_DIR,
        capture_output=True,
        check=False,
    )
    records = result.stdout.split(b'\0')
    status: dict[str, str] = {}
    index = 0
    while index < len(records):
        raw = records[index]
        index += 1
        if not raw:
            continue
        text = raw.decode('utf-8', errors='surrogateescape')
        code = text[:2]
        path = text[3:].replace('\\', '/')
        if 'R' in code or 'C' in code:
            if index < len(records) and records[index]:
                path = records[index].decode(
                    'utf-8', errors='surrogateescape'
                ).replace('\\', '/')
                index += 1
        status[path] = code
    warning = result.stderr.decode('utf-8', errors='replace').strip()
    return status, warning


def sha256_file(path: Path) -> str:
    '''分段計算檔案 SHA-256，不一次載入大型音訊。'''
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def looks_text(path: Path) -> bool:
    '''以副檔名與內容取樣判斷是否為文字檔。'''
    if path.suffix.casefold() in TEXT_SUFFIXES:
        return True
    if path.suffix.casefold() in AUDIO_SUFFIXES:
        return False
    try:
        sample = path.read_bytes()[:8192]
    except OSError:
        return False
    if b'\0' in sample:
        return False
    try:
        sample.decode('utf-8')
    except UnicodeDecodeError:
        return False
    return True


def file_kind(path: Path) -> str:
    '''依副檔名回傳便於篩選的檔案類型。'''
    suffix = path.suffix.casefold()
    kinds = {
        '.py': 'python',
        '.md': 'markdown',
        '.csv': 'csv',
        '.json': 'json',
        '.jsonc': 'json',
        '.html': 'html',
        '.css': 'css',
        '.js': 'javascript',
        '.mjs': 'javascript',
        '.ts': 'typescript',
        '.tsx': 'typescript',
        '.bat': 'batch',
        '.ps1': 'powershell',
        '.yaml': 'yaml',
        '.yml': 'yaml',
        '.wav': 'audio_wav',
        '.flac': 'audio_flac',
        '.mp3': 'audio_mp3',
        '.pyc': 'python_cache',
    }
    return kinds.get(suffix, suffix.lstrip('.') or 'no_extension')


def is_work_data(relative: str) -> bool:
    '''判定是否為不可由清理任務擅自處理的工作或歷史資料。'''
    return relative.startswith(('data/', 'logs/', 'out/'))


def classification(relative: str, path: Path) -> tuple[str, str]:
    '''依任務書 A～F 分類，證據不足一律落在 F。'''
    parts = set(path.parts)
    suffix = path.suffix.casefold()
    basename = path.name

    if suffix in AUDIO_SUFFIXES:
        return 'A.現行核心', '音訊受回收站紅線保護，不因所在目錄判定為可清理'

    if (
        parts & GENERATED_DIR_NAMES
        or suffix == '.pyc'
        or relative.startswith('.tmp/')
        or relative in {'logs/.hash_cache.json', 'webui_test.log'}
        or (
            relative.startswith('out/')
            and basename == 'index.html'
        )
    ):
        return 'B.可重新產生', '快取、測試暫存或可由 review 重建的靜態頁'

    if (
        relative in {'config/app_config.json', 'webui_config.json'}
        or parts & MACHINE_DIR_NAMES
        or relative.startswith(('.codex/', '.agents/'))
    ):
        return 'D.機器專屬', '本機設定、IDE、虛擬環境或套件快取'

    if (
        relative.startswith('docs/archive/')
        or relative in {'logs/manifest.csv'}
        or relative.startswith('out/voices/')
    ):
        return 'C.歷史與稽核', '已退役版本或歸檔文件，仍須保留稽核性'

    if relative.startswith('logs/'):
        return 'C.歷史與稽核', 'append-only 現行或歷史生成紀錄'

    if relative.startswith('omega-control-room/'):
        return 'F.不可判定', '獨立子專案；需人工裁決 repository 邊界'

    if relative.startswith('scripts/'):
        return 'F.不可判定', '使用者未追蹤腳本；用途與外部入口不足'

    current_prefixes = (
        'src/',
        'webui/',
        'tests/',
        'workflows/',
        'config/',
        'data/',
        'out/',
        'docs/',
        'tools/',
    )
    current_root_files = {
        '.gitignore',
        'AGENTS.md',
        'AUDITION_UX_TASKS.md',
        'CHARACTER_LIFECYCLE_TASKS.md',
        'PLATFORM_TASKS.md',
        'PROJECT_OVERVIEW.md',
        'README.md',
        'SETUP.md',
        'STORAGE_TASKS.md',
        'UX_AUDIT_TASKS.md',
        'WEBUI_PROGRESS.md',
        'environment.yml',
        'requirements.txt',
        'run_pipeline.bat',
        'run_webui.bat',
    }
    if relative.startswith(current_prefixes) or relative in current_root_files:
        return 'A.現行核心', '現行程式、資料、測試、設定或權威文件'

    return 'F.不可判定', '靜態證據不足，需人工確認用途與外部入口'


def regenerable(relative: str, category: str, path: Path) -> tuple[bool, str]:
    '''判斷可再生性；任何音訊即使在暫存區也不標為可直接處理。'''
    if path.suffix.casefold() in AUDIO_SUFFIXES:
        return False, '音訊受回收站紅線保護'
    if category == 'B.可重新產生':
        if relative.endswith('/index.html') and relative.startswith('out/'):
            return True, '可由 run_pipeline review 重建'
        return True, '可由測試、Python 或掃描流程重建'
    return False, ''


def external_reference_hint(relative: str) -> str:
    '''標示靜態分析無法取代的外部或人工入口。'''
    if relative in {'run_webui.bat', 'run_pipeline.bat'}:
        return 'manual_entry'
    if relative in {'SETUP.md', 'AGENTS.md'}:
        return 'operator_document'
    if relative.startswith('omega-control-room/'):
        return 'separate_subproject'
    if relative.startswith(('data/', 'out/', 'logs/')):
        return 'work_or_audit_data'
    return 'not_determined'


def walk_files(report_dir: Path) -> tuple[list[Path], list[str]]:
    '''遍歷 repository；排除 Git 內部與本次報表自我引用。'''
    files: list[Path] = []
    warnings: list[str] = []
    report_relative = report_dir.relative_to(ROOT_DIR).as_posix()

    def on_error(error: OSError) -> None:
        warnings.append(f'{error.filename}: {error}')

    for root, directories, filenames in os.walk(
        ROOT_DIR,
        topdown=True,
        onerror=on_error,
        followlinks=False,
    ):
        root_path = Path(root)
        kept: list[str] = []
        for directory in directories:
            candidate = root_path / directory
            relative = normalized_path(candidate)
            if directory == '.git' or relative == report_relative:
                continue
            kept.append(directory)
        directories[:] = kept
        for filename in filenames:
            path = root_path / filename
            if path.is_symlink():
                files.append(path)
                continue
            try:
                if path.is_file():
                    files.append(path)
            except OSError as error:
                warnings.append(f'{path}: {error}')
    files.sort(key=lambda item: normalized_path(item).casefold())
    return files, warnings


def read_search_corpus(paths: Iterable[Path]) -> dict[str, str]:
    '''讀取引用分析需要的文字檔，排除大型工作紀錄與音訊。'''
    corpus: dict[str, str] = {}
    for path in paths:
        relative = normalized_path(path)
        if relative.startswith(('logs/', 'out/', 'data/backups/')):
            continue
        if not looks_text(path) or path.stat().st_size > 2 * 1024 * 1024:
            continue
        try:
            corpus[relative] = path.read_text(
                encoding='utf-8-sig', errors='replace'
            )
        except OSError:
            continue
    return corpus


def test_evidence(relative: str, test_corpus: dict[str, str]) -> list[str]:
    '''以模組路徑與檔名尋找直接測試引用證據。'''
    path = Path(relative)
    stem = path.stem
    module = relative.removeprefix('src/').removesuffix('.py').replace('/', '.')
    needles = {
        stem,
        module,
        relative,
    }
    if relative == 'webui/index.html':
        needles.update({'INDEX_HTML', 'webui_static', 'project_tree_ui'})
    matched = []
    for test_path, text in test_corpus.items():
        if any(needle and needle in text for needle in needles):
            matched.append(test_path)
    return matched


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    '''以 Excel 相容 utf-8-sig 寫入報表 CSV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def build_file_inventory(
    files: list[Path],
    tracked: set[str],
    ignored: set[str],
    untracked: set[str],
    status: dict[str, str],
    corpus: dict[str, str],
) -> list[dict[str, Any]]:
    '''建立逐檔 metadata、分類、hash 與引用證據。'''
    test_corpus = {
        relative: text
        for relative, text in corpus.items()
        if relative.startswith('tests/')
    }
    all_text = '\n'.join(corpus.values())
    basename_counts: dict[str, int] = defaultdict(int)
    for path in files:
        basename_counts[path.name] += 1

    rows: list[dict[str, Any]] = []
    for path in files:
        relative = normalized_path(path)
        try:
            stat = path.stat()
            digest = sha256_file(path)
            mtime = datetime.fromtimestamp(
                stat.st_mtime, timezone.utc
            ).isoformat()
            size = stat.st_size
            readable = True
            error = ''
        except OSError as caught:
            digest = ''
            mtime = ''
            size = 0
            readable = False
            error = str(caught)
        category, reason = classification(relative, path)
        can_rebuild, rebuild_reason = regenerable(relative, category, path)
        tests = test_evidence(relative, test_corpus)
        path_refs = all_text.count(relative)
        name_refs = (
            all_text.count(path.name)
            if basename_counts[path.name] == 1
            else 0
        )
        rows.append(
            {
                'relative_path': relative,
                'file_type': file_kind(path),
                'size_bytes': size,
                'modified_utc': mtime,
                'git_status': status.get(relative, ''),
                'tracked': relative in tracked,
                'ignored': relative in ignored,
                'untracked': relative in untracked,
                'sha256': digest,
                'is_text': looks_text(path) if readable else False,
                'readable': readable,
                'classification': category,
                'classification_reason': reason,
                'regenerable': can_rebuild,
                'regenerable_reason': rebuild_reason,
                'machine_specific': category == 'D.機器專屬',
                'historical': category == 'C.歷史與稽核',
                'work_data': is_work_data(relative),
                'suspected_unused': False,
                'static_reference_count': path_refs + name_refs,
                'external_reference_hint': external_reference_hint(relative),
                'test_evidence_count': len(tests),
                'test_evidence': ';'.join(tests),
                'scan_error': error,
            }
        )
    return rows


def python_module_name(relative: str) -> str:
    '''把 src 下 Python 路徑轉成模組名稱。'''
    return relative.removeprefix('src/').removesuffix('.py').replace('/', '.')


def python_import_report(corpus: dict[str, str]) -> str:
    '''從 AST 建立 Python import graph 與入口圖。'''
    modules: dict[str, dict[str, set[str]]] = {}
    parse_errors: list[str] = []
    internal_names = {
        python_module_name(relative)
        for relative in corpus
        if relative.startswith('src/') and relative.endswith('.py')
    }
    internal_roots = {name.split('.')[0] for name in internal_names}

    for relative, text in sorted(corpus.items()):
        if not relative.startswith('src/') or not relative.endswith('.py'):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as error:
            parse_errors.append(f'{relative}: {error}')
            continue
        internal: set[str] = set()
        external: set[str] = set()
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                target = (
                    internal
                    if name.split('.')[0] in internal_roots
                    else external
                )
                target.add(name)
        modules[python_module_name(relative)] = {
            'internal': internal,
            'external': external,
        }

    lines = [
        '# Python import 與入口關係',
        '',
        '> 由 `tools/cleanup_inventory.py` 靜態 AST 產生；動態 import 仍需人工覆核。',
        '',
        '| 模組 | 內部 imports | 外部／標準庫 imports |',
        '|---|---|---|',
    ]
    for module, groups in sorted(modules.items()):
        lines.append(
            f"| `{module}` | "
            f"{', '.join(f'`{item}`' for item in sorted(groups['internal'])) or '—'} | "
            f"{', '.join(f'`{item}`' for item in sorted(groups['external'])) or '—'} |"
        )
    lines.extend(
        [
            '',
            '## 執行入口',
            '',
            '```text',
            'run_webui.bat → src/webui_app.py → uvicorn → webui.app:create_app',
            'run_pipeline.bat → src/run_pipeline.py → 六個 CLI 子指令',
            'voice-design → src/batch_voice_design.py → engines → comfy_client',
            'production → src/batch_generate_from_profile.py → engines → comfy_client',
            'Web clone preview job → src/clone_preview.py → engines → comfy_client',
            '```',
            '',
            '## 靜態解析警告',
            '',
        ]
    )
    if parse_errors:
        lines.extend(f'- {error}' for error in parse_errors)
    else:
        lines.append('- 無 Python AST parse error。')
    return '\n'.join(lines) + '\n'


def frontend_api_literals(frontend: str) -> list[str]:
    '''擷取前端字串中的 API 路徑字面值。'''
    values = re.findall(r'["\'`](/api/[^"\'`\s]*)', frontend)
    return sorted(set(value.split('?', 1)[0] for value in values))


def api_route_report(corpus: dict[str, str]) -> str:
    '''建立 FastAPI route、前端呼叫與測試證據對照。'''
    app_text = corpus.get('src/webui/app.py', '')
    frontend = corpus.get('webui/index.html', '')
    tests = {
        relative: text
        for relative, text in corpus.items()
        if relative.startswith('tests/')
    }
    literals = frontend_api_literals(frontend)
    route_pattern = re.compile(
        r'@app\.(?P<method>get|post|put|patch|delete|websocket)'
        r'\((?P<quote>[\'"])(?P<path>.+?)(?P=quote)\)'
    )
    lines = [
        '# FastAPI route 與前端呼叫圖',
        '',
        '| Method | Route | 定義行 | 前端靜態證據 | 測試檔數 |',
        '|---|---|---:|---:|---:|',
    ]
    for match in route_pattern.finditer(app_text):
        method = match.group('method').upper()
        path = match.group('path')
        line = app_text.count('\n', 0, match.start()) + 1
        prefix = path.split('{', 1)[0]
        frontend_count = sum(
            int(value.startswith(prefix))
            for value in literals
        )
        test_count = sum(
            int(path in text or prefix in text)
            for text in tests.values()
        )
        lines.append(
            f'| `{method}` | `{path}` | {line} | {frontend_count} | {test_count} |'
        )
    lines.extend(
        [
            '',
            '## 前端 API 字面值',
            '',
        ]
    )
    lines.extend(f'- `{value}`' for value in literals)
    lines.extend(
        [
            '',
            '> 動態 template literal 及 event delegation 只能視為靜態證據；'
            'route path 是否可移除仍須 endpoint 測試與人工 E2E。',
        ]
    )
    return '\n'.join(lines) + '\n'


def line_number(text: str, offset: int) -> int:
    '''把字元 offset 轉成一基底行號。'''
    return text.count('\n', 0, offset) + 1


def js_reference_report(corpus: dict[str, str]) -> str:
    '''建立前端函式定義、靜態呼叫與事件字串引用表。'''
    html = corpus.get('webui/index.html', '')
    script_match = re.search(r'<script>(?P<body>.*?)</script>', html, re.S)
    script = script_match.group('body') if script_match else ''
    definitions: dict[str, int] = {}
    patterns = [
        re.compile(
            r'(?m)^(?:async\s+)?function\s+'
            r'(?P<name>[A-Za-z_$][\w$]*)\s*\('
        ),
        re.compile(
            r'(?m)^(?:const|let)\s+(?P<name>[A-Za-z_$][\w$]*)\s*='
            r'\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>'
        ),
    ]
    for pattern in patterns:
        for match in pattern.finditer(script):
            definitions.setdefault(
                match.group('name'),
                line_number(html, (script_match.start('body') if script_match else 0) + match.start()),
            )

    lines = [
        '# JavaScript 函式定義／呼叫表',
        '',
        '> 靜態 regex 同時涵蓋具名 function 與 arrow function；'
        'DOM delegation、template string 與瀏覽器 callback 需人工覆核。',
        '',
        '| 函式 | 定義行 | 呼叫字面次數 | HTML／事件字串次數 | 初步狀態 |',
        '|---|---:|---:|---:|---|',
    ]
    for name, defined_line in sorted(
        definitions.items(), key=lambda item: item[1]
    ):
        call_count = max(
            0,
            len(re.findall(rf'\b{re.escape(name)}\s*\(', script)) - 1,
        )
        event_count = len(
            re.findall(
                rf'(?:onclick|onchange|addEventListener|data-[\w-]+)'
                rf'[^\r\n]{{0,160}}\b{re.escape(name)}\b',
                html,
            )
        )
        state = (
            '有靜態引用'
            if call_count or event_count
            else '需動態／人工覆核'
        )
        lines.append(
            f'| `{name}` | {defined_line} | {call_count} | {event_count} | {state} |'
        )
    lines.append('')
    lines.append(f'- 定義總數：{len(definitions)}')
    return '\n'.join(lines) + '\n'


def css_reference_report(corpus: dict[str, str]) -> str:
    '''建立 CSS selector 與 HTML／JavaScript token 命中表。'''
    html = corpus.get('webui/index.html', '')
    style_match = re.search(r'<style>(?P<body>.*?)</style>', html, re.S)
    style = style_match.group('body') if style_match else ''
    body_without_style = (
        html[: style_match.start()]
        + html[style_match.end():]
        if style_match
        else html
    )
    entries: list[tuple[str, str, int]] = []
    for match in re.finditer(r'(?m)(?P<selector>[^@{}\r\n][^{}]+)\{', style):
        raw = ' '.join(match.group('selector').split())
        if raw.startswith(('from', 'to', '0%', '50%', '100%')):
            continue
        for selector in raw.split(','):
            selector = selector.strip()
            tokens = re.findall(r'([.#])([A-Za-z_][\w-]*)', selector)
            if not tokens:
                continue
            hit_count = 0
            for prefix, token in tokens:
                if prefix == '#':
                    hit_count += len(
                        re.findall(
                            rf'(?:id=["\']{re.escape(token)}["\']|'
                            rf'#{re.escape(token)}\b)',
                            body_without_style,
                        )
                    )
                else:
                    hit_count += len(
                        re.findall(
                            rf'(?:class=["\'][^"\']*\b{re.escape(token)}\b|'
                            rf'\.{re.escape(token)}\b)',
                            body_without_style,
                        )
                    )
            entries.append(
                (
                    selector,
                    'id' if selector.startswith('#') else 'class/mixed',
                    hit_count,
                )
            )

    lines = [
        '# CSS selector 命中表',
        '',
        '> 命中是 HTML／JavaScript 字面證據，不代表 runtime template 一定建立或一定不建立。',
        '',
        '| Selector | 類型 | 靜態 token 命中 | 初步狀態 |',
        '|---|---|---:|---|',
    ]
    for selector, kind, hits in entries:
        state = '有靜態命中' if hits else '需 template／runtime 覆核'
        safe_selector = selector.replace('|', '\\|')
        lines.append(f'| `{safe_selector}` | {kind} | {hits} | {state} |')
    lines.append('')
    lines.append(f'- Selector group 展開後筆數：{len(entries)}')
    return '\n'.join(lines) + '\n'


def docs_link_report(corpus: dict[str, str]) -> str:
    '''建立 Markdown 顯式連結與反引號文件路徑圖。'''
    markdown = {
        relative: text
        for relative, text in corpus.items()
        if relative.endswith('.md')
    }
    rows: list[dict[str, Any]] = []
    for relative, text in markdown.items():
        source = ROOT_DIR / relative
        candidates: set[str] = set()
        candidates.update(
            match.group(1)
            for match in re.finditer(r'\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)', text)
            if not re.match(r'^[a-z]+://', match.group(1), re.I)
        )
        candidates.update(
            match.group(1)
            for match in re.finditer(r'`([^`]+\.md)`', text, re.I)
            if not re.match(r'^[A-Za-z]:[\\/]', match.group(1))
        )
        for target in sorted(candidates):
            cleaned = target.replace('\\', '/')
            target_path = (
                ROOT_DIR / cleaned
                if '/' in cleaned and (ROOT_DIR / cleaned).exists()
                else source.parent / cleaned
            )
            if not target_path.exists():
                root_target = ROOT_DIR / cleaned
                if root_target.exists():
                    target_path = root_target
            rows.append(
                {
                    'source': relative,
                    'target': cleaned,
                    'exists': target_path.exists(),
                }
            )
    lines = [
        '# 文件連結圖',
        '',
        '| 來源 | 目標 | 存在 |',
        '|---|---|---|',
    ]
    for row in rows:
        lines.append(
            f"| `{row['source']}` | `{row['target']}` | "
            f"{'是' if row['exists'] else '否／需人工判定'} |"
        )
    lines.extend(
        [
            '',
            '> 本表涵蓋 Markdown 顯式連結及反引號內 `.md` 路徑；'
            '自然語言、Git 歷史與外部文件引用仍需人工覆核。',
        ]
    )
    return '\n'.join(lines) + '\n'


def test_coverage_report(corpus: dict[str, str]) -> str:
    '''建立現行模組／前端與測試檔的直接引用證據。'''
    tests = {
        relative: text
        for relative, text in corpus.items()
        if relative.startswith('tests/')
    }
    targets = [
        relative
        for relative in corpus
        if (
            relative.startswith('src/') and relative.endswith('.py')
        )
        or relative == 'webui/index.html'
    ]
    lines = [
        '# 測試覆蓋證據圖',
        '',
        '> 這是檔名／模組／路徑的靜態直接引用，不等同 coverage line percentage。',
        '',
        '| 目標 | 直接證據測試 | 數量 |',
        '|---|---|---:|',
    ]
    for relative in sorted(targets):
        matches = test_evidence(relative, tests)
        lines.append(
            f"| `{relative}` | "
            f"{', '.join(f'`{item}`' for item in matches) or '—'} | "
            f"{len(matches)} |"
        )
    return '\n'.join(lines) + '\n'


def write_text_report(path: Path, content: str) -> None:
    '''以 UTF-8 與 LF 寫入 Markdown 報表。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8', newline='\n')


def generate(report_dir: Path) -> dict[str, Any]:
    '''執行完整唯讀掃描並寫入 Phase 1 報表。'''
    tracked, tracked_warning = run_git_paths(['ls-files', '-z'])
    ignored, ignored_warning = run_git_paths(
        ['ls-files', '-z', '--others', '--ignored', '--exclude-standard']
    )
    untracked, untracked_warning = run_git_paths(
        ['ls-files', '-z', '--others', '--exclude-standard']
    )
    status, status_warning = git_status_map()
    files, walk_warnings = walk_files(report_dir)
    corpus = read_search_corpus(files)
    rows = build_file_inventory(
        files,
        tracked,
        ignored,
        untracked,
        status,
        corpus,
    )

    fields = [
        'relative_path',
        'file_type',
        'size_bytes',
        'modified_utc',
        'git_status',
        'tracked',
        'ignored',
        'untracked',
        'sha256',
        'is_text',
        'readable',
        'classification',
        'classification_reason',
        'regenerable',
        'regenerable_reason',
        'machine_specific',
        'historical',
        'work_data',
        'suspected_unused',
        'static_reference_count',
        'external_reference_hint',
        'test_evidence_count',
        'test_evidence',
        'scan_error',
    ]
    write_csv(report_dir / 'files.csv', fields, rows)

    large_rows = [
        row for row in rows if int(row['size_bytes']) >= 1024 * 1024
    ]
    large_rows.sort(key=lambda row: int(row['size_bytes']), reverse=True)
    write_csv(report_dir / 'large_files.csv', fields, large_rows)
    list_fields = [
        'relative_path',
        'file_type',
        'size_bytes',
        'git_status',
        'sha256',
        'classification',
        'classification_reason',
        'regenerable',
        'regenerable_reason',
        'work_data',
        'external_reference_hint',
    ]
    write_csv(
        report_dir / 'untracked.csv',
        list_fields,
        (row for row in rows if row['untracked']),
    )
    write_csv(
        report_dir / 'ignored.csv',
        list_fields,
        (row for row in rows if row['ignored']),
    )
    write_csv(
        report_dir / 'generated_candidates.csv',
        list_fields,
        (row for row in rows if row['regenerable']),
    )
    write_csv(
        report_dir / 'machine_specific.csv',
        list_fields,
        (
            row
            for row in rows
            if row['machine_specific']
            or row['external_reference_hint'] == 'manual_entry'
        ),
    )

    duplicates: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        digest = str(row['sha256'])
        size = int(row['size_bytes'])
        if digest and size > 0:
            duplicates[(digest, size)].append(row)
    duplicate_rows: list[dict[str, Any]] = []
    group_number = 0
    for (digest, size), items in sorted(
        duplicates.items(), key=lambda item: (-item[0][1], item[0][0])
    ):
        if len(items) < 2:
            continue
        group_number += 1
        for item in items:
            duplicate_rows.append(
                {
                    'group_id': f'DUP_{group_number:04d}',
                    'sha256': digest,
                    'size_bytes': size,
                    'duplicate_count': len(items),
                    'relative_path': item['relative_path'],
                    'file_type': item['file_type'],
                    'work_data': item['work_data'],
                    'classification': item['classification'],
                    'action': (
                        'report_only_audio_protected'
                        if Path(str(item['relative_path'])).suffix.casefold()
                        in AUDIO_SUFFIXES
                        else 'review_only'
                    ),
                }
            )
    write_csv(
        report_dir / 'duplicate_hashes.csv',
        [
            'group_id',
            'sha256',
            'size_bytes',
            'duplicate_count',
            'relative_path',
            'file_type',
            'work_data',
            'classification',
            'action',
        ],
        duplicate_rows,
    )

    write_text_report(
        report_dir / 'python_imports.md',
        python_import_report(corpus),
    )
    write_text_report(
        report_dir / 'api_routes.md',
        api_route_report(corpus),
    )
    write_text_report(
        report_dir / 'js_references.md',
        js_reference_report(corpus),
    )
    write_text_report(
        report_dir / 'css_references.md',
        css_reference_report(corpus),
    )
    write_text_report(
        report_dir / 'docs_links.md',
        docs_link_report(corpus),
    )
    write_text_report(
        report_dir / 'test_coverage_map.md',
        test_coverage_report(corpus),
    )

    warnings = [
        warning
        for warning in (
            tracked_warning,
            ignored_warning,
            untracked_warning,
            status_warning,
            *walk_warnings,
        )
        if warning
    ]
    summary = {
        'scanned_files': len(rows),
        'tracked_files': sum(int(bool(row['tracked'])) for row in rows),
        'untracked_files': sum(int(bool(row['untracked'])) for row in rows),
        'ignored_files': sum(int(bool(row['ignored'])) for row in rows),
        'total_bytes': sum(int(row['size_bytes']) for row in rows),
        'large_files': len(large_rows),
        'duplicate_groups': group_number,
        'duplicate_files': len(duplicate_rows),
        'classification_counts': {
            category: sum(
                int(row['classification'] == category)
                for row in rows
            )
            for category in sorted(
                {str(row['classification']) for row in rows}
            )
        },
        'warnings': warnings,
        'excluded': [
            '.git/**（Git 內部 metadata）',
            f'{report_dir.relative_to(ROOT_DIR).as_posix()}/**（避免報表自我引用）',
        ],
    }
    write_text_report(
        report_dir / 'summary.json',
        __import__('json').dumps(
            summary,
            ensure_ascii=False,
            indent=2,
        )
        + '\n',
    )
    return summary


def parse_args() -> argparse.Namespace:
    '''解析輸出目錄；預設固定在 reports/cleanup_inventory。'''
    parser = argparse.ArgumentParser(
        description='產生 AI Voice Batch 清理盤點報表',
    )
    parser.add_argument(
        '--report-dir',
        type=Path,
        default=DEFAULT_REPORT_DIR,
        help='報表輸出目錄',
    )
    return parser.parse_args()


def main() -> int:
    '''產生報表並輸出摘要。'''
    args = parse_args()
    report_dir = args.report_dir
    if not report_dir.is_absolute():
        report_dir = (ROOT_DIR / report_dir).resolve()
    try:
        report_dir.relative_to(ROOT_DIR)
    except ValueError as error:
        raise SystemExit('報表目錄必須位於 repository 內') from error
    summary = generate(report_dir)
    print(__import__('json').dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
