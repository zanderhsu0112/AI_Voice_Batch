"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

import json
import os
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import run_pipeline
from app_config import ConfigError, get_app_config, save_machine_config
from speech_budget import is_auto
from webui.csv_store import csv_store
from webui.dependencies import WebUIDependencies
from webui.security import UnsafePathError, path_security
from webui.settings import SettingsValidationError, settings_store


def register_settings_read_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    config_store = dependencies.config_store_override
    @router.get('/api/settings')
    def api_get_settings() -> JSONResponse:
        '''讀取 server 覆寫與工具頁需要的唯讀本機資訊。'''
        target_store = store or csv_store
        target_config = config_store or settings_store
        try:
            payload: dict[str, Any] = target_config.read()
        except SettingsValidationError as error:
            return JSONResponse(status_code=500, content={'message': str(error)})
        app_config = get_app_config()

        def _as_display_number(value: Any) -> Any:
            '''整數值不帶小數點顯示（維持 v1.1 的 20／30 呈現）。

            v1.5 L2 起這些鍵可能是 "auto"（依台詞長度逐句推算），此時原樣回傳字串，
            由前端決定顯示文案。
            '''
            if is_auto(value):
                return value
            return int(value) if float(value).is_integer() else value

        payload['info'] = {
            'project_root': str(target_store.root_dir),
            'comfy_input_dir': app_config.get('comfy.input_dir'),
            'max_new_tokens': app_config.get('generation.max_new_tokens'),
            'voice_design_max_seconds': _as_display_number(app_config.get('generation.max_duration_stage1')),
            'production_max_seconds': _as_display_number(app_config.get('generation.max_duration_stage2')),
        }
        return JSONResponse(payload)


def register_settings_write_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    config_store = dependencies.config_store_override
    machine_config_path = dependencies.machine_config_path
    path_guard = dependencies.path_guard_override
    folder_opener = dependencies.folder_opener
    @router.get('/api/app-config')
    def api_get_app_config() -> JSONResponse:
        '''機器層設定：每鍵生效值與來源層、config 檔原始內容與存在狀態。'''
        app_config = get_app_config()
        config_path = machine_config_path or app_config.config_path
        file_payload: dict[str, Any] = {}
        if config_path.exists():
            try:
                file_payload = json.loads(config_path.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                file_payload = {}
        return JSONResponse({
            'entries': app_config.report(),
            'file': file_payload,
            'config_path': str(config_path),
            'config_exists': config_path.exists(),
        })

    @router.put('/api/app-config')
    def api_put_app_config(payload: dict[str, Any]) -> JSONResponse:
        '''驗證並原子寫入 config/app_config.json，成功後重新載入全域設定。'''
        try:
            save_machine_config(payload, machine_config_path)
        except ConfigError as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        except OSError as error:
            return JSONResponse(status_code=500, content={'message': f'寫入設定檔失敗：{error}'})
        return api_get_app_config()

    @router.post('/api/app-config/test')
    def api_test_app_config(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''測試連線與上傳：偵測 ComfyUI ＋ 依目前上傳模式跑 round-trip。'''
        preferred = str((payload or {}).get('server') or '').strip() or None
        items: list[dict[str, str]] = []
        try:
            server = run_pipeline.detect_server(preferred)
            items.append({'status': 'pass', 'message': f'已連線 ComfyUI：{server}'})
            for item in run_pipeline.collect_ref_upload_items(server):
                items.append({'status': item['status'], 'message': item['message']})
        except Exception as error:
            items.append({'status': 'fail', 'message': str(error)})
        ok = all(item['status'] != 'fail' for item in items)
        return JSONResponse({'ok': ok, 'items': items})

    @router.put('/api/settings')
    def api_put_settings(payload: dict[str, Any]) -> JSONResponse:
        '''驗證並原子保存 Web 控制台設定。'''
        target_config = config_store or settings_store
        try:
            saved = target_config.write(payload)
        except SettingsValidationError as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        return JSONResponse(saved)

    @router.post('/api/os/open-folder')
    def api_open_folder(payload: dict[str, Any]) -> JSONResponse:
        '''只允許以檔案總管開啟 out、data、logs 白名單內資料夾。'''
        guard = path_guard or path_security
        try:
            folder = guard.resolve(str(payload.get('path') or ''))
            if not folder.is_dir():
                raise UnsafePathError('指定路徑不是資料夾')
            opener = folder_opener or (lambda path: os.startfile(str(path)))
            opener(folder)
        except UnsafePathError as error:
            return JSONResponse(status_code=400, content={'message': str(error)})
        except OSError as error:
            return JSONResponse(
                status_code=500,
                content={'message': f'無法開啟資料夾：{error}'},
            )
        return JSONResponse({'opened': True, 'path': str(folder)})
