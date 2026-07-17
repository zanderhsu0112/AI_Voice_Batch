'''引擎抽象層測試（v1.2 E1／E2）：職責切分、mock 引擎、註冊表與逐位元回歸關鍵值。'''

from __future__ import annotations

import io
import json
import sys
import wave
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import batch_voice_design as design  # noqa: E402
from engines import (  # noqa: E402
    AudioResult,
    DesignVoiceRequest,
    EngineCapabilities,
    EngineCapabilityError,
    TTSEngine,
)
from engines.qwen3_comfy import Qwen3ComfyEngine, download_comfy_audio_as_temp_wav  # noqa: E402
from engines.registry import create_active_engine, load_engines_config  # noqa: E402
from pipeline_common import AudioTooLongError, finalize_engine_wav  # noqa: E402


def _write_wav(path: Path, seconds: float, sample_rate: int = 8000) -> None:
    '''寫一個指定長度的無聲 wav。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(b'\x00\x00' * int(seconds * sample_rate))


class MockDesignEngine(TTSEngine):
    '''測試用引擎：記錄收到的請求並輸出固定長度的暫存 wav。'''

    name = 'mock_design'
    capabilities = EngineCapabilities(voice_design=True, ref_clone=False, emotion_instruct=False)

    def __init__(self, wav_seconds: float = 0.1) -> None:
        self.wav_seconds = wav_seconds
        self.requests: list[DesignVoiceRequest] = []

    def design_voice(self, request: DesignVoiceRequest) -> AudioResult:
        self.requests.append(request)
        temp_path = request.output_path.with_name(f'{request.output_path.stem}.__comfy_tmp.wav')
        _write_wav(temp_path, self.wav_seconds)
        return AudioResult(temp_path, f'mock/{request.filename_prefix}.wav')

    def doctor(self):  # noqa: D102 - 測試用引擎不需檢查
        return []


@pytest.fixture()
def isolated_design(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    '''把 batch_voice_design 的輸出與紀錄導到暫存目錄。'''
    monkeypatch.setattr(design, 'OUT_DIR', tmp_path / 'out')
    monkeypatch.setattr(design, 'MANIFEST_CSV', tmp_path / 'logs' / 'manifest.csv')
    monkeypatch.setattr(design, 'ERRORS_CSV', tmp_path / 'logs' / 'errors.csv')
    return tmp_path


ROW = {'voice_id': 'V1', 'character_id': '獅鷲獸', 'voice_design_prompt': 'deep cry',
       'audition_text': 'RAAAGH!', 'audition_count': '1', 'sample_number': 1}


def test_pipeline_keeps_seed_filename_manifest_engine_only_generates(isolated_design: Path) -> None:
    '''職責切分：seed／檔名／manifest 在管線層，引擎只拿到生成需要的資料。'''
    from pipeline_common import build_voice_design_filename, build_voice_design_seed

    engine = MockDesignEngine()
    status = design.generate_candidate(engine, ROW, 1)

    assert status == 'generated'
    request = engine.requests[0]
    # 引擎收到的 seed 與檔名前綴＝管線層以既有規則算出的值（引擎不得自算）。
    assert request.seed == build_voice_design_seed(ROW, 1)
    expected_name = build_voice_design_filename(ROW, 1)
    assert request.filename_prefix == Path(expected_name).stem
    # 成品落在既有檔名規則的位置，暫存檔已清。
    final_path = design.OUT_DIR / '獅鷲獸' / expected_name
    assert final_path.exists()
    assert not list(final_path.parent.glob('*__comfy_tmp*'))
    # manifest 由管線層寫入。
    manifest = design.MANIFEST_CSV.read_text(encoding='utf-8-sig')
    assert 'generated_comfy' in manifest and 'mock/' in manifest


def test_skip_exists_never_calls_engine(isolated_design: Path) -> None:
    '''skip-exists 屬管線層：檔案已存在時引擎完全不被呼叫。'''
    engine = MockDesignEngine()
    assert design.generate_candidate(engine, ROW, 1) == 'generated'

    assert design.generate_candidate(engine, ROW, 1) == 'skipped_exists'
    assert len(engine.requests) == 1, '已存在時不得再呼叫引擎'
    manifest = design.MANIFEST_CSV.read_text(encoding='utf-8-sig')
    assert 'skipped_exists' in manifest


def test_duration_check_is_pipeline_responsibility(isolated_design: Path) -> None:
    '''時長檢查在管線層：引擎回傳過長音訊時報錯、清暫存、不落最終檔、寫 errors。'''
    engine = MockDesignEngine(wav_seconds=25.0)  # 超過階段① 上限 20 秒

    design.generate_row(engine, ROW)

    character_dir = design.OUT_DIR / '獅鷲獸'
    assert not list(character_dir.glob('*.wav')) if character_dir.exists() else True
    assert not list(character_dir.glob('*__comfy_tmp*')) if character_dir.exists() else True
    assert list((isolated_design / 'out' / 'trash').rglob('*__comfy_tmp*.wav'))
    errors = design.ERRORS_CSV.read_text(encoding='utf-8-sig')
    assert '音訊過長，疑似生成雜音' in errors


def test_capability_error_when_unsupported() -> None:
    '''未宣告的能力必須拋 EngineCapabilityError（中文訊息）。'''
    engine = MockDesignEngine()
    with pytest.raises(EngineCapabilityError):
        engine.synthesize(None)  # type: ignore[arg-type]


def test_finalize_engine_wav_error_message_matches_v11(tmp_path: Path) -> None:
    '''過長錯誤訊息必須與 v1.1 逐字相同（errors.csv 回歸）。'''
    temp = tmp_path / 'out' / 'x.__comfy_tmp.wav'
    _write_wav(temp, 25.0)
    with pytest.raises(AudioTooLongError) as excinfo:
        finalize_engine_wav(temp, tmp_path / 'out' / 'x.wav', 20.0)
    assert str(excinfo.value) == '音訊過長，疑似生成雜音：25.00s > 20.00s'
    assert not temp.exists()
    trashed = list((tmp_path / 'out' / 'trash').rglob('x.__comfy_tmp.wav'))
    assert len(trashed) == 1


def test_comfy_conversion_moves_original_temp_audio_to_trash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''Comfy 回傳非 wav 時，轉檔來源要進回收站且不留在生成目錄。'''
    import numpy as np
    import soundfile as sf
    import engines.qwen3_comfy as module

    buffer = io.BytesIO()
    sf.write(buffer, np.zeros(800, dtype='float32'), 8000, format='FLAC')
    source = {'kind': 'audio', 'filename': 'preview.flac', 'subfolder': ''}
    monkeypatch.setattr(module, 'extract_output_files', lambda history: [source])
    monkeypatch.setattr(module, 'download_output_file', lambda server, item: buffer.getvalue())
    output = tmp_path / 'out' / 'production' / 'preview.wav'

    result = download_comfy_audio_as_temp_wav('127.0.0.1:8188', {}, output, 'prompt-1')

    assert result.temp_wav_path.is_file()
    assert not list(output.parent.glob('*__comfy_tmp*.flac'))
    assert len(list((tmp_path / 'out' / 'trash').rglob('*__comfy_tmp*.flac'))) == 1


