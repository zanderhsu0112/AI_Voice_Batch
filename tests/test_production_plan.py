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
    assert payload['target_count'] == 3
    assert payload['active_count'] == 1
    assert payload['missing_count'] == 2
    # 新欄位採 additive 擴充；舊 exists／pending／take_count 仍保留相同意義。
    assert payload['lines'] == [
        {
            'line_id': 'L1', 'character_id': 'A', 'take_count': 2,
            'exists': 1, 'pending': 1, 'missing_profile': False,
            'target_count': 2, 'active_count': 1, 'missing_count': 1,
            'active_take_numbers': [1], 'historical_max_take': 1,
            'next_take_number': 2, 'planned_take_numbers': [2],
        },
        {
            'line_id': 'L2', 'character_id': 'B', 'take_count': 1,
            'exists': 0, 'pending': 1, 'missing_profile': True,
            'target_count': 1, 'active_count': 0, 'missing_count': 1,
            'active_take_numbers': [], 'historical_max_take': 0,
            'next_take_number': 1, 'planned_take_numbers': [1],
        },
    ]


def test_plan_uses_active_count_and_never_backfills_historical_gap(tmp_path: Path) -> None:
    '''刪除低號 take 後，plan 只補 active deficit 並預覽下一個永久編號。'''
    store = CsvStore(tmp_path)
    line = _line('L1', 'A', '3')
    store.write('script', [line])
    store.write('voice_profiles', [_profile('A')])
    output_dir = tmp_path / 'out' / 'production' / 'A'
    output_dir.mkdir(parents=True)
    for number in (5, 6):
        (output_dir / build_production_filename(line, number)).write_bytes(b'active')

    payload = TestClient(create_app(store=store)).get('/api/production/plan').json()

    assert payload['total'] == 3
    assert payload['skipped_exists'] == 2
    assert payload['pending'] == 1
    assert payload['lines'][0]['active_take_numbers'] == [5, 6]
    assert payload['lines'][0]['historical_max_take'] == 6
    assert payload['lines'][0]['next_take_number'] == 7
    assert payload['lines'][0]['planned_take_numbers'] == [7]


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
