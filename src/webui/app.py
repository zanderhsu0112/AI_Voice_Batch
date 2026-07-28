from __future__ import annotations

import asyncio
import csv
import json
import mimetypes
import os
import stat
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Iterator

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

import run_pipeline
from app_config import ConfigError, get_app_config, save_machine_config
from pipeline_common import build_production_filename, build_voice_design_filename, safe_filename_part

from webui.csv_store import CsvStore, CsvValidationError, csv_store
from webui.character_rename import CharacterRenameError, CharacterRenamer
from webui.jobs import (
    JobConflictError,
    JobManager,
    JobPayloadError,
    ProtectedOutputExistsError,
    UnknownJobTypeError,
    job_manager,
)
from webui.ref_audio import (
    MAX_UPLOAD_BYTES,
    RefAudioError,
    RefAudioService,
    parse_multipart_upload,
    ref_audio_service,
)
from webui.projects import (
    ProjectStore,
    ProjectsError,
    project_character_ids,
    project_store,
)
from webui.scan import AudioScanner, audio_scanner
from webui.storage import StorageReporter, storage_reporter
from webui.security import AUDIO_SUFFIXES, PathSecurity, UnsafePathError, path_security
from webui.settings import SettingsStore, SettingsValidationError, settings_store
from webui.trash import TrashError, TrashManager, trash_manager


# 專案根目錄與前端單檔頁面位置。
ROOT_DIR = Path(__file__).resolve().parents[2]
WEBUI_DIR = ROOT_DIR / "webui"
WEBUI_STATIC_DIR = WEBUI_DIR / "static"
INDEX_HTML = WEBUI_DIR / "index.html"

# 可由紀錄分頁查詢的檔名固定白名單，避免任意讀取專案檔案。
LOG_FILES = {
    'voice_design_manifest': 'voice_design_manifest.csv',
    'production_manifest': 'production_manifest.csv',
    'manifest': 'manifest.csv',
    'errors': 'errors.csv',
}

LOG_AUDIO_PATH_COLUMNS = ('output_path', 'output_wav', 'wav_path')

CHARACTER_DELETE_SCOPES = (
    'candidates',
    'production',
    'ref_and_profile',
    'script_rows',
    'design_rows',
)


def normalized_project_path(root_dir: Path, value: str) -> str:
    '''把專案內路徑正規化成不分大小寫的相對鍵，供引用守門比對。'''
    raw = str(value or '').strip()
    if not raw:
        return ''
    candidate = Path(raw)
    resolved = (candidate if candidate.is_absolute() else Path(root_dir) / candidate).resolve()
    try:
        return resolved.relative_to(Path(root_dir).resolve()).as_posix().casefold()
    except ValueError:
        return resolved.as_posix().casefold()


def read_optional_csv(path: Path) -> list[dict[str, str]]:
    '''讀取可能不存在的輔助 CSV；空檔或缺檔視為沒有引用。'''
    if not path.is_file():
        return []
    with path.open('r', encoding='utf-8-sig', newline='') as file:
        return [dict(row) for row in csv.DictReader(file)]


def character_ids_from_store(store: CsvStore) -> list[str]:
    '''從核心角色資料表收集技術 ID，並展開音色設計表的留空沿用規則。'''
    return project_character_ids(store.root_dir)


def read_character_labels(store: CsvStore) -> list[dict[str, str]]:
    '''讀取可選的角色顯示名稱表；尚未建立時視為沒有自訂名稱。'''
    try:
        return store.read('character_labels')
    except FileNotFoundError:
        return []


def single_audio_dependencies(
    root_dir: Path,
    audio_path: Path,
    store: CsvStore,
) -> dict[str, Any]:
    '''檢查單檔是否為 profile 參考音檔或已列入 take_selection。'''
    target_key = normalized_project_path(root_dir, str(audio_path))
    profile_characters = [
        str(row.get('character_id') or '').strip()
        for row in store.read('voice_profiles')
        if normalized_project_path(root_dir, str(row.get('ref_audio_path') or '')) == target_key
    ]
    selection_rows = read_optional_csv(Path(root_dir) / 'data' / 'take_selection.csv')
    selected = any(
        normalized_project_path(
            root_dir,
            str(
                row.get('selected_take_path', '')
                or row.get('selected_path', '')
                or row.get('output_path', '')
            ),
        ) == target_key
        for row in selection_rows
    )
    return {'profile_characters': profile_characters, 'in_take_selection': selected}


def collect_character_delete_files(
    root_dir: Path,
    character_id: str,
    scopes: dict[str, bool],
    impact: dict[str, Any],
) -> list[Path]:
    '''依刪除範圍蒐集角色音檔；只列檔案，不在此函式搬移或刪除。'''
    root = Path(root_dir).resolve()
    safe_character = safe_filename_part(character_id)
    files: set[Path] = set()

    def add_audio_tree(directory: Path) -> None:
        '''加入資料夾內所有非 Comfy 暫存音訊。'''
        if not directory.exists() or not directory.is_dir():
            return
        for path in directory.rglob('*'):
            if (
                path.is_file()
                and path.suffix.lower() in AUDIO_SUFFIXES
                and '__comfy_tmp' not in path.name
            ):
                files.add(path.resolve())

    candidate_dirs = {
        root / 'out' / 'voice_design_candidates' / character_id,
        root / 'out' / 'voice_design_candidates' / safe_character,
    }
    if scopes.get('candidates'):
        for directory in candidate_dirs:
            add_audio_tree(directory)

    production_names: set[str] = set()
    if scopes.get('production'):
        production_dirs = {
            root / 'out' / 'production' / character_id,
            root / 'out' / 'production' / safe_character,
        }
        for directory in production_dirs:
            add_audio_tree(directory)
            if directory.exists():
                production_names.update(
                    path.name.casefold()
                    for path in directory.rglob('*.wav')
                    if path.is_file()
                )
        final_root = root / 'out' / 'final'
        for directory in {final_root / character_id, final_root / safe_character}:
            add_audio_tree(directory)
        if final_root.exists():
            for path in final_root.rglob('*.wav'):
                if path.is_file() and path.name.casefold() in production_names:
                    files.add(path.resolve())

    ref = impact.get('ref_audio') or {}
    if scopes.get('ref_and_profile') and ref.get('source') == 'upload':
        raw_path = str(ref.get('path') or '').strip()
        if raw_path:
            candidate = Path(raw_path)
            resolved = candidate if candidate.is_absolute() else root / candidate
            if resolved.is_file():
                files.add(resolved.resolve())
    return sorted(files, key=lambda path: path.as_posix().casefold())


