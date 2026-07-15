from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import traceback
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

from comfy_client import (
    DEFAULT_SERVER,
    ComfyUIError,
    download_output_file,
    extract_output_files,
    replace_workflow_fields,
    run_workflow,
)


# 專案根目錄與第一階段 Voice Design 相關路徑。
ROOT_DIR = Path(__file__).resolve().parents[1]
VOICE_DESIGN_CSV = ROOT_DIR / "data" / "voice_design.csv"
WORKFLOW_JSON = ROOT_DIR / "workflows" / "qwen_tts_voice_design_api.json"
OUT_DIR = ROOT_DIR / "out" / "voice_design_candidates"
LOG_DIR = ROOT_DIR / "logs"
MANIFEST_CSV = LOG_DIR / "voice_design_manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"
DEFAULT_MAX_NEW_TOKENS = 64
DEFAULT_MAX_DURATION_SECONDS = 20.0


def safe_filename_part(value: str) -> str:
    """把 CSV 欄位清理成可安全使用的 Windows 檔名片段。"""
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', "_", str(value).strip())
    return cleaned.strip("._") or "unknown"


def load_voice_design() -> list[dict[str, Any]]:
    """讀取 voice_design.csv，並確認試音色需要的欄位都存在。"""
    with VOICE_DESIGN_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fieldnames = set(reader.fieldnames or [])
        design = [{key: value or "" for key, value in row.items()} for row in reader]

    required_columns = {
        "voice_id",
        "character_id",
        "voice_design_prompt",
        "audition_text",
        "audition_count",
    }
    missing_columns = required_columns - fieldnames
    if missing_columns:
        raise ValueError(f"voice_design.csv 缺少欄位：{', '.join(sorted(missing_columns))}")

    current_voice_id = ""
    current_character_id = ""
    current_voice_design_prompt = ""

    for row_number, row in enumerate(design, start=2):
        voice_id = str(row.get("voice_id", "")).strip()
        character_id = str(row.get("character_id", "")).strip()
        voice_design_prompt = str(row.get("voice_design_prompt", "")).strip()
        audition_text = str(row.get("audition_text", "")).strip()
        audition_count_text = str(row.get("audition_count", "")).strip()

        # 同一個角色連續多列時，可省略前面三欄，沿用上一列設定。
        voice_id = voice_id or current_voice_id
        character_id = character_id or current_character_id
        voice_design_prompt = voice_design_prompt or current_voice_design_prompt

        if not voice_id:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 voice_id 不可為空，或前一列必須已有 voice_id 可沿用")
        if not character_id:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 character_id 不可為空，或前一列必須已有 character_id 可沿用")
        if not voice_design_prompt:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 voice_design_prompt 不可為空，或前一列必須已有 voice_design_prompt 可沿用")
        if not audition_text:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 audition_text 不可為空")
        if not audition_count_text:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 audition_count 不可為空，請填 1、2、3 這類整數")

        try:
            audition_count = int(audition_count_text)
        except ValueError as error:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 audition_count 必須是整數：{audition_count_text}") from error

        if audition_count < 1:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 audition_count 必須大於 0")

        row["voice_id"] = voice_id
        row["character_id"] = character_id
        row["voice_design_prompt"] = voice_design_prompt
        row["audition_text"] = audition_text
        row["audition_count"] = audition_count

        current_voice_id = voice_id
        current_character_id = character_id
        current_voice_design_prompt = voice_design_prompt

    sample_counters: dict[tuple[str, str], int] = {}
    for row in design:
        key = (str(row["voice_id"]), str(row["character_id"]))
        sample_counters[key] = sample_counters.get(key, 0) + 1
        row["sample_number"] = sample_counters[key]

    return design


def load_workflow() -> dict[str, Any]:
    """讀取 ComfyUI 匯出的 Voice Design API workflow JSON。"""
    if not WORKFLOW_JSON.exists():
        raise FileNotFoundError(f"找不到 workflow：{WORKFLOW_JSON}")

    with WORKFLOW_JSON.open("r", encoding="utf-8") as file:
        workflow = json.load(file)

    if not isinstance(workflow, dict):
        raise ValueError(f"workflow 必須是 JSON object：{WORKFLOW_JSON}")
    return workflow


