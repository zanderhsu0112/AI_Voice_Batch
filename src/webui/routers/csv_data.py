"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import WebUIDependencies
from webui.services.csv_data import profile_path_metadata, script_emotion_options


def register_csv_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    @router.get('/api/csv/{name}')
    def api_get_csv(name: str) -> JSONResponse:
        '''讀取白名單內 CSV，回傳固定欄序與逐列資料。'''
        target_store = store or csv_store
        try:
            schema = target_store.schema(name)
            rows = target_store.read(name)
        except KeyError as error:
            return JSONResponse(status_code=404, content={'message': str(error)})
        except FileNotFoundError:
            return JSONResponse(status_code=404, content={'message': f'找不到 CSV：{name}'})
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        payload: dict[str, Any] = {'name': name, 'columns': list(schema.columns), 'rows': rows}
        if name == 'script':
            payload['options'] = {'emotion': script_emotion_options(target_store.root_dir)}
        elif name == 'voice_design':
            payload['options'] = {
                'voice_description_max_length': target_store.voice_description_max_length,
            }
        elif name == 'voice_profiles':
            payload['row_meta'] = profile_path_metadata(target_store.root_dir, rows)
        return JSONResponse(payload)

    @router.put('/api/csv/{name}')
    def api_put_csv(name: str, payload: dict[str, Any]) -> JSONResponse:
        '''驗證、備份並原子寫入白名單內 CSV。'''
        target_store = store or csv_store
        try:
            schema = target_store.schema(name)
        except KeyError as error:
            return JSONResponse(status_code=404, content={'message': str(error)})

        rows = payload.get('rows')
        if not isinstance(rows, list):
            return JSONResponse(
                status_code=422,
                content={'errors': [{'row': 0, 'column': '__root__', 'message': 'rows 必須是陣列'}]},
            )
        try:
            saved_rows = target_store.write(name, rows)
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        payload: dict[str, Any] = {
            'name': name,
            'columns': list(schema.columns),
            'rows': saved_rows,
            'saved': len(saved_rows),
        }
        if name == 'voice_profiles':
            payload['row_meta'] = profile_path_metadata(target_store.root_dir, saved_rows)
        return JSONResponse(payload)