def query_log_rows(
    root_dir: Path,
    name: str,
    offset: int = 0,
    limit: int = 50,
    character_id: str = '',
    status: str = '',
    query: str = '',
    sort_by: str = '',
    sort_dir: str = 'asc',
    line_id: str = '',
    voice_id: str = '',
) -> dict[str, Any]:
    """讀取白名單紀錄，於伺服器端篩選、排序並只回傳指定分頁。"""
    if name not in LOG_FILES:
        raise KeyError(f'不支援的紀錄：{name}')
    path = Path(root_dir) / 'logs' / LOG_FILES[name]
    if not path.exists():
        return {
            'name': name, 'columns': [], 'rows': [],
            'offset': offset, 'limit': limit, 'total': 0,
        }

    with path.open('r', encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        columns = [str(column) for column in (reader.fieldnames or []) if column]
        rows = [
            {column: str(row.get(column, '') or '') for column in columns}
            for row in reader
        ]

    character_filter = character_id.strip().casefold()
    status_filter = status.strip().casefold()
    text_filter = query.strip().casefold()
    if character_filter:
        rows = [
            row for row in rows
            if row.get('character_id', '').strip().casefold() == character_filter
        ]
    if status_filter:
        rows = [
            row for row in rows
            if row.get('status', '').strip().casefold() == status_filter
        ]
    if text_filter:
        rows = [
            row for row in rows
            if any(text_filter in value.casefold() for value in row.values())
        ]
    line_filter = line_id.strip().casefold()
    if line_filter:
        rows = [
            row for row in rows
            if row.get('line_id', '').strip().casefold() == line_filter
        ]
    voice_filter = voice_id.strip().casefold()
    if voice_filter:
        # errors.csv 沿用 line_id 欄位存 voice_design 的 voice_id；manifest 則有獨立 voice_id 欄。
        voice_column = 'voice_id' if 'voice_id' in columns else 'line_id'
        rows = [
            row for row in rows
            if row.get(voice_column, '').strip().casefold() == voice_filter
        ]
    if sort_by and sort_by in columns:
        rows.sort(
            key=lambda row: row.get(sort_by, '').casefold(),
            reverse=sort_dir.casefold() == 'desc',
        )
    total = len(rows)
    page_rows = rows[offset:offset + limit]
    if name != 'errors':
        row_paths = [
            next(
                (
                    str(row.get(column) or '').strip()
                    for column in LOG_AUDIO_PATH_COLUMNS
                    if str(row.get(column) or '').strip()
                ),
                '',
            )
            for row in page_rows
        ]
        states = TrashManager(Path(root_dir)).file_states(
            [path for path in row_paths if path]
        )
        for row, audio_path in zip(page_rows, row_paths):
            if not audio_path:
                continue
            state = states.get(audio_path, 'cleared')
            row['_file_state'] = state
            row['_file_status'] = (
                '可播放'
                if state == 'available'
                else '已移除（回收站）'
                if state == 'trash'
                else '已移除（已清空）'
            )
    return {
        'name': name,
        'columns': columns,
        'rows': page_rows,
        'offset': offset,
        'limit': limit,
        'total': total,
    }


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


def build_production_plan(
    root_dir: Path,
    script_rows: list[dict[str, str]],
    profile_rows: list[dict[str, str]],
) -> dict[str, Any]:
    '''使用正式生成相同檔名規則，預估總 take、既存略過與缺 profile。'''
    root = Path(root_dir).resolve()
    profile_characters = {
        str(row.get('character_id') or '').strip()
        for row in profile_rows
        if str(row.get('character_id') or '').strip()
    }
    total = 0
    skipped_exists = 0
    missing_profiles: list[str] = []
    missing_profile_takes = 0
    items: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    for row in script_rows:
        character_id = str(row.get('character_id') or '').strip()
        take_count = int(str(row.get('take_count') or '0'))
        missing_profile = character_id not in profile_characters
        if missing_profile and character_id not in missing_profiles:
            missing_profiles.append(character_id)
        line_exists = 0
        for take_number in range(1, take_count + 1):
            output_path = (
                root
                / 'out'
                / 'production'
                / safe_filename_part(character_id)
                / build_production_filename(row, take_number)
            )
            exists = output_path.is_file()
            total += 1
            skipped_exists += int(exists)
            line_exists += int(exists)
            missing_profile_takes += int(missing_profile)
            items.append(
                {
                    'line_id': str(row.get('line_id') or ''),
                    'character_id': character_id,
                    'take_number': take_number,
                    'output_path': output_path.relative_to(root).as_posix(),
                    'exists': exists,
                    'missing_profile': missing_profile,
                }
            )
        # v1.1：逐列彙總，供台詞列狀態欄顯示 ✓N takes／缺 N／未定音。
        lines.append(
            {
                'line_id': str(row.get('line_id') or ''),
                'character_id': character_id,
                'take_count': take_count,
                'exists': line_exists,
                'pending': take_count - line_exists,
                'missing_profile': missing_profile,
            }
        )
    # E4：profile 的 engine 與 active 引擎不符時提示（可續跑——部分引擎間 ref 音檔可通用，由使用者判斷）。
    active_engine = run_pipeline.active_engine_name()
    engine_mismatches: list[dict[str, str]] = []
    used_characters = {str(row.get('character_id') or '').strip() for row in script_rows}
    for profile_row in profile_rows:
        character_id = str(profile_row.get('character_id') or '').strip()
        profile_engine = str(profile_row.get('engine') or '').strip() or 'qwen3_comfy'
        if character_id and character_id in used_characters and profile_engine != active_engine:
            engine_mismatches.append(
                {'character_id': character_id, 'profile_engine': profile_engine, 'active_engine': active_engine}
            )

    return {
        'total': total,
        'skipped_exists': skipped_exists,
        'pending': total - skipped_exists,
        'missing_profile_count': len(missing_profiles),
        'missing_profile_takes': missing_profile_takes,
        'missing_profiles': missing_profiles,
        'items': items,
        'lines': lines,
        'active_engine': active_engine,
        'engine_mismatches': engine_mismatches,
    }


def _flow_count(value: Any) -> int:
    '''把流程 CSV 的數量欄轉成非負整數；無效值留給健康檢查呈現，不讓總覽失效。'''
    try:
        return max(0, int(str(value or '0').strip()))
    except (TypeError, ValueError):
        return 0


def _flow_wav_count(directory: Path) -> int:
    '''計算階段目錄內已落地的 wav，排除尚未完成搬檔的 ComfyUI 暫存音訊。'''
    if not directory.is_dir():
        return 0
    return sum(
        1
        for path in directory.rglob('*.wav')
        if path.is_file() and '__comfy_tmp' not in path.name
    )


def _voice_design_flow_progress(
    design_rows: list[dict[str, str]],
    output_root: Path | None = None,
) -> dict[str, dict[str, int]]:
    '''依階段①實際檔名規則，統計各角色目前設計表要求與已存在的候選數。'''
    current_voice_id = ''
    current_character_id = ''
    sample_counters: dict[tuple[str, str], int] = {}
    progress: dict[str, dict[str, int]] = {}

    for source_row in design_rows:
        voice_id = str(source_row.get('voice_id') or '').strip() or current_voice_id
        character_id = str(source_row.get('character_id') or '').strip() or current_character_id
        if str(source_row.get('voice_id') or '').strip():
            current_voice_id = voice_id
        if str(source_row.get('character_id') or '').strip():
            current_character_id = character_id
        if not voice_id or not character_id:
            continue

        key = (voice_id, character_id)
        sample_counters[key] = sample_counters.get(key, 0) + 1
        target = _flow_count(source_row.get('audition_count'))
        item = progress.setdefault(character_id, {'target': 0, 'completed': 0})
        item['target'] += target

        # 與 batch_voice_design.build_output_path 完全相同，避免舊檔或其他 wav 冒充本次完成數。
        planned_row = {
            **source_row,
            'voice_id': voice_id,
            'character_id': character_id,
            'sample_number': sample_counters[key],
        }
        character_dir = (
            output_root or run_pipeline.VOICE_DESIGN_OUT
        ) / safe_filename_part(character_id)
        item['completed'] += sum(
            int((character_dir / build_voice_design_filename(planned_row, number)).is_file())
            for number in range(1, target + 1)
        )
    return progress


def _production_flow_progress(
    script_rows: list[dict[str, str]],
    output_root: Path | None = None,
) -> dict[str, dict[str, int]]:
    '''依階段②實際檔名規則，統計各角色目前台詞要求與已存在的正式 take。'''
    progress: dict[str, dict[str, int]] = {}
    for row in script_rows:
        character_id = str(row.get('character_id') or '').strip()
        if not character_id:
            continue
        target = _flow_count(row.get('take_count'))
        item = progress.setdefault(character_id, {'target': 0, 'completed': 0})
        item['target'] += target
        character_dir = (
            output_root or run_pipeline.PRODUCTION_OUT
        ) / safe_filename_part(character_id)
        item['completed'] += sum(
            int((character_dir / build_production_filename(row, number)).is_file())
            for number in range(1, target + 1)
        )
    return progress


def character_flow_status(
    root_dir: Path | None = None,
    store: CsvStore | None = None,
) -> list[dict[str, Any]]:
    """統計每個角色在兩階段流程中的實際完成度，供儀表板流程訊號條使用。"""
    if store is None:
        design_rows = run_pipeline.read_csv_rows(run_pipeline.VOICE_DESIGN_CSV)
        selection_rows = run_pipeline.read_csv_rows(run_pipeline.VOICE_SELECTION_CSV)
        profile_rows = run_pipeline.read_csv_rows(run_pipeline.VOICE_PROFILES_CSV)
        script_rows = run_pipeline.read_csv_rows(run_pipeline.SCRIPT_CSV)
        active_root = Path(root_dir or ROOT_DIR)
        design_output = (
            active_root / 'out' / 'voice_design_candidates'
            if root_dir is not None
            else run_pipeline.VOICE_DESIGN_OUT
        )
        production_output = (
            active_root / 'out' / 'production'
            if root_dir is not None
            else run_pipeline.PRODUCTION_OUT
        )
    else:
        def safe_read(name: str) -> list[dict[str, str]]:
            '''隔離 store 的可選空表缺檔時視為沒有角色資料。'''
            try:
                return store.read(name)
            except FileNotFoundError:
                return []

        design_rows = safe_read('voice_design')
        selection_rows = safe_read('voice_selection')
        profile_rows = safe_read('voice_profiles')
        script_rows = safe_read('script')
        active_root = Path(root_dir or store.root_dir)
        design_output = active_root / 'out' / 'voice_design_candidates'
        production_output = active_root / 'out' / 'production'

    selection_by_character = {row.get("character_id", "").strip(): row for row in selection_rows}
    profiles_by_character = {row.get("character_id", "").strip(): row for row in profile_rows}
    design_progress = _voice_design_flow_progress(design_rows, design_output)
    production_progress = _production_flow_progress(script_rows, production_output)
    # 清單模式需要句數；此值只作顯示，不改變既有 take 完成度與生成輸入。
    script_line_counts: dict[str, int] = {}
    for row in script_rows:
        character_id = str(row.get("character_id") or "").strip()
        if character_id:
            script_line_counts[character_id] = script_line_counts.get(character_id, 0) + 1

    # 角色來源：voice_design、script 與 voice_profiles 的聯集（保留出現順序）。
    characters: list[str] = []
    for row in [*design_rows, *script_rows, *profile_rows]:
        character_id = row.get("character_id", "").strip()
        if character_id and character_id not in characters:
            characters.append(character_id)

    flow: list[dict[str, Any]] = []
    for character_id in characters:
        safe_character_id = safe_filename_part(character_id)
        candidate_dir = design_output / safe_character_id
        production_dir = production_output / safe_character_id
        candidate_count = _flow_wav_count(candidate_dir)
        production_count = _flow_wav_count(production_dir)
        candidate_stage = design_progress.get(character_id, {'target': 0, 'completed': 0})
        production_stage = production_progress.get(character_id, {'target': 0, 'completed': 0})

        selection = selection_by_character.get(character_id, {})
        selected_path = selection.get("selected_candidate_path", "").strip()
        selected_ref_exists = False
        if selected_path:
            path = Path(selected_path)
            resolved = path if path.is_absolute() else active_root / path
            selected_ref_exists = resolved.is_file()
        profile = profiles_by_character.get(character_id)

        ref_exists = False
        ref_source = ''
        if profile:
            ref_audio_path = profile.get("ref_audio_path", "").strip()
            ref_source = profile.get('ref_source', '').strip()
            if not ref_source:
                ref_source = (
                    'upload'
                    if normalized_project_path(active_root, ref_audio_path).startswith('data/ref_audio/')
                    else 'candidate'
                )
            if ref_audio_path:
                path = Path(ref_audio_path)
                resolved = path if path.is_absolute() else active_root / path
                ref_exists = resolved.is_file()

        flow.append(
            {
                "character_id": character_id,
                "candidates": candidate_count,
                "candidate_target": candidate_stage['target'],
                "candidate_completed": candidate_stage['completed'],
                "selected": bool(selected_path),
                "selected_ref_exists": selected_ref_exists,
                "profile": profile is not None,
                "profile_ref_exists": ref_exists,
                "ref_source": ref_source,
                "production_takes": production_count,
                "production_completed": production_stage['completed'],
                "script_take_total": production_stage['target'],
                "script_line_count": script_line_counts.get(character_id, 0),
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
    """組裝 FastAPI 應用：靜態頁與 API 路由。"""
    def active_trash_manager() -> TrashManager:
        '''依測試注入或正式根目錄取得同一個回收站管理器。'''
        target_store = store or csv_store
        return trash_store or (
            trash_manager
            if target_store.root_dir == ROOT_DIR
            else TrashManager(target_store.root_dir)
        )

    def active_project_store() -> ProjectStore:
        '''依目前專案根目錄取得同一份 projects.json 管理器。'''
        target_store = store or csv_store
        return projects_store or (
            project_store
            if target_store.root_dir == ROOT_DIR
            else ProjectStore(target_store.root_dir)
        )

    def active_job_manager() -> JobManager:
        '''依注入的專案根目錄取得任務與 errors.csv 管理器。'''
        target_store = store or csv_store
        target_root = (
            path_guard.root_dir
            if path_guard is not None
            else target_store.root_dir
        )
        return manager or (
            job_manager
            if target_root == ROOT_DIR
            else JobManager(target_root)
        )

    def projects_error_response(error: ProjectsError) -> JSONResponse:
        '''把專案資料錯誤轉為可理解且不會靜默清空的 API 回應。'''
        if error.code == 'projects_data_invalid' or error.status_code >= 500:
            active_job_manager().write_webui_error(f'專案工作樹操作失敗：{error}')
        return JSONResponse(
            status_code=error.status_code,
            content={
                'message': str(error),
                'code': error.code,
                'issues': error.issues,
                'backups': error.backups,
                'blocking': error.code == 'projects_data_invalid',
            },
        )

    def active_ref_audio_service() -> RefAudioService:
        '''依目前專案根目錄取得參考音檔上傳服務。'''
        target_store = store or csv_store
        if ref_audio_store is not None:
            return ref_audio_store
        if target_store.root_dir == ROOT_DIR and path_guard is None:
            return ref_audio_service
        guard = path_guard or PathSecurity(target_store.root_dir)
        return RefAudioService(target_store.root_dir, path_guard=guard)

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

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        '''啟動時依持久化設定清除過期 batch；預設關閉且失敗只記錄錯誤。'''
        target_config = config_store or settings_store
        try:
            cleanup = target_config.read().get('trash_auto_cleanup', {})
            if cleanup.get('enabled'):
                active_trash_manager().cleanup_older_than(int(cleanup.get('days') or 30))
        except Exception as error:
            active_job_manager().write_webui_error(f'回收站自動清理失敗：{error}')
        yield

    app = FastAPI(
        title="AI_Voice_Batch Web 控制台",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    # 前端資產僅由專案內建目錄提供，確保離線環境不需 CDN 或建置工具。
    app.mount("/static", StaticFiles(directory=WEBUI_STATIC_DIR), name="static")

    @app.get("/")
    def index() -> FileResponse:
        """回傳單檔前端頁面。"""
        return FileResponse(INDEX_HTML, media_type="text/html")

    @app.get("/api/check")
    def api_check(server: str = Query(default="")) -> JSONResponse:
        """結構化健康檢查報告＋流程進度＋最近錯誤摘要。"""
        report = run_pipeline.collect_check_report(server or None)
        target_store = store or csv_store
        report["flow"] = character_flow_status(target_store.root_dir, target_store)
        report["recent_errors"] = recent_errors()
        report['projects'] = active_project_store().doctor(
            character_ids_from_store(target_store)
        )
        return JSONResponse(report)

    @app.get('/api/projects')
    def api_projects() -> JSONResponse:
        '''回傳專案樹、未分類角色、角色真實流程摘要與一致性問題。'''
        target_store = store or csv_store
        try:
            characters = character_ids_from_store(target_store)
            flow = character_flow_status(target_store.root_dir, target_store)
            return JSONResponse(
                active_project_store().tree_summary(characters, flow)
            )
        except ProjectsError as error:
            return projects_error_response(error)
        except (OSError, CsvValidationError) as error:
            message = f'讀取專案工作樹失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

    @app.post('/api/projects')
    def api_create_project(payload: dict[str, Any]) -> JSONResponse:
        '''建立空專案，不自動移動任何既有角色。'''
        try:
            project = active_project_store().create_project(
                str(payload.get('name') or '')
            )
            return JSONResponse({'project': project}, status_code=201)
        except ProjectsError as error:
            return projects_error_response(error)

    @app.patch('/api/projects/{project_id}')
    def api_rename_project(
        project_id: str,
        payload: dict[str, Any],
    ) -> JSONResponse:
        '''只修改專案顯示名稱，穩定 ID 與工作資料保持不變。'''
        try:
            project = active_project_store().rename_project(
                project_id,
                str(payload.get('name') or ''),
            )
            return JSONResponse({'project': project})
        except ProjectsError as error:
            return projects_error_response(error)

    @app.post('/api/projects/{project_id}/archive')
    def api_archive_project(project_id: str) -> JSONResponse:
        '''封存專案但保留全部角色 membership。'''
        try:
            return JSONResponse(
                {'project': active_project_store().set_archived(project_id, True)}
            )
        except ProjectsError as error:
            return projects_error_response(error)

    @app.post('/api/projects/{project_id}/unarchive')
    def api_unarchive_project(project_id: str) -> JSONResponse:
        '''取消封存並讓專案回到一般工作樹。'''
        try:
            return JSONResponse(
                {'project': active_project_store().set_archived(project_id, False)}
            )
        except ProjectsError as error:
            return projects_error_response(error)

    @app.delete('/api/projects/{project_id}')
    def api_delete_project(project_id: str) -> JSONResponse:
        '''只刪除空專案，不涉及角色、CSV、音訊或回收站。'''
        try:
            return JSONResponse(
                active_project_store().delete_empty_project(project_id)
            )
        except ProjectsError as error:
            return projects_error_response(error)

    @app.post('/api/projects/move-character')
    def api_move_project_character(payload: dict[str, Any]) -> JSONResponse:
        '''以同一支 API 完成選單與拖曳移動；不修改任何音訊或核心 CSV。'''
        target_store = store or csv_store
        target_project_id = payload.get('target_project_id')
        if target_project_id is not None and not isinstance(target_project_id, str):
            return JSONResponse(
                status_code=422,
                content={'message': 'target_project_id 必須是字串或 null'},
            )
        try:
            result = active_project_store().move_character(
                str(payload.get('character_id') or ''),
                target_project_id,
                valid_character_ids=character_ids_from_store(target_store),
            )
            return JSONResponse(result)
        except ProjectsError as error:
            return projects_error_response(error)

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
        elif name == 'voice_design':
            payload['options'] = {
                'voice_description_max_length': target_store.voice_description_max_length,
            }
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

    @app.get('/api/character-labels')
    def api_character_labels() -> JSONResponse:
        '''回傳角色技術 ID 與顯示名稱對照；未命名角色由前端退回顯示技術 ID。'''
        target_store = store or csv_store
        try:
            rows = read_character_labels(target_store)
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        return JSONResponse(
            {
                'rows': rows,
                'labels': {
                    row['character_id']: row['display_name']
                    for row in rows
                },
            }
        )

    @app.put('/api/character/{name}/display-name')
    def api_character_display_name(name: str, payload: dict[str, Any]) -> JSONResponse:
        '''完整重新命名角色，同步核心資料、索引與受控音訊路徑。'''
        target_manager = active_job_manager()
        target_store = store or csv_store
        character_id = str(name or '').strip()
        display_name = str(payload.get('display_name') or '').strip()
        dry_run = payload.get('dry_run', False)
        if not isinstance(dry_run, bool):
            return JSONResponse(
                status_code=422,
                content={'message': 'dry_run 必須是布林值'},
            )
        if (
            target_manager.involves_character(character_id)
            or target_manager.involves_character(display_name)
        ):
            return JSONResponse(
                status_code=409,
                content={'message': '此角色有進行中或排隊的生成任務，請先等待或取消任務'},
            )
        try:
            result = CharacterRenamer(
                target_store.root_dir,
                target_store,
                active_project_store(),
            ).rename(
                character_id,
                display_name,
                dry_run=dry_run,
            )
        except CharacterRenameError as error:
            if error.status_code >= 500:
                target_manager.write_webui_error(str(error))
            return JSONResponse(
                status_code=error.status_code,
                content={'message': str(error), 'code': error.code},
            )
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        except Exception as error:
            message = f'角色重新命名失敗：{error}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

        cache_invalidated = True
        if not dry_run:
            target_scanner = scanner
            if target_scanner is None:
                target_scanner = (
                    audio_scanner
                    if target_store.root_dir == ROOT_DIR
                    else AudioScanner(target_store.root_dir)
                )
            try:
                target_scanner.invalidate_cache()
            except OSError as error:
                cache_invalidated = False
                result['warnings'].append(f'掃描快取清除失敗：{error}')
                target_manager.write_webui_error(
                    f'角色重新命名後清除掃描快取失敗：{error}'
                )
        result['cache_invalidated'] = cache_invalidated
        return JSONResponse(result)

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
    def api_selection_apply(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''先確保選音表，再驗證候選；可用 character_id 只套用單一角色（一步定音）。'''
        target_store = store or csv_store
        character_id = str((payload or {}).get('character_id') or '').strip()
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
            character_ids={character_id} if character_id else None,
        )
        result['character_id'] = character_id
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

    @app.get('/api/production/plan')
    def api_production_plan() -> JSONResponse:
        '''回傳台詞正式生成前的 take、略過與缺 profile 預估。'''
        target_store = store or csv_store
        try:
            script_rows = target_store.read('script')
            profile_rows = target_store.read('voice_profiles')
        except FileNotFoundError as error:
            return JSONResponse(status_code=404, content={'message': str(error)})
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        return JSONResponse(build_production_plan(target_store.root_dir, script_rows, profile_rows))

    @app.get('/api/character/{name}/impact')
    def api_character_impact(name: str) -> JSONResponse:
        '''回傳角色刪除前影響預覽；相關生成任務活動中時拒絕。'''
        target_manager = active_job_manager()
        if target_manager.involves_character(name):
            return JSONResponse(
                status_code=409,
                content={'message': '此角色有進行中或排隊的生成任務，請先等待或取消任務'},
            )
        target_store = store or csv_store
        target_scanner = scanner
        if target_scanner is None:
            target_scanner = (
                audio_scanner
                if target_store.root_dir == ROOT_DIR
                else AudioScanner(target_store.root_dir)
            )
        configured_input = comfy_input_dir
        if configured_input is None:
            configured_input = Path(str(get_app_config().get('comfy.input_dir'))).expanduser()
        return JSONResponse(
            target_scanner.character_impact(name, comfy_input_dir=configured_input)
        )

    @app.post('/api/character/{name}/delete')
    def api_character_delete(name: str, payload: dict[str, Any] | None = None) -> JSONResponse:
        '''依勾選範圍把角色音檔移入回收站、刪除核心 CSV 列並回傳 batch id。'''
        target_manager = active_job_manager()
        if target_manager.involves_character(name):
            return JSONResponse(
                status_code=409,
                content={'message': '此角色有進行中或排隊的生成任務，請先等待或取消任務'},
            )
        raw_scopes = payload or {}
        invalid = [
            key for key in CHARACTER_DELETE_SCOPES
            if key in raw_scopes and not isinstance(raw_scopes[key], bool)
        ]
        if invalid:
            return JSONResponse(
                status_code=422,
                content={'message': f'刪除範圍必須是布林值：{", ".join(invalid)}'},
            )
        scopes = {key: bool(raw_scopes.get(key, True)) for key in CHARACTER_DELETE_SCOPES}
        if not any(scopes.values()):
            return JSONResponse(status_code=422, content={'message': '至少勾選一個刪除範圍'})

        target_store = store or csv_store
        target_projects = active_project_store()
        try:
            projects_snapshot = target_projects.snapshot()
            original_project_id = target_projects.membership(projects_snapshot, name)
        except ProjectsError as error:
            return projects_error_response(error)
        target_scanner = scanner
        if target_scanner is None:
            target_scanner = (
                audio_scanner
                if target_store.root_dir == ROOT_DIR
                else AudioScanner(target_store.root_dir)
            )
        impact = target_scanner.character_impact(name, comfy_input_dir=comfy_input_dir)
        current_count = (
            impact['candidates']['count']
            + impact['production']['count']
            + sum(impact['csv_rows'].values())
            + int(bool(impact['ref_audio']['path']))
        )
        if current_count == 0:
            return JSONResponse(status_code=404, content={'message': f'找不到角色：{name}'})

        files = collect_character_delete_files(target_store.root_dir, name, scopes, impact)
        snapshots: list[dict[str, Any]] = []
        membership_removed = False
        membership_attempted = False
        try:
            if scopes['design_rows']:
                snapshots.extend(
                    target_store.delete_rows_by_key(
                        'voice_design', 'character_id', name, inherit_blank=True
                    )
                )
                snapshots.extend(
                    target_store.delete_rows_by_key('voice_selection', 'character_id', name)
                )
            if scopes['ref_and_profile']:
                snapshots.extend(
                    target_store.delete_rows_by_key('voice_profiles', 'character_id', name)
                )
            if scopes['script_rows']:
                snapshots.extend(target_store.delete_rows_by_key('script', 'character_id', name))
            if all(
                scopes[key]
                for key in ('design_rows', 'ref_and_profile', 'script_rows')
            ):
                try:
                    snapshots.extend(
                        target_store.delete_rows_by_key(
                            'character_labels',
                            'character_id',
                            name,
                        )
                    )
                except FileNotFoundError:
                    pass

            character_still_exists = any(
                character_id.casefold() == name.casefold()
                for character_id in character_ids_from_store(target_store)
            )
            if not character_still_exists:
                membership_attempted = True
                target_projects.remove_character(name)
                membership_removed = original_project_id is not None

            target_trash = trash_store or (
                trash_manager
                if target_store.root_dir == ROOT_DIR
                else TrashManager(target_store.root_dir)
            )
            manifest = target_trash.move_to_trash(
                files,
                action_type='character',
                safe_name=name,
                csv_rows=snapshots,
                metadata={
                    'character_id': name,
                    'scopes': scopes,
                    'project_id': original_project_id,
                },
            )
        except Exception as error:
            rollback_errors: list[str] = []
            if membership_attempted:
                try:
                    target_projects.restore_snapshot(projects_snapshot)
                except Exception as rollback_error:
                    rollback_errors.append(f'projects.json: {rollback_error}')
            for table in reversed(list(dict.fromkeys(item['table'] for item in snapshots))):
                try:
                    target_store.restore_rows(
                        table,
                        [item for item in snapshots if item['table'] == table],
                    )
                except Exception as rollback_error:
                    rollback_errors.append(f'{table}: {rollback_error}')
            message = f'角色刪除失敗，已嘗試回復：{error}'
            if rollback_errors:
                message += f'；CSV 回復異常：{"；".join(rollback_errors)}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

        cache_invalidated = True
        try:
            target_scanner.invalidate_cache()
        except OSError as error:
            cache_invalidated = False
            target_manager.write_webui_error(f'角色刪除後清除掃描快取失敗：{error}')

        return JSONResponse(
            {
                'batch_id': manifest['batch_id'],
                'character_id': name,
                'scopes': scopes,
                'moved_files': len(manifest['files']),
                'removed_csv_rows': len(snapshots),
                'project_id': original_project_id,
                'membership_removed': membership_removed,
                'cache_invalidated': cache_invalidated,
            }
        )

    @app.post('/api/trash/{batch_id}/restore')
    def api_trash_restore(
        batch_id: str,
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''不覆寫地還原指定 batch，逐項回報檔案與 CSV 衝突。'''
        target_store = store or csv_store
        target_manager = active_job_manager()
        target_trash = trash_store or (
            trash_manager
            if target_store.root_dir == ROOT_DIR
            else TrashManager(target_store.root_dir)
        )
        try:
            source_paths: list[str] | None = None
            if payload is not None and 'paths' in payload:
                raw_paths = payload.get('paths')
                if not isinstance(raw_paths, list) or not all(
                    isinstance(path, str) and path.strip() for path in raw_paths
                ):
                    return JSONResponse(
                        status_code=422,
                        content={'message': 'paths 必須是非空路徑字串陣列'},
                    )
                source_paths = raw_paths
            report = target_trash.restore_batch(
                batch_id,
                target_store,
                source_paths=source_paths,
            )
            membership_restored = False
            if (
                report.get('action_type') == 'character'
                and report.get('character_id')
                and any(
                    character_id.casefold() == str(report['character_id']).casefold()
                    for character_id in character_ids_from_store(target_store)
                )
            ):
                membership = active_project_store().restore_character_membership(
                    str(report['character_id']),
                    report.get('project_id'),
                )
                membership_restored = not membership.get('no_op', False)
                report['target_project_id'] = membership.get('target_project_id')
            report['membership_restored'] = membership_restored
            target_scanner = scanner or (
                audio_scanner
                if target_store.root_dir == ROOT_DIR
                else AudioScanner(target_store.root_dir)
            )
            try:
                target_scanner.invalidate_cache()
                report['cache_invalidated'] = True
            except OSError as error:
                report['cache_invalidated'] = False
                target_manager.write_webui_error(f'回收站還原後清除掃描快取失敗：{error}')
            return JSONResponse(report)
        except (TrashError, UnsafePathError, ProjectsError, ValueError, OSError) as error:
            message = f'還原回收站項目失敗：{error}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=400, content={'message': message})

    @app.get('/api/trash')
    def api_trash_list() -> JSONResponse:
        '''回傳回收站容量、batch 摘要與檔案明細。'''
        try:
            return JSONResponse(active_trash_manager().list_batches())
        except (TrashError, UnsafePathError, OSError) as error:
            return JSONResponse(status_code=500, content={'message': f'讀取回收站失敗：{error}'})

    @app.post('/api/trash/{batch_id}/purge')
    def api_trash_purge(batch_id: str, payload: dict[str, Any]) -> JSONResponse:
        '''永久刪除單一 batch；API 也要求明確確認字串。'''
        if payload.get('confirmation') != '永久刪除':
            return JSONResponse(status_code=422, content={'message': '請先完成永久刪除的雙重確認'})
        try:
            return JSONResponse(active_trash_manager().purge_batch(batch_id))
        except (TrashError, UnsafePathError, OSError) as error:
            message = f'永久刪除回收站項目失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=400, content={'message': message})

    @app.post('/api/trash/clear')
    def api_trash_clear(payload: dict[str, Any]) -> JSONResponse:
        '''永久清空全部 batch；只有確認字串完全等於「清空」才執行。'''
        if payload.get('confirmation') != '清空':
            return JSONResponse(status_code=422, content={'message': '請輸入「清空」後再執行'})
        try:
            return JSONResponse(active_trash_manager().clear_all())
        except (TrashError, UnsafePathError, OSError) as error:
            message = f'清空回收站失敗：{error}'
            active_job_manager().write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

    @app.post('/api/audio/trash')
    def api_audio_trash(payload: dict[str, Any]) -> JSONResponse:
        '''把候選或成品單檔移入當日回收 batch，並先執行引用守門。'''
        raw_path = str(payload.get('path') or '').strip()
        confirm_selected = payload.get('confirm_selected', False)
        if not isinstance(confirm_selected, bool):
            return JSONResponse(status_code=422, content={'message': 'confirm_selected 必須是布林值'})
        target_store = store or csv_store
        guard = path_guard or (
            path_security
            if target_store.root_dir == ROOT_DIR
            else PathSecurity(target_store.root_dir)
        )
        try:
            audio_path = guard.resolve_audio(raw_path)
        except UnsafePathError as error:
            return JSONResponse(status_code=400, content={'message': str(error)})

        try:
            dependencies = single_audio_dependencies(target_store.root_dir, audio_path, target_store)
        except (CsvValidationError, OSError, csv.Error) as error:
            return JSONResponse(status_code=422, content={'message': f'無法檢查音檔引用：{error}'})
        if dependencies['profile_characters']:
            characters = '、'.join(dependencies['profile_characters'])
            return JSONResponse(
                status_code=409,
                content={
                    'code': 'profile_ref',
                    'characters': dependencies['profile_characters'],
                    'message': f'此檔為角色 {characters} 的參考音檔，請先更換參考音檔或刪除整個角色',
                },
            )
        if dependencies['in_take_selection'] and not confirm_selected:
            return JSONResponse(
                status_code=409,
                content={
                    'code': 'take_selected',
                    'requires_confirmation': True,
                    'message': '此檔已列入 take_selection；再次確認後仍可移至回收站',
                },
            )

        target_manager = active_job_manager()
        target_trash = trash_store or (
            trash_manager
            if target_store.root_dir == ROOT_DIR
            else TrashManager(target_store.root_dir)
        )
        try:
            manifest = target_trash.move_file_to_daily_batch(audio_path)
        except (TrashError, UnsafePathError, OSError) as error:
            message = f'移至回收站失敗：{error}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})
        return JSONResponse(
            {
                'batch_id': manifest['batch_id'],
                'path': normalized_project_path(target_store.root_dir, str(audio_path)),
                'in_take_selection': dependencies['in_take_selection'],
            }
        )

    @app.get('/api/logs/{name}')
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

    @app.get('/api/settings')
    def api_get_settings() -> JSONResponse:
        '''讀取 server 覆寫與工具頁需要的唯讀本機資訊。'''
        target_store = store or csv_store
        target_config = config_store or settings_store
        try:
            payload: dict[str, Any] = target_config.read()
        except SettingsValidationError as error:
            return JSONResponse(status_code=500, content={'message': str(error)})
        app_config = get_app_config()

        def _as_display_number(value: float) -> int | float:
            '''整數值不帶小數點顯示（維持 v1.1 的 20／30 呈現）。'''
            return int(value) if float(value).is_integer() else value

        payload['info'] = {
            'project_root': str(target_store.root_dir),
            'comfy_input_dir': app_config.get('comfy.input_dir'),
            'max_new_tokens': app_config.get('generation.max_new_tokens'),
            'voice_design_max_seconds': _as_display_number(app_config.get('generation.max_duration_stage1')),
            'production_max_seconds': _as_display_number(app_config.get('generation.max_duration_stage2')),
        }
        return JSONResponse(payload)

    @app.get('/api/engines')
    def api_list_engines() -> JSONResponse:
        '''列出全部已註冊引擎：active 標記、能力宣告與逐引擎 doctor（E4 引擎區）。'''
        from engines.base import EngineError
        from engines.registry import list_engines

        try:
            return JSONResponse(list_engines(config_path=engines_config_path))
        except EngineError as error:
            return JSONResponse(status_code=500, content={'message': str(error)})

    @app.post('/api/engines/active')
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

    @app.get('/api/audio-files')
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

    @app.post('/api/ref_audio/upload')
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

    @app.post('/api/profile/from_ref')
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

    @app.get('/api/app-config')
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

    @app.put('/api/app-config')
    def api_put_app_config(payload: dict[str, Any]) -> JSONResponse:
        '''驗證並原子寫入 config/app_config.json，成功後重新載入全域設定。'''
        try:
            save_machine_config(payload, machine_config_path)
        except ConfigError as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        except OSError as error:
            return JSONResponse(status_code=500, content={'message': f'寫入設定檔失敗：{error}'})
        return api_get_app_config()

    @app.post('/api/app-config/test')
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

    @app.put('/api/settings')
    def api_put_settings(payload: dict[str, Any]) -> JSONResponse:
        '''驗證並原子保存 Web 控制台設定。'''
        target_config = config_store or settings_store
        try:
            saved = target_config.write(payload)
        except SettingsValidationError as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        return JSONResponse(saved)

    @app.post('/api/os/open-folder')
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

    @app.post('/api/jobs')
    async def api_start_job(payload: dict[str, Any]) -> JSONResponse:
        '''啟動白名單任務；同時間已有任務時回 409。'''
        target_manager = active_job_manager()
        job_type = str(payload.get('type') or '').strip()
        server = str(payload.get('server') or '').strip()
        character_id = str(payload.get('character_id') or '').strip()
        options = {
            key: str(payload.get(key) or '').strip()
            for key in ('text', 'ref_path', 'ref_text', 'language', 'profile_id')
        }
        raw_character_ids = payload.get('character_ids')
        if raw_character_ids is not None:
            if (
                job_type not in {'voice_design', 'production'}
                or not isinstance(raw_character_ids, list)
                or not all(isinstance(item, str) for item in raw_character_ids)
            ):
                return JSONResponse(
                    status_code=422,
                    content={'message': 'character_ids 只可用於兩階段生成，且必須是字串陣列'},
                )
            # 專案範圍在 Web 層展開為技術角色 ID；核心生成不接收 project 物件。
            scoped_characters = list(dict.fromkeys(
                item.strip() for item in raw_character_ids if item.strip()
            ))
            valid_characters = set(character_ids_from_store(store or csv_store))
            unknown_characters = [
                character for character in scoped_characters
                if character not in valid_characters
            ]
            if not scoped_characters:
                return JSONResponse(
                    status_code=422,
                    content={'message': '目前範圍沒有可生成的角色'},
                )
            if unknown_characters:
                return JSONResponse(
                    status_code=422,
                    content={'message': f'找不到角色：{"、".join(unknown_characters)}'},
                )
            options['character_ids'] = scoped_characters
        if job_type == 'clone_preview' and options['ref_path']:
            guard = path_guard or path_security
            target_store = store or csv_store
            try:
                resolved_ref = guard.resolve_profile_ref_audio(options['ref_path'])
                options['ref_path'] = resolved_ref.relative_to(target_store.root_dir).as_posix()
            except UnsafePathError as error:
                return JSONResponse(status_code=422, content={'message': str(error)})
        try:
            snapshot = await target_manager.start(job_type, server, character_id, options)
        except (UnknownJobTypeError, JobPayloadError) as error:
            return JSONResponse(status_code=422, content={'message': str(error)})
        except (JobConflictError, ProtectedOutputExistsError) as error:
            return JSONResponse(status_code=409, content={'message': str(error)})
        return JSONResponse(snapshot)

    @app.get('/api/jobs/current')
    async def api_current_job() -> JSONResponse:
        '''回傳斷線重連所需的目前任務完整快照。'''
        target_manager = active_job_manager()
        return JSONResponse(target_manager.current())

    @app.post('/api/jobs/current/cancel')
    async def api_cancel_job() -> JSONResponse:
        '''取消目前任務；沒有活動任務時回傳現況。'''
        target_manager = active_job_manager()
        return JSONResponse(await target_manager.cancel())

    @app.websocket('/ws/jobs')
    async def websocket_jobs(websocket: WebSocket) -> None:
        '''傳送 state、log 與 progress；前端斷線後可重新連線。'''
        target_manager = active_job_manager()
        await websocket.accept()
        queue = target_manager.subscribe()
        try:
            await websocket.send_json({'type': 'state', 'job': target_manager.current()})
            while True:
                queue_task = asyncio.create_task(queue.get())
                receive_task = asyncio.create_task(websocket.receive())
                done, pending = await asyncio.wait(
                    {queue_task, receive_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                if receive_task in done:
                    incoming = receive_task.result()
                    if incoming.get('type') == 'websocket.disconnect':
                        break
                if queue_task in done:
                    await websocket.send_json(queue_task.result())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            target_manager.unsubscribe(queue)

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

    @app.get('/api/storage/report')
    def api_storage_report() -> JSONResponse:
        '''儲存空間盤點（唯讀）：各消耗點大小、可回收量、外部快取；不刪除任何檔案。'''
        target_scanner = scanner or audio_scanner
        reporter = (
            storage_reporter
            if target_scanner is audio_scanner
            else StorageReporter(target_scanner.root_dir, scanner=target_scanner)
        )
        try:
            result = reporter.report()
        except OSError as error:
            return storage_error_response('儲存盤點失敗', error)
        return JSONResponse(result)

    def active_storage_reporter() -> StorageReporter:
        '''依測試注入或正式根目錄取得盤點器（重用同一掃描器）。'''
        target_scanner = scanner or audio_scanner
        if target_scanner is audio_scanner:
            return storage_reporter
        return StorageReporter(target_scanner.root_dir, scanner=target_scanner)

    def storage_error_response(action: str, error: object) -> JSONResponse:
        '''將儲存維護失敗寫入 errors.csv，並回傳一致的 500 訊息。'''
        target_store = store or csv_store
        target_manager = manager or (
            job_manager
            if target_store.root_dir == ROOT_DIR
            else JobManager(target_store.root_dir)
        )
        message = f'{action}：{error}'
        target_manager.write_webui_error(message)
        return JSONResponse(status_code=500, content={'message': message})

    @app.post('/api/storage/reclaim/caches')
    def api_storage_reclaim_caches() -> JSONResponse:
        '''B0：清可再生快取（非音訊，直接刪）；下次掃描自動重建。'''
        try:
            result = active_storage_reporter().clear_caches()
        except OSError as error:
            return storage_error_response('清理快取失敗', error)
        if result.get('errors'):
            target_store = store or csv_store
            target_manager = manager or (
                job_manager
                if target_store.root_dir == ROOT_DIR
                else JobManager(target_store.root_dir)
            )
            target_manager.write_webui_error(
                '清理快取部分失敗：' + '；'.join(str(item) for item in result['errors'])
            )
        return JSONResponse(result)

    @app.post('/api/storage/reclaim/candidates')
    def api_storage_reclaim_candidates(payload: dict[str, Any] | None = None) -> JSONResponse:
        '''B2：把未選用候選逐角色移入回收站；使用中候選保護、未定音角色略過、忙碌角色跳過。'''
        character_ids: list[str] | None = None
        if payload is not None and payload.get('character_ids') is not None:
            raw = payload.get('character_ids')
            if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
                return JSONResponse(
                    status_code=422, content={'message': 'character_ids 必須是字串陣列'}
                )
            character_ids = raw
        target_manager = active_job_manager()
        try:
            result = active_storage_reporter().reclaim_candidates(
                active_trash_manager(),
                character_ids=character_ids,
                is_busy=target_manager.involves_character,
            )
        except (TrashError, UnsafePathError, OSError) as error:
            return storage_error_response('回收候選失敗', error)
        return JSONResponse(result)

    @app.post('/api/storage/reclaim/clone-previews')
    def api_storage_reclaim_clone_previews() -> JSONResponse:
        '''B3：把克隆試聽暫存 wav 移入回收站；preview_log.csv 保留。'''
        try:
            result = active_storage_reporter().reclaim_clone_previews(active_trash_manager())
        except (TrashError, UnsafePathError, OSError) as error:
            return storage_error_response('回收克隆試聽失敗', error)
        return JSONResponse(result)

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

    @app.get('/api/audio/download')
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

    return app
