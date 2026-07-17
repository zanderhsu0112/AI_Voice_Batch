'''R1 使用者參考音檔上傳、正規化與播放 API 測試。'''

from __future__ import annotations

import hashlib
import io
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.ref_audio import RefAudioError, RefAudioService
from webui.security import PathSecurity
from webui.settings import SettingsStore


def _audio_bytes(
    seconds: float,
    *,
    sample_rate: int = 8000,
    channels: int = 1,
    audio_format: str = 'WAV',
    leading_silence: float = 0.0,
    trailing_silence: float = 0.0,
) -> bytes:
    '''建立可由 libsndfile 讀取的測試音訊。'''
    frame_count = int(round(seconds * sample_rate))
    time_axis = np.arange(frame_count, dtype='float32') / sample_rate
    signal = (0.2 * np.sin(2 * np.pi * 220 * time_axis)).astype('float32')
    lead = min(frame_count, int(round(leading_silence * sample_rate)))
    tail = min(frame_count - lead, int(round(trailing_silence * sample_rate)))
    signal[:lead] = 0
    if tail:
        signal[-tail:] = 0
    audio_data = signal if channels == 1 else np.repeat(signal[:, None], channels, axis=1)
    buffer = io.BytesIO()
    subtype = 'VORBIS' if audio_format == 'OGG' else None
    sf.write(buffer, audio_data, sample_rate, format=audio_format, subtype=subtype)
    return buffer.getvalue()


def _services(
    tmp_path: Path,
    *,
    ffmpeg_finder=None,
) -> tuple[TestClient, RefAudioService, SettingsStore]:
    '''建立隔離的 R1 服務與 API client。'''
    for relative in ('out', 'data/ref_audio', 'logs'):
        (tmp_path / relative).mkdir(parents=True, exist_ok=True)
    guard = PathSecurity(tmp_path)
    service = RefAudioService(
        tmp_path,
        path_guard=guard,
        ffmpeg_finder=ffmpeg_finder,
    )
    settings = SettingsStore(tmp_path)
    client = TestClient(
        create_app(
            store=CsvStore(tmp_path),
            path_guard=guard,
            config_store=settings,
            ref_audio_store=service,
        )
    )
    return client, service, settings


