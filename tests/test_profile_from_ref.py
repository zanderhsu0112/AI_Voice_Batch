'''R2 從上傳或白名單音檔建立正式 profile 的測試。'''

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore, CsvValidationError
from webui.scan import AudioScanner
from webui.security import PathSecurity


def _client(tmp_path: Path) -> tuple[CsvStore, TestClient]:
    '''建立含自訂 active engine 的隔離 R2 API。'''
    for relative in ('out', 'data/ref_audio', 'logs'):
        (tmp_path / relative).mkdir(parents=True, exist_ok=True)
    config = tmp_path / 'config' / 'engines.json'
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps(
            {
                'active_engine': 'demo_tts',
                'engines': {'demo_tts': {'type': 'comfy_workflow'}},
            }
        ),
        encoding='utf-8',
    )
    store = CsvStore(tmp_path)
    client = TestClient(
        create_app(
            store=store,
            path_guard=PathSecurity(tmp_path),
            engines_config_path=config,
        )
    )
    return store, client


def _audio(path: Path, content: bytes = b'RIFF-reference') -> Path:
    '''建立白名單內的參考音檔占位資料。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_create_upload_profile_writes_source_engine_and_bom(tmp_path: Path) -> None:
    '''上傳來源建立 profile 時寫入 upload、active engine 並使用 UTF-8 BOM。'''
    store, client = _client(tmp_path)
    ref = _audio(tmp_path / 'data' / 'ref_audio' / 'AKI_deadbeef.wav')

    response = client.post(
        '/api/profile/from_ref',
        json={
            'character': 'AKI',
            'ref_path': ref.relative_to(tmp_path).as_posix(),
            'ref_text': '這是逐字內容',
            'language': 'Chinese',
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['created'] is True
    assert payload['previous_ref_path'] == ''
    assert payload['profile'] == {
        'character_id': 'AKI',
        'profile_id': 'AKI_PROFILE_001',
        'ref_audio_path': 'data/ref_audio/AKI_deadbeef.wav',
        'ref_text': '這是逐字內容',
        'language': 'Chinese',
        'engine': 'demo_tts',
        'ref_source': 'upload',
    }
    assert store.path('voice_profiles').read_bytes().startswith(b'\xef\xbb\xbf')
    assert not list(store.backup_dir.glob('voice_profiles.*.csv'))


def test_update_profile_preserves_old_ref_and_creates_backup(tmp_path: Path) -> None:
    '''更換 ref 只更新指標，舊檔保留且 CSV 寫入前有備份。'''
    store, client = _client(tmp_path)
    old_ref = _audio(tmp_path / 'data' / 'ref_audio' / 'AKI_11111111.wav', b'old')
    new_ref = _audio(tmp_path / 'data' / 'ref_audio' / 'AKI_22222222.wav', b'new')
    first = client.post(
        '/api/profile/from_ref',
        json={
            'character': 'AKI',
            'profile_id': 'AKI_CUSTOM',
            'ref_path': old_ref.relative_to(tmp_path).as_posix(),
            'ref_text': '舊逐字稿',
            'language': 'Japanese',
        },
    )
    assert first.status_code == 200

    updated = client.post(
        '/api/profile/from_ref',
        json={
            'character': 'AKI',
            'ref_path': new_ref.relative_to(tmp_path).as_posix(),
            'ref_text': '新逐字稿',
        },
    )

    assert updated.status_code == 200
    payload = updated.json()
    assert payload['created'] is False
    assert payload['previous_ref_path'] == 'data/ref_audio/AKI_11111111.wav'
    assert payload['profile']['profile_id'] == 'AKI_CUSTOM'
    assert payload['profile']['language'] == 'Japanese'
    assert payload['profile']['ref_audio_path'].endswith('AKI_22222222.wav')
    assert old_ref.read_bytes() == b'old'
    assert new_ref.read_bytes() == b'new'
    assert len(store.read('voice_profiles')) == 1
    assert len(list(store.backup_dir.glob('voice_profiles.*.csv'))) == 1


def test_out_candidate_path_is_marked_candidate(tmp_path: Path) -> None:
    '''out 白名單內的既有候選建立 profile 時來源為 candidate。'''
    store, client = _client(tmp_path)
    ref = _audio(tmp_path / 'out' / 'voice_design_candidates' / 'LUNA' / 'candidate.wav')

    response = client.post(
        '/api/profile/from_ref',
        json={
            'character': 'LUNA',
            'ref_path': ref.relative_to(tmp_path).as_posix(),
            'ref_text': '候選音內容',
        },
    )

    assert response.status_code == 200
    assert response.json()['profile']['ref_source'] == 'candidate'
    assert store.read('voice_profiles')[0]['engine'] == 'demo_tts'


def test_missing_ref_text_returns_field_level_422(tmp_path: Path) -> None:
    '''ref_text 必填且錯誤定位到欄位，不寫空 profile。'''
    store, client = _client(tmp_path)
    ref = _audio(tmp_path / 'data' / 'ref_audio' / 'AKI_deadbeef.wav')

    response = client.post(
        '/api/profile/from_ref',
        json={'character': 'AKI', 'ref_path': str(ref), 'ref_text': '   '},
    )

    assert response.status_code == 422
    assert response.json()['errors'][0]['column'] == 'ref_text'
    assert not store.path('voice_profiles').exists()


@pytest.mark.parametrize(
    'ref_path',
    ['data/missing.wav', '../outside.wav', 'data/table.csv'],
)
def test_ref_path_must_be_existing_whitelisted_audio(tmp_path: Path, ref_path: str) -> None:
    '''不存在、越界或非音訊 ref_path 都由欄位級錯誤阻擋。'''
    _store, client = _client(tmp_path)
    (tmp_path / 'data' / 'table.csv').write_text('x', encoding='utf-8')

    response = client.post(
        '/api/profile/from_ref',
        json={'character': 'AKI', 'ref_path': ref_path, 'ref_text': '逐字稿'},
    )

    assert response.status_code == 422
    assert response.json()['errors'][0]['column'] == 'ref_path'


def test_legacy_profile_without_additive_columns_defaults_to_candidate(tmp_path: Path) -> None:
    '''舊 CSV 缺 engine/ref_source 可直接讀，來源預設 candidate。'''
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    (data_dir / 'voice_profiles.csv').write_text(
        'character_id,profile_id,ref_audio_path,ref_text,language\n'
        'OLD,OLD_PROFILE,out/old.wav,舊內容,Chinese\n',
        encoding='utf-8-sig',
    )

    rows = CsvStore(tmp_path).read('voice_profiles')

    assert rows[0]['engine'] == ''
    assert rows[0]['ref_source'] == 'candidate'


def test_generation_loader_keeps_old_csv_compatible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''階段② loader 不把 additive ref_source 列為必填，舊檔可直接生成。'''
    import batch_generate_from_profile as production

    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    profiles_path = data_dir / 'voice_profiles.csv'
    profiles_path.write_text(
        'character_id,profile_id,ref_audio_path,ref_text,language\n'
        'OLD,OLD_PROFILE,out/old.wav,舊內容,Chinese\n',
        encoding='utf-8-sig',
    )
    monkeypatch.setattr(production, 'VOICE_PROFILES_CSV', profiles_path)

    profiles = production.load_profiles()

    assert profiles[0]['character_id'] == 'OLD'
    assert 'ref_source' not in profiles[0]


