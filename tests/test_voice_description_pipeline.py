'''驗證 WebUI 與實際 voice-design 生成入口共用描述規格。'''

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import batch_voice_design
from voice_design_rules import VOICE_DESCRIPTION_MAX_LENGTH, voice_description_length


def _write_design(path: Path, prompt: str) -> None:
    '''直接建立測試 CSV，模擬 CLI 讀到尚未經 WebUI 儲存的內容。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(
            file,
            fieldnames=(
                'voice_id', 'character_id', 'voice_design_prompt',
                'audition_text', 'audition_count',
            ),
        )
        writer.writeheader()
        writer.writerow(
            {
                'voice_id': '1',
                'character_id': '角色',
                'voice_design_prompt': prompt,
                'audition_text': '試音',
                'audition_count': '1',
            }
        )


def test_unicode_length_uses_code_points() -> None:
    '''中文、日文、英文、換行與 Emoji 都以 code point 穩定計數。'''
    assert voice_description_length('中日A\n🙂') == 5


def test_cli_loader_rejects_same_over_limit_prompt(tmp_path: Path, monkeypatch) -> None:
    '''即使繞過 WebUI 直接改 CSV，生成入口仍需套用同一上限。'''
    csv_path = tmp_path / 'voice_design.csv'
    _write_design(csv_path, 'a' * (VOICE_DESCRIPTION_MAX_LENGTH + 1))
    monkeypatch.setattr(batch_voice_design, 'VOICE_DESIGN_CSV', csv_path)

    with pytest.raises(ValueError, match='音色描述不可超過'):
        batch_voice_design.load_voice_design()


def test_cli_loader_normalizes_without_truncating(tmp_path: Path, monkeypatch) -> None:
    '''合法描述只做前後空白與換行正規化，不改寫內容或截短。'''
    csv_path = tmp_path / 'voice_design.csv'
    _write_design(csv_path, '  中文\r\n日本語 English  ')
    monkeypatch.setattr(batch_voice_design, 'VOICE_DESIGN_CSV', csv_path)

    rows = batch_voice_design.load_voice_design()

    assert rows[0]['voice_design_prompt'] == '中文\n日本語 English'
