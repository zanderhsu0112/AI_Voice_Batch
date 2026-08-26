'''R3 克隆試聽腳本的 profile、seed、輸出與紀錄隔離測試。'''

from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

import clone_preview
from engines import AudioResult
from pipeline_common import AudioTooLongError, build_clone_preview_seed
from webui.app import create_app
from webui.csv_store import CsvStore
from webui.scan import AudioScanner
from webui.security import PathSecurity


ROOT_DIR = Path(__file__).resolve().parents[1]


class MockEngine:
    '''依要求長度建立暫存 wav，避免測試連線 ComfyUI。'''

    name = 'mock_engine'

    def __init__(self, seconds: float = 1.0) -> None:
        self.seconds = seconds
        self.request = None

    def synthesize(self, request):
        '''記住請求並建立符合引擎契約的 __comfy_tmp wav。'''
        self.request = request
        temporary = request.output_path.with_name(
            f'{request.output_path.stem}.__comfy_tmp.wav'
        )
        temporary.parent.mkdir(parents=True, exist_ok=True)
        sf.write(temporary, [0.0] * int(8000 * self.seconds), 8000, subtype='PCM_16')
        return AudioResult(temporary, 'mock/source.wav', 'mock-prompt')


def _configure_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    '''把腳本全域路徑切到隔離專案，並建立可用參考音檔。'''
    ref_path = tmp_path / 'data' / 'ref_audio' / 'AKI_ref.wav'
    ref_path.parent.mkdir(parents=True)
    sf.write(ref_path, [0.0] * 16000, 8000, subtype='PCM_16')
    monkeypatch.setattr(clone_preview, 'ROOT_DIR', tmp_path)
    monkeypatch.setattr(clone_preview, 'PROFILES_CSV', tmp_path / 'data' / 'voice_profiles.csv')
    monkeypatch.setattr(clone_preview, 'OUT_DIR', tmp_path / 'out' / 'clone_preview')
    monkeypatch.setattr(
        clone_preview,
        'PREVIEW_LOG_CSV',
        tmp_path / 'out' / 'clone_preview' / 'preview_log.csv',
    )
    monkeypatch.setattr(clone_preview, 'ERRORS_CSV', tmp_path / 'logs' / 'errors.csv')
    return ref_path


def _profile() -> dict[str, str]:
    '''建立上傳來源的未落檔 profile。'''
    return {
        'character_id': 'AKI',
        'profile_id': 'AKI_PROFILE_001',
        'ref_audio_path': 'data/ref_audio/AKI_ref.wav',
        'ref_text': '這是參考音檔。',
        'language': 'Chinese',
    }


def test_seed_is_stable_and_changes_with_preview_text() -> None:
    '''相同輸入 seed 可重現，試聽句改變時 seed 也改變。'''
    first = build_clone_preview_seed('AKI', 'P1', '測試句')
    assert first == build_clone_preview_seed('AKI', 'P1', '測試句')
    assert first != build_clone_preview_seed('AKI', 'P1', '另一句')


