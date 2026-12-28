"""依角色語言與台詞情緒執行官方 2.5 推論。"""
import io
import json
import random
import sys
import struct

# 模型訊息與二進位輸出分流。
output = sys.stdout.buffer
sys.stdout = sys.stderr

import numpy
import soundfile
import torch
from indextts.infer_v2_5 import IndexTTS2
from indextts.gpt import model_v2
from transformers.generation import GenerationMixin

# Transformers 4.52 已將 generate 移出基底模型。
if not hasattr(model_v2.GPT2InferenceModel, "generate"):
    class GenerationModel(model_v2.GPT2InferenceModel, GenerationMixin):
        pass

    model_v2.GPT2InferenceModel = GenerationModel

languages = {
    "chinese": "zh", "english": "en", "japanese": "ja", "spanish": "es",
    "arabic": "ar", "cantonese": "yue", "auto": "zh",
}


class MemoryIndexTTS(IndexTTS2):
    # 官方流程會以兩種採樣率重讀同一份參考音訊。
    def _load_and_cut_audio(self, audio_path, *args, **kwargs):
        if isinstance(audio_path, io.BytesIO):
            audio_path.seek(0)
        return super()._load_and_cut_audio(audio_path, *args, **kwargs)


# 批次內共用模型，情緒模型只在需要時載入。
model = MemoryIndexTTS(cfg_path="checkpoints/config.yaml", model_dir="checkpoints",
                  use_bf16=True, use_cuda_kernel=False)
while header := sys.stdin.buffer.readline():
    request = json.loads(header)
    reference = io.BytesIO(sys.stdin.buffer.read(request["size"]))
    language = request["language"].strip().lower()
    emotion = request["emotion"].strip()
    if emotion and model.qwen_emo is None:
        from indextts.infer_v2_5 import QwenEmotion
        model.qwen_emo = QwenEmotion("checkpoints/qwen0.6bemo4-merge")
    seed = request["seed"]
    random.seed(seed)
    numpy.random.seed(seed % 2**32)
    torch.manual_seed(seed)
    rate, samples = model.infer(
        spk_audio_prompt=reference, text=request["text"], output_path=None,
        lang=languages.get(language, language), use_emo_text=bool(emotion), emo_text=emotion or None,
    )
    buffer = io.BytesIO()
    soundfile.write(buffer, samples, rate, format="WAV")
    output.write(struct.pack("<I", buffer.tell()))
    output.write(buffer.getvalue())
    output.flush()
