'''驗證選音表合併、套用原子性、CLI 共用邏輯與 Web API。'''

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import run_pipeline
from webui.app import create_app
from webui.csv_store import CsvStore


def _design(character_id: str, text: str = '試音文字') -> dict[str, str]:
    '''建立合法的單一角色音色設計列。'''
    return {
        'voice_id': '1',
        'character_id': character_id,
        'voice_design_prompt': '清楚自然',
        'audition_text': text,
        'audition_count': '1',
    }


def _selection(character_id: str, path: str, text: str = '人工參考文字') -> dict[str, str]:
    '''建立包含人工欄位的選音列。'''
    return {
        'character_id': character_id,
        'selected_candidate_path': path,
        'ref_text': text,
        'language': 'Japanese',
        'profile_id': f'{character_id}_MANUAL_PROFILE',
    }


def _profile(character_id: str = 'OLD') -> dict[str, str]:
    '''建立用於確認未被意外覆寫的既有 profile。'''
    return {
        'character_id': character_id,
        'profile_id': f'{character_id}_PROFILE',
        'ref_audio_path': 'out/old.wav',
        'ref_text': '舊資料',
        'language': 'Chinese',
    }


def _prepare_root(root: Path, candidate_path: str = 'out/candidate.wav') -> tuple[Path, Path, Path]:
    '''建立 CLI 與函式比對所需的隔離 CSV 和候選檔。'''
    store = CsvStore(root)
    store.write('voice_design', [_design('A')])
    store.write('voice_selection', [_selection('A', candidate_path)])
    store.write('voice_profiles', [_profile()])
    candidate = root / candidate_path
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_bytes(b'RIFF-test')
    return (
        store.path('voice_design'),
        store.path('voice_selection'),
        store.path('voice_profiles'),
    )


def test_ensure_preserves_manual_values_and_adds_missing_character(tmp_path: Path) -> None:
    '''ensure 必須保留人工值，並只替新增角色填入預設值。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('A', '甲預設'), _design('B', '乙預設')])
    manual = _selection('A', 'out/a.wav')
    store.write('voice_selection', [manual])
    original = store.path('voice_selection').read_bytes()

    result = run_pipeline.ensure_voice_selection(
        store.path('voice_design'),
        store.path('voice_selection'),
        write=False,
        announce=False,
    )

    assert store.path('voice_selection').read_bytes() == original
    assert result['preserved'] == 1
    assert result['created'] == 1
    assert result['rows'][0] == manual
    assert result['rows'][1] == {
        'character_id': 'B',
        'selected_candidate_path': '',
        'ref_text': '乙預設',
        'language': 'Chinese',
        'profile_id': 'B_PROFILE_001',
    }


def test_ensure_preserves_current_project_selection_without_writing() -> None:
    '''以專案現有選音表驗證人工 ref_text、language 與 profile_id 不變。'''
    before = run_pipeline.read_csv_rows(run_pipeline.VOICE_SELECTION_CSV)

    result = run_pipeline.ensure_voice_selection(write=False, announce=False)

    assert result['rows'] == before
    assert result['preserved'] == len(before)


def test_apply_missing_candidate_is_atomic(tmp_path: Path) -> None:
    '''任一候選缺檔時，有效角色也只能標成 blocked，profile 完全不寫入。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('A'), _design('B')])
    store.write(
        'voice_selection',
        [_selection('A', 'out/missing.wav'), _selection('B', 'out/valid.wav')],
    )
    store.write('voice_profiles', [_profile()])
    valid = tmp_path / 'out' / 'valid.wav'
    valid.parent.mkdir(parents=True)
    valid.write_bytes(b'RIFF-valid')
    original = store.path('voice_profiles').read_bytes()

    result = run_pipeline.apply_selection(
        store.path('voice_design'),
        store.path('voice_selection'),
        store.path('voice_profiles'),
        tmp_path,
        write=True,
        ensure=False,
    )

    assert result['ok'] is False
    assert result['written'] is False
    assert result['failed'] == 1
    assert result['blocked'] == 1
    assert result['applied'] == 0
    assert store.path('voice_profiles').read_bytes() == original


def test_importable_apply_matches_cli_result(tmp_path: Path, monkeypatch) -> None:
    '''成功套用時，可匯入函式與 CLI wrapper 必須產生相同 profiles。'''
    direct_root = tmp_path / 'direct'
    cli_root = tmp_path / 'cli'
    direct_paths = _prepare_root(direct_root)
    cli_paths = _prepare_root(cli_root)

    result = run_pipeline.apply_selection(
        *direct_paths,
        direct_root,
        write=True,
        ensure=True,
        announce=False,
    )
    assert result['ok'] is True
    assert result['applied'] == 1

    monkeypatch.setattr(run_pipeline, 'ROOT_DIR', cli_root)
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_CSV', cli_paths[0])
    monkeypatch.setattr(run_pipeline, 'VOICE_SELECTION_CSV', cli_paths[1])
    monkeypatch.setattr(run_pipeline, 'VOICE_PROFILES_CSV', cli_paths[2])
    run_pipeline.apply_voice_selection(argparse.Namespace())

    direct_rows = run_pipeline.read_csv_rows(direct_paths[2])
    cli_rows = run_pipeline.read_csv_rows(cli_paths[2])
    assert direct_rows == cli_rows


