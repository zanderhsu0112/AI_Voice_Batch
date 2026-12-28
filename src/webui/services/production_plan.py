from __future__ import annotations

from pathlib import Path
from typing import Any

import run_pipeline
from production_takes import ProductionTakeIndex


def build_production_plan(
    root_dir: Path,
    script_rows: list[dict[str, str]],
    profile_rows: list[dict[str, str]],
) -> dict[str, Any]:
    '''以 active 數量與永久遞增編號，預估補缺 take 與缺 profile。'''
    root = Path(root_dir).resolve()
    take_index = ProductionTakeIndex(root, script_rows)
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
    active_total = 0
    global_historical_max = 0
    for row in script_rows:
        character_id = str(row.get('character_id') or '').strip()
        take_plan = take_index.line_plan(row)
        take_count = take_plan.target_count
        missing_profile = character_id not in profile_characters
        if (
            missing_profile
            and take_plan.missing_count > 0
            and character_id not in missing_profiles
        ):
            missing_profiles.append(character_id)
        total += take_count
        active_total += take_plan.active_count
        # 相容欄位仍表示「本輪目標中可略過的數量」；額外 takes 不使其超過 total。
        skipped_exists += min(take_plan.active_count, take_count)
        missing_profile_takes += take_plan.missing_count if missing_profile else 0
        global_historical_max = max(global_historical_max, take_plan.historical_max_take)

        for active_take in take_plan.active_takes:
            items.append(
                {
                    'line_id': str(row.get('line_id') or ''),
                    'character_id': character_id,
                    'take_number': active_take.take_number,
                    'output_path': active_take.path.relative_to(root).as_posix(),
                    'exists': True,
                    'missing_profile': missing_profile,
                }
            )
        for take_number in take_plan.planned_take_numbers:
            output_path = take_index.output_path(row, take_number)
            items.append(
                {
                    'line_id': str(row.get('line_id') or ''),
                    'character_id': character_id,
                    'take_number': take_number,
                    'output_path': output_path.relative_to(root).as_posix(),
                    'exists': False,
                    'missing_profile': missing_profile,
                }
            )
        # v1.1：逐列彙總，供台詞列狀態欄顯示 ✓N takes／缺 N／未定音。
        lines.append(
            {
                'line_id': str(row.get('line_id') or ''),
                'character_id': character_id,
                'take_count': take_count,
                'exists': take_plan.active_count,
                'pending': take_plan.missing_count,
                'missing_profile': missing_profile,
                'target_count': take_count,
                'active_count': take_plan.active_count,
                'missing_count': take_plan.missing_count,
                'active_take_numbers': list(take_plan.active_take_numbers),
                'historical_max_take': take_plan.historical_max_take,
                'next_take_number': take_plan.next_take_number,
                'planned_take_numbers': list(take_plan.planned_take_numbers),
            }
        )
    # E4：profile 的 engine 與 active 引擎不符時提示（可續跑——部分引擎間 ref 音檔可通用，由使用者判斷）。
    active_engine = run_pipeline.active_engine_name()
    engine_mismatches: list[dict[str, str]] = []
    used_characters = {str(row.get('character_id') or '').strip() for row in script_rows}
    for profile_row in profile_rows:
        character_id = str(profile_row.get('character_id') or '').strip()
        profile_engine = str(profile_row.get('engine') or '').strip() or 'qwen3_comfy'
        # 兩個工作流都能直接使用同一份參考音檔。
        if {profile_engine, active_engine} == {'qwen3_comfy', 'indextts_25'}:
            continue
        if character_id and character_id in used_characters and profile_engine != active_engine:
            engine_mismatches.append(
                {'character_id': character_id, 'profile_engine': profile_engine, 'active_engine': active_engine}
            )

    return {
        'total': total,
        'skipped_exists': skipped_exists,
        'pending': sum(item['missing_count'] for item in lines),
        'target_count': total,
        'active_count': active_total,
        'missing_count': sum(item['missing_count'] for item in lines),
        'historical_max_take': global_historical_max,
        'missing_profile_count': len(missing_profiles),
        'missing_profile_takes': missing_profile_takes,
        'missing_profiles': missing_profiles,
        'items': items,
        'lines': lines,
        'active_engine': active_engine,
        'engine_mismatches': engine_mismatches,
    }
