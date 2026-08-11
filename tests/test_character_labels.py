'''驗證角色顯示名稱只影響展示層，並可隨完整角色刪除安全還原。'''

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.character_rename import CharacterRenameError, CharacterRenamer
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.projects import ProjectStore
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.trash import TrashManager
from production_batches import ProductionBatchStore
from production_takes import ProductionTakeIndex


def _sha256(path: Path) -> str:
    '''計算檔案雜湊，確認改名不會觸碰核心流程資料。'''
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _client(tmp_path: Path) -> tuple[TestClient, CsvStore]:
    '''建立只有角色 A 的隔離 API client。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {
                'voice_id': '1',
                'character_id': 'A',
                'voice_design_prompt': '自然',
                'audition_text': '測試',
                'audition_count': '1',
            }
        ],
    )
    store.write(
        'voice_selection',
        [
            {
                'character_id': 'A',
                'selected_candidate_path': '',
                'ref_text': '測試',
                'language': 'Chinese',
                'profile_id': 'A_PROFILE_001',
            }
        ],
    )
    store.write('voice_profiles', [])
    store.write(
        'script',
        [
            {
                'line_id': 'S01',
                'character_id': 'A',
                'text': '正式台詞',
                'emotion': '',
                'take_count': '1',
            }
        ],
    )
    manager = JobManager(tmp_path)
    trash = TrashManager(tmp_path)
    client = TestClient(
        create_app(
            store=store,
            scanner=AudioScanner(tmp_path),
            path_guard=PathSecurity(tmp_path),
            manager=manager,
            trash_store=trash,
            comfy_input_dir=tmp_path / 'comfy-input',
        )
    )
    return client, store


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    '''建立測試用輔助 CSV，欄位取所有列的聯集。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(dict.fromkeys(key for row in rows for key in row))
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict[str, str]]:
    '''讀回測試用輔助 CSV。'''
    with path.open('r', encoding='utf-8-sig', newline='') as file:
        return [dict(row) for row in csv.DictReader(file)]


