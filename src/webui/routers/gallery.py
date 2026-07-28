"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from webui.dependencies import WebUIDependencies
from webui.scan import audio_scanner


def register_gallery_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    scanner = dependencies.scanner_override
    @router.get('/api/scan/candidates')
    def api_scan_candidates(with_hash: bool = Query(default=False)) -> JSONResponse:
        '''掃描候選音檔；with_hash 會補算尚未快取的 sha256。'''
        target_scanner = scanner or audio_scanner
        return JSONResponse(target_scanner.scan_candidates(with_hash=with_hash))

    @router.get('/api/scan/production')
    def api_scan_production(with_hash: bool = Query(default=False)) -> JSONResponse:
        '''掃描正式成品；with_hash 會補算尚未快取的 sha256。'''
        target_scanner = scanner or audio_scanner
        return JSONResponse(target_scanner.scan_production(with_hash=with_hash))
