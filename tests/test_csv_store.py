'''驗證 Web UI CSV 儲存層的資料安全規則。'''

from __future__ import annotations

from pathlib import Path

import pytest

from src.webui.csv_store import CsvStore, CsvValidationError
from src.voice_design_rules import VOICE_DESCRIPTION_MAX_LENGTH


def _design_rows(count: str = '1') -> list[dict[str, str]]:
    '''建立包含留空沿用列的合法音色設計資料。'''
    return [
        {
            'voice_id': '1',
            'character_id': '測試角色',
            'voice_design_prompt': '低沉、清楚',
            'audition_text': '第一句',
            'audition_count': count,
        },
        {
            'voice_id': '',
            'character_id': '',
            'voice_design_prompt': '',
            'audition_text': '第二句',
            'audition_count': '2',
        },
    ]


def test_write_uses_utf8_bom_and_round_trips(tmp_path: Path) -> None:
    '''寫出的檔案需有 BOM，且讀回內容一致。'''
    store = CsvStore(tmp_path)
    rows = _design_rows()

    store.write('voice_design', rows)

    assert (tmp_path / 'data' / 'voice_design.csv').read_bytes().startswith(b'\xef\xbb\xbf')
    assert store.read('voice_design') == rows


@pytest.mark.parametrize('bad_count', ['', '0', '-1', '1.5', 'abc'])
def test_voice_design_rejects_invalid_count(tmp_path: Path, bad_count: str) -> None:
    '''audition_count 空白、非整數或非正數都必須被擋下。'''
    store = CsvStore(tmp_path)

    with pytest.raises(CsvValidationError) as caught:
        store.write('voice_design', _design_rows(bad_count))

    assert any(issue.column == 'audition_count' for issue in caught.value.issues)
    assert not (tmp_path / 'data' / 'voice_design.csv').exists()


def test_voice_design_rejects_missing_inheritance_source(tmp_path: Path) -> None:
    '''第一列不可用留空沿用規則逃過必要欄位驗證。'''
    store = CsvStore(tmp_path)
    rows = _design_rows()
    rows[0]['character_id'] = ''

    with pytest.raises(CsvValidationError) as caught:
        store.write('voice_design', rows)

    assert caught.value.issues[0].row == 1
    assert any(issue.column == 'character_id' for issue in caught.value.issues)


def test_voice_description_normalizes_whitespace_and_preserves_newlines(tmp_path: Path) -> None:
    '''描述前後空白需統一移除，中文、日文與內容內換行必須保留。'''
    store = CsvStore(tmp_path)
    rows = _design_rows()
    rows[0]['voice_design_prompt'] = '  中文\n日本語\nEnglish  '

    saved = store.write('voice_design', rows)

    assert saved[0]['voice_design_prompt'] == '中文\n日本語\nEnglish'
    assert store.read('voice_design')[0]['voice_design_prompt'] == '中文\n日本語\nEnglish'


def test_voice_description_rejects_over_limit_without_truncation(tmp_path: Path) -> None:
    '''超長描述必須完整進入驗證並拒絕，不可先截斷成看似合法。'''
    store = CsvStore(tmp_path)
    rows = _design_rows()
    rows[0]['voice_design_prompt'] = '聲' * (VOICE_DESCRIPTION_MAX_LENGTH + 1)

    with pytest.raises(CsvValidationError) as caught:
        store.write('voice_design', rows)

    issue = next(item for item in caught.value.issues if item.column == 'voice_design_prompt')
    assert str(VOICE_DESCRIPTION_MAX_LENGTH + 1) in issue.message
    assert not store.path('voice_design').exists()


def test_invalid_write_keeps_original_file(tmp_path: Path) -> None:
    '''驗證失敗時不得建立備份或動到原始資料。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', _design_rows())
    original = (tmp_path / 'data' / 'voice_design.csv').read_bytes()

    with pytest.raises(CsvValidationError):
        store.write('voice_design', _design_rows('0'))

    assert (tmp_path / 'data' / 'voice_design.csv').read_bytes() == original
    assert not list((tmp_path / 'data' / 'backups').glob('*.csv'))


def test_backup_rotation_keeps_latest_thirty(tmp_path: Path) -> None:
    '''連續寫入後每張表只能留下最近三十份備份。'''
    store = CsvStore(tmp_path)
    for index in range(36):
        rows = _design_rows()
        rows[0]['audition_text'] = f'第 {index} 次'
        store.write('voice_design', rows)

    backups = list((tmp_path / 'data' / 'backups').glob('voice_design.*.csv'))
    assert len(backups) == 30
    assert store.read('voice_design')[0]['audition_text'] == '第 35 次'


def test_duplicate_primary_value_is_rejected(tmp_path: Path) -> None:
    '''角色或台詞識別欄位重複時必須回報對應儲存格。'''
    store = CsvStore(tmp_path)
    rows = [
        {'line_id': 'S01', 'character_id': 'A', 'text': '甲', 'emotion': '', 'take_count': '1'},
        {'line_id': 'S01', 'character_id': 'B', 'text': '乙', 'emotion': '', 'take_count': '1'},
    ]

    with pytest.raises(CsvValidationError) as caught:
        store.write('script', rows)

    duplicate = next(issue for issue in caught.value.issues if issue.column == 'line_id')
    assert duplicate.row == 2
