"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, JSONResponse

import run_pipeline
from production_batches import ProductionBatchStore
from webui.csv_store import csv_store
from webui.dependencies import INDEX_HTML, WebUIDependencies
from webui.services.logs import recent_errors
from webui.services.project_summary import character_flow_status
from webui.services.workspace_scope import character_ids_from_store


def register_system_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    active_project_store = dependencies.active_project_store
    @router.get("/")
    def index() -> FileResponse:
        """回傳單檔前端頁面。"""
        return FileResponse(INDEX_HTML, media_type="text/html")

    @router.get("/api/check")
    def api_check(server: str = Query(default="")) -> JSONResponse:
        """結構化健康檢查報告＋流程進度＋最近錯誤摘要。"""
        report = run_pipeline.collect_check_report(server or None)
        target_store = store or csv_store
        character_ids = character_ids_from_store(target_store)
        report["flow"] = character_flow_status(target_store.root_dir, target_store)
        report["recent_errors"] = recent_errors()
        report['projects'] = active_project_store().doctor(
            character_ids
        )
        report['production_batches'] = ProductionBatchStore(
            target_store.root_dir
        ).doctor(character_ids)
        return JSONResponse(report)