def test_character_rename_syncs_core_audio_paths_profiles_and_logs(tmp_path: Path) -> None:
    '''總覽改名要同步所有核心角色鍵與索引，音訊只搬移且位元不變。'''
    client, store = _client(tmp_path)
    projects = ProjectStore(tmp_path)
    project = projects.create_project('故事專案')
    projects.move_character('A', project['project_id'], valid_character_ids=['A'])
    candidate = tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample01_candidate01.wav'
    production = tmp_path / 'out' / 'production' / 'A' / 'S01_A__take01.wav'
    candidate.parent.mkdir(parents=True)
    production.parent.mkdir(parents=True)
    candidate.write_bytes(b'candidate-audio')
    production.write_bytes(b'production-audio')
    candidate_hash = _sha256(candidate)
    production_hash = _sha256(production)
    candidate_mtime = candidate.stat().st_mtime_ns
    production_mtime = production.stat().st_mtime_ns

    selection = store.read('voice_selection')
    selection[0]['selected_candidate_path'] = candidate.relative_to(tmp_path).as_posix()
    store.write('voice_selection', selection)
    store.write(
        'voice_profiles',
        [
            {
                'character_id': 'A',
                'profile_id': 'A_PROFILE_001',
                'ref_audio_path': candidate.relative_to(tmp_path).as_posix(),
                'ref_text': '測試',
                'language': 'Chinese',
                'engine': 'qwen3_comfy',
                'ref_source': 'candidate',
            }
        ],
    )
    _write_csv(
        tmp_path / 'logs' / 'voice_design_manifest.csv',
        [{'character_id': 'A', 'output_path': str(candidate)}],
    )
    _write_csv(
        tmp_path / 'logs' / 'production_manifest.csv',
        [
            {
                'character_id': 'A',
                'profile_id': 'A_PROFILE_001',
                'output_path': str(production),
                'ref_audio_path': candidate.relative_to(tmp_path).as_posix(),
            }
        ],
    )

    renamed = client.put(
        '/api/character/A/display-name',
        json={'display_name': '艾莉絲'},
    )

    assert renamed.status_code == 200
    payload = renamed.json()
    assert payload['previous_character_id'] == 'A'
    assert payload['character_id'] == '艾莉絲'
    assert payload['moved_audio'] == 2
    assert payload['legacy_repair'] is False
    assert payload['path_map'] == {
        'out/production/A/S01_A__take01.wav': 'out/production/艾莉絲/S01_艾莉絲__take01.wav',
        'out/voice_design_candidates/A/1_A_sample01_candidate01.wav': (
            'out/voice_design_candidates/艾莉絲/1_艾莉絲_sample01_candidate01.wav'
        ),
    }

    assert store.read('voice_design')[0]['character_id'] == '艾莉絲'
    selection_row = store.read('voice_selection')[0]
    profile_row = store.read('voice_profiles')[0]
    assert selection_row['character_id'] == '艾莉絲'
    assert selection_row['profile_id'] == '艾莉絲_PROFILE_001'
    assert profile_row['character_id'] == '艾莉絲'
    assert profile_row['profile_id'] == '艾莉絲_PROFILE_001'
    assert store.read('script')[0]['character_id'] == '艾莉絲'
    assert projects.membership(projects.read(), '艾莉絲') == project['project_id']
    assert projects.membership(projects.read(), 'A') is None
    assert not store.path('character_labels').exists()

    moved_candidate = tmp_path / payload['path_map'][candidate.relative_to(tmp_path).as_posix()]
    moved_production = tmp_path / payload['path_map'][production.relative_to(tmp_path).as_posix()]
    assert not candidate.exists()
    assert not production.exists()
    assert _sha256(moved_candidate) == candidate_hash
    assert _sha256(moved_production) == production_hash
    assert moved_candidate.stat().st_mtime_ns == candidate_mtime
    assert moved_production.stat().st_mtime_ns == production_mtime
    assert selection_row['selected_candidate_path'] == moved_candidate.relative_to(tmp_path).as_posix()
    assert profile_row['ref_audio_path'] == moved_candidate.relative_to(tmp_path).as_posix()

    design_log = _read_csv(tmp_path / 'logs' / 'voice_design_manifest.csv')[0]
    production_log = _read_csv(tmp_path / 'logs' / 'production_manifest.csv')[0]
    assert design_log['character_id'] == '艾莉絲'
    assert design_log['output_path'] == str(moved_candidate)
    assert production_log['character_id'] == '艾莉絲'
    assert production_log['profile_id'] == '艾莉絲_PROFILE_001'
    assert production_log['output_path'] == str(moved_production)
    assert production_log['ref_audio_path'] == moved_candidate.relative_to(tmp_path).as_posix()


