"""在獨立環境執行 IndexTTS，避免與 ComfyUI 的套件互相衝突。"""
import os
import subprocess
import tempfile
from pathlib import Path

import soundfile
import torch


class IndexNode:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "reference": ("AUDIO",),
            "text": ("STRING", {"multiline": True}),
            "seed": ("INT", {"default": 0, "min": 0, "max": 2**64-1}),
        }}

    RETURN_TYPES = ("AUDIO",)
    FUNCTION = "generate"
    CATEGORY = "audio"

    def generate(self, reference, text, seed):
        root = Path(os.environ["AVB_INDEX_ROOT"])
        # 每次推論使用獨立目錄，保留音訊供回收站處理。
        folder = Path(tempfile.mkdtemp(dir=root / "out" / "trash"))
        source = folder / "reference.wav"
        result = folder / "result.wav"
        samples = reference["waveform"][0].cpu().float().numpy().T
        soundfile.write(str(source), samples, reference["sample_rate"])
        subprocess.run([
            str(root / "index-tts/.venv/Scripts/python.exe"), "-c",
            "import sys;exec(open(sys.argv.pop(1),encoding='utf8').read())",
            str(Path(__file__).with_name("worker.py")), str(source), str(result), str(seed)
        ], cwd=root / "index-tts", input=text.encode("utf8"), check=True)
        data, rate = soundfile.read(str(result), dtype="float32", always_2d=True)
        return ({"waveform": torch.from_numpy(data.T).unsqueeze(0), "sample_rate": rate},)


NODE_CLASS_MAPPINGS = {"AVBIndexTTS25": IndexNode}
