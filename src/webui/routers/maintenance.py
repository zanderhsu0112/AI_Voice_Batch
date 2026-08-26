"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

import csv
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from webui.csv_store import csv_store
from webui.dependencies import ROOT_DIR, WebUIDependencies
from webui.jobs import JobManager, job_manager
from webui.security import UnsafePathError
from webui.trash import TrashError
from webui.services.audio_trash import (
    AudioTrashOperationError,
    AudioTrashRequestError,
    AudioTrashService,
)


def register_trash_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    active_job_manager = dependencies.active_job_manager
    active_trash_manager = dependencies.active_trash_manager
    def audio_trash_service() -> AudioTrashService:
        '''建立單檔與批次端點共用的安全回收服務。'''
        target_store = dependencies.store
        guard = dependencies.guard
        return AudioTrashService(
            store=target_store,
            guard=guard,
            trash=dependencies.active_trash_manager(),
            scanner=dependencies.character_scanner(),
            manager=dependencies.active_job_manager(),
        )
    @router.get('/api/trash')
    def api_trash_list() -> JSONResponse:
        '''回傳回收站容量、batch 摘要與檔案明細。'''
        try:
            return JSONResponse(active_trash_manager().list_batches())
        except (TrashError, UnsafePathError, OSError) as error:
            return JSONResponse(status_code=500, content={'message': f'讀取回收站失敗：{error}'})

    @router.post('/api/trash/{batch_id}/purge')
    def api_trash_purge(batch_id: str, payload: dict[str, Any]) -> JSONResponse:
        '''永久刪除單一 batch；API 也要求明確確認字串。'''
        if payload.get('confirmation') != '永久刪除':
            return JSONResponse(status_code=422, content={'message': '請先完成永久刪除的雙重確認'})
        try:
            return JSONResponse(active_trash_manager().purge_batch(batch_id))
        except (TrashError, UnsafePathError, OSError) as error:
            message = f'永久刪除回收站項目失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=400, content={'message': message})

    @router.post('/api/trash/clear')
    def api_trash_clear(payload: dict[str, Any]) -> JSONResponse:
        '''永久清空全部 batch；只有確認字串完全等於「清空」才執行。'''
        if payload.get('confirmation') != '清空':
            return JSONResponse(status_code=422, content={'message': '請輸入「清空」後再執行'})
        try:
            return JSONResponse(active_trash_manager().clear_all())
        except (TrashError, UnsafePathError, OSError) as error:
            message = f'清空回收站失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

    @router.post('/api/audio/trash')
    def api_audio_trash(payload: dict[str, Any]) -> JSONResponse:
        '''把候選或成品單檔移入當日回收 batch，並先執行引用守門。'''
        raw_path = str(payload.get('path') or '').strip()
        confirm_selected = payload.get('confirm_selected', False)
        if not isinstance(confirm_selected, bool):
            return JSONResponse(status_code=422, content={'message': 'confirm_selected 必須是布林值'})
        try:
            result = audio_trash_service().trash_single(
                raw_path,
                confirm_selected=confirm_selected,
            )
        except AudioTrashOperationError as error:
            message = str(error)
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})
        if not result['moved']:
            skipped = result['skipped'][0] if result['skipped'] else {
                'reason': 'invalid_path',
                'message': '音訊路徑無效',
            }
            if skipped['reason'] == 'profile_reference':
                return JSONResponse(
                    status_code=409,
                    content={
                        'code': 'profile_ref',
                        'characters': skipped.get('characters', []),
                        'message': skipped['message'],
                    },
                )
            if skipped['reason'] == 'take_selected':
                return JSONResponse(
                    status_code=409,
                    content={
                        'code': 'take_selected',
                        'requires_confirmation': True,
                        'message': '此檔已列入 take_selection；再次確認後仍可移至回收站',
                    },
                )
            return JSONResponse(status_code=400, content={'message': skipped['message']})
        return JSONResponse(
            {
                'batch_id': result['batch_id'],
                'path': result['moved'][0],
                'in_take_selection': result['in_take_selection'],
                'cache_invalidated': result['cache_invalidated'],
            }
        )

    @router.post('/api/audio/trash/batch')
    def api_audio_trash_batch(payload: dict[str, Any]) -> JSONResponse:
        '''逐項驗證後，把所有合法音檔移入同一個可復原回收 batch。'''
        try:
            raw_paths = AudioTrashService.validate_batch_payload(payload)
            result = audio_trash_service().trash_batch(raw_paths)
        except AudioTrashRequestError as error:
            return JSONResponse(status_code=error.status_code, content={'message': str(error)})
        except AudioTrashOperationError as error:
            message = str(error)
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})
        return JSONResponse(result)