def test_generate_preview_writes_only_preview_log(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    '''mock 生成成功後檔名、請求與 preview_log 正確，production manifest 不受影響。'''
    ref_path = _configure_paths(monkeypatch, tmp_path)
    engine = MockEngine(seconds=1.25)
    created_at = datetime(2026, 7, 17, 1, 2, 3, 456789, tzinfo=timezone.utc)

    result = clone_preview.generate_preview(
        engine,
        _profile(),
        '你好，這是一段克隆試聽。',
        created_at=created_at,
    )

    output = tmp_path / result['output_path']
    assert output.is_file()
    assert output.name.startswith('AKI_20260717T010203456789Z_')
    assert output.name.endswith('.wav')
    assert result['duration'] == pytest.approx(1.25)
    assert engine.request.ref_audio_path == ref_path
    assert engine.request.text == '你好，這是一段克隆試聽。'
    assert engine.request.instruct == ''
    assert engine.request.output_path == output
    with clone_preview.PREVIEW_LOG_CSV.open('r', encoding='utf-8-sig', newline='') as file:
        rows = list(csv.DictReader(file))
    assert rows[0]['character_id'] == 'AKI'
    assert rows[0]['output_path'] == result['output_path']
    assert rows[0]['status'] == 'generated'
    assert not (tmp_path / 'logs' / 'production_manifest.csv').exists()
    assert AudioScanner(tmp_path).scan_production()['count'] == 0
    client = TestClient(
        create_app(
            store=CsvStore(tmp_path),
            scanner=AudioScanner(tmp_path),
            path_guard=PathSecurity(tmp_path),
        )
    )
    ranged = client.get(
        '/api/audio',
        params={'path': result['output_path']},
        headers={'Range': 'bytes=0-31'},
    )
    assert ranged.status_code == 206
    assert len(ranged.content) == 32


def test_preview_never_overwrites_same_timestamp_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    '''相同時間與輸入再跑時拒絕覆寫既有 wav。'''
    _configure_paths(monkeypatch, tmp_path)
    created_at = datetime(2026, 7, 17, tzinfo=timezone.utc)
    clone_preview.generate_preview(MockEngine(), _profile(), '固定句', created_at=created_at)

    with pytest.raises(FileExistsError, match='避免覆蓋'):
        clone_preview.generate_preview(MockEngine(), _profile(), '固定句', created_at=created_at)


def test_explicit_seed_creates_distinct_versions_and_log_rows(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    '''Web 指定不同 seed 時，即使其他輸入相同也要保留兩個獨立版本。'''
    _configure_paths(monkeypatch, tmp_path)
    created_at = datetime(2026, 7, 17, tzinfo=timezone.utc)

    first = clone_preview.generate_preview(
        MockEngine(),
        _profile(),
        '固定句',
        created_at=created_at,
        seed=101,
    )
    second = clone_preview.generate_preview(
        MockEngine(),
        _profile(),
        '固定句',
        created_at=created_at,
        seed=202,
    )

    assert first['seed'] == 101
    assert second['seed'] == 202
    assert first['output_path'] != second['output_path']
    assert (tmp_path / first['output_path']).is_file()
    assert (tmp_path / second['output_path']).is_file()
    with clone_preview.PREVIEW_LOG_CSV.open('r', encoding='utf-8-sig', newline='') as file:
        rows = list(csv.DictReader(file))
    assert [row['seed'] for row in rows] == ['101', '202']
    assert not (tmp_path / 'logs' / 'production_manifest.csv').exists()


def test_overlong_preview_moves_temporary_wav_to_trash(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    '''超過階段② 30 秒上限時不留成品，暫存 wav 只移入回收站。'''
    _configure_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(clone_preview, 'MAX_DURATION_SETTING', 30.0)

    with pytest.raises(AudioTooLongError):
        clone_preview.generate_preview(MockEngine(seconds=30.1), _profile(), '過長測試')

    assert not list(clone_preview.OUT_DIR.glob('AKI_*.wav'))
    assert len(list((tmp_path / 'out' / 'trash').rglob('*.__comfy_tmp.wav'))) == 1
    assert not clone_preview.PREVIEW_LOG_CSV.exists()


def test_build_preview_profile_requires_ref_text_for_uncommitted_ref(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    '''未定案 ref 必須帶逐字內容；省略 ref_path 時則讀正式 profile。'''
    _configure_paths(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match='ref_text 不可為空'):
        clone_preview.build_preview_profile('AKI', ref_path='data/ref_audio/AKI_ref.wav')


def test_clone_preview_help_is_additive_and_does_not_generate() -> None:
    '''新腳本 --help 可獨立使用且不會進入引擎生成。'''
    result = subprocess.run(
        [sys.executable, str(ROOT_DIR / 'src' / 'clone_preview.py'), '--help'],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=10,
        check=False,
    )
    assert result.returncode == 0
    assert '--character' in result.stdout
    assert '--ref-path' in result.stdout
    assert '--seed' in result.stdout


@pytest.mark.parametrize(
    'command',
    ['check', 'status', 'voice-design', 'apply-selection', 'production', 'review'],
)
def test_existing_run_pipeline_command_help_is_unchanged(command: str) -> None:
    '''六個既有總控指令的 --help 都維持 exit 0，且不執行命令本體。'''
    result = subprocess.run(
        [sys.executable, str(ROOT_DIR / 'src' / 'run_pipeline.py'), command, '--help'],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=10,
        check=False,
    )
    assert result.returncode == 0
    assert 'usage:' in result.stdout.casefold()


def test_main_emits_complete_progress_without_real_engine(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    '''main 成功路徑輸出可解析的 start、item_done、summary，不連線真實引擎。'''
    class ReadyEngine:
        '''只記錄 ensure_ready 階段的假引擎。'''

        def ensure_ready(self, stage: str) -> None:
            assert stage == 'production'

    monkeypatch.setattr(
        sys,
        'argv',
        [
            'clone_preview.py', '--character', 'AKI', '--text', '試聽句',
            '--ref-path', 'data/ref_audio/AKI.wav', '--ref-text', '參考文字',
            '--progress-json',
        ],
    )
    monkeypatch.setattr(clone_preview, 'get_active_engine', lambda server: ReadyEngine())
    monkeypatch.setattr(
        clone_preview,
        'generate_preview',
        lambda engine, profile, text, **kwargs: {
            'output_path': 'out/clone_preview/AKI_mock.wav',
            'name': 'AKI_mock.wav',
            'duration': 1.0,
            'sample_rate': 8000,
            'channels': 1,
            'frames': 8000,
            'sha256': 'a' * 64,
            'hash12': 'a' * 12,
            'seed': 123,
            'character_id': 'AKI',
            'profile_id': 'AKI_PROFILE_001',
        },
    )

    assert clone_preview.main() == 0
    progress = [
        json.loads(line.removeprefix(clone_preview.PROGRESS_PREFIX))
        for line in capsys.readouterr().out.splitlines()
        if line.startswith(clone_preview.PROGRESS_PREFIX)
    ]
    # UX3.2：phase 為疊加事件，既有骨幹事件的順序與語意不得改變。
    core = [item for item in progress if item['event'] != 'phase']
    assert [item['event'] for item in core] == ['run_start', 'item_done', 'run_summary']
    assert core[1]['output_path'] == 'out/clone_preview/AKI_mock.wav'
    assert core[2]['generated'] == 1
    # 送出後先報 queued；本測試不連真實 ComfyUI，故不會有 executing。
    assert [item['phase'] for item in progress if item['event'] == 'phase'] == ['queued']
