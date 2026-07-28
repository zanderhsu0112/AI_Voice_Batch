"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from webui.csv_store import csv_store
from webui.dependencies import WebUIDependencies
from webui.jobs import (
    JobConflictError,
    JobPayloadError,
    ProtectedOutputExistsError,
    UnknownJobTypeError,
)
from webui.security import UnsafePathError, path_security
from webui.services.workspace_scope import character_ids_from_store


def register_job_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    path_guard = dependencies.path_guard_override
    active_job_manager = dependencies.active_job_manager
    @router.post('/api/jobs')
    async def api_start_job(payload: dict[str, Any]) -> JSONResponse:
        '''啟動白名單任務；同時間已有任務時回 409。'''
        target_manager = active_job_manager()
        job_type = str(payload.get('type') or '').strip()
        server = str(payload.get('server') or '').strip()
        character_id = str(payload.get('character_id') or '').strip()
        options = {
            key: str(payload.get(key) or '').strip()
            for key in ('text', 'ref_path', 'ref_text', 'language', 'profile_id')
        }
        raw_character_ids = payload.get('character_ids')
        if raw_character_ids is not None:
            if (
                job_type not in {'voice_design', 'production'}
                or not isinstance(raw_character_ids, list)
                or not all(isinstance(item, str) for item in raw_character_ids)
            ):
                return JSONResponse(
                    status_code=422,
                    content={'message': 'character_ids 只可用於兩階段生成，且必須是字串陣列'},
                )
            # 專案範圍在 Web 層展開為技術角色 ID；核心生成不接收 project 物件。
            scoped_characters = list(dict.fromkeys(
                item.strip() for item in raw_character_ids if item.strip()
            ))
            valid_characters = set(character_ids_from_store(store or csv_store))
            unknown_characters = [
                character for character in scoped_characters
                if character not in valid_characters
            ]
            if not scoped_characters:
                return JSONResponse(
                    status_code=422,
                    content={'message': '目前範圍沒有可生成的角色'},
                )
            if unknown_characters:
                return JSONResponse(
                    status_code=422,
                    content={'message': f'找不到角色：{"、".join(unknown_characters)}'},
                )
            options['character_ids'] = scoped_characters
        if job_type == 'clone_preview' and options['ref_path']:
            guard = path_guard or path_security
            target_store = store or csv_store
            try:
                resolved_ref = guard.resolve_profile_ref_audio(options['ref_path'])
                options['ref_path'] = resolved_ref.relative_to(target_store.root_dir).as_posix()
            except UnsafePathError as error:
                return JSONResponse(status_code=422, content={'message': str(error)})
        try:
            snapshot = await target_manager.start(job_type, server, character_id, options)
        except (UnknownJobTypeError, JobPayloadError) as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        except (JobConflictError, ProtectedOutputExistsError) as error:
            return JSONResponse(status_code=409, content={'message': str(error)})
        return JSONResponse(snapshot)

    @router.get('/api/jobs/current')
    async def api_current_job() -> JSONResponse:
        '''回傳斷線重連所需的目前任務完整快照。'''
        target_manager = active_job_manager()
        return JSONResponse(target_manager.current())

    @router.post('/api/jobs/current/cancel')
    async def api_cancel_job() -> JSONResponse:
        '''取消目前任務；沒有活動任務時回傳現況。'''
        target_manager = active_job_manager()
        return JSONResponse(await target_manager.cancel())

    @router.websocket('/ws/jobs')
    async def websocket_jobs(websocket: WebSocket) -> None:
        '''傳送 state、log 與 progress；前端斷線後可重新連線。'''
        target_manager = active_job_manager()
        await websocket.accept()
        queue = target_manager.subscribe()
        try:
            await websocket.send_json({'type': 'state', 'job': target_manager.current()})
            while True:
                queue_task = asyncio.create_task(queue.get())
                receive_task = asyncio.create_task(websocket.receive())
                done, pending = await asyncio.wait(
                    {queue_task, receive_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                if receive_task in done:
                    incoming = receive_task.result()
                    if incoming.get('type') == 'websocket.disconnect':
                        break
                if queue_task in done:
                    await websocket.send_json(queue_task.result())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            target_manager.unsubscribe(queue)