def register_storage_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    manager = dependencies.manager_override
    active_job_manager = dependencies.active_job_manager
    active_storage_reporter = dependencies.active_storage_reporter
    active_trash_manager = dependencies.active_trash_manager
    @router.get('/api/storage/report')
    def api_storage_report() -> JSONResponse:
        '''儲存空間盤點（唯讀）：各消耗點大小、可回收量、外部快取；不刪除任何檔案。'''
        try:
            result = active_storage_reporter().report()
        except OSError as error:
            return storage_error_response('儲存盤點失敗', error)
        return JSONResponse(result)

    def storage_error_response(action: str, error: object) -> JSONResponse:
        '''將儲存維護失敗寫入 errors.csv，並回傳一致的 500 訊息。'''
        target_store = store or csv_store
        target_manager = manager or (
            job_manager
            if target_store.root_dir == ROOT_DIR
            else JobManager(target_store.root_dir)
        )
        message = f'{action}：{error}'
        target_manager.write_webui_error(message)
        return JSONResponse(status_code=500, content={'message': message})

    @router.post('/api/storage/reclaim/caches')
    def api_storage_reclaim_caches() -> JSONResponse:
        '''B0：清可再生快取（非音訊，直接刪）；下次掃描自動重建。'''
        try:
            result = active_storage_reporter().clear_caches()
        except OSError as error:
            return storage_error_response('清理快取失敗', error)
        if result.get('errors'):
            target_store = store or csv_store
            target_manager = manager or (
                job_manager
                if target_store.root_dir == ROOT_DIR
                else JobManager(target_store.root_dir)
            )
            target_manager.write_webui_error(
                '清理快取部分失敗：' + '；'.join(str(item) for item in result['errors'])
            )
        return JSONResponse(result)

    @router.post('/api/storage/reclaim/test-workspace')
    def api_storage_reclaim_test_workspace(
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''輪替 .tmp 測試工作區：保留最近 keep 份快照，其餘直接刪（不經回收站）。

        直接刪除的依據見 AGENTS.md 紅線例外——.tmp 內音訊是 pytest 合成素材，
        不進 manifest、不屬生成史；範圍守門由 storage.prune_test_workspace() 負責。
        '''
        keep = 3
        if payload is not None and payload.get('keep') is not None:
            raw = payload.get('keep')
            if not isinstance(raw, int) or isinstance(raw, bool) or raw < 0:
                return JSONResponse(
                    status_code=422, content={'message': 'keep 必須是 0 以上的整數'}
                )
            keep = raw
        try:
            result = active_storage_reporter().prune_test_workspace(keep=keep)
        except (ValueError, OSError) as error:
            return storage_error_response('輪替測試工作區失敗', error)
        if result.get('errors'):
            target_store = store or csv_store
            target_manager = manager or (
                job_manager
                if target_store.root_dir == ROOT_DIR
                else JobManager(target_store.root_dir)
            )
            target_manager.write_webui_error(
                '輪替測試工作區部分失敗：'
                + '；'.join(str(item) for item in result['errors'])
            )
        return JSONResponse(result)

    @router.post('/api/storage/reclaim/candidates')
    def api_storage_reclaim_candidates(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''B2：把未選用候選逐角色移入回收站；使用中候選保護、未定音角色略過、忙碌角色跳過。'''
        character_ids: list[str] | None = None
        if payload is not None and payload.get('character_ids') is not None:
            raw = payload.get('character_ids')
            if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
                return JSONResponse(
                    status_code=422, content={'message': 'character_ids 必須是字串陣列'}
                )
            character_ids = raw
        target_manager = active_job_manager()
        try:
            result = active_storage_reporter().reclaim_candidates(
                active_trash_manager(),
                character_ids=character_ids,
                is_busy=target_manager.involves_character,
            )
        except (TrashError, UnsafePathError, OSError) as error:
            return storage_error_response('回收候選失敗', error)
        return JSONResponse(result)

    @router.post('/api/storage/reclaim/clone-previews')
    def api_storage_reclaim_clone_previews() -> JSONResponse:
        '''B3：把克隆試聽暫存 wav 移入回收站；preview_log.csv 保留。'''
        try:
            result = active_storage_reporter().reclaim_clone_previews(active_trash_manager())
        except (TrashError, UnsafePathError, OSError) as error:
            return storage_error_response('回收克隆試聽失敗', error)
        return JSONResponse(result)

    @router.post('/api/storage/reclaim/orphan-refs')
    def api_storage_reclaim_orphan_refs(
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''B4：把無任何 profile 引用的上傳 ref 移入回收站。'''
        raw_paths = None if payload is None else payload.get('paths')
        if (
            not isinstance(raw_paths, list)
            or not raw_paths
            or not all(isinstance(path, str) and path.strip() for path in raw_paths)
        ):
            return JSONResponse(
                status_code=422,
                content={'message': 'paths 必須是非空路徑字串陣列'},
            )
        try:
            result = active_storage_reporter().reclaim_orphan_refs(
                active_trash_manager(),
                paths=raw_paths,
            )
        except (TrashError, UnsafePathError, OSError, UnicodeError, csv.Error) as error:
            return storage_error_response('回收孤兒參考音檔失敗', error)
        return JSONResponse(result)
