from __future__ import annotations

import csv
import mimetypes
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

import run_pipeline

from webui.csv_store import CsvStore, CsvValidationError, csv_store
from webui.scan import AudioScanner, audio_scanner
from webui.security import PathSecurity, UnsafePathError, path_security


# 專案根目錄與前端單檔頁面位置。
ROOT_DIR = Path(__file__).resolve().parents[2]
INDEX_HTML = ROOT_DIR / "webui" / "index.html"


def parse_byte_range(value: str, size: int) -> tuple[int, int]:
    """解析單一 HTTP bytes Range，回傳含頭尾的位元組位置。"""
    if not value.startswith('bytes=') or ',' in value:
        raise ValueError('只支援單一 bytes Range')
    start_text, separator, end_text = value[6:].partition('-')
    if not separator or (not start_text and not end_text):
        raise ValueError('Range 格式錯誤')
    try:
        if not start_text:
            suffix = int(end_text)
            if suffix <= 0:
                raise ValueError
            return max(0, size - suffix), size - 1
        start = int(start_text)
        end = int(end_text) if end_text else size - 1
    except ValueError as error:
        raise ValueError('Range 數值錯誤') from error
    if start < 0 or start >= size or end < start:
        raise ValueError('Range 超出檔案範圍')
    return start, min(end, size - 1)


def iter_file_range(path: Path, start: int, end: int) -> Iterator[bytes]:
    """分段串流指定檔案的閉區間位元組。"""
    remaining = end - start + 1
    with path.open('rb') as file:
        file.seek(start)
        while remaining > 0:
            block = file.read(min(64 * 1024, remaining))
            if not block:
                break
            remaining -= len(block)
            yield block


def script_emotion_options(root_dir: Path) -> list[str]:
    """從 production manifest 依出現順序整理常用情緒。"""
    manifest = root_dir / 'logs' / 'production_manifest.csv'
    if not manifest.exists():
        return []
    try:
        with manifest.open('r', encoding='utf-8-sig', newline='') as file:
            rows = csv.DictReader(file)
            emotions: list[str] = []
            for row in rows:
                emotion = str(row.get('emotion', '') or '').strip()
                if emotion and emotion not in emotions:
                    emotions.append(emotion)
            return emotions
    except (OSError, csv.Error):
        return []


