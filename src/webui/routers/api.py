"""組裝 WebUI 各領域 API router，端點順序維持既有契約。"""

from __future__ import annotations

from fastapi import APIRouter

from webui.dependencies import WebUIDependencies
from webui.routers.audio import (
    register_audio_playback_routes,
    register_reference_audio_routes,
)
from webui.routers.characters import (
    register_character_identity_routes,
    register_character_lifecycle_routes,
)
from webui.routers.csv_data import register_csv_routes
from webui.routers.engines import register_engine_routes
from webui.routers.gallery import register_gallery_routes
from webui.routers.jobs import register_job_routes
from webui.routers.logs import register_log_routes
from webui.routers.maintenance import (
    register_storage_routes,
    register_trash_routes,
)
from webui.routers.production import register_production_routes
from webui.routers.projects import register_project_routes
from webui.routers.settings import (
    register_settings_read_routes,
    register_settings_write_routes,
)
from webui.routers.system import register_system_routes


def create_api_router(dependencies: WebUIDependencies) -> APIRouter:
    """依既有端點順序組裝所有領域路由。"""
    router = APIRouter()
    register_system_routes(router, dependencies)
    register_project_routes(router, dependencies)
    register_csv_routes(router, dependencies)
    register_character_identity_routes(router, dependencies)
    register_production_routes(router, dependencies)
    register_character_lifecycle_routes(router, dependencies)
    register_trash_routes(router, dependencies)
    register_log_routes(router, dependencies)
    register_settings_read_routes(router, dependencies)
    register_engine_routes(router, dependencies)
    register_reference_audio_routes(router, dependencies)
    register_settings_write_routes(router, dependencies)
    register_job_routes(router, dependencies)
    register_gallery_routes(router, dependencies)
    register_storage_routes(router, dependencies)
    register_audio_playback_routes(router, dependencies)
    return router
