'''驗證角色整體刪除、範圍勾選、manifest 不動與不覆寫還原。'''

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.projects import ProjectStore
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.trash import TrashManager
from webui_source import read_webui_source
from production_batches import ProductionBatchStore


def _wav(path: Path, marker: bytes = b'\x00\x00') -> None:
    '''建立可掃描且內容可區分的短 wav。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(marker * 80)


def _write_log(path: Path, rows: list[dict[str, str]]) -> None:
    '''建立角色歷史 manifest。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=['character_id', 'status', 'output_path'])
        writer.writeheader()
        writer.writerows(rows)


def _sha(path: Path) -> str:
    '''計算測試檔 SHA-256。'''
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _prepare(tmp_path: Path) -> tuple[TestClient, CsvStore, TrashManager, dict[str, Path]]:
    '''建立 A／B 兩角色與 A 的候選、成品、final、upload ref。'''
    store = CsvStore(tmp_path)
    design_rows = [
        {'voice_id': '1', 'character_id': 'A', 'voice_design_prompt': '甲', 'audition_text': '一', 'audition_count': '1'},
        {'voice_id': '', 'character_id': '', 'voice_design_prompt': '', 'audition_text': '二', 'audition_count': '1'},
        {'voice_id': '2', 'character_id': 'B', 'voice_design_prompt': '乙', 'audition_text': '三', 'audition_count': '1'},
    ]
    store.write('voice_design', design_rows)
    store.write(
        'voice_selection',
        [
            {'character_id': 'A', 'selected_candidate_path': 'out/voice_design_candidates/A/1_A_sample01_candidate01.wav', 'ref_text': '一', 'language': 'Chinese', 'profile_id': 'A_PROFILE'},
            {'character_id': 'B', 'selected_candidate_path': 'out/voice_design_candidates/B/2_B_sample01_candidate01.wav', 'ref_text': '三', 'language': 'Chinese', 'profile_id': 'B_PROFILE'},
        ],
    )
    store.write(
        'voice_profiles',
        [
            {'character_id': 'A', 'profile_id': 'A_PROFILE', 'ref_audio_path': 'data/ref_audio/A_deadbeef.wav', 'ref_text': '一', 'language': 'Chinese', 'engine': 'qwen3_comfy', 'ref_source': 'upload'},
            {'character_id': 'B', 'profile_id': 'B_PROFILE', 'ref_audio_path': 'out/voice_design_candidates/B/2_B_sample01_candidate01.wav', 'ref_text': '三', 'language': 'Chinese', 'engine': 'qwen3_comfy', 'ref_source': 'candidate'},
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

    paths = {
        'candidate_a1': tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample01_candidate01.wav',
        'candidate_a2': tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample02_candidate01.wav',
        'candidate_b': tmp_path / 'out' / 'voice_design_candidates' / 'B' / '2_B_sample01_candidate01.wav',
        'production_a1': tmp_path / 'out' / 'production' / 'A' / 'S01_A_calm_take01.wav',
        'production_a2': tmp_path / 'out' / 'production' / 'A' / 'S02_A_calm_take01.wav',
        'production_b': tmp_path / 'out' / 'production' / 'B' / 'S03_B_calm_take01.wav',
        'final_a': tmp_path / 'out' / 'final' / 'A' / 'S01_A_calm_take01.wav',
        'ref_a': tmp_path / 'data' / 'ref_audio' / 'A_deadbeef.wav',
    }
    for index, path in enumerate(paths.values(), start=1):
        _wav(path, index.to_bytes(2, 'little'))

    _write_log(
        tmp_path / 'logs' / 'voice_design_manifest.csv',
        [{'character_id': 'A', 'status': 'generated', 'output_path': 'out/a.wav'}],
    )
    _write_log(
        tmp_path / 'logs' / 'production_manifest.csv',
        [
            {'character_id': 'A', 'status': 'generated', 'output_path': 'out/p1.wav'},
            {'character_id': 'A', 'status': 'generated', 'output_path': 'out/p2.wav'},
        ],
    )
    _write_log(
        tmp_path / 'logs' / 'errors.csv',
        [{'character_id': 'A', 'status': 'failed', 'output_path': 'out/error.wav'}],
    )
    manager = JobManager(tmp_path)
    trash = TrashManager(tmp_path)
    projects = ProjectStore(tmp_path)
    project = projects.create_project('角色測試專案')
    projects.move_character('A', project['project_id'], valid_character_ids=['A', 'B'])
    client = TestClient(
        create_app(
            store=store,
            scanner=AudioScanner(tmp_path),
            path_guard=PathSecurity(tmp_path),
            manager=manager,
            trash_store=trash,
            projects_store=projects,
            comfy_input_dir=tmp_path / 'comfy-input',
        )
    )
    return client, store, trash, paths


def test_delete_all_and_restore_preserve_manifests_and_everything(tmp_path: Path) -> None:
    '''預設全選應移走 A 全部範圍，還原後檔案與核心 CSV 完整回復。'''
    client, store, trash, paths = _prepare(tmp_path)
    manifest_paths = [
        tmp_path / 'logs' / 'voice_design_manifest.csv',
        tmp_path / 'logs' / 'production_manifest.csv',
        tmp_path / 'logs' / 'errors.csv',
    ]
    manifest_hashes = [_sha(path) for path in manifest_paths]

    before_candidates = client.get('/api/scan/candidates?with_hash=true').json()
    before_production = client.get('/api/scan/production?with_hash=true').json()
    assert any(group['character_id'] == 'A' for group in before_candidates['groups'])
    assert any(group['character_id'] == 'A' for group in before_production['groups'])

    deleted = client.post('/api/character/A/delete', json={})

    assert deleted.status_code == 200
    payload = deleted.json()
    assert payload['moved_files'] == 6
    assert payload['removed_csv_rows'] == 6
    assert payload['membership_removed'] is True
    project_store_id = ProjectStore(tmp_path).read()['projects'][0]['project_id']
    assert payload['project_id'] == project_store_id
    assert ProjectStore(tmp_path).membership(ProjectStore(tmp_path).read(), 'A') is None
    assert payload['cache_invalidated'] is True
    assert all(not paths[key].exists() for key in paths if key != 'candidate_b' and key != 'production_b')
    assert paths['candidate_b'].exists() and paths['production_b'].exists()
    assert [row['character_id'] for row in store.read('voice_profiles')] == ['B']
    assert [row['line_id'] for row in store.read('script')] == ['S03']
    assert [row['character_id'] for row in store.read('voice_design')] == ['B']
    assert [_sha(path) for path in manifest_paths] == manifest_hashes
    assert not any(
        group['character_id'] == 'A'
        for group in client.get('/api/scan/candidates').json()['groups']
    )
    assert not any(
        group['character_id'] == 'A'
        for group in client.get('/api/scan/production').json()['groups']
    )
    assert not any(
        item['character_id'] == 'A'
        for item in client.get('/api/production/plan').json()['items']
    )
    hash_cache = json.loads(
        (tmp_path / 'logs' / '.hash_cache.json').read_text(encoding='utf-8')
    )
    assert not any(f'{os.sep}A{os.sep}' in key for key in hash_cache)
    assert any(f'{os.sep}B{os.sep}' in key for key in hash_cache)

    batch_dir = trash.trash_root / payload['batch_id']
    manifest = json.loads((batch_dir / 'trash_manifest.json').read_text(encoding='utf-8'))
    assert manifest['metadata']['character_id'] == 'A'
    assert manifest['metadata']['project_id'] == project_store_id
    assert manifest['metadata']['scopes'] == payload['scopes']
    assert len(manifest['csv_rows']) == 6

    restored = client.post(f"/api/trash/{payload['batch_id']}/restore")

    assert restored.status_code == 200
    report = restored.json()
    assert report['state'] == 'restored'
    assert report['character_id'] == 'A'
    assert report['membership_restored'] is True
    assert report['target_project_id'] == project_store_id
    assert ProjectStore(tmp_path).membership(ProjectStore(tmp_path).read(), 'A') == project_store_id
    assert report['cache_invalidated'] is True
    assert len(report['restored_files']) == 6
    assert len(report['csv_inserted']) == 6
    assert all(path.exists() for path in paths.values())
    assert [row['character_id'] for row in store.read('voice_design')] == ['A', '', 'B']
    assert [row['line_id'] for row in store.read('script')] == ['S01', 'S02', 'S03']
    assert [_sha(path) for path in manifest_paths] == manifest_hashes
    assert any(
        group['character_id'] == 'A'
        for group in client.get('/api/scan/candidates').json()['groups']
    )
    assert any(
        group['character_id'] == 'A'
        for group in client.get('/api/scan/production').json()['groups']
    )
    assert any(
        item['character_id'] == 'A'
        for item in client.get('/api/production/plan').json()['items']
    )


def test_open_batch_blocks_delete_then_closed_state_round_trips_with_character(
    tmp_path: Path,
) -> None:
    '''未關閉取代必須阻擋；取消後完整刪除會封存 batch 並在角色復原時接回。'''
    client, store, trash, paths = _prepare(tmp_path)
    batch_store = ProductionBatchStore(tmp_path)
    created = batch_store.create(
        {
            'batch_id': 'PB_DELETE_LIFECYCLE',
            'line_id': 'S01',
            'character_id': 'A',
            'mode': 'replace',
            'status': 'replacement_incomplete',
            'old_active_paths': [
                paths['production_a1'].relative_to(tmp_path).as_posix(),
                paths['production_a2'].relative_to(tmp_path).as_posix(),
            ],
            'successful_new_paths': [
                paths['production_a1'].relative_to(tmp_path).as_posix(),
            ],
            'reserved_take_numbers': [2],
        }
    )

    impact = client.get('/api/character/A/impact')
    blocked = client.post('/api/character/A/delete', json={})

    assert impact.status_code == 200
    assert impact.json()['production_batches'] == {
        'total_count': 1,
        'open_count': 1,
        'closed_count': 0,
        'blocking': True,
        'old_snapshot_count': 2,
        'successful_new_count': 1,
        'items': [
            {
                'batch_id': 'PB_DELETE_LIFECYCLE',
                'mode': 'replace',
                'status': 'replacement_incomplete',
                'line_id': 'S01',
            }
        ],
    }
    assert blocked.status_code == 409
    assert blocked.json()['code'] == 'open_production_batch'
    assert all(path.exists() for path in paths.values())
    assert any(row['character_id'] == 'A' for row in store.read('script'))
    assert not trash.trash_root.exists()

    batch_store.cancel(str(created['batch_id']))
    deleted = client.post('/api/character/A/delete', json={})

    assert deleted.status_code == 200
    assert deleted.json()['detached_production_batches'] == 1
    assert ProductionBatchStore(tmp_path).list(character_id='A') == []
    manifest_path = (
        trash.trash_root / deleted.json()['batch_id'] / 'trash_manifest.json'
    )
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    archived = manifest['metadata']['production_batches']
    assert len(archived) == 1
    assert archived[0]['batch_id'] == 'PB_DELETE_LIFECYCLE'
    assert archived[0]['status'] == 'cancelled'

    restored = client.post(f"/api/trash/{deleted.json()['batch_id']}/restore")

    assert restored.status_code == 200
    assert restored.json()['production_batches']['restored'] == [
        'PB_DELETE_LIFECYCLE'
    ]
    restarted = ProductionBatchStore(tmp_path).get('PB_DELETE_LIFECYCLE')
    assert restarted['character_id'] == 'A'
    assert restarted['status'] == 'cancelled'
    assert all(path.exists() for path in paths.values())
    assert any(row['character_id'] == 'A' for row in store.read('script'))


def test_corrupt_batch_state_blocks_character_impact_and_delete_with_error_log(
    tmp_path: Path,
) -> None:
    '''batch JSON 損壞時不得猜測角色可刪，並須把阻擋原因寫入 errors.csv。'''
    client, store, _trash, paths = _prepare(tmp_path)
    batch_path = tmp_path / 'data' / 'production_batches.json'
    batch_path.write_text('{broken', encoding='utf-8')
    (tmp_path / 'logs' / 'errors.csv').write_text(
        'created_at,stage,error,traceback\n',
        encoding='utf-8-sig',
    )

    impact = client.get('/api/character/A/impact')
    deleted = client.post('/api/character/A/delete', json={})

    assert impact.status_code == 500
    assert deleted.status_code == 500
    assert all(path.exists() for path in paths.values())
    assert any(row['character_id'] == 'A' for row in store.read('script'))
    error_log = (tmp_path / 'logs' / 'errors.csv').read_text(encoding='utf-8-sig')
    assert '無法確認角色的 production batch 狀態' in error_log


def test_restore_conflicts_never_overwrite_and_keep_items_in_trash(tmp_path: Path) -> None:
    '''原位同名與 CSV 列鍵衝突需略過，其他項目仍正常還原。'''
    client, store, trash, paths = _prepare(tmp_path)
    deleted = client.post('/api/character/A/delete', json={}).json()
    occupied = paths['candidate_a1']
    occupied.parent.mkdir(parents=True, exist_ok=True)
    occupied.write_bytes(b'occupied')
    rows = store.read('script')
    rows.append({'line_id': 'S01', 'character_id': 'X', 'text': '占用列', 'emotion': '', 'take_count': '1'})
    store.write('script', rows)

    restored = client.post(f"/api/trash/{deleted['batch_id']}/restore")

    assert restored.status_code == 200
    report = restored.json()
    assert report['state'] == 'partially_restored'
    assert occupied.read_bytes() == b'occupied'
    assert any(item['path'].endswith('candidate01.wav') for item in report['file_conflicts'])
    assert any(item['identity_key']['value'] == 'S01' for item in report['csv_skipped'])
    rows_by_id = {row['line_id']: row for row in store.read('script')}
    assert rows_by_id['S01']['text'] == '占用列'
    assert rows_by_id['S02']['text'] == '正式二'
    manifest = json.loads(
        (trash.trash_root / deleted['batch_id'] / 'trash_manifest.json').read_text(encoding='utf-8')
    )
    conflict = next(item for item in manifest['files'] if item['source_relative_path'].endswith('candidate01.wav'))
    assert conflict['status'] == 'conflict'
    assert (trash.trash_root / conflict['trash_relative_path']).is_file()


def test_partial_scope_ref_and_profile_leaves_other_character_data(tmp_path: Path) -> None:
    '''只刪 ref_and_profile 時不得動候選、成品、設計列或台詞列。'''
    client, store, trash, paths = _prepare(tmp_path)
    scopes = {
        'candidates': False,
        'production': False,
        'ref_and_profile': True,
        'script_rows': False,
        'design_rows': False,
    }

    response = client.post('/api/character/A/delete', json=scopes)

    assert response.status_code == 200
    payload = response.json()
    assert payload['moved_files'] == 1
    assert payload['removed_csv_rows'] == 1
    assert payload['membership_removed'] is False
    assert ProjectStore(tmp_path).membership(ProjectStore(tmp_path).read(), 'A') == payload['project_id']
    assert not paths['ref_a'].exists()
    assert paths['candidate_a1'].exists()
    assert paths['production_a1'].exists()
    assert any(row['character_id'] == 'A' for row in store.read('voice_design'))
    assert any(row['character_id'] == 'A' for row in store.read('script'))
    assert all(row['character_id'] != 'A' for row in store.read('voice_profiles'))
    manifest = json.loads(
        (trash.trash_root / payload['batch_id'] / 'trash_manifest.json').read_text(encoding='utf-8')
    )
    assert manifest['files'][0]['source_relative_path'] == 'data/ref_audio/A_deadbeef.wav'


def test_delete_failure_restores_project_membership_and_core_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''回收站批次建立失敗時，membership 與已刪核心列都必須回復。'''
    client, store, trash, paths = _prepare(tmp_path)
    projects = ProjectStore(tmp_path)
    project_id = projects.membership(projects.read(), 'A')

    def fail_trash(*_args: object, **_kwargs: object) -> dict[str, object]:
        '''模擬音訊尚未搬移前的回收站寫入失敗。'''
        raise OSError('模擬回收站失敗')

    monkeypatch.setattr(trash, 'move_to_trash', fail_trash)

    response = client.post('/api/character/A/delete', json={})

    assert response.status_code == 500
    assert projects.membership(projects.read(), 'A') == project_id
    assert any(row['character_id'] == 'A' for row in store.read('voice_design'))
    assert any(row['character_id'] == 'A' for row in store.read('script'))
    assert all(path.exists() for path in paths.values())


def test_restore_returns_to_archived_project_or_unassigned_if_project_missing(
    tmp_path: Path,
) -> None:
    '''還原優先回封存原專案；原專案刪除後則安全回到未分類。'''
    client, _store, _trash, _paths = _prepare(tmp_path)
    projects = ProjectStore(tmp_path)
    project_id = projects.membership(projects.read(), 'A')
    assert project_id

    first_delete = client.post('/api/character/A/delete', json={}).json()
    projects.set_archived(project_id, True)
    archived_restore = client.post(
        f"/api/trash/{first_delete['batch_id']}/restore"
    )

    assert archived_restore.status_code == 200
    assert archived_restore.json()['target_project_id'] == project_id
    assert projects.membership(projects.read(), 'A') == project_id

    projects.set_archived(project_id, False)
    second_delete = client.post('/api/character/A/delete', json={}).json()
    projects.delete_empty_project(project_id)
    missing_restore = client.post(
        f"/api/trash/{second_delete['batch_id']}/restore"
    )

    assert missing_restore.status_code == 200
    assert missing_restore.json()['target_project_id'] is None
    assert projects.membership(projects.read(), 'A') is None


def test_delete_character_reanchors_next_shared_voice_id_and_undo_restores_format(tmp_path: Path) -> None:
    '''API 刪除提供繼承 voice_id 的角色時不得 500，undo 後原列格式需一致。'''
    client, store, _trash, _paths = _prepare(tmp_path)
    original = [
        {'voice_id': '5', 'character_id': 'A', 'voice_design_prompt': '甲', 'audition_text': '一', 'audition_count': '1'},
        {'voice_id': '', 'character_id': '', 'voice_design_prompt': '', 'audition_text': '二', 'audition_count': '1'},
        {'voice_id': '', 'character_id': 'B', 'voice_design_prompt': '乙', 'audition_text': '三', 'audition_count': '1'},
    ]
    store.write('voice_design', original)

    deleted = client.post('/api/character/A/delete', json={})

    assert deleted.status_code == 200
    remaining = store.read('voice_design')
    assert remaining == [
        {'voice_id': '5', 'character_id': 'B', 'voice_design_prompt': '乙', 'audition_text': '三', 'audition_count': '1'},
    ]

    restored = client.post(f"/api/trash/{deleted.json()['batch_id']}/restore")

    assert restored.status_code == 200
    assert store.read('voice_design') == original


def test_character_card_delete_ui_has_impact_scopes_and_undo() -> None:
    '''角色卡應以選單開影響預覽，並把 batch 還原接到 Toast 復原。'''
    html = read_webui_source()

    for marker in (
        'data-char-menu-trigger',
        'data-char-delete',
        'character-delete-dialog',
        'data-delete-scope="candidates"',
        'data-delete-scope="production"',
        'data-delete-scope="ref_and_profile"',
        'data-delete-scope="script_rows"',
        'data-delete-scope="design_rows"',
        '/api/character/${encodeURIComponent(character)}/impact',
        '/api/character/${encodeURIComponent(character)}/delete',
        '/api/trash/${encodeURIComponent(batchId)}/restore',
        'label: "復原"',
        '已定案或匯出',
        '未關閉生成批次',
        'production_batches?.blocking',
        '完成或取消這些批次',
    ):
        assert marker in html
