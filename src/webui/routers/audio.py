"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

import mimetypes
import stat
from pathlib import Path, PureWindowsPath
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from engines.registry import load_engines_config
from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import ROOT_DIR, WebUIDependencies
from webui.jobs import JobManager, job_manager
from webui.ref_audio import (
    MAX_UPLOAD_BYTES,
    RefAudioError,
    parse_multipart_upload,
)
from webui.security import PathSecurity, UnsafePathError, path_security
from webui.settings import SettingsValidationError, settings_store
from webui.trash import TrashError, TrashManager, trash_manager
from webui.services.audio import iter_file_range, parse_byte_range


def register_reference_audio_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    config_store = dependencies.config_store_override
    path_guard = dependencies.path_guard_override
    engines_config_path = dependencies.engines_config_path
    active_job_manager = dependencies.active_job_manager
    active_ref_audio_service = dependencies.active_ref_audio_service
    @router.get('/api/audio-files')
    def api_audio_files(root: str = Query(default='out')) -> JSONResponse:
        '''列出白名單資料夾內的音訊檔（「從既有音檔建立正式音色」選檔用）。'''
        guard = path_guard or path_security
        target_store = store or csv_store
        try:
            base = guard.resolve(root)
            if not base.is_dir():
                raise UnsafePathError('指定路徑不是資料夾')
        except UnsafePathError as error:
            return JSONResponse(status_code=400, content={'message': str(error)})
        audio_suffixes = {'.wav', '.flac', '.mp3', '.ogg'}
        files: list[str] = []
        limit = 2000
        truncated = False
        for path in sorted(base.rglob('*')):
            if path.suffix.lower() not in audio_suffixes or not path.is_file():
                continue
            if len(files) >= limit:
                truncated = True
                break
            files.append(path.relative_to(target_store.root_dir).as_posix())
        return JSONResponse({'files': files, 'truncated': truncated})

    @router.post('/api/ref_audio/upload')
    async def api_ref_audio_upload(request: Request) -> JSONResponse:
        '''接收 multipart 參考音檔並回傳正規化 wav 的本機白名單路徑。'''
        content_length = request.headers.get('content-length', '')
        if content_length.isdigit() and int(content_length) > MAX_UPLOAD_BYTES:
            return JSONResponse(status_code=413, content={'message': '參考音檔上傳大小不可超過 100 MB'})
        try:
            character, filename, audio_bytes = parse_multipart_upload(
                request.headers.get('content-type', ''),
                await request.body(),
            )
            target_config = config_store or settings_store
            trim_silence = bool(target_config.read().get('ref_audio_trim_silence', True))
            result = active_ref_audio_service().upload(
                character,
                filename,
                audio_bytes,
                trim_silence=trim_silence,
            )
        except RefAudioError as error:
            return JSONResponse(status_code=error.status_code, content={'message': str(error)})
        except SettingsValidationError as error:
            return JSONResponse(status_code=500, content={'message': str(error)})
        except OSError as error:
            message = f'參考音檔落地失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})
        return JSONResponse(result)

    @router.post('/api/profile/from_ref')
    def api_profile_from_ref(payload: dict[str, Any]) -> JSONResponse:
        '''以白名單參考音檔新增或更新正式 profile，舊 ref 檔保留原位。'''
        target_store = store or csv_store
        character = str(payload.get('character') or '').strip()
        ref_path = str(payload.get('ref_path') or '').strip()
        ref_text = str(payload.get('ref_text') or '').strip()
        field_errors: list[dict[str, Any]] = []
        for column, value, message in (
            ('character', character, '角色名稱不可為空'),
            ('ref_path', ref_path, '參考音檔不可為空'),
            ('ref_text', ref_text, '請填寫參考音檔的逐字內容'),
        ):
            if not value:
                field_errors.append({'row': 0, 'column': column, 'message': message})
        if field_errors:
            return JSONResponse(status_code=422, content={'errors': field_errors})

        guard = path_guard or (
            path_security
            if target_store.root_dir == ROOT_DIR
            else PathSecurity(target_store.root_dir)
        )
        try:
            resolved_ref = guard.resolve_profile_ref_audio(ref_path)
        except UnsafePathError as error:
            return JSONResponse(
                status_code=422,
                content={
                    'errors': [
                        {'row': 0, 'column': 'ref_path', 'message': str(error)}
                    ]
                },
            )

        try:
            existing_rows = target_store.read('voice_profiles')
        except FileNotFoundError:
            existing_rows = []
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        existing = next(
            (row for row in existing_rows if row.get('character_id', '').strip() == character),
            {},
        )
        try:
            from engines.registry import load_engines_config

            active_engine = str(
                load_engines_config(engines_config_path).get('active_engine', 'qwen3_comfy')
            )
        except Exception as error:
            return JSONResponse(status_code=500, content={'message': f'讀取 active engine 失敗：{error}'})

        relative_ref = resolved_ref.relative_to(target_store.root_dir).as_posix()
        ref_source = (
            'upload'
            if resolved_ref.is_relative_to(guard.ref_audio_root)
            else 'candidate'
        )
        profile = {
            'character_id': character,
            'profile_id': (
                str(payload.get('profile_id') or '').strip()
                or str(existing.get('profile_id') or '').strip()
                or f'{character}_PROFILE_001'
            ),
            'ref_audio_path': relative_ref,
            'ref_text': ref_text,
            'language': (
                str(payload.get('language') or '').strip()
                or str(existing.get('language') or '').strip()
                or 'Chinese'
            ),
            'engine': active_engine,
            'ref_source': ref_source,
        }
        try:
            result = target_store.upsert_by_key(
                'voice_profiles',
                'character_id',
                profile,
            )
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        previous = result.get('previous') or {}
        return JSONResponse(
            {
                'created': result['created'],
                'profile': result['row'],
                'previous_ref_path': str(previous.get('ref_audio_path') or ''),
            }
        )


