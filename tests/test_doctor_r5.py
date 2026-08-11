'''R5 參考音檔、ffmpeg、克隆預覽統計與 CLI/Web 同步健康檢查。'''

from __future__ import annotations

import argparse
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import run_pipeline
from webui.app import create_app


def test_environment_checks_ref_audio_writable_and_ffmpeg_warn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''上傳目錄可寫為 pass；缺 ffmpeg 只回 warn 且說明仍可用格式。'''
    ref_dir = tmp_path / 'data' / 'ref_audio'
    ref_dir.mkdir(parents=True)
    monkeypatch.setattr(run_pipeline, 'REF_AUDIO_DIR', ref_dir)
    monkeypatch.setattr(run_pipeline.shutil, 'which', lambda name: None)

    section = run_pipeline.collect_environment_section()

    ref_item = next(item for item in section['items'] if '參考音檔上傳目錄' in item['message'])
    ffmpeg_item = next(item for item in section['items'] if 'ffmpeg' in item['message'])
    assert ref_item['status'] == 'pass'
    assert ffmpeg_item['status'] == 'warn'
    assert 'wav／flac／ogg 仍可用' in ffmpeg_item['message']
    assert not list(ref_dir.glob('.avb_write_probe_*.tmp'))


def test_environment_reports_missing_ref_dir_and_available_ffmpeg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''缺上傳目錄為 fail；找到 ffmpeg 時明列 mp3/m4a 已啟用。'''
    ref_dir = tmp_path / 'data' / 'ref_audio'
    monkeypatch.setattr(run_pipeline, 'REF_AUDIO_DIR', ref_dir)
    monkeypatch.setattr(run_pipeline.shutil, 'which', lambda name: 'C:/tools/ffmpeg.exe')

    section = run_pipeline.collect_environment_section()

    ref_item = next(item for item in section['items'] if '參考音檔上傳目錄' in item['message'])
    ffmpeg_item = next(item for item in section['items'] if 'ffmpeg' in item['message'])
    assert ref_item['status'] == 'fail'
    assert ffmpeg_item['status'] == 'pass'
    assert 'mp3／m4a' in ffmpeg_item['message']


def test_upload_profile_missing_ref_has_source_specific_fix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''upload profile 缺檔時訊息與下一步指向重新上傳，不誤導去候選選音。'''
    data = tmp_path / 'data'
    data.mkdir()
    profiles = data / 'voice_profiles.csv'
    profiles.write_text(
        'character_id,profile_id,ref_audio_path,ref_text,language,ref_source\n'
        'AKI,AKI_PROFILE,data/ref_audio/AKI_missing.wav,內容,Chinese,upload\n',
        encoding='utf-8-sig',
    )
    for name, header in (
        ('voice_design.csv', 'voice_id,character_id,voice_design_prompt,audition_text,audition_count\n'),
        ('script.csv', 'line_id,character_id,text,emotion,take_count\n'),
    ):
        (data / name).write_text(header, encoding='utf-8-sig')
    monkeypatch.setattr(run_pipeline, 'ROOT_DIR', tmp_path)
    monkeypatch.setattr(run_pipeline, 'VOICE_PROFILES_CSV', profiles)
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_CSV', data / 'voice_design.csv')
    monkeypatch.setattr(run_pipeline, 'SCRIPT_CSV', data / 'script.csv')

    section = run_pipeline.collect_csv_section()

    missing = next(item for item in section['items'] if 'AKI_missing.wav' in item['message'])
    assert missing['status'] == 'warn'
    assert 'upload reference wav' in missing['message']
    assert '重新上傳參考音檔' in missing['fix']


def test_outputs_include_clone_preview_wav_and_log_counts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''Outputs 保留原統計並新增 clone_preview wav／preview_log 筆數。'''
    clone_dir = tmp_path / 'out' / 'clone_preview'
    clone_dir.mkdir(parents=True)
    (clone_dir / 'A_1.wav').write_bytes(b'one')
    (clone_dir / 'A_2.wav').write_bytes(b'two')
    (clone_dir / 'A.__comfy_tmp.wav').write_bytes(b'temp')
    preview_log = clone_dir / 'preview_log.csv'
    preview_log.write_text('created_at,status\n1,generated\n2,generated\n', encoding='utf-8-sig')
    monkeypatch.setattr(run_pipeline, 'CLONE_PREVIEW_OUT', clone_dir)
    monkeypatch.setattr(run_pipeline, 'CLONE_PREVIEW_LOG', preview_log)
    for name in ('VOICE_DESIGN_OUT', 'PRODUCTION_OUT'):
        monkeypatch.setattr(run_pipeline, name, tmp_path / name.lower())
    for name in ('VOICE_DESIGN_MANIFEST', 'PRODUCTION_MANIFEST', 'ERRORS_CSV'):
        monkeypatch.setattr(run_pipeline, name, tmp_path / f'{name.lower()}.csv')

    section = run_pipeline.collect_outputs_section()

    assert section['stats']['voice_design_wav'] == 0
    assert section['stats']['production_wav'] == 0
    assert section['stats']['clone_preview_wav'] == 2
    assert section['stats']['clone_preview_log'] == 2


def test_check_keeps_six_sections_and_cli_web_share_report(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    '''原六大面向順序不減；CLI 與 Web 直接呈現同一份新增 doctor 結果。'''
    section_ids = ['comfyui', 'workflows', 'csv', 'outputs', 'environment', 'settings']
    collectors = [
        'collect_comfyui_section', 'collect_workflows_section', 'collect_csv_section',
        'collect_outputs_section', 'collect_environment_section', 'collect_settings_section',
    ]
    for function_name, section_id in zip(collectors, section_ids):
        if function_name == 'collect_comfyui_section':
            monkeypatch.setattr(
                run_pipeline,
                function_name,
                lambda preferred, value=section_id: {
                    'id': value, 'title': value, 'items': [{'status': 'pass', 'cli_line': value, 'message': value, 'fix': ''}],
                },
            )
        else:
            monkeypatch.setattr(
                run_pipeline,
                function_name,
                lambda value=section_id: {
                    'id': value, 'title': value, 'items': [{'status': 'pass', 'cli_line': value, 'message': value, 'fix': ''}],
                },
            )
    report = run_pipeline.collect_check_report()
    assert [section['id'] for section in report['sections']] == section_ids

    monkeypatch.setattr(run_pipeline, 'collect_check_report', lambda preferred=None: report)
    run_pipeline.print_check(argparse.Namespace(server=None))
    cli_output = capsys.readouterr().out
    for section_id in section_ids:
        assert section_id in cli_output

    with TestClient(create_app()) as client:
        web_report = client.get('/api/check').json()
    assert web_report['sections'] == report['sections']
    assert web_report['production_batches']['status'] in {'pass', 'warn', 'fail'}
