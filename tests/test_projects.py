'''驗證專案資料層、API、一致性診斷與不觸碰核心工作資料的安全界線。'''

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.projects import (
    PROJECTS_SCHEMA_VERSION,
    ProjectStore,
    ProjectsError,
)
from production_batches import ProductionBatchStore


def _sha(path: Path) -> str:
    '''計算測試檔雜湊，確認移動角色只改 projects.json。'''
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _store_with_characters(tmp_path: Path) -> CsvStore:
    '''建立 A／B／C 三個有效角色，來源涵蓋核心資料表。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {
                'voice_id': '1',
                'character_id': 'A',
                'voice_design_prompt': '低沉',
                'audition_text': '第一句',
                'audition_count': '1',
            },
            {
                'voice_id': '',
                'character_id': '',
                'voice_design_prompt': '',
                'audition_text': '第二句',
                'audition_count': '1',
            },
        ],
    )
    store.write(
        'voice_selection',
        [
            {
                'character_id': 'B',
                'selected_candidate_path': '',
                'ref_text': '內容',
                'language': 'Chinese',
                'profile_id': 'B_PROFILE_001',
            }
        ],
    )
    store.write(
        'voice_profiles',
        [
            {
                'character_id': 'C',
                'profile_id': 'C_PROFILE_001',
                'ref_audio_path': 'data/ref_audio/c.wav',
                'ref_text': '內容',
                'language': 'Chinese',
                'engine': 'qwen3_comfy',
                'ref_source': 'upload',
            }
        ],
    )
    store.write('script', [])
    return store


def test_empty_initialization_creates_versioned_file(tmp_path: Path) -> None:
    '''缺少 projects.json 時建立空結構，不修改任何核心 CSV。'''
    projects = ProjectStore(tmp_path)

    payload = projects.read()

    assert payload == {'version': PROJECTS_SCHEMA_VERSION, 'projects': []}
    assert json.loads(projects.path.read_text(encoding='utf-8')) == payload
    assert not (tmp_path / 'data' / 'voice_design.csv').exists()


def test_create_rename_archive_and_empty_delete_keep_stable_id(tmp_path: Path) -> None:
    '''專案建立後 ID 穩定；改名與封存只改對應欄位，空專案可刪除。'''
    projects = ProjectStore(tmp_path)

    created = projects.create_project(' 冰川星球 ')
    project_id = created['project_id']
    renamed = projects.rename_project(project_id, '冰川基地')
    archived = projects.set_archived(project_id, True)
    unarchived = projects.set_archived(project_id, False)
    deleted = projects.delete_empty_project(project_id)

    assert project_id.startswith('proj_')
    assert renamed['project_id'] == project_id
    assert renamed['name'] == '冰川基地'
    assert archived['archived'] is True
    assert unarchived['archived'] is False
    assert deleted == {'project_id': project_id, 'deleted': True}
    assert projects.read()['projects'] == []


@pytest.mark.parametrize('name', ['', '  ', '未分類', '全部角色', '已封存'])
def test_project_name_validation_and_uniqueness(tmp_path: Path, name: str) -> None:
    '''空白、系統虛擬節點與不分大小寫重名都不得寫入。'''
    projects = ProjectStore(tmp_path)
    projects.create_project('Alpha')

    with pytest.raises(ProjectsError):
        projects.create_project(name)
    with pytest.raises(ProjectsError):
        projects.create_project(' alpha ')

    assert [item['name'] for item in projects.read()['projects']] == ['Alpha']


def test_move_character_between_projects_and_unassigned(tmp_path: Path) -> None:
    '''角色可由未分類移到 A、再移到 B、最後移回未分類。'''
    projects = ProjectStore(tmp_path)
    first = projects.create_project('第一專案')
    second = projects.create_project('第二專案')

    into_first = projects.move_character('A', first['project_id'], valid_character_ids=['A'])
    into_second = projects.move_character('A', second['project_id'], valid_character_ids=['A'])
    no_op = projects.move_character('A', second['project_id'], valid_character_ids=['A'])
    unassigned = projects.move_character('A', None, valid_character_ids=['A'])

    assert into_first['original_project_id'] is None
    assert into_second['original_project_id'] == first['project_id']
    assert no_op['no_op'] is True
    assert unassigned['target_project_id'] is None
    assert all(not item['character_ids'] for item in projects.read()['projects'])


def test_move_rejects_unknown_character_project_and_archived_target(tmp_path: Path) -> None:
    '''不存在角色、無效專案與封存專案都不可成為一般移動結果。'''
    projects = ProjectStore(tmp_path)
    archived = projects.create_project('封存測試')
    projects.set_archived(archived['project_id'], True)

    with pytest.raises(ProjectsError) as unknown_character:
        projects.move_character('X', archived['project_id'], valid_character_ids=['A'])
    with pytest.raises(ProjectsError) as unknown_project:
        projects.move_character('A', 'proj_missing', valid_character_ids=['A'])
    with pytest.raises(ProjectsError) as archived_target:
        projects.move_character('A', archived['project_id'], valid_character_ids=['A'])

    assert unknown_character.value.status_code == 404
    assert unknown_project.value.status_code == 404
    assert archived_target.value.code == 'archived_target'


def test_non_empty_project_cannot_be_deleted(tmp_path: Path) -> None:
    '''含角色專案回 409 語意，不會偷偷把角色變成未分類。'''
    projects = ProjectStore(tmp_path)
    project = projects.create_project('有角色')
    projects.move_character('A', project['project_id'], valid_character_ids=['A'])

    with pytest.raises(ProjectsError) as error:
        projects.delete_empty_project(project['project_id'])

    assert error.value.status_code == 409
    assert projects.membership(projects.read(), 'A') == project['project_id']


def test_duplicate_membership_is_blocking_and_never_auto_repaired(tmp_path: Path) -> None:
    '''同角色出現在多專案時正式讀取阻斷，doctor 回報且檔案原文不變。'''
    path = tmp_path / 'data' / 'projects.json'
    path.parent.mkdir(parents=True)
    payload = {
        'version': 1,
        'projects': [
            {
                'project_id': 'proj_a',
                'name': 'A 專案',
                'archived': False,
                'sort_order': 10,
                'character_ids': ['角色'],
            },
            {
                'project_id': 'proj_b',
                'name': 'B 專案',
                'archived': False,
                'sort_order': 20,
                'character_ids': ['角色'],
            },
        ],
    }
    original = json.dumps(payload, ensure_ascii=False, indent=2)
    path.write_text(original, encoding='utf-8')
    projects = ProjectStore(tmp_path)

    with pytest.raises(ProjectsError) as error:
        projects.read()
    doctor = projects.doctor(['角色'])

    assert error.value.code == 'projects_data_invalid'
    assert doctor['status'] == 'fail'
    assert any('已屬於' in item['message'] for item in doctor['issues'])
    assert path.read_text(encoding='utf-8') == original


def test_corrupt_json_reports_backups_and_keeps_formal_file(tmp_path: Path) -> None:
    '''JSON 損壞時不靜默清空，回報可用備份位置並阻斷後續寫入。'''
    projects = ProjectStore(tmp_path)
    projects.create_project('第一版')
    projects.rename_project(projects.read()['projects'][0]['project_id'], '第二版')
    projects.path.write_text('{broken', encoding='utf-8')

    with pytest.raises(ProjectsError) as error:
        projects.create_project('不得寫入')

    assert error.value.code == 'projects_data_invalid'
    assert error.value.backups
    assert projects.path.read_text(encoding='utf-8') == '{broken'


def test_orphan_membership_is_warning_and_not_auto_deleted(tmp_path: Path) -> None:
    '''不存在角色只由 doctor 警告，不擅自建立或移除 membership。'''
    projects = ProjectStore(tmp_path)
    project = projects.create_project('孤兒測試')
    payload = projects.read()
    payload['projects'][0]['character_ids'] = ['已不存在']
    projects.write(payload)

    doctor = projects.doctor(['有效角色'])

    assert doctor['status'] == 'warn'
    assert '目前不存在' in doctor['issues'][0]['message']
    assert projects.read()['projects'][0]['character_ids'] == ['已不存在']
    assert project['project_id'] == projects.read()['projects'][0]['project_id']


def test_write_creates_backup_and_is_atomic_on_replace_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''寫入前建立備份；原子替換失敗時正式檔保持原內容。'''
    import webui.projects as projects_module

    projects = ProjectStore(tmp_path)
    projects.create_project('原始')
    original = projects.path.read_bytes()
    payload = projects.read()
    payload['projects'][0]['name'] = '新名稱'
    real_replace = projects_module.os.replace

    def fail_projects_replace(source: Path, destination: Path) -> None:
        '''只讓正式 projects.json 替換失敗。'''
        if Path(destination) == projects.path:
            raise OSError('模擬原子替換失敗')
        real_replace(source, destination)

    monkeypatch.setattr(projects_module.os, 'replace', fail_projects_replace)
    with pytest.raises(OSError):
        projects.write(payload)

    assert projects.path.read_bytes() == original
    assert list((tmp_path / 'data' / 'backups').glob('projects_*.json'))
    assert not list((tmp_path / 'data').glob('.projects.*.tmp'))


