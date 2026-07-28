'''可重建 review HTML 的離線契約測試。'''

from __future__ import annotations

import argparse
import hashlib
import sys
import wave
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

import run_pipeline


def _write_wav(path: Path) -> None:
    '''建立可被 review metadata 讀取的最小 WAV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        file.writeframes(b'\x00\x00' * 160)


def _sha256(path: Path) -> str:
    '''計算音訊內容 hash，確認 review 不覆寫來源。'''
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_review_rebuilds_both_indexes_without_changing_audio(
    tmp_path: Path,
    monkeypatch,
) -> None:
    '''review 必須可離線重建兩份 HTML，重跑仍不改音訊 bytes。'''
    candidate_root = tmp_path / 'out' / 'voice_design_candidates'
    production_root = tmp_path / 'out' / 'production'
    candidate = candidate_root / 'HERO' / 'candidate.wav'
    production = production_root / 'HERO' / 'line_take01.wav'
    _write_wav(candidate)
    _write_wav(production)
    before = {
        candidate: _sha256(candidate),
        production: _sha256(production),
    }
    monkeypatch.setattr(run_pipeline, 'ROOT_DIR', tmp_path)
    monkeypatch.setattr(run_pipeline, 'VOICE_DESIGN_OUT', candidate_root)
    monkeypatch.setattr(run_pipeline, 'PRODUCTION_OUT', production_root)

    run_pipeline.run_review(argparse.Namespace())
    run_pipeline.run_review(argparse.Namespace())

    candidate_html = (candidate_root / 'index.html').read_text(
        encoding='utf-8'
    )
    production_html = (production_root / 'index.html').read_text(
        encoding='utf-8'
    )
    assert 'Voice Design Candidates' in candidate_html
    assert 'Production Takes' in production_html
    assert 'HERO/candidate.wav' in candidate_html
    assert 'HERO/line_take01.wav' in production_html
    assert _sha256(candidate) == before[candidate]
    assert _sha256(production) == before[production]
