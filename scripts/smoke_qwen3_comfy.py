# -*- coding: utf-8 -*-
"""一次性煙霧測試：確認家用機 ComfyUI + Qwen3-TTS 節點可完整生成（會觸發模型自動下載）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from engines.base import DesignVoiceRequest, SynthesizeRequest
from engines.qwen3_comfy import Qwen3ComfyEngine


def main() -> None:
    stage = sys.argv[1] if len(sys.argv) > 1 else "voice_design"
    engine = Qwen3ComfyEngine("127.0.0.1:8188")
    engine.ensure_ready(stage)
    out_dir = ROOT / "output" / "_smoke"

    if stage == "voice_design":
        request = DesignVoiceRequest(
            text="測試安裝是否成功。",
            voice_prompt="年輕女性，標準普通話，語速中等。",
            seed=12345,
            max_new_tokens=256,
            filename_prefix="audio/smoke_test",
            output_path=out_dir / "smoke_voice_design.wav",
        )
        result = engine.design_voice(request)
    else:
        request = SynthesizeRequest(
            text="第二階段也沒問題。",
            ref_audio_path=out_dir / "smoke_voice_design.__comfy_tmp.wav",
            ref_text="測試安裝是否成功。",
            language="Chinese",
            instruct="",
            seed=12345,
            max_new_tokens=256,
            filename_prefix="audio/smoke_test_prod",
            output_path=out_dir / "smoke_production.wav",
            profile_id="smoke",
        )
        result = engine.synthesize(request)

    size = result.temp_wav_path.stat().st_size
    print(f"OK stage={stage} temp_wav={result.temp_wav_path} bytes={size} source={result.source_output}")


if __name__ == "__main__":
    main()
