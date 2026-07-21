'''驗證兩支 batch 腳本的 progress-json 協議與既有人類輸出相容性。'''

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import batch_generate_from_profile as production
import batch_voice_design as voice_design


class _FakeEngine:
    '''progress 測試用假引擎：不做任何事（生成行為由 fake generate_* 模擬）。'''

    def ensure_ready(self, stage: str) -> None:
        return None


def _split_output(text: str) -> tuple[list[str], list[dict[str, object]]]:
    '''把人類輸出與 @@PROGRESS JSON 行分開。'''
    human: list[str] = []
    progress: list[dict[str, object]] = []
    for line in text.splitlines():
        if line.startswith('@@PROGRESS '):
            progress.append(json.loads(line.removeprefix('@@PROGRESS ')))
        else:
            human.append(line)
    return human, progress


def test_voice_design_progress_and_disabled_output_match(tmp_path: Path, monkeypatch, capsys) -> None:
    '''候選生成每個 item 恰好一筆事件，關閉旗標時人類輸出逐行相同。'''
    rows = [
        {'voice_id': '1', 'character_id': 'A', 'audition_count': 2},
        {'voice_id': '2', 'character_id': 'B', 'audition_count': 1},
    ]
    monkeypatch.setattr(voice_design, 'OUT_DIR', tmp_path / 'voice_out')
    monkeypatch.setattr(voice_design, 'LOG_DIR', tmp_path / 'logs')
    monkeypatch.setattr(voice_design, 'get_active_engine', lambda server: _FakeEngine())
    monkeypatch.setattr(voice_design, 'load_voice_design', lambda: rows)
    monkeypatch.setattr(voice_design, 'write_error', lambda *args: None)

    def fake_generate(engine, row, candidate_number):
        '''模擬 generated、skipped 與 error，完全不產生音檔。'''
        if row['character_id'] == 'B':
            raise RuntimeError('模擬候選失敗')
        if candidate_number == 2:
            print('略過已存在音檔：mock.wav')
            return 'skipped_exists'
        print('完成候選音色：mock.wav')
        return 'generated'

    monkeypatch.setattr(voice_design, 'generate_candidate', fake_generate)

    monkeypatch.setattr(
        voice_design,
        'parse_args',
        lambda: argparse.Namespace(server='127.0.0.1:8188', progress_json=False),
    )
    voice_design.main()
    disabled_human, disabled_progress = _split_output(capsys.readouterr().out)

    monkeypatch.setattr(
        voice_design,
        'parse_args',
        lambda: argparse.Namespace(server='127.0.0.1:8188', progress_json=True),
    )
    voice_design.main()
    enabled_human, events = _split_output(capsys.readouterr().out)

    assert disabled_progress == []
    assert enabled_human == disabled_human
    assert events[0] == {'event': 'run_start', 'total': 3}
    item_events = [event for event in events if str(event['event']).startswith('item_')]
    assert [event['index'] for event in item_events] == [1, 2, 3]
    assert [event['event'] for event in item_events] == ['item_done', 'item_done', 'item_error']
    assert [event.get('status') for event in item_events] == ['generated', 'skipped_exists', None]
    assert events[-1] == {
        'event': 'run_summary',
        'generated': 1,
        'skipped': 1,
        'failed': 1,
    }


def test_production_progress_counts_missing_profile_per_take(tmp_path: Path, monkeypatch, capsys) -> None:
    '''正式生成遇到缺 profile 時，每個預定 take 仍各有一筆 item_error。'''
    lines = [
        {'line_id': 'L1', 'character_id': 'A', 'text': '甲', 'emotion': 'calm', 'take_count': 2},
        {'line_id': 'L2', 'character_id': 'MISSING', 'text': '乙', 'emotion': 'calm', 'take_count': 2},
    ]
    profiles = [{'character_id': 'A', 'profile_id': 'A_PROFILE'}]
    monkeypatch.setattr(production, 'OUT_DIR', tmp_path / 'production_out')
    monkeypatch.setattr(production, 'LOG_DIR', tmp_path / 'logs')
    monkeypatch.setattr(production, 'get_active_engine', lambda server: _FakeEngine())
    monkeypatch.setattr(production, 'load_script', lambda: lines)
    monkeypatch.setattr(production, 'load_profiles', lambda: profiles)
    monkeypatch.setattr(production, 'write_error', lambda *args: None)

    def fake_generate(engine, line, profile, take_number):
        '''模擬一筆生成與一筆略過，不碰 ComfyUI 或 wav。'''
        if take_number == 2:
            print('略過已存在音檔：mock.wav')
            return 'skipped_exists'
        print('完成正式 take：mock.wav')
        return 'generated'

    monkeypatch.setattr(production, 'generate_take', fake_generate)

    monkeypatch.setattr(
        production,
        'parse_args',
        lambda: argparse.Namespace(server='127.0.0.1:8188', progress_json=False),
    )
    production.main()
    disabled_human, disabled_progress = _split_output(capsys.readouterr().out)

    monkeypatch.setattr(
        production,
        'parse_args',
        lambda: argparse.Namespace(server='127.0.0.1:8188', progress_json=True),
    )
    production.main()
    enabled_human, events = _split_output(capsys.readouterr().out)

    assert disabled_progress == []
    assert enabled_human == disabled_human
    assert events[0] == {'event': 'run_start', 'total': 4}
    item_events = [event for event in events if str(event['event']).startswith('item_')]
    assert len(item_events) == 4
    assert [event['index'] for event in item_events] == [1, 2, 3, 4]
    assert [event['event'] for event in item_events] == [
        'item_done',
        'item_done',
        'item_error',
        'item_error',
    ]
    assert events[-1] == {
        'event': 'run_summary',
        'generated': 1,
        'skipped': 1,
        'failed': 2,
    }


def test_phase_events_are_additive_and_do_not_disturb_core_protocol() -> None:
    '''UX3.2：phase 為疊加事件——骨幹事件語意不變，且 executing 由 ComfyUI 掛鉤觸發。'''
    import comfy_client

    emitted: list[dict[str, object]] = []
    progress = {'enabled': True}
    # 兩支 batch 腳本各自註冊掛鉤，行為必須一致。
    for module in (voice_design, production):
        emitted.clear()
        original_emit = module.emit_progress
        try:
            module.emit_progress = lambda enabled, event, **payload: emitted.append(
                {'event': event, **payload}
            )
            module.register_execution_phase_hook(progress)
            # 模擬 ComfyUI 送來同一個 prompt 的多則 executing：只回報一次。
            comfy_client._notify_execution_start('prompt-1')
            comfy_client._notify_execution_start('prompt-1')
        finally:
            module.emit_progress = original_emit
            comfy_client.set_execution_start_hook(None)
        assert emitted == [{'event': 'phase', 'phase': 'executing'}]

    # 取消註冊後不得再回報。
    comfy_client._notify_execution_start('prompt-2')
    assert emitted == [{'event': 'phase', 'phase': 'executing'}]


def test_execution_start_hook_failure_never_breaks_generation() -> None:
    '''掛鉤自身丟例外時必須被吞掉——進度回報不得中斷生成。'''
    import comfy_client

    def exploding_hook(_prompt_id: str) -> None:
        raise RuntimeError('進度回報壞掉了')

    comfy_client.set_execution_start_hook(exploding_hook)
    try:
        comfy_client._notify_execution_start('prompt-1')
    finally:
        comfy_client.set_execution_start_hook(None)
