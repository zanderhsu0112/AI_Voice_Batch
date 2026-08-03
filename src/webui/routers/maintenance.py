"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

import csv
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import ROOT_DIR, WebUIDependencies
from webui.jobs import JobManager, job_manager
from webui.scan import audio_scanner
from webui.security import PathSecurity, UnsafePathError, path_security
from webui.storage import StorageReporter, storage_reporter
from webui.trash import TrashError, TrashManager, trash_manager
from webui.services.character_lifecycle import single_audio_dependencies
from webui.services.workspace_scope import normalized_project_path


def register_trash_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    path_guard = dependencies.path_guard_override
    trash_store = dependencies.trash_store_override
    active_job_manager = dependencies.active_job_manager
    active_trash_manager = dependencies.active_trash_manager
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
        target_store = store or csv_store
        guard = path_guard or (
            path_security
            if target_store.root_dir == ROOT_DIR
            else PathSecurity(target_store.root_dir)
        )
        try:
            audio_path = guard.resolve_audio(raw_path)
        except UnsafePathError as error:
            return JSONResponse(status_code=400, content={'message': str(error)})

        try:
            dependencies = single_audio_dependencies(target_store.root_dir, audio_path, target_store)
        except (CsvValidationError, OSError, csv.Error) as error:
            return JSONResponse(status_code=422, content={'message': f'無法檢查音檔引用：{error}'})
        if dependencies['profile_characters']:
            characters = '、'.join(dependencies['profile_characters'])
            return JSONResponse(
                status_code=409,
                content={
                    'code': 'profile_ref',
                    'characters': dependencies['profile_characters'],
                    'message': f'此檔為角色 {characters} 的參考音檔，請先更換參考音檔或刪除整個角色',
                },
            )
        if dependencies['in_take_selection'] and not confirm_selected:
            return JSONResponse(
                status_code=409,
                content={
                    'code': 'take_selected',
                    'requires_confirmation': True,
                    'message': '此檔已列入 take_selection；再次確認後仍可移至回收站',
                },
            )

        target_manager = active_job_manager()
        target_trash = trash_store or (
            trash_manager
            if target_store.root_dir == ROOT_DIR
            else TrashManager(target_store.root_dir)
        )
        try:
            manifest = target_trash.move_file_to_daily_batch(audio_path)
        except (TrashError, UnsafePathError, OSError) as error:
            message = f'移至回收站失敗：{error}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})
        return JSONResponse(
            {
                'batch_id': manifest['batch_id'],
                'path': normalized_project_path(target_store.root_dir, str(audio_path)),
                'in_take_selection': dependencies['in_take_selection'],
            }
        )


def register_storage_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    scanner = dependencies.scanner_override
    manager = dependencies.manager_override
    active_job_manager = dependencies.active_job_manager
    active_trash_manager = dependencies.active_trash_manager
    @router.get('/api/storage/report')
    def api_storage_report() -> JSONResponse:
        '''儲存空間盤點（唯讀）：各消耗點大小、可回收量、外部快取；不刪除任何檔案。'''
        target_scanner = scanner or audio_scanner
        reporter = (
            storage_reporter
            if target_scanner is audio_scanner
            else StorageReporter(target_scanner.root_dir, scanner=target_scanner)
        )
        try:
            result = reporter.report()
        except OSError as error:
            return storage_error_response('儲存盤點失敗', error)
        return JSONResponse(result)

    def active_storage_reporter() -> StorageReporter:
        '''依測試注入或正式根目錄取得盤點器（重用同一掃描器）。'''
        target_scanner = scanner or audio_scanner
        if target_scanner is audio_scanner:
            return storage_reporter
        return StorageReporter(target_scanner.root_dir, scanner=target_scanner)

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