def test_character_rename_updates_batch_state_and_trash_restore_across_restart(
    tmp_path: Path,
) -> None:
    '''改名要同步未完成批次與既有 trash 來源，重啟後仍從新角色路徑復原。'''
    client, store = _client(tmp_path)
    active = tmp_path / 'out' / 'production' / 'A' / 'S01_A_unknown_take11.wav'
    trashed = tmp_path / 'out' / 'production' / 'A' / 'S01_A_unknown_take12.wav'
    active.parent.mkdir(parents=True)
    active.write_bytes(b'active-take-11')
    trashed.write_bytes(b'trashed-take-12')
    trash = TrashManager(tmp_path)
    trash_manifest = trash.move_to_trash(
        [trashed],
        action_type='files',
        safe_name='A',
        metadata={
            'character_id': 'A',
            'profile_id': 'A_PROFILE_001',
        },
    )
    original_trash_path = trash_manifest['files'][0]['trash_relative_path']
    batch_store = ProductionBatchStore(tmp_path)
    batch_store.create(
        {
            'batch_id': 'PB_RENAME_RESTART',
            'line_id': 'S01',
            'character_id': 'A',
            'profile_id': 'A_PROFILE_001',
            'safe_name': 'A',
            'mode': 'replace',
            'status': 'replacement_incomplete',
            'requested_count': 1,
            'reserved_take_numbers': [13],
            'line_snapshot': {
                'line_id': 'S01',
                'character_id': 'A',
                'profile_id': 'A_PROFILE_001',
            },
            'old_active_paths': [active.relative_to(tmp_path).as_posix()],
            'old_active_files': [
                {
                    'relative_path': active.relative_to(tmp_path).as_posix(),
                    'absolute_path': str(active),
                }
            ],
            'successful_new_paths': [active.relative_to(tmp_path).as_posix()],
            'trash_recovery_required': [trashed.relative_to(tmp_path).as_posix()],
            'takes': [
                {
                    'take_number': 13,
                    'status': 'failed',
                    'output_path': '',
                }
            ],
        }
    )

    renamed = client.put(
        '/api/character/A/display-name',
        json={'display_name': '艾莉絲'},
    )

    assert renamed.status_code == 200
    assert renamed.json()['changed_rows']['data/production_batches.json'] == 1
    assert renamed.json()['rewritten_trash_manifests'] == 1
    moved_active = (
        tmp_path / 'out' / 'production' / '艾莉絲' / 'S01_艾莉絲_unknown_take11.wav'
    )
    fresh_batch = ProductionBatchStore(tmp_path).get('PB_RENAME_RESTART')
    assert moved_active.read_bytes() == b'active-take-11'
    assert fresh_batch['character_id'] == '艾莉絲'
    assert fresh_batch['profile_id'] == '艾莉絲_PROFILE_001'
    assert fresh_batch['line_snapshot']['character_id'] == '艾莉絲'
    assert fresh_batch['old_active_paths'] == [
        'out/production/艾莉絲/S01_艾莉絲_unknown_take11.wav'
    ]
    assert fresh_batch['old_active_files'][0]['absolute_path'] == str(moved_active)
    assert fresh_batch['successful_new_paths'] == [
        'out/production/艾莉絲/S01_艾莉絲_unknown_take11.wav'
    ]
    assert fresh_batch['trash_recovery_required'] == [
        'out/production/艾莉絲/S01_艾莉絲_unknown_take12.wav'
    ]

    trash_path = (
        trash.trash_root / trash_manifest['batch_id'] / 'trash_manifest.json'
    )
    rewritten_trash = json.loads(trash_path.read_text(encoding='utf-8'))
    assert rewritten_trash['metadata']['character_id'] == '艾莉絲'
    assert rewritten_trash['metadata']['profile_id'] == '艾莉絲_PROFILE_001'
    assert rewritten_trash['safe_name'] == '艾莉絲'
    assert rewritten_trash['files'][0]['source_relative_path'] == (
        'out/production/艾莉絲/S01_艾莉絲_unknown_take12.wav'
    )
    assert rewritten_trash['files'][0]['trash_relative_path'] == original_trash_path
    assert (trash.trash_root / original_trash_path).read_bytes() == b'trashed-take-12'

    restored = client.post(f"/api/trash/{trash_manifest['batch_id']}/restore")

    restored_take = (
        tmp_path / 'out' / 'production' / '艾莉絲' / 'S01_艾莉絲_unknown_take12.wav'
    )
    assert restored.status_code == 200
    assert restored_take.read_bytes() == b'trashed-take-12'
    assert not trashed.exists()
    line_plan = ProductionTakeIndex(tmp_path, store.read('script')).line_plan(
        store.read('script')[0]
    )
    assert line_plan.active_take_numbers == (11, 12)
    assert line_plan.historical_max_take == 13
    assert line_plan.next_take_number == 14


