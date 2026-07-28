"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import WebUIDependencies
from webui.projects import ProjectsError
from webui.services.project_summary import character_flow_status
from webui.services.workspace_scope import character_ids_from_store


def register_project_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    active_project_store = dependencies.active_project_store
    active_job_manager = dependencies.active_job_manager
    def projects_error_response(error: ProjectsError) -> JSONResponse:
        '''把專案資料錯誤轉為可理解且不會靜默清空的 API 回應。'''
        if error.code == 'projects_data_invalid' or error.status_code >= 500:
            active_job_manager().write_webui_error(f'專案工作樹操作失敗：{error}')
        return JSONResponse(
            status_code=error.status_code,
            content={
                'message': str(error),
                'code': error.code,
                'issues': error.issues,
                'backups': error.backups,
                'blocking': error.code == 'projects_data_invalid',
            },
        )
    @router.get('/api/projects')
    def api_projects() -> JSONResponse:
        '''回傳專案樹、未分類角色、角色真實流程摘要與一致性問題。'''
        target_store = store or csv_store
        try:
            characters = character_ids_from_store(target_store)
            flow = character_flow_status(target_store.root_dir, target_store)
            return JSONResponse(
                active_project_store().tree_summary(characters, flow)
            )
        except ProjectsError as error:
            return projects_error_response(error)
        except (OSError, CsvValidationError) as error:
            message = f'讀取專案工作樹失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

    @router.post('/api/projects')
    def api_create_project(payload: dict[str, Any]) -> JSONResponse:
        '''建立空專案，不自動移動任何既有角色。'''
        try:
            project = active_project_store().create_project(
                str(payload.get('name') or '')
            )
            return JSONResponse({'project': project}, status_code=201)
        except ProjectsError as error:
            return projects_error_response(error)

    @router.patch('/api/projects/{project_id}')
    def api_rename_project(
        project_id: str,
        payload: dict[str, Any],
    ) -> JSONResponse:
        '''只修改專案顯示名稱，穩定 ID 與工作資料保持不變。'''
        try:
            project = active_project_store().rename_project(
                project_id,
                str(payload.get('name') or ''),
            )
            return JSONResponse({'project': project})
        except ProjectsError as error:
            return projects_error_response(error)

    @router.post('/api/projects/{project_id}/archive')
    def api_archive_project(project_id: str) -> JSONResponse:
        '''封存專案但保留全部角色 membership。'''
        try:
            return JSONResponse(
                {'project': active_project_store().set_archived(project_id, True)}
            )
        except ProjectsError as error:
            return projects_error_response(error)

    @router.post('/api/projects/{project_id}/unarchive')
    def api_unarchive_project(project_id: str) -> JSONResponse:
        '''取消封存並讓專案回到一般工作樹。'''
        try:
            return JSONResponse(
                {'project': active_project_store().set_archived(project_id, False)}
            )
        except ProjectsError as error:
            return projects_error_response(error)

    @router.delete('/api/projects/{project_id}')
    def api_delete_project(project_id: str) -> JSONResponse:
        '''只刪除空專案，不涉及角色、CSV、音訊或回收站。'''
        try:
            return JSONResponse(
                active_project_store().delete_empty_project(project_id)
            )
        except ProjectsError as error:
            return projects_error_response(error)

    @router.post('/api/projects/move-character')
    def api_move_project_character(payload: dict[str, Any]) -> JSONResponse:
        '''以同一支 API 完成選單與拖曳移動；不修改任何音訊或核心 CSV。'''
        target_store = store or csv_store
        target_project_id = payload.get('target_project_id')
        if target_project_id is not None and not isinstance(target_project_id, str):
            return JSONResponse(
                status_code=422,
                content={'message': 'target_project_id 必須是字串或 null'},
            )
        try:
            result = active_project_store().move_character(
                str(payload.get('character_id') or ''),
                target_project_id,
                valid_character_ids=character_ids_from_store(target_store),
            )
            return JSONResponse(result)
        except ProjectsError as error:
            return projects_error_response(error)
