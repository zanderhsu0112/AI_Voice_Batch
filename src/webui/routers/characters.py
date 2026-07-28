"""角色名稱、影響預覽、回收與還原的 HTTP 路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from webui.dependencies import WebUIDependencies
from webui.services.character_lifecycle import (
    CharacterLifecycleService,
    LifecycleResult,
)


def _service(dependencies: WebUIDependencies) -> CharacterLifecycleService:
    """以 app factory 注入項目建立同一組角色生命週期依賴。"""
    return CharacterLifecycleService(
        store=dependencies.store,
        scanner=dependencies.character_scanner(),
        manager=dependencies.active_job_manager(),
        projects=dependencies.active_project_store(),
        trash=dependencies.active_trash_manager(),
        comfy_input_dir=dependencies.comfy_input_dir,
    )


def _response(result: LifecycleResult) -> JSONResponse:
    """把 service 結果轉成既有 JSONResponse。"""
    return JSONResponse(
        result.content,
        status_code=result.status_code,
    )


def register_character_identity_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """註冊角色名稱端點。"""

    @router.get('/api/character-labels')
    def api_character_labels() -> JSONResponse:
        '''回傳角色技術 ID 與顯示名稱對照；未命名角色由前端退回顯示技術 ID。'''
        return _response(_service(dependencies).labels())

    @router.put('/api/character/{name}/display-name')
    def api_character_display_name(
        name: str,
        payload: dict[str, Any],
    ) -> JSONResponse:
        '''完整重新命名角色，同步核心資料、索引與受控音訊路徑。'''
        return _response(_service(dependencies).rename(name, payload))


def register_character_lifecycle_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """註冊角色影響預覽、回收與還原端點。"""

    @router.get('/api/character/{name}/impact')
    def api_character_impact(name: str) -> JSONResponse:
        '''回傳角色刪除前影響預覽；相關生成任務活動中時拒絕。'''
        return _response(_service(dependencies).impact(name))

    @router.post('/api/character/{name}/delete')
    def api_character_delete(
        name: str,
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''依勾選範圍把角色音檔移入回收站、刪除核心 CSV 列並回傳 batch id。'''
        return _response(_service(dependencies).delete(name, payload))

    @router.post('/api/trash/{batch_id}/restore')
    def api_trash_restore(
        batch_id: str,
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''不覆寫地還原指定 batch，逐項回報檔案與 CSV 衝突。'''
        return _response(_service(dependencies).restore(batch_id, payload))
