'''音訊不就地刪除紅線的靜態稽核。'''

from __future__ import annotations

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]


def test_audio_runtime_modules_do_not_unlink_or_remove_files() -> None:
    '''生成、引擎與任務清理模組不得直接呼叫 unlink 或 os.remove。'''
    runtime_files = [
        ROOT_DIR / 'src' / 'pipeline_common.py',
        ROOT_DIR / 'src' / 'output_writer.py',
        ROOT_DIR / 'src' / 'audio_validation.py',
        ROOT_DIR / 'src' / 'engines' / 'qwen3_comfy.py',
        ROOT_DIR / 'src' / 'engines' / 'stub_api_engine.py',
        ROOT_DIR / 'src' / 'test_one_line.py',
        ROOT_DIR / 'src' / 'clone_preview.py',
        ROOT_DIR / 'src' / 'webui' / 'jobs.py',
        ROOT_DIR / 'src' / 'webui' / 'ref_audio.py',
        ROOT_DIR / 'src' / 'webui' / 'services' / 'audio_trash.py',
    ]

    violations: list[str] = []
    for path in runtime_files:
        source = path.read_text(encoding='utf-8')
        if '.unlink(' in source or 'os.remove(' in source or 'sf.write(' in source:
            violations.append(path.relative_to(ROOT_DIR).as_posix())

    assert violations == [], f'音訊就地刪除紅線違規：{violations}'


def test_project_has_no_os_remove_outside_trash_clear_path() -> None:
    '''全專案不得另開 os.remove 音訊刪除捷徑。'''
    violations: list[str] = []
    for path in (ROOT_DIR / 'src').rglob('*.py'):
        if path.name == 'trash.py':
            continue
        if 'os.remove(' in path.read_text(encoding='utf-8'):
            violations.append(path.relative_to(ROOT_DIR).as_posix())

    assert violations == [], f'發現未授權的 os.remove：{violations}'