def test_replace_remove_and_restore_membership_support_lifecycle(tmp_path: Path) -> None:
    '''角色改名、刪除與還原可同步同一 membership，封存原專案亦可還原。'''
    projects = ProjectStore(tmp_path)
    project = projects.create_project('生命週期')
    projects.move_character('舊名', project['project_id'], valid_character_ids=['舊名'])

    snapshot = projects.snapshot()
    assert projects.replace_character_id('舊名', '新名') is True
    assert projects.membership(projects.read(), '新名') == project['project_id']
    original_project_id = projects.remove_character('新名')
    projects.set_archived(project['project_id'], True)
    restored = projects.restore_character_membership('新名', original_project_id)

    assert restored['target_project_id'] == project['project_id']
    projects.restore_snapshot(snapshot)
    assert projects.membership(projects.read(), '舊名') == project['project_id']


def test_missing_original_project_restores_character_as_unassigned(tmp_path: Path) -> None:
    '''原專案已不存在時，角色還原到未分類而不是建立假專案。'''
    projects = ProjectStore(tmp_path)
    project = projects.create_project('稍後刪除')
    projects.delete_empty_project(project['project_id'])

    restored = projects.restore_character_membership('A', project['project_id'])

    assert restored['target_project_id'] is None
    assert projects.read()['projects'] == []