def test_character_rename_rolls_back_batch_state_when_trash_manifest_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''trash manifest 最後寫入失敗時，批次、核心列與 active 音訊需一起回復。'''
    _client_instance, store = _client(tmp_path)
    active = tmp_path / 'out' / 'production' / 'A' / 'S01_A__take07.wav'
    archived = tmp_path / 'out' / 'production' / 'A' / 'S01_A__take08.wav'
    active.parent.mkdir(parents=True)
    active.write_bytes(b'active-before-rollback')
    archived.write_bytes(b'trash-before-rollback')
    trash = TrashManager(tmp_path)
    trash_manifest = trash.move_to_trash(
        [archived],
        action_type='files',
        safe_name='A',
        metadata={'character_id': 'A'},
    )
    batch_store = ProductionBatchStore(tmp_path)
    batch_store.create(
        {
            'batch_id': 'PB_RENAME_ROLLBACK',
            'line_id': 'S01',
            'character_id': 'A',
            'mode': 'replace',
            'status': 'replacement_incomplete',
            'old_active_paths': [active.relative_to(tmp_path).as_posix()],
            'reserved_take_numbers': [9],
        }
    )
    original_core = {
        table: store.read(table)
        for table in ('voice_design', 'voice_selection', 'voice_profiles', 'script')
    }
    original_batches = batch_store.read()
    trash_path = (
        trash.trash_root / trash_manifest['batch_id'] / 'trash_manifest.json'
    )
    original_trash = trash_path.read_bytes()

    def fail_manifest_apply(_rewrites: object) -> int:
        '''模擬跨 manifest 交易在最後一步失敗。'''
        raise OSError('模擬 trash manifest 寫入失敗')

    monkeypatch.setattr(trash, 'apply_manifest_rewrites', fail_manifest_apply)

    with pytest.raises(CharacterRenameError) as error:
        CharacterRenamer(
            tmp_path,
            store,
            batch_store=batch_store,
            trash=trash,
        ).rename('A', '艾莉絲')

    assert error.value.code == 'rename_failed'
    assert active.read_bytes() == b'active-before-rollback'
    assert not (
        tmp_path / 'out' / 'production' / '艾莉絲' / 'S01_艾莉絲__take07.wav'
    ).exists()
    assert batch_store.read() == original_batches
    assert trash_path.read_bytes() == original_trash
    assert {
        table: store.read(table)
        for table in original_core
    } == original_core


def test_character_rename_dry_run_does_not_change_files_or_rows(tmp_path: Path) -> None:
    '''dry-run 只回報搬移與同步數量，不得寫 CSV 或搬動音訊。'''
    client, store = _client(tmp_path)
    candidate = tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample01_candidate01.wav'
    candidate.parent.mkdir(parents=True)
    candidate.write_bytes(b'candidate-audio')
    before = {name: _sha256(store.path(name)) for name in ('voice_design', 'voice_selection', 'script')}

    response = client.put(
        '/api/character/A/display-name',
        json={'display_name': '艾莉絲', 'dry_run': True},
    )

    assert response.status_code == 200
    assert response.json()['dry_run'] is True
    assert response.json()['moved_audio'] == 1
    assert candidate.exists()
    assert {name: _sha256(store.path(name)) for name in before} == before
    assert not store.path('character_labels').exists()


def test_legacy_display_alias_repairs_partially_renamed_character(tmp_path: Path) -> None:
    '''舊版別名配合部分手動改表時，自動完成剩餘同步並移除別名。'''
    client, store = _client(tmp_path)
    design = store.read('voice_design')
    design[0]['character_id'] = 'B'
    store.write('voice_design', design)
    selection = store.read('voice_selection')
    selection[0]['character_id'] = 'B'
    selection[0]['selected_candidate_path'] = (
        'out/voice_design_candidates/A/1_A_sample01_candidate01.wav'
    )
    store.write('voice_selection', selection)
    store.write(
        'voice_profiles',
        [
            {
                'character_id': 'B',
                'profile_id': 'A_PROFILE_001',
                'ref_audio_path': 'out/voice_design_candidates/A/1_A_sample01_candidate01.wav',
                'ref_text': '測試',
                'language': 'Chinese',
                'engine': 'qwen3_comfy',
                'ref_source': 'candidate',
            }
        ],
    )
    store.write(
        'character_labels',
        [{'character_id': 'A', 'display_name': 'B', 'updated_at': '2026-07-27T00:00:00+00:00'}],
    )
    source = tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample01_candidate01.wav'
    historical = tmp_path / 'out' / 'voice_design_candidates' / 'B' / '9_B_sample01_candidate01.wav'
    source.parent.mkdir(parents=True)
    historical.parent.mkdir(parents=True)
    source.write_bytes(b'newer-character')
    historical.write_bytes(b'historical-target')

    response = client.put('/api/character/A/display-name', json={'display_name': 'B'})

    assert response.status_code == 200
    assert response.json()['legacy_repair'] is True
    assert all(
        row['character_id'] == 'B'
        for table in ('voice_design', 'voice_selection', 'voice_profiles', 'script')
        for row in store.read(table)
        if row.get('character_id')
    )
    assert store.read('voice_selection')[0]['profile_id'] == 'B_PROFILE_001'
    assert store.read('voice_profiles')[0]['profile_id'] == 'B_PROFILE_001'
    assert store.read('character_labels') == []
    assert not source.exists()
    assert historical.read_bytes() == b'historical-target'
    assert (
        tmp_path / 'out' / 'voice_design_candidates' / 'B' / '1_B_sample01_candidate01.wav'
    ).read_bytes() == b'newer-character'


def test_rename_rejects_existing_character_and_audio_collision(tmp_path: Path) -> None:
    '''沒有舊版別名不得合併既有角色；修復模式也不得覆寫同名音訊。'''
    client, store = _client(tmp_path)
    script = store.read('script')
    script.append(
        {'line_id': 'S02', 'character_id': 'B', 'text': '另一句', 'emotion': '', 'take_count': '1'}
    )
    store.write('script', script)
    before = _sha256(store.path('script'))

    existing = client.put('/api/character/A/display-name', json={'display_name': 'B'})

    assert existing.status_code == 409
    assert existing.json()['code'] == 'target_exists'
    assert _sha256(store.path('script')) == before

    store.write(
        'character_labels',
        [{'character_id': 'A', 'display_name': 'B', 'updated_at': '2026-07-27T00:00:00+00:00'}],
    )
    source = tmp_path / 'out' / 'voice_design_candidates' / 'A' / '1_A_sample01_candidate01.wav'
    target = tmp_path / 'out' / 'voice_design_candidates' / 'B' / '1_B_sample01_candidate01.wav'
    source.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True)
    source.write_bytes(b'source')
    target.write_bytes(b'target')

    collision = client.put('/api/character/A/display-name', json={'display_name': 'B'})

    assert collision.status_code == 409
    assert collision.json()['code'] == 'audio_file_exists'
    assert source.read_bytes() == b'source'
    assert target.read_bytes() == b'target'
    assert _sha256(store.path('script')) == before


def test_character_rename_validates_name_and_unknown_character(tmp_path: Path) -> None:
    '''空白、控制字元與不存在角色都不得啟動重新命名。'''
    client, store = _client(tmp_path)

    empty = client.put('/api/character/A/display-name', json={'display_name': '   '})
    hidden = client.put('/api/character/A/display-name', json={'display_name': '名稱\n換行'})
    missing = client.put('/api/character/Z/display-name', json={'display_name': '不存在'})

    assert empty.status_code == 422
    assert hidden.status_code == 422
    assert missing.status_code == 404
    assert store.read('voice_design')[0]['character_id'] == 'A'


def test_character_rename_rolls_back_when_project_membership_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''projects.json 同步失敗時，核心 CSV 與已搬音訊都必須回到原角色。'''
    _client_instance, store = _client(tmp_path)
    projects = ProjectStore(tmp_path)
    project = projects.create_project('回復測試')
    projects.move_character('A', project['project_id'], valid_character_ids=['A'])
    candidate = (
        tmp_path
        / 'out'
        / 'voice_design_candidates'
        / 'A'
        / '1_A_sample01_candidate01.wav'
    )
    candidate.parent.mkdir(parents=True)
    candidate.write_bytes(b'rollback-audio')
    original_core = {
        table: store.path(table).read_bytes()
        for table in ('voice_design', 'voice_selection', 'voice_profiles', 'script')
    }

    def fail_membership(_old_name: str, _new_name: str) -> bool:
        '''模擬專案 membership 原子寫入失敗。'''
        raise OSError('模擬 projects.json 寫入失敗')

    monkeypatch.setattr(projects, 'replace_character_id', fail_membership)

    with pytest.raises(CharacterRenameError) as error:
        CharacterRenamer(tmp_path, store, projects).rename('A', '艾莉絲')

    assert error.value.code == 'rename_failed'
    assert candidate.read_bytes() == b'rollback-audio'
    assert not (candidate.parent.parent / '艾莉絲').exists()
    assert {
        table: store.path(table).read_bytes()
        for table in original_core
    } == original_core
    assert projects.membership(projects.read(), 'A') == project['project_id']


def test_full_delete_and_restore_include_display_name(tmp_path: Path) -> None:
    '''舊版別名仍會跟隨完整角色刪除進回收站並可還原。'''
    client, store = _client(tmp_path)
    store.write(
        'character_labels',
        [
            {
                'character_id': 'A',
                'display_name': '艾莉絲',
                'updated_at': '2026-07-27T00:00:00+00:00',
            }
        ],
    )

    deleted = client.post('/api/character/A/delete', json={})

    assert deleted.status_code == 200
    assert deleted.json()['removed_csv_rows'] == 4
    assert store.read('character_labels') == []

    restored = client.post(f"/api/trash/{deleted.json()['batch_id']}/restore")

    assert restored.status_code == 200
    assert store.read('character_labels')[0]['display_name'] == '艾莉絲'
