from __future__ import annotations

from pathlib import Path
from typing import Any

import run_pipeline
from pipeline_common import (
    build_voice_design_filename,
    safe_filename_part,
)
from production_takes import ProductionTakeIndex

from webui.csv_store import CsvStore
from webui.dependencies import ROOT_DIR
from webui.services.workspace_scope import normalized_project_path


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
    '''依 active-count 語意，統計各角色目標數與目前有效正式 take。'''
    production_root = Path(output_root or run_pipeline.PRODUCTION_OUT).resolve()
    # production root 固定為 <project>/out/production；共用 index 會一次掃描，不逐列重掃資料夾。
    root_dir = production_root.parents[1]
    take_index = ProductionTakeIndex(root_dir, script_rows)
    progress: dict[str, dict[str, int]] = {}
    for row in script_rows:
        character_id = str(row.get('character_id') or '').strip()
        if not character_id:
            continue
        take_plan = take_index.line_plan(row)
        target = take_plan.target_count
        item = progress.setdefault(character_id, {'target': 0, 'completed': 0})
        item['target'] += target
        item['completed'] += take_plan.active_count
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
