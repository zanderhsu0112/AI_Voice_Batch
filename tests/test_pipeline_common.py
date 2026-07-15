'''驗證共用檔名與 seed 抽取後和既有批次行為完全一致。'''

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import batch_generate_from_profile
import batch_voice_design
from pipeline_common import (
    build_production_filename,
    build_production_seed,
    build_voice_design_filename,
    build_voice_design_seed,
    safe_filename_part,
)


def test_fixed_seed_values_match_pre_extract_baseline() -> None:
    '''固定輸入必須維持抽取前記錄的 seed 數值。'''
    voice_row = {'voice_id': '1', 'character_id': '獅鷲獸'}
    line = {'line_id': 'S01_001', 'character_id': 'AKI'}
    profile = {'profile_id': 'AKI_PROFILE_001'}

    assert build_voice_design_seed(voice_row, 1) == 691343054026608969
    assert build_production_seed(line, profile, 1) == 537581505059459121


def test_batch_modules_keep_original_public_function_names() -> None:
    '''兩支 batch 腳本的既有函式名稱與回傳值不得改變。'''
    voice_row = {'voice_id': '1', 'character_id': '獅鷲獸', 'sample_number': 2}
    line = {'line_id': 'S01_001', 'character_id': 'AKI', 'emotion': 'serious'}

    assert batch_voice_design.build_filename(voice_row, 3) == build_voice_design_filename(voice_row, 3)
    assert batch_voice_design.build_candidate_seed(voice_row, 3) == build_voice_design_seed(voice_row, 3)
    assert batch_generate_from_profile.build_filename(line, 2) == build_production_filename(line, 2)


def test_current_voice_manifest_paths_match_filename_builder() -> None:
    '''逐筆比對 manifest 中採現行 sample 規則的候選檔名。'''
    manifest = ROOT_DIR / 'logs' / 'voice_design_manifest.csv'
    checked = 0
    pattern = re.compile(r'_sample(\d+)_candidate(\d+)\.wav$')
    with manifest.open('r', encoding='utf-8-sig', newline='') as file:
        for row in csv.DictReader(file):
            output_name = Path(row['output_path']).name
            match = pattern.search(output_name)
            if not match:
                continue
            sample_number, candidate_number = map(int, match.groups())
            expected = build_voice_design_filename(
                {
                    'voice_id': row['voice_id'],
                    'character_id': row['character_id'],
                    'sample_number': sample_number,
                },
                candidate_number,
            )
            assert output_name == expected
            checked += 1
    assert checked > 0


def test_production_manifest_paths_match_filename_builder() -> None:
    '''逐筆比對正式生成 manifest 的所有 output_path。'''
    manifest = ROOT_DIR / 'logs' / 'production_manifest.csv'
    checked = 0
    with manifest.open('r', encoding='utf-8-sig', newline='') as file:
        for row in csv.DictReader(file):
            expected = build_production_filename(row, int(row['take']))
            assert Path(row['output_path']).name == expected
            checked += 1
    assert checked > 0


def test_safe_filename_part_keeps_windows_rule() -> None:
    '''Windows 不合法字元與空白需維持相同清理結果。'''
    assert safe_filename_part(' A:B / C? ') == 'A_B_C'
