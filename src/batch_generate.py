from __future__ import annotations

import csv
import re
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


# 專案路徑設定。
ROOT_DIR = Path(__file__).resolve().parents[1]
CHARACTERS_CSV = ROOT_DIR / "data" / "characters.csv"
SCRIPT_CSV = ROOT_DIR / "data" / "script.csv"
OUT_DIR = ROOT_DIR / "out" / "voices"
LOG_DIR = ROOT_DIR / "logs"
MANIFEST_CSV = LOG_DIR / "manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"
MODEL_NAME = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"


# 避免 Windows 檔名不合法字元造成輸出失敗。
def safe_filename_part(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', "_", str(value).strip())
    return cleaned.strip("._") or "unknown"


# 使用官方 from_pretrained 寫法載入 Qwen3-TTS CustomVoice 模型。
def load_model() -> Qwen3TTSModel:
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32

    return Qwen3TTSModel.from_pretrained(
        MODEL_NAME,
        device_map=device,
        dtype=dtype,
    )


# 讀取角色設定表，並用 character_id 當索引方便查找。
def load_characters() -> pd.DataFrame:
    characters = pd.read_csv(CHARACTERS_CSV, encoding="utf-8-sig").fillna("")
    required_columns = {"character_id", "speaker", "language", "base_instruct"}
    missing_columns = required_columns - set(characters.columns)
    if missing_columns:
        raise ValueError(f"characters.csv 缺少欄位：{', '.join(sorted(missing_columns))}")

    characters["character_id"] = characters["character_id"].astype(str).str.strip()
    return characters.set_index("character_id", drop=False)


# 讀取台詞表，並檢查必要欄位。
def load_script() -> pd.DataFrame:
    script = pd.read_csv(SCRIPT_CSV, encoding="utf-8-sig").fillna("")
    required_columns = {"line_id", "character_id", "text", "emotion", "take_count"}
    missing_columns = required_columns - set(script.columns)
    if missing_columns:
        raise ValueError(f"script.csv 缺少欄位：{', '.join(sorted(missing_columns))}")

    script["take_count"] = script["take_count"].astype(int)
    return script


# 將 base_instruct 和 emotion 組合成 Qwen3-TTS 的 instruct。
def build_instruct(base_instruct: str, emotion: str) -> str:
    base_instruct = str(base_instruct).strip()
    emotion = str(emotion).strip()
    if emotion:
        return f"{base_instruct}；這句台詞的情緒是：{emotion}"
    return base_instruct


# 建立每個 take 的輸出路徑。
def build_output_path(line: pd.Series, take_number: int) -> Path:
    line_id = safe_filename_part(line["line_id"])
    character_id = safe_filename_part(line["character_id"])
    emotion = safe_filename_part(line["emotion"])
    filename = f"{line_id}_{character_id}_{emotion}_take{take_number:02d}.wav"
    return OUT_DIR / character_id / filename


# 呼叫 Qwen3TTSModel 生成單一 wav。
def generate_wav(model: Qwen3TTSModel, text: str, speaker: str, language: str, instruct: str, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 官方 CustomVoice 生成介面會回傳 wavs 與 sample rate。
    wavs, sr = model.generate_custom_voice(
        text=text,
        language=language,
        speaker=speaker,
        instruct=instruct,
    )

    # 將第一個生成結果寫成 wav 檔。
    sf.write(str(output_path), wavs[0], sr)


# 追加一筆 CSV 紀錄；第一次寫入時會自動建立表頭。
def append_csv_row(path: Path, fieldnames: list[str], row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    should_write_header = not path.exists()

    with path.open("a", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if should_write_header:
            writer.writeheader()
        writer.writerow({fieldname: row.get(fieldname, "") for fieldname in fieldnames})


# 成功或跳過時寫入 manifest.csv。
def write_manifest(line: pd.Series, take_number: int, output_path: Path, status: str) -> None:
    append_csv_row(
        MANIFEST_CSV,
        ["created_at", "line_id", "character_id", "emotion", "take", "text", "output_path", "status"],
        {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "line_id": line["line_id"],
            "character_id": line["character_id"],
            "emotion": line["emotion"],
            "take": f"{take_number:02d}",
            "text": line["text"],
            "output_path": str(output_path),
            "status": status,
        },
    )


# 失敗時寫入 errors.csv。
def write_error(line: pd.Series, take_number: int | str, output_path: Path | str, error: Exception) -> None:
    append_csv_row(
        ERRORS_CSV,
        ["created_at", "line_id", "character_id", "emotion", "take", "text", "output_path", "error", "traceback"],
        {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "line_id": line.get("line_id", ""),
            "character_id": line.get("character_id", ""),
            "emotion": line.get("emotion", ""),
            "take": f"{take_number:02d}" if isinstance(take_number, int) else take_number,
            "text": line.get("text", ""),
            "output_path": str(output_path),
            "error": str(error),
            "traceback": traceback.format_exc(),
        },
    )


# 生成單一句台詞的所有 take。
def generate_line(model: Qwen3TTSModel, characters: pd.DataFrame, line: pd.Series) -> None:
    character_id = str(line["character_id"]).strip()
    if character_id not in characters.index:
        raise KeyError(f"找不到角色設定：{character_id}")

    character = characters.loc[character_id]
    text = str(line["text"]).strip()
    speaker = str(character["speaker"]).strip()
    language = str(character["language"]).strip()
    instruct = build_instruct(character["base_instruct"], line["emotion"])
    take_count = int(line["take_count"])

    for take_number in range(1, take_count + 1):
        output_path = build_output_path(line, take_number)

        if output_path.exists():
            print(f"略過已存在檔案：{output_path}")
            write_manifest(line, take_number, output_path, "skipped_exists")
            continue

        try:
            generate_wav(model, text, speaker, language, instruct, output_path)
            print(f"完成：{output_path}")
            write_manifest(line, take_number, output_path, "generated")
        except Exception as error:
            print(f"失敗：{line['line_id']} take{take_number:02d}，已寫入 logs/errors.csv")
            write_error(line, take_number, output_path, error)


# 批次入口：讀取 CSV、載入模型，然後逐句生成語音。
def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    characters = load_characters()
    script = load_script()
    model = load_model()

    for _, line in script.iterrows():
        try:
            generate_line(model, characters, line)
        except Exception as error:
            print(f"失敗：{line.get('line_id', '')}，已寫入 logs/errors.csv")
            write_error(line, "", "", error)


if __name__ == "__main__":
    main()
