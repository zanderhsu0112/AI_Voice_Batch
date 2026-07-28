'''驗證候選與正式 wav 掃描、中繼資料、hash 快取與分組。'''

from __future__ import annotations

import json
import os
import sys
import time
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.scan import AudioScanner
from webui.csv_store import CsvStore


def _write_wav(path: Path, frames: int = 800) -> None:
    '''建立可由 soundfile 讀取的單聲道測試 wav。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(b'\x00\x00' * frames)


def _write_design_csv(root: Path) -> None:
    '''建立候選掃描所需的音色設計索引。'''
    data_dir = root / 'data'
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / 'voice_design.csv').write_text(
        '\ufeffvoice_id,character_id,voice_design_prompt,audition_text,audition_count\n'
        '1,griffin,prompt,測試叫聲,2\n',
        encoding='utf-8',
    )


def test_candidate_scan_metadata_group_and_duplicate(tmp_path: Path) -> None:
    '''候選掃描需回 header、階層分組與重複 hash 標記。'''
    _write_design_csv(tmp_path)
    folder = tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
    _write_wav(folder / '1_griffin_sample01_candidate01.wav')
    _write_wav(folder / '1_griffin_sample01_candidate02.wav')

    result = AudioScanner(tmp_path).scan_candidates(with_hash=True)

    assert result['count'] == 2
    assert result['hashed'] == 2
    assert result['duplicates'] == 2
    assert result['items'][0]['duration'] == 0.1
    assert result['items'][0]['sample_rate'] == 8000
    assert result['items'][0]['channels'] == 1
    assert result['items'][0]['audition_text'] == '測試叫聲'
    assert result['items'][0]['duplicate'] is True
    assert result['groups'][0]['voices'][0]['samples'][0]['sample_number'] == 1
    assert (tmp_path / 'logs' / '.hash_cache.json').exists()


def test_default_scan_does_not_compute_missing_hash(tmp_path: Path) -> None:
    '''未指定 with_hash 時不得主動計算未快取檔案。'''
    _write_design_csv(tmp_path)
    _write_wav(
        tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
        / '1_griffin_sample01_candidate01.wav'
    )

    result = AudioScanner(tmp_path).scan_candidates()

    assert result['hashed'] == 0
    assert result['items'][0]['sha256'] == ''
    assert not (tmp_path / 'logs' / '.hash_cache.json').exists()


def test_production_scan_uses_script_metadata(tmp_path: Path) -> None:
    '''正式掃描需帶回 line、台詞、情緒與 take 編號。'''
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    (data_dir / 'script.csv').write_text(
        '\ufeffline_id,character_id,text,emotion,take_count\nS01,A,正式台詞,calm,1\n',
        encoding='utf-8',
    )
    _write_wav(tmp_path / 'out' / 'production' / 'A' / 'S01_A_calm_take01.wav')

    result = AudioScanner(tmp_path).scan_production(with_hash=True)

    item = result['items'][0]
    assert item['line_id'] == 'S01'
    assert item['text'] == '正式台詞'
    assert item['emotion'] == 'calm'
    assert item['take_number'] == 1
    assert result['groups'][0]['lines'][0]['takes'][0]['name'].endswith('take01.wav')


def test_second_hash_scan_is_faster(tmp_path: Path, monkeypatch) -> None:
    '''以受控 hash 延遲斷言第二次掃描命中快取且明顯較快。'''
    _write_design_csv(tmp_path)
    folder = tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
    for candidate in range(1, 4):
        _write_wav(folder / f'1_griffin_sample01_candidate{candidate:02d}.wav')
    scanner = AudioScanner(tmp_path)
    original = scanner._compute_hash

    def slow_hash(path: Path) -> str:
        '''模擬大型音檔 hash 成本。'''
        time.sleep(0.03)
        return original(path)

    monkeypatch.setattr(scanner, '_compute_hash', slow_hash)
    started = time.perf_counter()
    scanner.scan_candidates(with_hash=True)
    first_elapsed = time.perf_counter() - started
    started = time.perf_counter()
    scanner.scan_candidates(with_hash=True)
    second_elapsed = time.perf_counter() - started

    assert first_elapsed >= 0.08
    assert second_elapsed < first_elapsed / 3


def test_second_metadata_scan_does_not_reopen_wav_header(
    tmp_path: Path,
    monkeypatch,
) -> None:
    '''相同指紋的第二次掃描必須直接重用中繼資料。'''
    _write_design_csv(tmp_path)
    _write_wav(
        tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
        / '1_griffin_sample01_candidate01.wav'
    )
    scanner = AudioScanner(tmp_path)
    original = __import__('webui.scan', fromlist=['soundfile']).soundfile.info
    calls = 0

    def counted_info(*args, **kwargs):
        '''計算實際開啟 WAV header 的次數。'''
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr('webui.scan.soundfile.info', counted_info)
    scanner.scan_candidates()
    scanner.scan_candidates()

    assert calls == 1
    payload = (tmp_path / 'logs' / '.scan_cache.json').read_text(encoding='utf-8')
    assert 'out/voice_design_candidates/griffin/' in payload


def test_changed_fingerprint_invalidates_metadata_and_hash(
    tmp_path: Path,
    monkeypatch,
) -> None:
    '''mtime 改變後必須重讀 header 並以真實內容重算 hash。'''
    _write_design_csv(tmp_path)
    audio_path = (
        tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
        / '1_griffin_sample01_candidate01.wav'
    )
    _write_wav(audio_path)
    scanner = AudioScanner(tmp_path)
    original_result = scanner.scan_candidates(with_hash=True)
    original_hash = original_result['items'][0]['sha256']
    current_stat = audio_path.stat()
    audio_path.touch()
    if audio_path.stat().st_mtime_ns == current_stat.st_mtime_ns:
        os.utime(
            audio_path,
            ns=(current_stat.st_atime_ns, current_stat.st_mtime_ns + 1_000_000),
        )
    info_calls = 0
    hash_calls = 0
    original_info = __import__('webui.scan', fromlist=['soundfile']).soundfile.info
    original_hash_method = scanner._compute_hash

    def counted_info(*args, **kwargs):
        '''計算指紋失效後的 WAV header 讀取。'''
        nonlocal info_calls
        info_calls += 1
        return original_info(*args, **kwargs)

    def counted_hash(path: Path) -> str:
        '''計算指紋失效後的內容 hash 讀取。'''
        nonlocal hash_calls
        hash_calls += 1
        return original_hash_method(path)

    monkeypatch.setattr('webui.scan.soundfile.info', counted_info)
    monkeypatch.setattr(scanner, '_compute_hash', counted_hash)
    changed_result = scanner.scan_candidates(with_hash=True)

    assert info_calls == 1
    assert hash_calls == 1
    assert changed_result['items'][0]['sha256'] == original_hash


def test_character_invalidation_only_removes_target_domain(tmp_path: Path) -> None:
    '''角色失效不得清掉其他角色可重用的掃描資料。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {
                'voice_id': '1',
                'character_id': 'A',
                'voice_design_prompt': '甲',
                'audition_text': '甲',
                'audition_count': '1',
            },
            {
                'voice_id': '2',
                'character_id': 'B',
                'voice_design_prompt': '乙',
                'audition_text': '乙',
                'audition_count': '1',
            },
        ],
    )
    _write_wav(
        tmp_path / 'out' / 'voice_design_candidates' / 'A'
        / '1_A_sample01_candidate01.wav'
    )
    _write_wav(
        tmp_path / 'out' / 'voice_design_candidates' / 'B'
        / '2_B_sample01_candidate01.wav'
    )
    scanner = AudioScanner(tmp_path)
    scanner.scan_candidates(with_hash=True)

    scanner.invalidate_characters(('A',))

    payload = json.loads(
        (tmp_path / 'logs' / '.scan_cache.json').read_text(encoding='utf-8')
    )
    assert not any('/A/' in key for key in payload['files'])
    assert any('/B/' in key for key in payload['files'])
    hash_payload = json.loads(
        (tmp_path / 'logs' / '.hash_cache.json').read_text(encoding='utf-8')
    )
    assert not any(f'{os.sep}A{os.sep}' in key for key in hash_payload)
    assert any(f'{os.sep}B{os.sep}' in key for key in hash_payload)


