'''E4 測試：引擎 API、plan 引擎警告、audio-files 白名單、manifest engine 欄 additive。'''

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import batch_voice_design as design  # noqa: E402
from webui.app import build_production_plan, create_app  # noqa: E402
from webui.csv_store import CsvStore  # noqa: E402


def _engines_config(tmp_path: Path) -> Path:
    '''建立含內建引擎、示範引擎與底線註解範例的暫存 engines.json。'''
    workflow = tmp_path / 'demo_api.json'
    workflow.write_text(json.dumps({
        '12': {'class_type': 'LoadAudio', 'inputs': {'audio': '', 'audioUI': ''}},
        '20': {'class_type': 'DemoTTS', 'inputs': {'target_text': '', 'seed': 0}},
    }), encoding='utf-8')
    config = tmp_path / 'engines.json'
    config.write_text(json.dumps({
        '_說明': '測試用註解，必須被保留',
        'active_engine': 'qwen3_comfy',
        'engines': {
            'qwen3_comfy': {'type': 'builtin'},
            'demo_tts': {
                'type': 'comfy_workflow',
                'capabilities': {'voice_design': False, 'ref_clone': True, 'emotion_instruct': False},
                'stages': {'production': {
                    'workflow': str(workflow),
                    'map': {'by_key': {'text': 'target_text', 'seed': 'seed'}},
                    'load_audio_node': '12',
                }},
            },
            '_example': {'type': 'comfy_workflow'},
        },
    }, ensure_ascii=False), encoding='utf-8')
    return config


def test_engines_api_lists_and_switches_active(tmp_path: Path) -> None:
    '''GET 列出引擎（跳過底線範例、含能力與 doctor）；POST 切換 active 並保留註解鍵。'''
    config = _engines_config(tmp_path)
    client = TestClient(create_app(CsvStore(tmp_path), engines_config_path=config))

    payload = client.get('/api/engines').json()
    names = [entry['name'] for entry in payload['engines']]
    assert names == ['qwen3_comfy', 'demo_tts'], '底線開頭的範例不得列出'
    assert payload['active_engine'] == 'qwen3_comfy'
    demo = payload['engines'][1]
    assert demo['capabilities']['ref_clone'] is True and demo['capabilities']['voice_design'] is False
    assert all(item['status'] == 'pass' for item in demo['doctor'] if 'mapping' in item['message'] or '驗證' in item['message'])

    switched = client.post('/api/engines/active', json={'name': 'demo_tts'})
    assert switched.status_code == 200
    assert switched.json()['active_engine'] == 'demo_tts'
    saved = json.loads(config.read_text(encoding='utf-8'))
    assert saved['active_engine'] == 'demo_tts'
    assert saved['_說明'] == '測試用註解，必須被保留'

    rejected = client.post('/api/engines/active', json={'name': 'ghost'})
    assert rejected.status_code == 422
    assert '未註冊' in rejected.json()['message']


def test_plan_reports_engine_mismatch(tmp_path: Path) -> None:
    '''profile 的 engine 與 active 不符→plan 回報警告（缺欄視為舊版 Qwen3）。'''
    script_rows = [
        {'line_id': 'L1', 'character_id': 'A', 'text': 'x', 'emotion': 'calm', 'take_count': '1'},
        {'line_id': 'L2', 'character_id': 'B', 'text': 'y', 'emotion': 'calm', 'take_count': '1'},
    ]
    profile_rows = [
        {'character_id': 'A', 'profile_id': 'A_P', 'ref_audio_path': 'a.wav', 'ref_text': '', 'language': 'Chinese', 'engine': 'other_tts'},
        {'character_id': 'B', 'profile_id': 'B_P', 'ref_audio_path': 'b.wav', 'ref_text': '', 'language': 'Chinese'},
    ]

    plan = build_production_plan(tmp_path, script_rows, profile_rows)

    assert plan['active_engine'] == 'indextts_25'
    assert plan['engine_mismatches'] == [
        {'character_id': 'A', 'profile_engine': 'other_tts', 'active_engine': 'indextts_25'},
        {'character_id': 'B', 'profile_engine': 'qwen3_comfy', 'active_engine': 'indextts_25'},
    ]


def test_audio_files_whitelist(tmp_path: Path) -> None:
    '''audio-files 只列白名單資料夾內音訊檔；穿越回 400。'''
    (tmp_path / 'out' / 'production' / 'A').mkdir(parents=True)
    (tmp_path / 'out' / 'production' / 'A' / 'x.wav').write_bytes(b'wav')
    (tmp_path / 'out' / 'production' / 'A' / 'skip.txt').write_bytes(b'txt')
    (tmp_path / 'data').mkdir()
    client = TestClient(create_app(CsvStore(tmp_path)))

    from webui.security import PathSecurity
    client_secure = TestClient(create_app(CsvStore(tmp_path), path_guard=PathSecurity(tmp_path)))

    payload = client_secure.get('/api/audio-files', params={'root': 'out'}).json()
    assert payload['files'] == ['out/production/A/x.wav']

    assert client_secure.get('/api/audio-files', params={'root': '..'}).status_code == 400


def test_old_voice_profiles_without_engine_column_still_readable(tmp_path: Path) -> None:
    '''additive 回歸：v1.1 的 voice_profiles.csv（無 engine 欄）直接可讀，engine 補空字串。'''
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / 'voice_profiles.csv').write_text(
        'character_id,profile_id,ref_audio_path,ref_text,language\n'
        'A,A_P,out/a.wav,你好,Chinese\n',
        encoding='utf-8-sig',
    )
    store = CsvStore(tmp_path)

    rows = store.read('voice_profiles')

    assert rows == [{
        'character_id': 'A', 'profile_id': 'A_P', 'ref_audio_path': 'out/a.wav',
        'ref_text': '你好', 'language': 'Chinese', 'engine': '', 'ref_source': 'candidate',
    }]

    client = TestClient(create_app(store))
    assert client.get('/api/csv/voice_profiles').status_code == 200


def test_manifest_append_respects_old_header_and_new_gets_engine(tmp_path: Path, monkeypatch) -> None:
    '''舊 manifest（無 engine 欄）追加不錯位；新 manifest 建檔即含 engine 欄。'''
    old_manifest = tmp_path / 'old_manifest.csv'
    old_manifest.write_text(
        'created_at,voice_id,character_id,candidate,voice_design_prompt,audition_text,output_path,source_output,status\n',
        encoding='utf-8-sig',
    )
    monkeypatch.setattr(design, 'MANIFEST_CSV', old_manifest)
    design.write_manifest({'voice_id': '1', 'character_id': 'A'}, 1, 'out/x.wav', 'src.flac', 'generated_comfy', 'demo_tts')

    with old_manifest.open('r', encoding='utf-8-sig', newline='') as file:
        rows = list(csv.reader(file))
    assert len(rows[0]) == 9 and 'engine' not in rows[0]
    assert len(rows[1]) == 9, '舊檔追加不得多出欄位（避免錯位）'

    new_manifest = tmp_path / 'new_manifest.csv'
    monkeypatch.setattr(design, 'MANIFEST_CSV', new_manifest)
    design.write_manifest({'voice_id': '1', 'character_id': 'A'}, 1, 'out/x.wav', 'src.flac', 'generated_comfy', 'demo_tts')

    with new_manifest.open('r', encoding='utf-8-sig', newline='') as file:
        parsed = list(csv.DictReader(file))
    assert parsed[0]['engine'] == 'demo_tts'
