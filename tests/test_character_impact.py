'''驗證角色影響預覽統計與進行中任務守門。'''

from __future__ import annotations

import csv
import sys
import wave
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.scan import AudioScanner
from webui.security import PathSecurity


def _wav(path: Path) -> None:
    '''建立可被 soundfile 掃描的短 wav。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(b'\x00\x00' * 80)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    '''以 UTF-8 BOM 寫入不屬於 CsvStore schema 的輔助 CSV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _prepare(tmp_path: Path) -> tuple[TestClient, JobManager]:
    '''建立含兩角色、選定 take、final 匯出與歷史紀錄的隔離專案。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {'voice_id': '1', 'character_id': 'A', 'voice_design_prompt': '甲', 'audition_text': '一', 'audition_count': '1'},
            {'voice_id': '', 'character_id': '', 'voice_design_prompt': '', 'audition_text': '二', 'audition_count': '1'},
            {'voice_id': '2', 'character_id': 'B', 'voice_design_prompt': '乙', 'audition_text': '三', 'audition_count': '1'},
        ],
    )
    store.write(
        'voice_selection',
        [
            {'character_id': 'A', 'selected_candidate_path': 'out/voice_design_candidates/A/1_A_sample01_candidate01.wav', 'ref_text': '一', 'language': 'Chinese', 'profile_id': 'A_PROFILE_001'},
        ],
    )
    store.write(
        'voice_profiles',
        [
            {'character_id': 'A', 'profile_id': 'A_PROFILE_001', 'ref_audio_path': 'out/voice_design_candidates/A/1_A_sample01_candidate01.wav', 'ref_text': '一', 'language': 'Chinese', 'engine': 'qwen3_comfy'},
        ],
    )
    store.write(
        'script',
        [
            {'line_id': 'S01', 'character_id': 'A', 'text': '正式一', 'emotion': 'calm', 'take_count': '1'},
            {'line_id': 'S02', 'character_id': 'A', 'text': '正式二', 'emotion': 'calm', 'take_count': '1'},
            {'line_id': 'S03', 'character_id': 'B', 'text': '正式三', 'emotion': 'calm', 'take_count': '1'},
        ],
    )

    _wav(tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample01_candidate01.wav')
    _wav(tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample02_candidate01.wav')
    _wav(tmp_path / 'out' / 'voice_design_candidates' / 'B' / '2_B_sample01_candidate01.wav')
    _wav(tmp_path / 'out' / 'production' / 'A' / 'S01_A_calm_take01.wav')
    _wav(tmp_path / 'out' / 'production' / 'A' / 'S02_A_calm_take01.wav')
    _wav(tmp_path / 'out' / 'production' / 'B' / 'S03_B_calm_take01.wav')
    _wav(tmp_path / 'out' / 'final' / 'A' / 'S02_A_calm_take01.wav')

    _write_csv(
        tmp_path / 'data' / 'take_selection.csv',
        ['line_id', 'character_id', 'selected_take_path', 'note'],
        [
            {'line_id': 'S01', 'character_id': 'A', 'selected_take_path': 'out/production/A/S01_A_calm_take01.wav', 'note': ''},
        ],
    )
    _write_csv(
        tmp_path / 'logs' / 'voice_design_manifest.csv',
        ['character_id', 'status'],
        [{'character_id': 'A', 'status': 'generated'}, {'character_id': 'B', 'status': 'generated'}],
    )
    _write_csv(
        tmp_path / 'logs' / 'production_manifest.csv',
        ['character_id', 'status'],
        [
            {'character_id': 'A', 'status': 'generated'},
            {'character_id': 'A', 'status': 'generated'},
        ],
    )
    _write_csv(
        tmp_path / 'logs' / 'errors.csv',
        ['character_id', 'error'],
        [{'character_id': 'A', 'error': '歷史錯誤'}],
    )
    comfy_input = tmp_path / 'comfy-input'
    _wav(comfy_input / 'A_PROFILE_001_deadbeef.wav')
    manager = JobManager(tmp_path)
    client = TestClient(
        create_app(
            store=store,
            scanner=AudioScanner(tmp_path),
            path_guard=PathSecurity(tmp_path),
            manager=manager,
            comfy_input_dir=comfy_input,
        )
    )
    return client, manager


def test_character_impact_counts_files_csv_history_and_readonly_hints(tmp_path: Path) -> None:
    '''影響預覽應逐項呈現角色檔案、受保護 take、CSV 與不刪歷史。'''
    client, _ = _prepare(tmp_path)

    response = client.get('/api/character/A/impact')

    assert response.status_code == 200
    payload = response.json()
    assert payload['character_id'] == 'A'
    assert payload['candidates']['count'] == 2
    assert payload['production']['count'] == 2
    assert payload['production']['protected_count'] == 2
    assert {item['in_take_selection'] for item in payload['production']['items']} == {False, True}
    assert {item['exported_final'] for item in payload['production']['items']} == {False, True}
    assert payload['ref_audio'] == {
        'path': 'out/voice_design_candidates/A/1_A_sample01_candidate01.wav',
        'source': 'candidate',
        'profile_id': 'A_PROFILE_001',
        'exists': True,
        'related_upload_count': 0,
        'related_uploads': [],
    }
    assert payload['csv_rows'] == {
        'voice_design': 2,
        'voice_selection': 1,
        'voice_profiles': 1,
        'script': 2,
    }
    assert payload['history']['voice_design_manifest'] == 1
    assert payload['history']['production_manifest'] == 2
    assert payload['history']['manifest_total'] == 3
    assert payload['history']['errors'] == 1
    assert len(payload['comfy_input_copies']) == 1
    assert Path(payload['comfy_input_copies'][0]).name == 'A_PROFILE_001_deadbeef.wav'


def test_character_impact_returns_409_for_related_running_or_queued_job(tmp_path: Path) -> None:
    '''production 執行中與 voice_design 排隊中都應擋住涉及角色。'''
    client, manager = _prepare(tmp_path)
    manager._job.update({'state': 'running', 'type': 'production', 'character_id': ''})

    running = client.get('/api/character/A/impact')

    assert running.status_code == 409
    assert '請先等待或取消任務' in running.json()['message']
    manager._job.update({'state': 'queued', 'type': 'voice_design', 'character_id': ''})

    queued = client.get('/api/character/A/impact')

    assert queued.status_code == 409
    manager._job.update({'state': 'running', 'type': 'production', 'character_id': '其他角色'})
    unrelated = client.get('/api/character/A/impact')
    assert unrelated.status_code == 200