def build_filename(row: dict[str, Any], candidate_number: int) -> str:
    """建立候選音色的固定檔名。"""
    voice_id = safe_filename_part(row["voice_id"])
    character_id = safe_filename_part(row["character_id"])
    sample_number = int(row.get("sample_number", 1))
    return f"{voice_id}_{character_id}_sample{sample_number:02d}_candidate{candidate_number:02d}.wav"


def build_output_path(row: dict[str, Any], candidate_number: int) -> Path:
    """建立候選音色在 out/voice_design_candidates 底下的輸出路徑。"""
    character_id = safe_filename_part(row["character_id"])
    return OUT_DIR / character_id / build_filename(row, candidate_number)


def build_candidate_seed(row: dict[str, Any], candidate_number: int) -> int:
    """依角色與候選編號產生穩定但不同的 seed，避免每個候選音色完全相同。"""
    seed_key = "|".join(
        [
            str(row.get("voice_id", "")).strip(),
            str(row.get("character_id", "")).strip(),
            str(candidate_number),
        ]
    )
    seed_hex = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:15]
    return int(seed_hex, 16)


def append_csv_row(path: Path, fieldnames: list[str], row: dict[str, Any]) -> None:
    """用 utf-8-sig 追加一列 CSV；新檔案會先寫入表頭。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    should_write_header = not path.exists()

    with path.open("a", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if should_write_header:
            writer.writeheader()
        writer.writerow({fieldname: row.get(fieldname, "") for fieldname in fieldnames})


def write_manifest(
    row: dict[str, Any],
    candidate_number: int | str,
    output_path: Path | str,
    source_output: str,
    status: str,
) -> None:
    """把 Voice Design 成功或略過結果寫入專用 manifest。"""
    append_csv_row(
        MANIFEST_CSV,
        [
            "created_at",
            "voice_id",
            "character_id",
            "candidate",
            "voice_design_prompt",
            "audition_text",
            "output_path",
            "source_output",
            "status",
        ],
        {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "voice_id": row.get("voice_id", ""),
            "character_id": row.get("character_id", ""),
            "candidate": f"{candidate_number:02d}" if isinstance(candidate_number, int) else candidate_number,
            "voice_design_prompt": row.get("voice_design_prompt", ""),
            "audition_text": row.get("audition_text", ""),
            "output_path": str(output_path),
            "source_output": source_output,
            "status": status,
        },
    )


def write_error(row: dict[str, Any], candidate_number: int | str, output_path: Path | str, error: Exception) -> None:
    """把 Voice Design 失敗資訊寫入共用 errors.csv。"""
    append_csv_row(
        ERRORS_CSV,
        [
            "created_at",
            "stage",
            "voice_id",
            "character_id",
            "candidate",
            "output_path",
            "error",
            "traceback",
        ],
        {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "stage": "voice_design",
            "voice_id": row.get("voice_id", ""),
            "character_id": row.get("character_id", ""),
            "candidate": f"{candidate_number:02d}" if isinstance(candidate_number, int) else candidate_number,
            "output_path": str(output_path),
            "error": str(error),
            "traceback": traceback.format_exc(),
        },
    )


def save_comfy_audio_as_wav(server: str, output_files: list[dict[str, str]], output_path: Path) -> str:
    """下載 ComfyUI 第一個 audio 輸出，必要時轉成 wav 存到指定路徑。"""
    audio_files = [item for item in output_files if item.get("kind") == "audio"]
    if not audio_files:
        raise ComfyUIError("ComfyUI history 沒有 audio 輸出")

    if output_path.exists():
        raise FileExistsError(f"目標 wav 已存在，停止覆蓋：{output_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    source = audio_files[0]
    source_name = source["filename"]
    source_suffix = Path(source_name).suffix or ".audio"
    temp_path = output_path.with_name(f"{output_path.stem}.__comfy_tmp{source_suffix}")
    temp_path.write_bytes(download_output_file(server, source))

    try:
        if temp_path.suffix.lower() == ".wav":
            with wave.open(str(temp_path), "rb") as wav_file:
                duration = wav_file.getnframes() / wav_file.getframerate()
            if duration > DEFAULT_MAX_DURATION_SECONDS:
                raise ComfyUIError(f"音訊過長，疑似生成雜音：{duration:.2f}s > {DEFAULT_MAX_DURATION_SECONDS:.2f}s")

            if output_path.exists():
                raise FileExistsError(f"目標 wav 已存在，停止覆蓋：{output_path}")
            temp_path.replace(output_path)
        else:
            try:
                import soundfile as sf
            except ModuleNotFoundError as error:
                raise ComfyUIError("需要安裝 soundfile 才能把 ComfyUI 非 wav 輸出轉成 wav") from error

            audio_data, sample_rate = sf.read(str(temp_path), always_2d=False)
            duration = len(audio_data) / sample_rate if sample_rate else 0
            if duration > DEFAULT_MAX_DURATION_SECONDS:
                raise ComfyUIError(f"音訊過長，疑似生成雜音：{duration:.2f}s > {DEFAULT_MAX_DURATION_SECONDS:.2f}s")

            if output_path.exists():
                raise FileExistsError(f"目標 wav 已存在，停止覆蓋：{output_path}")
            sf.write(str(output_path), audio_data, sample_rate)
            temp_path.unlink(missing_ok=True)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    subfolder = source.get("subfolder", "")
    return f"{subfolder}/{source_name}" if subfolder else source_name


def generate_candidate(server: str, workflow_template: dict[str, Any], row: dict[str, Any], candidate_number: int) -> None:
    """依單列 voice_design 設定產生一個候選音色。"""
    output_path = build_output_path(row, candidate_number)
    if output_path.exists():
        print(f"略過已存在音檔：{output_path}")
        write_manifest(row, candidate_number, output_path, "", "skipped_exists")
        return

    filename_prefix = output_path.stem
    workflow = replace_workflow_fields(
        workflow_template,
        text=str(row["audition_text"]).strip(),
        filename_prefix=filename_prefix,
        extra_inputs={
            "voice_instruction": str(row["voice_design_prompt"]).strip(),
            "voice_design_prompt": str(row["voice_design_prompt"]).strip(),
            "seed": build_candidate_seed(row, candidate_number),
            "max_new_tokens": DEFAULT_MAX_NEW_TOKENS,
        },
    )

    prompt_id, history = run_workflow(server, workflow)
    source_output = save_comfy_audio_as_wav(server, extract_output_files(history), output_path)
    print(f"完成候選音色：{output_path}")
    write_manifest(row, candidate_number, output_path, source_output or prompt_id, "generated_comfy")


def generate_row(server: str, workflow_template: dict[str, Any], row: dict[str, Any]) -> None:
    """依 audition_count 連續產生同一角色的多個候選音色。"""
    for candidate_number in range(1, int(row["audition_count"]) + 1):
        output_path = build_output_path(row, candidate_number)
        try:
            generate_candidate(server, workflow_template, row, candidate_number)
        except Exception as error:
            print(f"失敗：{row.get('voice_id', '')} candidate{candidate_number:02d}，已寫入 logs/errors.csv")
            write_error(row, candidate_number, output_path, error)


def parse_args() -> argparse.Namespace:
    """解析命令列參數。"""
    parser = argparse.ArgumentParser(description="第一階段：Qwen3-TTS Voice Design 候選音色批次生成")
    parser.add_argument("--server", default=DEFAULT_SERVER, help="ComfyUI server，預設 127.0.0.1:8188")
    return parser.parse_args()


def main() -> None:
    """批次讀取 voice_design.csv 並透過 ComfyUI 產生候選音色。"""
    args = parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    try:
        workflow_template = load_workflow()
        voice_design = load_voice_design()
    except Exception as error:
        print("初始化失敗，已寫入 logs/errors.csv")
        write_error({}, "", "", error)
        return

    for row in voice_design:
        generate_row(args.server, workflow_template, row)


if __name__ == "__main__":
    main()
