'''凍結 Phase 4 拆分前的 FastAPI 路由與 OpenAPI 契約。'''

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from fastapi.routing import APIRoute, APIWebSocketRoute


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app


# Queue-Q3：新增待辦佇列端點（暫存決定、一次執行）後重新凍結。
OPENAPI_SHA256 = 'e011a23b0ba7e2516da6c0721f4a93113fa883ebdc03ce8fcd79b8d1249adfe0'

ROUTE_CONTRACT = (
    ('GET', '/', 'index'),
    ('GET', '/api/check', 'api_check'),
    ('GET', '/api/projects', 'api_projects'),
    ('POST', '/api/projects', 'api_create_project'),
    ('PATCH', '/api/projects/{project_id}', 'api_rename_project'),
    ('POST', '/api/projects/{project_id}/archive', 'api_archive_project'),
    ('POST', '/api/projects/{project_id}/unarchive', 'api_unarchive_project'),
    ('DELETE', '/api/projects/{project_id}', 'api_delete_project'),
    ('POST', '/api/projects/move-character', 'api_move_project_character'),
    ('GET', '/api/csv/{name}', 'api_get_csv'),
    ('PUT', '/api/csv/{name}', 'api_put_csv'),
    ('GET', '/api/character-labels', 'api_character_labels'),
    ('PUT', '/api/character/{name}/display-name', 'api_character_display_name'),
    ('POST', '/api/selection/ensure', 'api_selection_ensure'),
    ('POST', '/api/selection/apply', 'api_selection_apply'),
    ('GET', '/api/production/plan', 'api_production_plan'),
    ('GET', '/api/production/batches', 'api_production_batches'),
    ('POST', '/api/production/batches', 'api_start_production_batch'),
    (
        'POST',
        '/api/production/batches/{batch_id}/complete',
        'api_complete_production_replacement',
    ),
    (
        'POST',
        '/api/production/batches/{batch_id}/cancel',
        'api_cancel_production_replacement',
    ),
    (
        'POST',
        '/api/production/batches/{batch_id}/undo',
        'api_undo_production_replacement',
    ),
    ('GET', '/api/production/queue', 'api_production_queue'),
    ('POST', '/api/production/queue', 'api_stage_production_queue'),
    ('DELETE', '/api/production/queue', 'api_clear_production_queue'),
    (
        'DELETE',
        '/api/production/queue/{entry_id}',
        'api_remove_production_queue_entry',
    ),
    ('POST', '/api/production/queue/run', 'api_run_production_queue'),
    ('GET', '/api/character/{name}/impact', 'api_character_impact'),
    ('POST', '/api/character/{name}/delete', 'api_character_delete'),
    ('POST', '/api/trash/{batch_id}/restore', 'api_trash_restore'),
    ('GET', '/api/trash', 'api_trash_list'),
    ('POST', '/api/trash/{batch_id}/purge', 'api_trash_purge'),
    ('POST', '/api/trash/clear', 'api_trash_clear'),
    ('POST', '/api/audio/trash', 'api_audio_trash'),
    ('POST', '/api/audio/trash/batch', 'api_audio_trash_batch'),
    ('GET', '/api/logs/{name}', 'api_logs'),
    ('GET', '/api/settings', 'api_get_settings'),
    ('GET', '/api/engines', 'api_list_engines'),
    ('POST', '/api/engines/active', 'api_set_active_engine'),
    ('GET', '/api/audio-files', 'api_audio_files'),
    ('POST', '/api/ref_audio/upload', 'api_ref_audio_upload'),
    ('POST', '/api/profile/from_ref', 'api_profile_from_ref'),
    ('GET', '/api/app-config', 'api_get_app_config'),
    ('PUT', '/api/app-config', 'api_put_app_config'),
    ('POST', '/api/app-config/test', 'api_test_app_config'),
    ('PUT', '/api/settings', 'api_put_settings'),
    ('POST', '/api/os/open-folder', 'api_open_folder'),
    ('POST', '/api/jobs', 'api_start_job'),
    ('GET', '/api/jobs/current', 'api_current_job'),
    ('POST', '/api/jobs/current/cancel', 'api_cancel_job'),
    ('WEBSOCKET', '/ws/jobs', 'websocket_jobs'),
    ('GET', '/api/scan/candidates', 'api_scan_candidates'),
    ('GET', '/api/scan/production', 'api_scan_production'),
    ('GET', '/api/storage/report', 'api_storage_report'),
    ('POST', '/api/storage/reclaim/caches', 'api_storage_reclaim_caches'),
    (
        'POST',
        '/api/storage/reclaim/test-workspace',
        'api_storage_reclaim_test_workspace',
    ),
    ('POST', '/api/storage/reclaim/candidates', 'api_storage_reclaim_candidates'),
    (
        'POST',
        '/api/storage/reclaim/clone-previews',
        'api_storage_reclaim_clone_previews',
    ),
    (
        'POST',
        '/api/storage/reclaim/orphan-refs',
        'api_storage_reclaim_orphan_refs',
    ),
    ('GET', '/api/audio', 'api_audio'),
    ('GET', '/api/audio/download', 'api_audio_download'),
)


def _flatten_declared_routes(routes: list[object]) -> list[object]:
    '''展開 FastAPI include_router 的內部容器，保留實際宣告順序。'''
    flattened: list[object] = []
    for route in routes:
        included = getattr(route, 'original_router', None)
        if included is not None:
            flattened.extend(_flatten_declared_routes(list(included.routes)))
        else:
            flattened.append(route)
    return flattened


def test_http_and_websocket_route_contract_is_frozen() -> None:
    '''拆分期間不得改變 method、path、route name 或宣告順序。'''
    actual: list[tuple[str, str, str]] = []
    for route in _flatten_declared_routes(list(create_app().routes)):
        if isinstance(route, APIRoute):
            methods = sorted(route.methods or ())
            assert len(methods) == 1
            actual.append((methods[0], route.path, route.name))
        elif isinstance(route, APIWebSocketRoute):
            actual.append(('WEBSOCKET', route.path, route.name))

    assert tuple(actual) == ROUTE_CONTRACT


def test_openapi_schema_is_byte_stable_under_sorted_json() -> None:
    '''Router 搬移後的 request、response、status 與 operation ID 必須一致。'''
    schema = create_app().openapi()
    serialized = json.dumps(
        schema,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    )

    assert len(schema['paths']) == 51
    assert hashlib.sha256(serialized.encode('utf-8')).hexdigest() == OPENAPI_SHA256
