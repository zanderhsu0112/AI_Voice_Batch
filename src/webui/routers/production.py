"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import run_pipeline
from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import WebUIDependencies
from webui.jobs import JobConflictError, JobPayloadError
from webui.services.production_batches import (
    ProductionBatchRequestError,
    ProductionBatchService,
)
from webui.services.production_plan import build_production_plan
from webui.services.production_queue import (
    ProductionQueueRequestError,
    ProductionQueueService,
)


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

    @router.get('/api/production/batches')
    def api_production_batches(line_id: str = '') -> JSONResponse:
        '''列出持久化 generation batch，讓 reload／restart 後可恢復 UI 狀態。'''
        target_store = store or csv_store
        service = ProductionBatchService(
            store=target_store,
            manager=dependencies.active_job_manager(),
            trash_manager=dependencies.active_trash_manager(),
        )
        try:
            batches = service.list(line_id=line_id)
        except Exception as error:
            dependencies.active_job_manager().write_webui_error(
                f'讀取 production batches 失敗：{error}'
            )
            return JSONResponse(status_code=500, content={'message': str(error)})
        return JSONResponse({'batches': batches})

    @router.post('/api/production/batches')
    async def api_start_production_batch(
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''建立單句 append batch；普通 production job API 的補缺語意保持不變。'''
        target_store = store or csv_store
        manager = dependencies.active_job_manager()
        service = ProductionBatchService(
            store=target_store,
            manager=manager,
            trash_manager=dependencies.active_trash_manager(),
        )
        try:
            started = await service.start(payload or {})
        except ProductionBatchRequestError as error:
            return JSONResponse(
                status_code=error.status_code,
                content={'message': str(error)},
            )
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        except FileNotFoundError as error:
            return JSONResponse(status_code=404, content={'message': str(error)})
        except (JobConflictError, JobPayloadError) as error:
            return JSONResponse(status_code=409, content={'message': str(error)})
        except Exception as error:
            manager.write_webui_error(f'啟動 production batch 失敗：{error}')
            return JSONResponse(status_code=500, content={'message': str(error)})
        return JSONResponse(
            status_code=202,
            content={'batch': started.batch, 'job': started.job},
        )

    @router.post('/api/production/batches/{batch_id}/complete')
    async def api_complete_production_replacement(
        batch_id: str,
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''補完同一 replacement 的失敗 reservation；全數成功後才回收舊 snapshot。'''
        target_store = store or csv_store
        manager = dependencies.active_job_manager()
        service = ProductionBatchService(
            store=target_store,
            manager=manager,
            trash_manager=dependencies.active_trash_manager(),
        )
        try:
            started = await service.complete_replacement(batch_id, payload or {})
        except ProductionBatchRequestError as error:
            return JSONResponse(status_code=error.status_code, content={'message': str(error)})
        except (JobConflictError, JobPayloadError) as error:
            return JSONResponse(status_code=409, content={'message': str(error)})
        except Exception as error:
            manager.write_webui_error(f'補完 production replacement 失敗：{error}')
            return JSONResponse(status_code=500, content={'message': str(error)})
        return JSONResponse(
            status_code=202 if started.job is not None else 200,
            content={'batch': started.batch, 'job': started.job},
        )

    @router.post('/api/production/batches/{batch_id}/cancel')
    def api_cancel_production_replacement(batch_id: str) -> JSONResponse:
        '''取消 pending replacement；不搬移舊檔，也保留所有成功新 takes。'''
        target_store = store or csv_store
        service = ProductionBatchService(
            store=target_store,
            manager=dependencies.active_job_manager(),
            trash_manager=dependencies.active_trash_manager(),
        )
        try:
            batch = service.cancel_replacement(batch_id)
        except ProductionBatchRequestError as error:
            return JSONResponse(status_code=error.status_code, content={'message': str(error)})
        return JSONResponse({'batch': batch})

    @router.post('/api/production/batches/{batch_id}/undo')
    def api_undo_production_replacement(batch_id: str) -> JSONResponse:
        '''沿用既有 trash restore 復原舊 takes；新版本保持 active。'''
        target_store = store or csv_store
        manager = dependencies.active_job_manager()
        service = ProductionBatchService(
            store=target_store,
            manager=manager,
            trash_manager=dependencies.active_trash_manager(),
        )
        try:
            result = service.undo_replacement(batch_id)
        except ProductionBatchRequestError as error:
            return JSONResponse(status_code=error.status_code, content={'message': str(error)})
        except Exception as error:
            manager.write_webui_error(f'復原 production replacement 舊 takes 失敗：{error}')
            return JSONResponse(status_code=500, content={'message': str(error)})
        return JSONResponse(result)

    def build_queue_service() -> ProductionQueueService:
        '''以目前 store／manager 建立待辦佇列服務。'''
        return ProductionQueueService(
            store=store or csv_store,
            manager=dependencies.active_job_manager(),
            trash_manager=dependencies.active_trash_manager(),
        )

    @router.get('/api/production/queue')
    def api_production_queue() -> JSONResponse:
        '''回傳待辦佇列現況，供台詞頁逐句顯示暫存標記。'''
        try:
            return JSONResponse(build_queue_service().state())
        except ProductionQueueRequestError as error:
            return JSONResponse(
                status_code=error.status_code, content={'message': str(error)}
            )

    @router.post('/api/production/queue')
    def api_stage_production_queue(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''排入一筆待辦；只暫存意圖，絕不啟動任何生成。'''
        try:
            entry = build_queue_service().stage(payload or {})
        except ProductionQueueRequestError as error:
            return JSONResponse(
                status_code=error.status_code, content={'message': str(error)}
            )
        return JSONResponse(status_code=201, content={'entry': entry})

    @router.delete('/api/production/queue')
    def api_clear_production_queue() -> JSONResponse:
        '''清空所有尚未執行的待辦。'''
        try:
            removed = build_queue_service().clear()
        except ProductionQueueRequestError as error:
            return JSONResponse(
                status_code=error.status_code, content={'message': str(error)}
            )
        return JSONResponse({'removed': removed})

    @router.delete('/api/production/queue/{entry_id}')
    def api_remove_production_queue_entry(entry_id: str) -> JSONResponse:
        '''移除單筆尚未執行的待辦。'''
        try:
            entry = build_queue_service().remove(entry_id)
        except ProductionQueueRequestError as error:
            return JSONResponse(
                status_code=error.status_code, content={'message': str(error)}
            )
        return JSONResponse({'entry': entry})

    @router.post('/api/production/queue/run')
    async def api_run_production_queue(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''依序執行待辦，跑完後視需要接普通補缺生成。'''
        manager = dependencies.active_job_manager()
        try:
            result = await build_queue_service().run(payload or {})
        except ProductionQueueRequestError as error:
            return JSONResponse(
                status_code=error.status_code, content={'message': str(error)}
            )
        except (JobConflictError, JobPayloadError) as error:
            return JSONResponse(status_code=409, content={'message': str(error)})
        except Exception as error:
            manager.write_webui_error(f'執行待辦佇列失敗：{error}')
            return JSONResponse(status_code=500, content={'message': str(error)})
        return JSONResponse(status_code=202, content=result)