def register_audio_playback_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    path_guard = dependencies.path_guard_override
    manager = dependencies.manager_override
    trash_store = dependencies.trash_store_override
    def download_error(status_code: int, message: str, *, detail: str = '') -> JSONResponse:
        '''回傳不洩漏磁碟路徑的下載錯誤，並依專案紀律寫入 errors.csv。'''
        target_store = store or csv_store
        target_root = path_guard.root_dir if path_guard is not None else target_store.root_dir
        target_manager = manager or (
            job_manager
            if target_root == ROOT_DIR
            else JobManager(target_root)
        )
        target_manager.write_webui_error(
            f'台詞畫廊下載失敗：{detail or message}'
        )
        return JSONResponse(status_code=status_code, content={'message': message})
    @router.get('/api/audio')
    def api_audio(request: Request, path: str = Query(...)) -> Response:
        '''從白名單串流音檔，並支援瀏覽器拖曳播放需要的 Range。'''
        guard = path_guard or path_security
        try:
            audio_path = guard.resolve_audio(path)
        except UnsafePathError as error:
            return JSONResponse(status_code=400, content={'message': str(error)})

        size = audio_path.stat().st_size
        range_header = request.headers.get('range', '')
        start, end, status_code = 0, max(0, size - 1), 200
        if range_header:
            try:
                start, end = parse_byte_range(range_header, size)
            except ValueError as error:
                return JSONResponse(
                    status_code=416,
                    content={'message': str(error)},
                    headers={'Content-Range': f'bytes */{size}', 'Accept-Ranges': 'bytes'},
                )
            status_code = 206

        content_length = max(0, end - start + 1)
        headers = {
            'Accept-Ranges': 'bytes',
            'Content-Length': str(content_length),
        }
        if status_code == 206:
            headers['Content-Range'] = f'bytes {start}-{end}/{size}'
        media_type = mimetypes.guess_type(audio_path.name)[0] or 'application/octet-stream'
        return StreamingResponse(
            iter_file_range(audio_path, start, end),
            status_code=status_code,
            media_type=media_type,
            headers=headers,
        )

    @router.get('/api/audio/download')
    def api_audio_download(path: str = Query(default='')) -> Response:
        '''唯讀下載單一正式台詞音檔，不接受完整磁碟路徑或畫廊外檔案。'''
        raw_path = str(path or '').strip()
        if not raw_path:
            return download_error(400, '下載參數缺少音訊檔案識別資訊')

        # 完整 Windows／POSIX 路徑與任何 .. 段都不是畫廊產生的受控相對路徑。
        normalized = raw_path.replace('\\', '/')
        if (
            Path(normalized).is_absolute()
            or PureWindowsPath(raw_path).is_absolute()
            or bool(PureWindowsPath(raw_path).drive)
            or '..' in Path(normalized).parts
        ):
            return download_error(400, '下載參數不是有效的畫廊相對路徑')

        guard = path_guard or path_security
        try:
            audio_path = guard.resolve_production_audio(normalized, must_exist=False)
        except UnsafePathError as error:
            return download_error(403, str(error))

        try:
            stat_result = audio_path.stat()
            if not stat.S_ISREG(stat_result.st_mode):
                return download_error(409, '指定的音訊項目目前不允許下載')
            # 先確認讀取權限，避免 FileResponse 開始送標頭後才發生權限錯誤。
            with audio_path.open('rb'):
                pass
        except FileNotFoundError:
            try:
                target_trash = trash_store or (
                    trash_manager
                    if guard.root_dir == ROOT_DIR
                    else TrashManager(guard.root_dir, path_guard=guard)
                )
                state = target_trash.file_states([normalized]).get(
                    normalized,
                    'cleared',
                )
            except (TrashError, UnsafePathError, OSError) as error:
                return download_error(
                    500,
                    '伺服器無法確認音訊檔案狀態，請查看錯誤紀錄',
                    detail=str(error),
                )
            if state == 'trash':
                return download_error(409, '音訊檔案已移至回收站，無法下載')
            return download_error(404, '音訊檔案已不存在')
        except PermissionError as error:
            return download_error(403, '沒有權限讀取這個音訊檔案', detail=str(error))
        except OSError as error:
            return download_error(
                500,
                '伺服器準備下載時發生未預期錯誤，請查看錯誤紀錄',
                detail=str(error),
            )

        # filename 僅取受控相對路徑的末段；Starlette 會以 RFC 5987 編碼非 ASCII 檔名。
        filename = Path(normalized).name
        media_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
        return FileResponse(
            audio_path,
            media_type=media_type,
            filename=filename,
            stat_result=stat_result,
            content_disposition_type='attachment',
        )