def test_projects_api_crud_move_summary_and_safety(tmp_path: Path) -> None:
    '''API 完成 CRUD 與移動，並證明 WAV、核心 CSV、manifest 全部不變。'''
    store = _store_with_characters(tmp_path)
    projects = ProjectStore(tmp_path)
    audio = tmp_path / 'out' / 'production' / 'A' / 'sample.wav'
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b'RIFF-project-tree-safety')
    manifest = tmp_path / 'logs' / 'production_manifest.csv'
    manifest.parent.mkdir(parents=True)
    manifest.write_text('character_id,status\nA,generated\n', encoding='utf-8-sig')
    batch_store = ProductionBatchStore(tmp_path)
    batch_store.create(
        {
            'batch_id': 'PB_PROJECT_SAFETY',
            'line_id': 'S01',
            'character_id': 'A',
            'mode': 'append',
            'status': 'append_completed',
            'reserved_take_numbers': [7],
            'successful_new_paths': ['out/production/A/sample.wav'],
        }
    )
    protected = [
        store.path('voice_design'),
        store.path('voice_selection'),
        store.path('voice_profiles'),
        store.path('script'),
        audio,
        manifest,
        batch_store.path,
    ]
    before = {path: _sha(path) for path in protected}
    client = TestClient(create_app(store=store, projects_store=projects))

    created = client.post('/api/projects', json={'name': '專案一'})
    assert created.status_code == 201
    project_id = created.json()['project']['project_id']
    moved = client.post(
        '/api/projects/move-character',
        json={'character_id': 'A', 'target_project_id': project_id},
    )
    tree = client.get('/api/projects')
    renamed = client.patch(f'/api/projects/{project_id}', json={'name': '專案一號'})
    archived = client.post(f'/api/projects/{project_id}/archive')
    rejected = client.post(
        '/api/projects/move-character',
        json={'character_id': 'B', 'target_project_id': project_id},
    )
    unarchived = client.post(f'/api/projects/{project_id}/unarchive')
    unassigned = client.post(
        '/api/projects/move-character',
        json={'character_id': 'A', 'target_project_id': None},
    )
    deleted = client.delete(f'/api/projects/{project_id}')

    assert moved.status_code == 200
    assert tree.status_code == 200
    assert tree.json()['projects'][0]['character_count'] == 1
    assert set(tree.json()['unassigned_character_ids']) == {'B', 'C'}
    assert renamed.json()['project']['project_id'] == project_id
    assert archived.json()['project']['archived'] is True
    assert rejected.status_code == 409
    assert unarchived.json()['project']['archived'] is False
    assert unassigned.json()['target_project_id'] is None
    assert deleted.json()['deleted'] is True
    assert {path: _sha(path) for path in protected} == before


def test_projects_api_returns_blocking_state_for_corrupt_file(tmp_path: Path) -> None:
    '''正式資料損壞時 GET API 回 409 與 blocking，不會回空樹假裝正常。'''
    store = _store_with_characters(tmp_path)
    projects = ProjectStore(tmp_path)
    projects.path.parent.mkdir(parents=True, exist_ok=True)
    projects.path.write_text('{bad', encoding='utf-8')
    client = TestClient(create_app(store=store, projects_store=projects))

    response = client.get('/api/projects')

    assert response.status_code == 409
    assert response.json()['blocking'] is True
    assert projects.path.read_text(encoding='utf-8') == '{bad'
    errors = (tmp_path / 'logs' / 'errors.csv').read_text(
        encoding='utf-8-sig'
    )
    assert '專案工作樹操作失敗' in errors
    assert 'projects.json 損壞或無法讀取' in errors
