"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import run_pipeline
from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import WebUIDependencies
from webui.services.production_plan import build_production_plan


def register_production_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    @router.post('/api/selection/ensure')
    def api_selection_ensure() -> JSONResponse:
        '''合併選音表、保留人工值，變更時透過 CsvStore 備份並原子寫入。'''
        target_store = store or csv_store
        result = run_pipeline.ensure_voice_selection(
            target_store.path('voice_design'),
            target_store.path('voice_selection'),
            write=False,
            announce=False,
        )
        try:
            saved_rows = (
                target_store.write('voice_selection', result['rows'])
                if result['changed']
                else result['rows']
            )
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        result['rows'] = saved_rows
        result['written'] = bool(result['changed'])
        return JSONResponse(result)

    @router.post('/api/selection/apply')
    def api_selection_apply(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''先確保選音表，再驗證候選；可用 character_id 只套用單一角色（一步定音）。'''
        target_store = store or csv_store
        character_id = str((payload or {}).get('character_id') or '').strip()
        ensure_result = run_pipeline.ensure_voice_selection(
            target_store.path('voice_design'),
            target_store.path('voice_selection'),
            write=False,
            announce=False,
        )
        try:
            if ensure_result['changed']:
                target_store.write('voice_selection', ensure_result['rows'])
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )

        result = run_pipeline.apply_selection(
            target_store.path('voice_design'),
            target_store.path('voice_selection'),
            target_store.path('voice_profiles'),
            target_store.root_dir,
            write=False,
            ensure=False,
            announce=False,
            character_ids={character_id} if character_id else None,
        )
        result['character_id'] = character_id
        if result['ok'] and result['applied']:
            try:
                result['profile_rows'] = target_store.write('voice_profiles', result['profile_rows'])
            except CsvValidationError as error:
                return JSONResponse(
                    status_code=422,
                    content={'errors': [issue.as_dict() for issue in error.issues]},
                )
            result['written'] = True
        return JSONResponse(result)

    @router.get('/api/production/plan')
    def api_production_plan() -> JSONResponse:
        '''回傳台詞正式生成前的 take、略過與缺 profile 預估。'''
        target_store = store or csv_store
        try:
            script_rows = target_store.read('script')
            profile_rows = target_store.read('voice_profiles')
        except FileNotFoundError as error:
            return JSONResponse(status_code=404, content={'message': str(error)})
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        return JSONResponse(build_production_plan(target_store.root_dir, script_rows, profile_rows))