def test_selection_api_ensure_and_apply_success(tmp_path: Path) -> None:
    '''Web API 應透過 CsvStore 合併選音並成功 upsert profile。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('A'), _design('B', '乙試音')])
    store.write('voice_selection', [_selection('A', 'out/a.wav')])
    store.write('voice_profiles', [_profile()])
    for name in ('a.wav', 'b.wav'):
        path = tmp_path / 'out' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'RIFF-' + name.encode('ascii'))
    client = TestClient(create_app(store=store))

    ensured = client.post('/api/selection/ensure')
    assert ensured.status_code == 200
    assert ensured.json()['preserved'] == 1
    assert ensured.json()['created'] == 1
    rows = ensured.json()['rows']
    rows[1]['selected_candidate_path'] = 'out/b.wav'
    assert client.put('/api/csv/voice_selection', json={'rows': rows}).status_code == 200

    applied = client.post('/api/selection/apply')
    assert applied.status_code == 200
    assert applied.json()['ok'] is True
    assert applied.json()['written'] is True
    assert applied.json()['applied'] == 2
    profiles = {row['character_id']: row for row in store.read('voice_profiles')}
    assert profiles['A']['profile_id'] == 'A_MANUAL_PROFILE'
    assert profiles['B']['ref_audio_path'] == 'out/b.wav'
    assert list(store.backup_dir.glob('voice_profiles.*.csv'))


def test_apply_selection_subset_only_affects_target_character(tmp_path: Path) -> None:
    '''指定 character_ids 子集時，其他角色（含缺檔者）不得影響或被影響。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('A'), _design('B')])
    store.write(
        'voice_selection',
        [_selection('A', 'out/missing.wav'), _selection('B', 'out/valid.wav')],
    )
    store.write('voice_profiles', [_profile()])
    valid = tmp_path / 'out' / 'valid.wav'
    valid.parent.mkdir(parents=True)
    valid.write_bytes(b'RIFF-valid')

    result = run_pipeline.apply_selection(
        store.path('voice_design'),
        store.path('voice_selection'),
        store.path('voice_profiles'),
        tmp_path,
        write=True,
        ensure=False,
        character_ids={'B'},
    )

    assert result['ok'] is True
    assert result['applied'] == 1
    assert [item['character_id'] for item in result['results']] == ['B']
    profiles = {row['character_id']: row for row in store.read('voice_profiles')}
    assert profiles['B']['ref_audio_path'] == 'out/valid.wav'
    assert 'A' not in profiles
    # E4 additive：voice_profiles 讀回含 engine 欄；未動的舊列缺欄＝空字串（視為預設 qwen3_comfy）。
    assert profiles['OLD'] == {**_profile(), 'engine': '', 'ref_source': 'candidate'}


def test_apply_selection_preserves_upload_ref_source(tmp_path: Path) -> None:
    '''候選套用不得把其他角色既有的 upload 來源欄位洗回 candidate。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('B')])
    store.write('voice_selection', [_selection('B', 'out/b.wav')])
    store.write(
        'voice_profiles',
        [
            {
                'character_id': 'A',
                'profile_id': 'A_PROFILE',
                'ref_audio_path': 'data/ref_audio/A_deadbeef.wav',
                'ref_text': '上傳內容',
                'language': 'Chinese',
                'engine': 'qwen3_comfy',
                'ref_source': 'upload',
            }
        ],
    )
    candidate = tmp_path / 'out' / 'b.wav'
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_bytes(b'RIFF-b')

    result = run_pipeline.apply_selection(
        store.path('voice_design'),
        store.path('voice_selection'),
        store.path('voice_profiles'),
        tmp_path,
        write=True,
        ensure=False,
    )

    assert result['ok'] is True
    profiles = {row['character_id']: row for row in store.read('voice_profiles')}
    assert profiles['A']['ref_source'] == 'upload'
    assert profiles['B']['ref_source'] == 'candidate'


def test_selection_api_apply_single_character(tmp_path: Path) -> None:
    '''一步定音 API 帶 character_id 時只套用該角色，缺檔的其他角色不阻擋。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('A'), _design('B', '乙試音')])
    store.write(
        'voice_selection',
        [_selection('A', 'out/missing.wav'), _selection('B', 'out/b.wav')],
    )
    store.write('voice_profiles', [_profile()])
    valid = tmp_path / 'out' / 'b.wav'
    valid.parent.mkdir(parents=True, exist_ok=True)
    valid.write_bytes(b'RIFF-b')
    selection_before = store.read('voice_selection')
    client = TestClient(create_app(store=store))

    response = client.post('/api/selection/apply', json={'character_id': 'B'})

    assert response.status_code == 200
    payload = response.json()
    assert payload['ok'] is True
    assert payload['written'] is True
    assert payload['applied'] == 1
    assert payload['character_id'] == 'B'
    assert [item['character_id'] for item in payload['results']] == ['B']
    profiles = {row['character_id']: row for row in store.read('voice_profiles')}
    assert profiles['B']['ref_audio_path'] == 'out/b.wav'
    assert 'A' not in profiles
    # 其他角色的選音列必須原封不動保留。
    assert store.read('voice_selection') == selection_before


def test_selection_api_missing_candidate_does_not_write_profiles(tmp_path: Path) -> None:
    '''Web apply 遇到缺檔要回逐角色失敗，且不得建立 profile 備份。'''
    store = CsvStore(tmp_path)
    store.write('voice_design', [_design('A')])
    store.write('voice_selection', [_selection('A', 'out/missing.wav')])
    store.write('voice_profiles', [_profile()])
    original = store.path('voice_profiles').read_bytes()
    client = TestClient(create_app(store=store))

    response = client.post('/api/selection/apply')

    assert response.status_code == 200
    assert response.json()['failed'] == 1
    assert response.json()['written'] is False
    assert store.path('voice_profiles').read_bytes() == original
    assert not list(store.backup_dir.glob('voice_profiles.*.csv'))

