'''泛用 comfy_workflow 引擎測試（v1.2 E3）：by_key／by_node 對映、doctor 驗證與註冊表。'''

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from engines.base import EngineCapabilityError, EngineError, SynthesizeRequest  # noqa: E402
from engines.comfy_workflow import ComfyWorkflowEngine  # noqa: E402
from engines.registry import create_active_engine  # noqa: E402

# 模擬「從 ComfyUI 匯出的新模型 workflow」：兩個節點、欄位名與現行 qwen 不同。
WORKFLOW = {
    '12': {'class_type': 'LoadAudio', 'inputs': {'audio': 'placeholder.wav', 'prompt_wav': '', 'audioUI': ''}},
    '20': {'class_type': 'MyNewTTS', 'inputs': {'target_text': '', 'seed': 0, 'style': 'default'}},
    '30': {'class_type': 'SaveAudio', 'inputs': {'filename_prefix': 'audio/out'}},
}


def _spec(workflow_path: Path, **overrides) -> dict:
    '''組出示範引擎設定（可覆寫個別欄位）。'''
    spec = {
        'type': 'comfy_workflow',
        'capabilities': {'voice_design': False, 'ref_clone': True, 'emotion_instruct': False},
        'stages': {
            'production': {
                'workflow': str(workflow_path),
                'map': {
                    'by_key': {'text': 'target_text', 'seed': 'seed', 'filename_prefix': 'filename_prefix'},
                    'by_node': {'12.inputs.prompt_wav': '@ref_audio_filename'},
                },
                'load_audio_node': '12',
                'output_format': 'wav',
            },
        },
    }
    stage = spec['stages']['production']
    for key, value in overrides.items():
        stage[key] = value
    return spec


@pytest.fixture()
def workflow_path(tmp_path: Path) -> Path:
    path = tmp_path / 'my_new_tts_api.json'
    path.write_text(json.dumps(WORKFLOW), encoding='utf-8')
    return path


def _request(tmp_path: Path) -> SynthesizeRequest:
    ref = tmp_path / 'ref.wav'
    ref.write_bytes(b'ref-bytes')
    return SynthesizeRequest(
        text='你好', ref_audio_path=ref, ref_text='參考', language='Chinese', instruct='calm',
        seed=42, max_new_tokens=64, filename_prefix='L1_A_calm_take01', output_path=tmp_path / 'L1.wav',
        profile_id='A_PROFILE_001',
    )


def test_by_key_and_by_node_mapping(workflow_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''by_key 遞迴替換＋by_node 精準注入＋load_audio_node 塞 ref 檔名。'''
    engine = ComfyWorkflowEngine('my_new_tts', _spec(workflow_path), '127.0.0.1:9999')
    engine.ensure_ready('production')

    captured: dict = {}

    import engines.comfy_workflow as module
    monkeypatch.setattr(module, 'prepare_ref_audio', lambda source, profile_id, server: 'uploaded_ref.wav')

    def fake_run(server, workflow):
        captured.update(workflow)
        raise RuntimeError('stop-after-capture')

    monkeypatch.setattr(module, 'run_workflow', fake_run)

    with pytest.raises(RuntimeError, match='stop-after-capture'):
        engine.synthesize(_request(tmp_path))

    assert captured['20']['inputs']['target_text'] == '你好'
    assert captured['20']['inputs']['seed'] == 42
    assert captured['20']['inputs']['style'] == 'default', '未對映欄位不得被動到'
    assert captured['30']['inputs']['filename_prefix'] == 'L1_A_calm_take01'
    assert captured['12']['inputs']['prompt_wav'] == 'uploaded_ref.wav'
    assert captured['12']['inputs']['audio'] == 'uploaded_ref.wav'


def test_doctor_reports_bad_mapping_in_chinese(workflow_path: Path) -> None:
    '''節點不存在、欄位不存在、未知保留字、未知管線欄位都要在 doctor 就報中文錯。'''
    bad_map = {
        'by_key': {'text': 'no_such_key', 'not_a_field': 'seed'},
        'by_node': {'99.inputs.x': '@ref_audio_filename', '20.inputs.missing': '@seed', '12.inputs.prompt_wav': '@unknown_word'},
    }
    engine = ComfyWorkflowEngine('bad', _spec(workflow_path, map=bad_map), '127.0.0.1:9999')

    items = engine.doctor()
    failures = ' / '.join(item.message for item in items if item.status == 'fail')

    assert '找不到：no_such_key' in failures
    assert '未知管線欄位：not_a_field' in failures
    assert '節點不存在或沒有 inputs：99' in failures
    assert '節點 20 的 inputs 不存在：missing' in failures
    assert '未知保留字：@unknown_word' in failures

    with pytest.raises(EngineError):
        engine.ensure_ready('production')


def test_doctor_warns_when_seed_unmapped(workflow_path: Path) -> None:
    '''mapping 沒對映 seed 時 doctor 出 warn（可跑但結果不受 seed 控制）。'''
    engine = ComfyWorkflowEngine(
        'no_seed', _spec(workflow_path, map={'by_key': {'text': 'target_text'}}), '127.0.0.1:9999',
    )
    items = engine.doctor()
    warns = [item.message for item in items if item.status == 'warn']
    assert any('未對映 seed' in message for message in warns)


def test_capability_gating(workflow_path: Path) -> None:
    '''未宣告 voice_design 能力時 design_voice 直接拋 EngineCapabilityError。'''
    engine = ComfyWorkflowEngine('my_new_tts', _spec(workflow_path), '127.0.0.1:9999')
    with pytest.raises(EngineCapabilityError):
        engine.design_voice(None)  # type: ignore[arg-type]


def test_registry_creates_comfy_workflow_engine(workflow_path: Path, tmp_path: Path) -> None:
    '''engines.json 宣告 comfy_workflow 型引擎並設為 active 後，registry 能正確建立。'''
    config = tmp_path / 'engines.json'
    config.write_text(json.dumps({
        'active_engine': 'my_new_tts',
        'engines': {
            'qwen3_comfy': {'type': 'builtin'},
            'my_new_tts': _spec(workflow_path),
        },
    }, ensure_ascii=False), encoding='utf-8')

    engine = create_active_engine('127.0.0.1:9999', config)

    assert isinstance(engine, ComfyWorkflowEngine)
    assert engine.name == 'my_new_tts'
    assert engine.capabilities.ref_clone and not engine.capabilities.voice_design


def test_registry_rejects_unknown_active(tmp_path: Path) -> None:
    '''active_engine 指向未註冊引擎時報中文錯誤。'''
    config = tmp_path / 'engines.json'
    config.write_text(json.dumps({'active_engine': 'ghost', 'engines': {'qwen3_comfy': {'type': 'builtin'}}}), encoding='utf-8')
    with pytest.raises(EngineError, match='未註冊'):
        create_active_engine('127.0.0.1:9999', config)
