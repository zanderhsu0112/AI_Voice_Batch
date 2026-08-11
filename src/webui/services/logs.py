from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import run_pipeline

from webui.trash import TrashManager


LOG_FILES = {
    'voice_design_manifest': 'voice_design_manifest.csv',
    'production_manifest': 'production_manifest.csv',
    'manifest': 'manifest.csv',
    'errors': 'errors.csv',
}

LOG_AUDIO_PATH_COLUMNS = ('output_path', 'output_wav', 'wav_path')


def _row_audio_path(row: dict[str, str]) -> str:
    """取得紀錄列第一個有效的音訊欄位。"""
    return next(
        (
            str(row.get(column) or '').strip()
            for column in LOG_AUDIO_PATH_COLUMNS
            if str(row.get(column) or '').strip()
        ),
        '',
    )


def _visible_audio_rows(
    root_dir: Path,
    name: str,
    rows: list[dict[str, str]],
) -> list[dict[str, str]]:
    """保留可操作或可還原的音訊紀錄，隱藏已永久清空項目。"""
    if name == 'errors':
        return rows
    row_paths = [_row_audio_path(row) for row in rows]
    unique_paths = list(dict.fromkeys(path for path in row_paths if path))
    states = TrashManager(Path(root_dir)).file_states(unique_paths)
    visible: list[dict[str, str]] = []
    for row, audio_path in zip(rows, row_paths):
        if not audio_path:
            visible.append(row)
            continue
        state = states.get(audio_path, 'cleared')
        # cleared 仍保留於 append-only CSV，但不應進入 UI 的總數與分頁。
        if state not in {'available', 'trash'}:
            continue
        row['_file_state'] = state
        row['_file_status'] = (
            '可播放' if state == 'available' else '已移除（回收站）'
        )
        visible.append(row)
    return visible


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
    # 顯示政策必須早於排序、總數與分頁，避免已清空列造成空頁。
    rows = _visible_audio_rows(Path(root_dir), name, rows)
    if sort_by and sort_by in columns:
        rows.sort(
            key=lambda row: row.get(sort_by, '').casefold(),
            reverse=sort_dir.casefold() == 'desc',
        )
    total = len(rows)
    page_rows = rows[offset:offset + limit]
    return {
        'name': name,
        'columns': columns,
        'rows': page_rows,
        'offset': offset,
        'limit': limit,
        'total': total,
    }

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