@pytest.mark.parametrize(
    ('extension', 'audio_format'),
    [('wav', 'WAV'), ('flac', 'FLAC'), ('ogg', 'OGG')],
)
def test_direct_formats_normalize_to_pcm16_mono_and_support_range(
    tmp_path: Path,
    extension: str,
    audio_format: str,
) -> None:
    '''wav、flac、ogg 皆正規化為 PCM16 wav，並可由白名單 Range 播放。'''
    client, _service, _settings = _services(tmp_path)
    content = _audio_bytes(6.0, sample_rate=12000, audio_format=audio_format)
    digest = hashlib.sha256(content).hexdigest()

    response = client.post(
        '/api/ref_audio/upload',
        data={'character': '角色 A'},
        files={'file': (f'reference.{extension}', content, 'application/octet-stream')},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['path'] == f'data/ref_audio/角色_A_{digest[:8]}.wav'
    assert payload['hash'] == digest
    assert payload['sample_rate'] == 12000
    assert payload['duration'] == pytest.approx(6.0, abs=0.001)
    assert payload['deduplicated'] is False
    destination = tmp_path / payload['path']
    info = sf.info(destination)
    assert info.channels == 1
    assert info.samplerate == 12000
    assert info.subtype == 'PCM_16'
    assert not list((tmp_path / 'out' / 'ref_audio_upload').glob('*.wav'))
    ranged = client.get(
        '/api/audio',
        params={'path': payload['path']},
        headers={'Range': 'bytes=0-31'},
    )
    assert ranged.status_code == 206
    assert ranged.headers['content-type'].startswith('audio/wav')
    assert len(ranged.content) == 32


def test_same_content_reuses_existing_file_without_overwrite(tmp_path: Path) -> None:
    '''同角色同內容重傳命中 hash，不建立第二份也不改動既有 wav。'''
    client, _service, _settings = _services(tmp_path)
    content = _audio_bytes(8.0)
    request = {
        'data': {'character': 'AKI'},
        'files': {'file': ('aki.wav', content, 'audio/wav')},
    }

    first = client.post('/api/ref_audio/upload', **request).json()
    destination = tmp_path / first['path']
    first_bytes = destination.read_bytes()
    first_mtime = destination.stat().st_mtime_ns
    second = client.post('/api/ref_audio/upload', **request).json()

    assert second['path'] == first['path']
    assert second['deduplicated'] is True
    assert any('沿用既有' in warning for warning in second['warnings'])
    assert destination.read_bytes() == first_bytes
    assert destination.stat().st_mtime_ns == first_mtime
    assert len(list((tmp_path / 'data' / 'ref_audio').glob('*.wav'))) == 1


def test_stereo_is_mixed_and_head_tail_silence_is_trimmed(tmp_path: Path) -> None:
    '''多聲道與頭尾靜音自動處理，回應會列出兩項警告。'''
    client, _service, _settings = _services(tmp_path)
    content = _audio_bytes(
        8.0,
        channels=2,
        leading_silence=1.0,
        trailing_silence=1.0,
    )

    payload = client.post(
        '/api/ref_audio/upload',
        data={'character': 'LUNA'},
        files={'file': ('luna.wav', content, 'audio/wav')},
    ).json()

    assert payload['duration'] == pytest.approx(6.0, abs=0.01)
    assert any('2 聲道' in warning for warning in payload['warnings'])
    assert any('頭尾靜音' in warning for warning in payload['warnings'])


def test_trim_silence_setting_can_disable_normalization_step(tmp_path: Path) -> None:
    '''設定關閉後保留原本頭尾靜音與完整時長。'''
    client, _service, settings = _services(tmp_path)
    settings.write({'ref_audio_trim_silence': False})
    content = _audio_bytes(8.0, leading_silence=1.0, trailing_silence=1.0)

    payload = client.post(
        '/api/ref_audio/upload',
        data={'character': 'BOSS'},
        files={'file': ('boss.wav', content, 'audio/wav')},
    ).json()

    assert payload['duration'] == pytest.approx(8.0, abs=0.001)
    assert not any('頭尾靜音' in warning for warning in payload['warnings'])


@pytest.mark.parametrize(
    ('seconds', 'accepted'),
    [(1.999, False), (2.0, True), (60.0, True), (60.001, False)],
)
def test_duration_boundaries(tmp_path: Path, seconds: float, accepted: bool) -> None:
    '''正規化後長度只接受含邊界的 2～60 秒。'''
    _client, service, _settings = _services(tmp_path)
    content = _audio_bytes(seconds)

    if accepted:
        payload = service.upload('EDGE', 'edge.wav', content, trim_silence=False)
        assert 2.0 <= payload['duration'] <= 60.0
    else:
        with pytest.raises(RefAudioError, match='至少需要 2 秒|不可超過 60 秒'):
            service.upload('EDGE', 'edge.wav', content, trim_silence=False)


def test_outside_recommended_duration_is_accepted_with_warning(tmp_path: Path) -> None:
    '''2～5 秒與 15～60 秒可用，但回應需附建議訊息。'''
    _client, service, _settings = _services(tmp_path)

    short = service.upload('SHORT', 'short.wav', _audio_bytes(3.0), trim_silence=False)
    long = service.upload('LONG', 'long.wav', _audio_bytes(20.0), trim_silence=False)

    assert any('5～15 秒' in warning for warning in short['warnings'])
    assert any('5～15 秒' in warning for warning in long['warnings'])


@pytest.mark.parametrize('extension', ['mp3', 'm4a'])
def test_mp3_m4a_require_ffmpeg_and_report_available_formats(
    tmp_path: Path,
    extension: str,
) -> None:
    '''缺少 ffmpeg 時只降級 mp3/m4a，錯誤列出仍可用格式。'''
    client, _service, _settings = _services(tmp_path, ffmpeg_finder=lambda: None)

    response = client.post(
        '/api/ref_audio/upload',
        data={'character': 'AKI'},
        files={'file': (f'voice.{extension}', b'fake-audio', 'application/octet-stream')},
    )

    assert response.status_code == 422
    assert 'ffmpeg' in response.json()['message']
    assert 'wav、flac、ogg' in response.json()['message']
    assert not list((tmp_path / 'data' / 'ref_audio').glob('*.wav'))


@pytest.mark.parametrize('extension', ['mp3', 'm4a'])
def test_mp3_m4a_use_ffmpeg_pipe_without_external_temp_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    extension: str,
) -> None:
    '''ffmpeg 可用時以 stdin/stdout 轉檔，流程不建立外部暫存副本。'''
    _client, service, _settings = _services(tmp_path, ffmpeg_finder=lambda: 'ffmpeg-test')
    decoded_wav = _audio_bytes(7.0)
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):  # noqa: ANN001, ANN202 - 測試替身保留 subprocess 介面
        captured['command'] = command
        captured['input'] = kwargs['input']
        return subprocess.CompletedProcess(command, 0, stdout=decoded_wav, stderr=b'')

    monkeypatch.setattr(subprocess, 'run', fake_run)

    payload = service.upload('PIPE', f'voice.{extension}', b'encoded-input')

    assert payload['duration'] == pytest.approx(7.0, abs=0.001)
    assert captured['input'] == b'encoded-input'
    assert 'pipe:0' in captured['command']
    assert 'pipe:1' in captured['command']
    assert (tmp_path / payload['path']).is_file()


def test_invalid_multipart_format_and_audio_leave_no_partial_file(tmp_path: Path) -> None:
    '''欄位、格式或內容錯誤皆回中文 4xx，且不留下半成品。'''
    client, _service, _settings = _services(tmp_path)

    assert client.post('/api/ref_audio/upload', content=b'raw').status_code == 415
    missing_character = client.post(
        '/api/ref_audio/upload',
        files={'file': ('voice.wav', _audio_bytes(5.0), 'audio/wav')},
    )
    assert missing_character.status_code == 422
    unsupported = client.post(
        '/api/ref_audio/upload',
        data={'character': 'AKI'},
        files={'file': ('voice.aac', b'fake', 'application/octet-stream')},
    )
    assert unsupported.status_code == 422
    broken = client.post(
        '/api/ref_audio/upload',
        data={'character': 'AKI'},
        files={'file': ('voice.wav', b'not-a-wav', 'audio/wav')},
    )
    assert broken.status_code == 422
    assert not list((tmp_path / 'data' / 'ref_audio').glob('*.wav'))
    assert not list((tmp_path / 'out' / 'ref_audio_upload').glob('*.wav')) if (tmp_path / 'out' / 'ref_audio_upload').exists() else True
