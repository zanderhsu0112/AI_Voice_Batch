'''驗證正式生成預估與實際 skip-exists 規則一致。'''

from __future__ import annotations

import csv
import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import batch_generate_from_profile as production
from pipeline_common import build_production_filename, safe_filename_part
from webui.app import create_app
from webui.csv_store import CsvStore


def _line(line_id: str, character_id: str, take_count: str) -> dict[str, str]:
    '''建立合法台詞列。'''
    return {
        'line_id': line_id,
        'character_id': character_id,
        'text': f'{line_id} 台詞',
        'emotion': 'calm',
        'take_count': take_count,
    }


def _profile(character_id: str) -> dict[str, str]:
    '''建立合法 profile 列。'''
    return {
        'character_id': character_id,
        'profile_id': f'{character_id}_PROFILE',
        'ref_audio_path': f'out/{character_id}.wav',
        'ref_text': '參考文字',
        'language': 'Chinese',
    }


def test_production_plan_counts_existing_and_missing_profile(tmp_path: Path) -> None:
    '''API 應回總 take、既存略過、待處理與缺 profile 角色。'''
    store = CsvStore(tmp_path)
    rows = [_line('L1', 'A', '2'), _line('L2', 'B', '1')]
    store.write('script', rows)
    store.write('voice_profiles', [_profile('A')])
    existing = (
        tmp_path
        / 'out'
        / 'production'
        / safe_filename_part('A')
        / build_production_filename(rows[0], 1)
    )
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b'existing-output')

    response = TestClient(create_app(store=store)).get('/api/production/plan')

    assert response.status_code == 200
    payload = response.json()
    assert payload['total'] == 3
    assert payload['skipped_exists'] == 1
    assert payload['pending'] == 2
    assert payload['missing_profile_count'] == 1
    assert payload['missing_profile_takes'] == 1
    assert payload['missing_profiles'] == ['B']
    assert sum(item['exists'] for item in payload['items']) == 1
    # v1.1：lines[] 逐列彙總供台詞列狀態欄使用。
    assert payload['lines'] == [
        {
            'line_id': 'L1', 'character_id': 'A', 'take_count': 2,
            'exists': 1, 'pending': 1, 'missing_profile': False,
        },
        {
            'line_id': 'L2', 'character_id': 'B', 'take_count': 1,
            'exists': 0, 'pending': 1, 'missing_profile': True,
        },
    ]


def test_plan_skip_count_matches_batch_manifest(tmp_path: Path, monkeypatch) -> None:
    '''同一既存檔案在 plan 與 batch 實際 manifest 都必須算 skipped_exists。'''
    store = CsvStore(tmp_path)
    line = _line('L1', 'A', '1')
    profile = _profile('A')
    store.write('script', [line])
    store.write('voice_profiles', [profile])
    output_dir = tmp_path / 'out' / 'production'
    existing = output_dir / 'A' / build_production_filename(line, 1)
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b'existing-output')
    manifest = tmp_path / 'logs' / 'production_manifest.csv'
    monkeypatch.setattr(production, 'OUT_DIR', output_dir)
    monkeypatch.setattr(production, 'MANIFEST_CSV', manifest)

    plan = TestClient(create_app(store=store)).get('/api/production/plan').json()
    # skip-exists 屬管線層；引擎在略過路徑完全不被使用，傳 None 即可。
    status = production.generate_take(None, line, profile, 1)

    with manifest.open('r', encoding='utf-8-sig', newline='') as file:
        skipped = sum(row['status'] == 'skipped_exists' for row in csv.DictReader(file))
    assert status == 'skipped_exists'
    assert plan['skipped_exists'] == skipped == 1

