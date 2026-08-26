from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from webui.csv_store import CsvStore, csv_store
from webui.dependencies import (
    INDEX_HTML,
    ROOT_DIR,
    WEBUI_DIR,
    WEBUI_STATIC_DIR,
    WebUIDependencies,
)
from webui.jobs import JobManager
from webui.projects import ProjectStore
from webui.ref_audio import RefAudioService
from webui.routers.api import create_api_router
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.services.audio import parse_byte_range
from webui.services.production_plan import build_production_plan
from webui.services.production_queue import ProductionQueueService
from webui.services.project_summary import (
    character_flow_status as _character_flow_status,
)
from webui.settings import SettingsStore
from webui.trash import TrashManager


def character_flow_status(
    root_dir: Path | None = None,
    store: CsvStore | None = None,
) -> list[dict[str, object]]:
    '''保留既有公開 helper，並讓測試替換 app.ROOT_DIR 時仍作用於路徑解析。'''
    effective_root = ROOT_DIR if root_dir is None and store is None else root_dir
    return _character_flow_status(effective_root, store)


def create_app(
    store: CsvStore | None = None,
    scanner: AudioScanner | None = None,
    path_guard: PathSecurity | None = None,
    manager: JobManager | None = None,
    config_store: SettingsStore | None = None,
    folder_opener: Callable[[Path], None] | None = None,
    machine_config_path: Path | None = None,
    engines_config_path: Path | None = None,
    comfy_input_dir: Path | None = None,
    trash_store: TrashManager | None = None,
    ref_audio_store: RefAudioService | None = None,
    projects_store: ProjectStore | None = None,
) -> FastAPI:
    """組裝 FastAPI 應用、靜態資產、生命週期與既有 API router。"""
    dependencies = WebUIDependencies(
        store_override=store,
        scanner_override=scanner,
        path_guard_override=path_guard,
        manager_override=manager,
        config_store_override=config_store,
        folder_opener=folder_opener,
        machine_config_path=machine_config_path,
        engines_config_path=engines_config_path,
        comfy_input_dir=comfy_input_dir,
        trash_store_override=trash_store,
        ref_audio_store_override=ref_audio_store,
        projects_store_override=projects_store,
    )

    async def drain_production_queue(settled: dict[str, Any]) -> None:
        """任務收斂後接續待辦佇列；只在該輪執行中才動作，其餘任務型別不受影響。"""
        active_manager = dependencies.active_job_manager()
        service = ProductionQueueService(
            store=store or csv_store,
            manager=active_manager,
            trash_manager=dependencies.active_trash_manager(),
        )
        await service.advance(settled)

    # 單任務 JobManager 本身不排隊；掛勾讓「一次全部生成」得以依序排空待辦。
    dependencies.active_job_manager().on_settled = drain_production_queue

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """啟動時依持久化設定清除過期 batch；預設關閉且失敗只記錄錯誤。"""
        try:
            cleanup = dependencies.settings.read().get('trash_auto_cleanup', {})
            if cleanup.get('enabled'):
                dependencies.active_trash_manager().cleanup_older_than(
                    int(cleanup.get('days') or 30)
                )
        except Exception as error:
            dependencies.active_job_manager().write_webui_error(
                f'回收站自動清理失敗：{error}'
            )
        yield

    app = FastAPI(
        title='AI_Voice_Batch Web 控制台',
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    # 前端資產僅由專案內建目錄提供，確保離線環境不需 CDN 或建置工具。
    app.mount('/static', StaticFiles(directory=WEBUI_STATIC_DIR), name='static')
    app.include_router(create_api_router(dependencies))
    return app