def test_scan_api_routes(tmp_path: Path) -> None:
    '''兩個掃描端點需回傳相同結構並接受 with_hash。'''
    _write_design_csv(tmp_path)
    _write_wav(
        tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
        / '1_griffin_sample01_candidate01.wav'
    )
    scanner = AudioScanner(tmp_path)
    client = TestClient(create_app(scanner=scanner))

    candidates = client.get('/api/scan/candidates?with_hash=1')
    production = client.get('/api/scan/production')

    assert candidates.status_code == 200
    assert candidates.json()['hashed'] == 1
    assert production.status_code == 200
    assert production.json()['count'] == 0


def test_scan_excludes_files_for_character_removed_from_current_csv(tmp_path: Path) -> None:
    '''歷史檔即使仍在原輸出樹，角色已不在核心 CSV 時也不可回到目前畫廊。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {
                'voice_id': '1', 'character_id': 'A', 'voice_design_prompt': '聲音',
                'audition_text': '測試', 'audition_count': '1',
            }
        ],
    )
    source = (
        tmp_path / 'out' / 'voice_design_candidates' / 'A'
        / '1_A_sample01_candidate01.wav'
    )
    _write_wav(source)
    assert AudioScanner(tmp_path).scan_candidates()['count'] == 1

    store.write('voice_design', [])

    assert source.is_file()
    assert AudioScanner(tmp_path).scan_candidates()['count'] == 0


def test_scan_rejects_symlink_that_resolves_outside_gallery_root(tmp_path: Path) -> None:
    '''掃描到的 symlink 若 resolve 後逃出候選根目錄，必須直接略過。'''
    _write_design_csv(tmp_path)
    outside = tmp_path / 'outside.wav'
    _write_wav(outside)
    linked = (
        tmp_path / 'out' / 'voice_design_candidates' / 'griffin'
        / '1_griffin_sample01_candidate01.wav'
    )
    linked.parent.mkdir(parents=True, exist_ok=True)
    try:
        linked.symlink_to(outside)
    except OSError:
        pytest.skip('目前 Windows 權限不允許建立 symlink')

    assert AudioScanner(tmp_path).scan_candidates(with_hash=True)['count'] == 0