def profile_path_metadata(root_dir: Path, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """整理角色檔案每列 reference wav 的解析路徑與存在性。"""
    metadata: list[dict[str, Any]] = []
    for row in rows:
        raw_path = str(row.get('ref_audio_path', '') or '').strip()
        path = Path(raw_path)
        resolved = path if path.is_absolute() else root_dir / path
        metadata.append(
            {
                'path': raw_path,
                'resolved_path': str(resolved.resolve()) if raw_path else '',
                'exists': bool(raw_path) and resolved.exists() and resolved.is_file(),
            }
        )
    return metadata


def character_flow_status() -> list[dict[str, Any]]:
    """統計每個角色在兩階段流程中的進度，供儀表板流程訊號條使用。"""
    design_rows = run_pipeline.read_csv_rows(run_pipeline.VOICE_DESIGN_CSV)
    selection_rows = run_pipeline.read_csv_rows(run_pipeline.VOICE_SELECTION_CSV)
    profile_rows = run_pipeline.read_csv_rows(run_pipeline.VOICE_PROFILES_CSV)
    script_rows = run_pipeline.read_csv_rows(run_pipeline.SCRIPT_CSV)

    selection_by_character = {row.get("character_id", "").strip(): row for row in selection_rows}
    profiles_by_character = {row.get("character_id", "").strip(): row for row in profile_rows}

    # 角色來源：voice_design、script 與 voice_profiles 的聯集（保留出現順序）。
    characters: list[str] = []
    for row in [*design_rows, *script_rows, *profile_rows]:
        character_id = row.get("character_id", "").strip()
        if character_id and character_id not in characters:
            characters.append(character_id)

    flow: list[dict[str, Any]] = []
    for character_id in characters:
        candidate_dir = run_pipeline.VOICE_DESIGN_OUT / character_id
        production_dir = run_pipeline.PRODUCTION_OUT / character_id
        candidate_count = len(list(candidate_dir.rglob("*.wav"))) if candidate_dir.exists() else 0
        production_count = len(list(production_dir.rglob("*.wav"))) if production_dir.exists() else 0

        selection = selection_by_character.get(character_id, {})
        selected_path = selection.get("selected_candidate_path", "").strip()
        profile = profiles_by_character.get(character_id)

        ref_exists = False
        if profile:
            ref_audio_path = profile.get("ref_audio_path", "").strip()
            if ref_audio_path:
                path = Path(ref_audio_path)
                resolved = path if path.is_absolute() else ROOT_DIR / path
                ref_exists = resolved.exists()

        script_take_total = sum(
            int(row.get("take_count", "0") or 0)
            for row in script_rows
            if row.get("character_id", "").strip() == character_id
        )

        flow.append(
            {
                "character_id": character_id,
                "candidates": candidate_count,
                "selected": bool(selected_path),
                "profile": profile is not None,
                "profile_ref_exists": ref_exists,
                "production_takes": production_count,
                "script_take_total": script_take_total,
            }
        )
    return flow


def recent_errors(limit: int = 5) -> list[dict[str, str]]:
    """取出 errors.csv 最後幾筆，供儀表板摘要顯示。"""
    rows = run_pipeline.read_csv_rows(run_pipeline.ERRORS_CSV)
    picked = rows[-limit:] if rows else []
    picked.reverse()
    return [
        {
            "created_at": row.get("created_at", ""),
            "stage": row.get("stage", ""),
            "character_id": row.get("character_id", ""),
            "error": row.get("error", ""),
        }
        for row in picked
    ]


def create_app(
    store: CsvStore | None = None,
    scanner: AudioScanner | None = None,
    path_guard: PathSecurity | None = None,
) -> FastAPI:
    """組裝 FastAPI 應用：靜態頁與 API 路由。"""
    app = FastAPI(title="AI_Voice_Batch Web 控制台", docs_url=None, redoc_url=None)

    @app.get("/")
    def index() -> FileResponse:
        """回傳單檔前端頁面。"""
        return FileResponse(INDEX_HTML, media_type="text/html")

    @app.get("/api/check")
    def api_check(server: str = Query(default="")) -> JSONResponse:
        """結構化健康檢查報告＋流程進度＋最近錯誤摘要。"""
        report = run_pipeline.collect_check_report(server or None)
        report["flow"] = character_flow_status()
        report["recent_errors"] = recent_errors()
        return JSONResponse(report)

    @app.get('/api/csv/{name}')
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
        elif name == 'voice_profiles':
            payload['row_meta'] = profile_path_metadata(target_store.root_dir, rows)
        return JSONResponse(payload)

    @app.put('/api/csv/{name}')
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

    @app.post('/api/selection/ensure')
    def api_selection_ensure() -> JSONResponse:
        '''合併選音表、保留人工值，變更時透過 CsvStore 備份並原子寫入。'''
        target_store = store or csv_store
        result = run_pipeline.ensure_voice_selection(
            target_store.path('voice_design'),
            target_store.path('voice_selection'),
            write=False,
            announce=False,
        )
        try:
            saved_rows = (
                target_store.write('voice_selection', result['rows'])
                if result['changed']
                else result['rows']
            )
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        result['rows'] = saved_rows
        result['written'] = bool(result['changed'])
        return JSONResponse(result)

    @app.post('/api/selection/apply')
    def api_selection_apply() -> JSONResponse:
        '''先確保選音表，再驗證全部候選；全數通過才原子更新 profiles。'''
        target_store = store or csv_store
        ensure_result = run_pipeline.ensure_voice_selection(
            target_store.path('voice_design'),
            target_store.path('voice_selection'),
            write=False,
            announce=False,
        )
        try:
            if ensure_result['changed']:
                target_store.write('voice_selection', ensure_result['rows'])
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )

        result = run_pipeline.apply_selection(
            target_store.path('voice_design'),
            target_store.path('voice_selection'),
            target_store.path('voice_profiles'),
            target_store.root_dir,
            write=False,
            ensure=False,
            announce=False,
        )
        if result['ok'] and result['applied']:
            try:
                result['profile_rows'] = target_store.write('voice_profiles', result['profile_rows'])
            except CsvValidationError as error:
                return JSONResponse(
                    status_code=422,
                    content={'errors': [issue.as_dict() for issue in error.issues]},
                )
            result['written'] = True
        return JSONResponse(result)

    @app.get('/api/scan/candidates')
    def api_scan_candidates(with_hash: bool = Query(default=False)) -> JSONResponse:
        '''掃描候選音檔；with_hash 會補算尚未快取的 sha256。'''
        target_scanner = scanner or audio_scanner
        return JSONResponse(target_scanner.scan_candidates(with_hash=with_hash))

    @app.get('/api/scan/production')
    def api_scan_production(with_hash: bool = Query(default=False)) -> JSONResponse:
        '''掃描正式成品；with_hash 會補算尚未快取的 sha256。'''
        target_scanner = scanner or audio_scanner
        return JSONResponse(target_scanner.scan_production(with_hash=with_hash))

    @app.get('/api/audio')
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

    return app
