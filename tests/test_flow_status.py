'''驗證總覽流程訊號條使用目前流程規格與實際音檔計算完成度。'''

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from pipeline_common import build_production_filename, build_voice_design_filename, safe_filename_part


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    '''以專案慣用的 UTF-8 BOM 建立隔離測試 CSV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _configure_flow_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    '''把流程統計所讀取的核心資料與輸出目錄切到隔離目錄。'''
    import run_pipeline
    import webui.app as webui_app

    data = tmp_path / 'data'
    monkeypatch.setattr(webui_app, 'ROOT_DIR', tmp_path)
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_CSV', data / 'voice_design.csv')
    monkeypatch.setattr(run_pipeline, 'VOICE_SELECTION_CSV', data / 'voice_selection.csv')
    monkeypatch.setattr(run_pipeline, 'VOICE_PROFILES_CSV', data / 'voice_profiles.csv')
    monkeypatch.setattr(run_pipeline, 'SCRIPT_CSV', data / 'script.csv')
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_OUT', tmp_path / 'out' / 'voice_design_candidates')
    monkeypatch.setattr(run_pipeline, 'PRODUCTION_OUT', tmp_path / 'out' / 'production')
    return run_pipeline, webui_app


def test_flow_status_counts_only_current_planned_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''完成度只計入目前 CSV 對應檔名，舊成品與暫存音訊另計但不可冒充完成。'''
    run_pipeline, webui_app = _configure_flow_paths(tmp_path, monkeypatch)
    character = '角色 A'
    design_rows = [
        {
            'voice_id': 'VOICE 1',
            'character_id': character,
            'voice_design_prompt': '穩定清楚',
            'audition_text': '第一句',
            'audition_count': '2',
        },
        {
            'voice_id': '',
            'character_id': '',
            'voice_design_prompt': '',
            'audition_text': '第二句',
            'audition_count': '1',
        },
    ]
    script_row = {
        'line_id': 'LINE 1',
        'character_id': character,
        'text': '正式台詞',
        'emotion': '平靜',
        'take_count': '3',
    }
    _write_csv(
        run_pipeline.VOICE_DESIGN_CSV,
        ['voice_id', 'character_id', 'voice_design_prompt', 'audition_text', 'audition_count'],
        design_rows,
    )
    candidate_dir = run_pipeline.VOICE_DESIGN_OUT / safe_filename_part(character)
    candidate_dir.mkdir(parents=True)
    first_planned = candidate_dir / build_voice_design_filename(
        {**design_rows[0], 'sample_number': 1},
        1,
    )
    second_planned = candidate_dir / build_voice_design_filename(
        {**design_rows[0], 'sample_number': 1},
        2,
    )
    first_planned.write_bytes(b'candidate-1')
    second_planned.write_bytes(b'candidate-2')
    (candidate_dir / '舊候選.wav').write_bytes(b'legacy')
    (candidate_dir / '生成中.__comfy_tmp.wav').write_bytes(b'temporary')

    selected_relative = first_planned.relative_to(tmp_path).as_posix()
    _write_csv(
        run_pipeline.VOICE_SELECTION_CSV,
        ['character_id', 'selected_candidate_path', 'ref_text', 'language', 'profile_id'],
        [{
            'character_id': character,
            'selected_candidate_path': selected_relative,
            'ref_text': '第一句',
            'language': 'Chinese',
            'profile_id': 'ROLE_A_PROFILE',
        }],
    )
    _write_csv(
        run_pipeline.VOICE_PROFILES_CSV,
        ['character_id', 'profile_id', 'ref_audio_path', 'ref_text', 'language', 'engine', 'ref_source'],
        [{
            'character_id': character,
            'profile_id': 'ROLE_A_PROFILE',
            'ref_audio_path': selected_relative,
            'ref_text': '第一句',
            'language': 'Chinese',
            'engine': 'qwen3_comfy',
            'ref_source': 'candidate',
        }],
    )
    _write_csv(
        run_pipeline.SCRIPT_CSV,
        ['line_id', 'character_id', 'text', 'emotion', 'take_count'],
        [script_row],
    )
    production_dir = run_pipeline.PRODUCTION_OUT / safe_filename_part(character)
    production_dir.mkdir(parents=True)
    (production_dir / build_production_filename(script_row, 1)).write_bytes(b'take-1')
    (production_dir / '舊台詞_take99.wav').write_bytes(b'legacy')
    (production_dir / '生成中.__comfy_tmp.wav').write_bytes(b'temporary')

    flow = webui_app.character_flow_status()

    assert flow == [{
        'character_id': character,
        'candidates': 3,
        'candidate_target': 3,
        'candidate_completed': 2,
        'selected': True,
        'selected_ref_exists': True,
        'profile': True,
        'profile_ref_exists': True,
        'ref_source': 'candidate',
        'production_takes': 2,
        'production_completed': 1,
        'script_take_total': 3,
        'script_line_count': 1,
    }]


def test_flow_status_does_not_treat_missing_paths_or_directories_as_audio(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''選音路徑缺檔與 profile 指向目錄時都必須回報未完成。'''
    run_pipeline, webui_app = _configure_flow_paths(tmp_path, monkeypatch)
    character = 'CLONE'
    _write_csv(
        run_pipeline.VOICE_DESIGN_CSV,
        ['voice_id', 'character_id', 'voice_design_prompt', 'audition_text', 'audition_count'],
        [],
    )
    _write_csv(
        run_pipeline.VOICE_SELECTION_CSV,
        ['character_id', 'selected_candidate_path', 'ref_text', 'language', 'profile_id'],
        [{
            'character_id': character,
            'selected_candidate_path': 'out/voice_design_candidates/CLONE/遺失.wav',
            'ref_text': '內容',
            'language': 'Chinese',
            'profile_id': 'CLONE_PROFILE',
        }],
    )
    ref_directory = tmp_path / 'data' / 'ref_audio'
    ref_directory.mkdir(parents=True)
    _write_csv(
        run_pipeline.VOICE_PROFILES_CSV,
        ['character_id', 'profile_id', 'ref_audio_path', 'ref_text', 'language', 'engine', 'ref_source'],
        [{
            'character_id': character,
            'profile_id': 'CLONE_PROFILE',
            'ref_audio_path': ref_directory.relative_to(tmp_path).as_posix(),
            'ref_text': '內容',
            'language': 'Chinese',
            'engine': 'qwen3_comfy',
            'ref_source': 'upload',
        }],
    )
    _write_csv(
        run_pipeline.SCRIPT_CSV,
        ['line_id', 'character_id', 'text', 'emotion', 'take_count'],
        [],
    )

    item = webui_app.character_flow_status()[0]

    assert item['selected'] is True
    assert item['selected_ref_exists'] is False
    assert item['profile'] is True
    assert item['profile_ref_exists'] is False
