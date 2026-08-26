'''驗證設定 JSON 與開啟資料夾 API 的安全邊界。'''

import json
from pathlib import Path

from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.security import PathSecurity
from webui.settings import SettingsStore


def _client(tmp_path: Path, opened: list[Path]) -> TestClient:
    '''以隔離設定檔與假的檔案總管建立測試用戶端。'''
    for name in ('out', 'data', 'logs'):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    return TestClient(
        create_app(
            store=CsvStore(tmp_path),
            path_guard=PathSecurity(tmp_path),
            config_store=SettingsStore(tmp_path),
            folder_opener=opened.append,
        )
    )


def test_settings_first_read_and_update_are_persistent(tmp_path: Path) -> None:
    '''首次 GET 應建檔，PUT 後再次 GET 應讀回 server 覆寫。'''
    client = _client(tmp_path, [])

    initial = client.get('/api/settings')
    assert initial.status_code == 200
    assert initial.json()['server'] == ''
    # v1.5 L2：唯讀常數改為 "auto"（依台詞長度逐句推算），前端負責顯示文案。
    assert initial.json()['info']['max_new_tokens'] == 'auto'
    assert initial.json()['info']['voice_design_max_seconds'] == 'auto'
    assert initial.json()['info']['production_max_seconds'] == 'auto'
    config_path = tmp_path / 'webui_config.json'
    assert json.loads(config_path.read_text(encoding='utf-8')) == {
        'server': '',
        'expert_mode': False,
        'last_defaults': {'audition_count': 10, 'take_count': 3, 'emotions': []},
        'trash_auto_cleanup': {'enabled': False, 'days': 30},
        'ref_audio_trim_silence': True,
        'workspace_context': {
            'selected_project_id': '__all__',
            'selected_character_id': '',
            'expanded_project_ids': [],
            'sidebar_collapsed': False,
            'sidebar_width': 300,
            'overview_view_mode': 'card',
            'last_character_by_project': {},
        },
    }

    saved = client.put('/api/settings', json={'server': '127.0.0.1:8188'})
    assert saved.status_code == 200
    assert client.get('/api/settings').json()['server'] == '127.0.0.1:8188'
    assert not list(tmp_path.glob('.webui_config.json.*.tmp'))


def test_settings_v11_fields_roundtrip_and_legacy_file(tmp_path: Path) -> None:
    '''expert_mode 與 last_defaults 應可保存；舊版只含 server 的設定檔要能補齊預設值。'''
    client = _client(tmp_path, [])
    config_path = tmp_path / 'webui_config.json'
    config_path.write_text(json.dumps({'server': '127.0.0.1:8000'}), encoding='utf-8')

    legacy = client.get('/api/settings').json()
    assert legacy['server'] == '127.0.0.1:8000'
    assert legacy['expert_mode'] is False
    assert legacy['last_defaults'] == {'audition_count': 10, 'take_count': 3, 'emotions': []}
    assert legacy['trash_auto_cleanup'] == {'enabled': False, 'days': 30}
    assert legacy['ref_audio_trim_silence'] is True
    assert legacy['workspace_context']['selected_project_id'] == '__all__'

    saved = client.put('/api/settings', json={
        'server': '',
        'expert_mode': True,
        'last_defaults': {'audition_count': 5, 'take_count': 2, 'emotions': ['serious', ' serious ', 'dark', '']},
    })
    assert saved.status_code == 200
    persisted = client.get('/api/settings').json()
    assert persisted['expert_mode'] is True
    # 情緒清單需去重、去空白且保序。
    assert persisted['last_defaults'] == {'audition_count': 5, 'take_count': 2, 'emotions': ['serious', 'dark']}

    cleanup = client.put('/api/settings', json={
        'trash_auto_cleanup': {'enabled': True, 'days': 45},
    })
    assert cleanup.status_code == 200
    assert cleanup.json()['trash_auto_cleanup'] == {'enabled': True, 'days': 45}

    trim = client.put('/api/settings', json={'ref_audio_trim_silence': False})
    assert trim.status_code == 200
    assert trim.json()['ref_audio_trim_silence'] is False

    assert client.put('/api/settings', json={'last_defaults': {'audition_count': 0}}).status_code == 422
    assert client.put('/api/settings', json={'expert_mode': 'yes'}).status_code == 422
    assert client.put('/api/settings', json={'trash_auto_cleanup': {'enabled': True, 'days': 0}}).status_code == 422
    assert client.put('/api/settings', json={'ref_audio_trim_silence': 'no'}).status_code == 422


def test_workspace_context_roundtrip_and_validation(tmp_path: Path) -> None:
    '''工作上下文可持久化，重複展開項會去重，非法偏好則回傳 422。'''
    client = _client(tmp_path, [])
    context = {
        'selected_project_id': 'project-a',
        'selected_character_id': 'hero',
        'expanded_project_ids': ['project-a', 'project-b', 'project-a'],
        'sidebar_collapsed': True,
        'sidebar_width': 360,
        'overview_view_mode': 'list',
        'last_character_by_project': {'project-a': 'hero'},
    }

    saved = client.put('/api/settings', json={'workspace_context': context})

    assert saved.status_code == 200
    assert saved.json()['workspace_context'] == {
        **context,
        'expanded_project_ids': ['project-a', 'project-b'],
    }
    assert client.get('/api/settings').json()['workspace_context'] == saved.json()['workspace_context']

    invalid_payloads = (
        {'workspace_context': []},
        {'workspace_context': {'selected_character_id': 7}},
        {'workspace_context': {'expanded_project_ids': ['']}},
        {'workspace_context': {'sidebar_collapsed': 'yes'}},
        {'workspace_context': {'sidebar_width': 500}},
        {'workspace_context': {'overview_view_mode': 'table'}},
        {'workspace_context': {'last_character_by_project': {'project-a': ''}}},
    )
    for payload in invalid_payloads:
        assert client.put('/api/settings', json=payload).status_code == 422


def test_settings_reject_invalid_server_type(tmp_path: Path) -> None:
    '''server 非字串或含空白時不得寫入設定。'''
    client = _client(tmp_path, [])

    assert client.put('/api/settings', json={'server': 8188}).status_code == 422
    assert client.put('/api/settings', json={'server': 'bad server'}).status_code == 422


def test_open_folder_uses_whitelist_and_injected_opener(tmp_path: Path) -> None:
    '''合法資料夾交給 opener，穿越與檔案路徑皆回 400。'''
    opened: list[Path] = []
    client = _client(tmp_path, opened)

    response = client.post('/api/os/open-folder', json={'path': 'logs'})
    assert response.status_code == 200
    assert opened == [(tmp_path / 'logs').resolve()]

    assert client.post('/api/os/open-folder', json={'path': '../'}).status_code == 400
    file_path = tmp_path / 'data' / 'sample.csv'
    file_path.write_text('x', encoding='utf-8')
    assert client.post('/api/os/open-folder', json={'path': 'data/sample.csv'}).status_code == 400
