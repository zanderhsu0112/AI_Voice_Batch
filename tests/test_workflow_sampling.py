"""防止出貨工作流的整數取樣參數被 ComfyUI 靜默截斷。"""

import json
from pathlib import Path

import pytest


@pytest.mark.parametrize("workflow_name", ["qwen_tts_voice_design_api.json", "qwen_tts_reference_voice_api.json"])
def test_sampling_top_k_does_not_require_lossy_integer_conversion(workflow_name):
    # ComfyUI 的 INT 輸入會把 1.05 轉成 1，令候選取樣退化為單一選項。
    path = Path(__file__).resolve().parents[1] / "workflows" / workflow_name
    workflow = json.loads(path.read_text(encoding="utf-8"))
    for node in workflow.values():
        for key in ("top_k", "subtalker_top_k"):
            if key in node.get("inputs", {}):
                value = node["inputs"][key]
                assert type(value) is int, f"{workflow_name}: {key}={value!r} 會被 INT 輸入截斷"
