from __future__ import annotations

from pathlib import Path
from typing import Any

import run_pipeline
from pipeline_common import build_production_filename, safe_filename_part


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
