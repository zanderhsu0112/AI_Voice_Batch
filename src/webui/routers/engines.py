"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from webui.dependencies import WebUIDependencies


def register_engine_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    engines_config_path = dependencies.engines_config_path
    @router.get('/api/engines')
    def api_list_engines() -> JSONResponse:
        '''列出全部已註冊引擎：active 標記、能力宣告與逐引擎 doctor（E4 引擎區）。'''
        from engines.base import EngineError
        from engines.registry import list_engines

        try:
            return JSONResponse(list_engines(config_path=engines_config_path))
        except EngineError as error:
            return JSONResponse(status_code=500, content={'message': str(error)})

    @router.post('/api/engines/active')
    def api_set_active_engine(payload: dict[str, Any]) -> JSONResponse:
        '''切換 active 引擎並寫回 config/engines.json。'''
        from engines.base import EngineError
        from engines.registry import save_active_engine

        name = str(payload.get('name') or '').strip()
        try:
            save_active_engine(name, engines_config_path)
        except EngineError as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        except OSError as error:
            return JSONResponse(status_code=500, content={'message': f'寫入引擎設定失敗：{error}'})
        return api_list_engines()
