"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

import csv

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from webui.csv_store import csv_store
from webui.dependencies import WebUIDependencies
from webui.services.logs import query_log_rows


def register_log_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    @router.get('/api/logs/{name}')
    def api_logs(
        name: str,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=50, ge=1, le=500),
        character_id: str = Query(default=''),
        status: str = Query(default=''),
        q: str = Query(default=''),
        sort_by: str = Query(default=''),
        sort_dir: str = Query(default='asc'),
        line_id: str = Query(default=''),
        voice_id: str = Query(default=''),
    ) -> JSONResponse:
        '''伺服器端查詢 manifest 與 errors，避免前端一次載入完整檔案。'''
        target_store = store or csv_store
        try:
            payload = query_log_rows(
                target_store.root_dir, name, offset, limit,
                character_id, status, q, sort_by, sort_dir,
                line_id, voice_id,
            )
        except KeyError as error:
            return JSONResponse(status_code=404, content={'message': str(error)})
        except (OSError, csv.Error) as error:
            return JSONResponse(
                status_code=500,
                content={'message': f'讀取紀錄失敗：{error}'},
            )
        return JSONResponse(payload)
