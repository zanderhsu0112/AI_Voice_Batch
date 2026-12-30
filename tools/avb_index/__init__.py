"""透過獨立 Python 環境執行 IndexTTS，音訊只在記憶體中傳遞。"""
import io
import json
import os
import subprocess
import threading
import struct
from pathlib import Path

import soundfile
import torch


# 批次內重用模型，閒置時釋放顯卡。
_lock = threading.Lock()
_worker = None
_timer = None


def _release(process):
    global _worker
    with _lock:
        if _worker is process and threading.current_thread() is _timer:
            process.stdin.close()
            _worker = None


def _synthesize(root, header, audio):
    global _worker, _timer
    with _lock:
        if _timer:
            _timer.cancel()
        if _worker is None or _worker.poll() is not None:
            import comfy.model_management
            comfy.model_management.unload_all_models()
            comfy.model_management.soft_empty_cache()
            _worker = subprocess.Popen([
                str(root / ".venv/Scripts/python.exe"), str(Path(__file__).with_name("worker.py"))
            ], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            _worker.stdin.write(header + b"\n" + audio)
            _worker.stdin.flush()
            size = _worker.stdout.read(4)
            if len(size) != 4:
                raise RuntimeError("IndexTTS 推論失敗，請查看 ComfyUI 主控台")
            result = _worker.stdout.read(struct.unpack("<I", size)[0])
        except Exception:
            _worker.kill()
            _worker = None
            raise
        _timer = threading.Timer(20, _release, args=(_worker,))
        _timer.daemon = True
        _timer.start()
        return result


class IndexNode:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "reference": ("AUDIO",),
            "text": ("STRING", {"multiline": True}),
            "language": ("STRING", {"default": "Chinese"}),
            "instruct": ("STRING", {"default": ""}),
            "seed": ("INT", {"default": 0, "min": 0, "max": 2**64-1}),
        }}

    RETURN_TYPES = ("AUDIO",)
    FUNCTION = "generate"
    CATEGORY = "audio"

    def generate(self, reference, text, seed, language, instruct):
        root = Path(os.environ["AVB_INDEX_ROOT"]) / "index-tts"
        source = io.BytesIO()
        samples = reference["waveform"][0].cpu().float().numpy().T
        soundfile.write(source, samples, reference["sample_rate"], format="WAV")
        header = json.dumps(dict(text=text, language=language, emotion=instruct, seed=seed,
                                 size=source.tell())).encode("utf8")
        result = _synthesize(root, header, source.getvalue())
        data, rate = soundfile.read(io.BytesIO(result), dtype="float32", always_2d=True)
        return ({"waveform": torch.from_numpy(data.T).unsqueeze(0), "sample_rate": rate},)


NODE_CLASS_MAPPINGS = {"AVBIndexTTS25": IndexNode}