def test_invalid_ref_source_is_rejected(tmp_path: Path) -> None:
    '''ref_source 僅允許 candidate 或 upload。'''
    store = CsvStore(tmp_path)
    with pytest.raises(CsvValidationError) as caught:
        store.write(
            'voice_profiles',
            [
                {
                    'character_id': 'A',
                    'profile_id': 'A_PROFILE',
                    'ref_audio_path': 'out/a.wav',
                    'ref_text': '內容',
                    'language': 'Chinese',
                    'ref_source': 'remote',
                }
            ],
        )
    assert caught.value.issues[0].column == 'ref_source'


def test_impact_lists_current_and_old_uploaded_refs(tmp_path: Path) -> None:
    '''更換後未刪的舊 upload ref 仍列入角色 impact 統計。'''
    store, client = _client(tmp_path)
    first = _audio(tmp_path / 'data' / 'ref_audio' / 'AKI_11111111.wav')
    second = _audio(tmp_path / 'data' / 'ref_audio' / 'AKI_22222222.wav')
    store.write(
        'voice_profiles',
        [
            {
                'character_id': 'AKI',
                'profile_id': 'AKI_PROFILE',
                'ref_audio_path': second.relative_to(tmp_path).as_posix(),
                'ref_text': '內容',
                'language': 'Chinese',
                'engine': 'demo_tts',
                'ref_source': 'upload',
            }
        ],
    )

    impact = AudioScanner(tmp_path).character_impact('AKI')

    assert impact['ref_audio']['related_upload_count'] == 2
    assert impact['ref_audio']['related_uploads'] == [
        first.relative_to(tmp_path).as_posix(),
        second.relative_to(tmp_path).as_posix(),
    ]


def test_character_flow_exposes_upload_source_for_badges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''總覽 flow 回傳 ref_source，讓角色卡與音色工作區徽章和 CSV 一致。'''
    import run_pipeline
    import webui.app as webui_app

    data = tmp_path / 'data'
    data.mkdir()
    ref = _audio(data / 'ref_audio' / 'CLONE_abcd1234.wav')
    (data / 'voice_design.csv').write_text(
        'voice_id,character_id,voice_design_prompt,audition_text,audition_count\n',
        encoding='utf-8-sig',
    )
    (data / 'voice_selection.csv').write_text(
        'character_id,selected_candidate_path,ref_text,language,profile_id\n',
        encoding='utf-8-sig',
    )
    (data / 'script.csv').write_text(
        'line_id,character_id,text,emotion,take_count\n',
        encoding='utf-8-sig',
    )
    (data / 'voice_profiles.csv').write_text(
        'character_id,profile_id,ref_audio_path,ref_text,language,engine,ref_source\n'
        f'CLONE,CLONE_PROFILE,{ref.relative_to(tmp_path).as_posix()},內容,Chinese,qwen3_comfy,upload\n',
        encoding='utf-8-sig',
    )
    monkeypatch.setattr(webui_app, 'ROOT_DIR', tmp_path)
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_CSV', data / 'voice_design.csv')
    monkeypatch.setattr(run_pipeline, 'VOICE_SELECTION_CSV', data / 'voice_selection.csv')
    monkeypatch.setattr(run_pipeline, 'VOICE_PROFILES_CSV', data / 'voice_profiles.csv')
    monkeypatch.setattr(run_pipeline, 'SCRIPT_CSV', data / 'script.csv')
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_OUT', tmp_path / 'out' / 'voice_design_candidates')
    monkeypatch.setattr(run_pipeline, 'PRODUCTION_OUT', tmp_path / 'out' / 'production')

    flow = webui_app.character_flow_status()

    assert flow == [
        {
            'character_id': 'CLONE',
            'candidates': 0,
            'candidate_target': 0,
            'candidate_completed': 0,
            'selected': False,
            'selected_ref_exists': False,
            'profile': True,
            'profile_ref_exists': True,
            'ref_source': 'upload',
            'production_takes': 0,
            'production_completed': 0,
            'script_take_total': 0,
            'script_line_count': 0,
        }
    ]