def test_finalize_engine_wav_never_overwrites_existing_output(tmp_path: Path) -> None:
    '''最終 wav 已存在時保留原內容，新的暫存音訊改移入回收站。'''
    temp = tmp_path / 'out' / 'x.__comfy_tmp.wav'
    output = tmp_path / 'out' / 'x.wav'
    _write_wav(temp, 0.1)
    output.write_bytes(b'original')

    with pytest.raises(FileExistsError):
        finalize_engine_wav(temp, output, 20.0)

    assert output.read_bytes() == b'original'
    assert not temp.exists()
    assert len(list((tmp_path / 'out' / 'trash').rglob('x.__comfy_tmp.wav'))) == 1


def test_registry_defaults_to_qwen3_comfy(tmp_path: Path) -> None:
    '''沒有 config/engines.json 時 active 引擎＝內建 qwen3_comfy（v1.1 行為）。'''
    engine = create_active_engine('127.0.0.1:8188', tmp_path / 'missing.json')
    assert isinstance(engine, Qwen3ComfyEngine)
    assert engine.capabilities.voice_design and engine.capabilities.ref_clone

    payload = load_engines_config(tmp_path / 'missing.json')
    assert payload['active_engine'] == 'qwen3_comfy'


def test_qwen3_comfy_replacements_match_v11() -> None:
    '''E2 回歸：qwen3_comfy 對 workflow 的欄位替換值與 v1.1 逐項相同。'''
    engine = Qwen3ComfyEngine('127.0.0.1:8188')
    template = {'9': {'class_type': 'X', 'inputs': {
        'text': '', 'filename_prefix': '', 'voice_instruction': '', 'voice_design_prompt': '',
        'seed': 0, 'max_new_tokens': 0,
    }}}
    engine._templates['voice_design'] = template

    captured: dict = {}

    def fake_run(server, workflow):
        captured.update(workflow)
        raise RuntimeError('stop-after-capture')

    import engines.qwen3_comfy as module
    original = module.run_workflow
    module.run_workflow = fake_run
    try:
        with pytest.raises(RuntimeError, match='stop-after-capture'):
            engine.design_voice(DesignVoiceRequest(
                text='RAAAGH!', voice_prompt='deep cry', seed=123, max_new_tokens=64,
                filename_prefix='V1_獅鷲獸_sample01_candidate01', output_path=Path('out/x.wav'),
            ))
    finally:
        module.run_workflow = original

    inputs = captured['9']['inputs']
    assert inputs == {
        'text': 'RAAAGH!',
        'filename_prefix': 'V1_獅鷲獸_sample01_candidate01',
        'voice_instruction': 'deep cry',
        'voice_design_prompt': 'deep cry',
        'seed': 123,
        'max_new_tokens': 64,
    }
