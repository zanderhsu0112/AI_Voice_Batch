"""使用官方 2.5 推論介面，從標準輸入讀取台詞。"""
import random
import sys

import numpy
import torch
from indextts.infer_v2_5 import IndexTTS2

source, result, seed = sys.argv[1:]
model = IndexTTS2(cfg_path="checkpoints/config.yaml", model_dir="checkpoints", use_bf16=True)
random.seed(int(seed))
numpy.random.seed(int(seed) % 2**32)
torch.manual_seed(int(seed))
model.infer(spk_audio_prompt=source, text=sys.stdin.buffer.read().decode("utf8"), output_path=result)
