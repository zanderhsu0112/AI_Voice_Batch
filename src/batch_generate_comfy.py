from __future__ import annotations

import argparse
import csv
import json
import re
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from comfy_client import (
    DEFAULT_SERVER,
    ComfyUIError,
    extract_output_paths,
    replace_workflow_fields,
    run_workflow,
)


# 專案路徑設定，沿用原本批次生成器的資料與日誌位置。
ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT_CSV = ROOT_DIR / "data" / "script.csv"
WORKFLOW_JSON = ROOT_DIR / "workflows" / "qwen_tts_single_line_api.json"
OUT_DIR = ROOT_DIR / "out" / "voices"
LOG_DIR = ROOT_DIR / "logs"
MANIFEST_CSV = LOG_DIR / "manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"


def safe_filename_part(value: str) -> str:
    """將 CSV 欄位轉成 Windows 可用的檔名片段。"""
    cleaned = re.sub(r'[<>:"/\\|?*\s]+', "_", str(value).strip())
    return cleaned.strip("._") or "unknown"


def load_script() -> pd.DataFrame:
    """讀取 script.csv，並檢查批次生成需要的欄位。"""
    script = pd.read_csv(SCRIPT_CSV, encoding="utf-8-sig").fillna("")
    required_columns = {"line_id", "character_id", "text", "emotion", "take_count"}
    missing_columns = required_columns - set(script.columns)
    if missing_columns:
        raise ValueError(f"script.csv 缺少欄位：{', '.join(sorted(missing_columns))}")

    script["take_count"] = script["take_count"].astype(int)
    return script


def load_workflow() -> dict[str, Any]:
    """讀取 ComfyUI API workflow JSON。"""
    if not WORKFLOW_JSON.exists():
        raise FileNotFoundError(f"找不到 workflow：{WORKFLOW_JSON}")

    with WORKFLOW_JSON.open("r", encoding="utf-8") as file:
        workflow = json.load(file)

    if not isinstance(workflow, dict):
        raise ValueError(f"workflow 必須是 JSON object：{WORKFLOW_JSON}")

    return workflow


def build_filename_prefix(line: pd.Series, take_number: int) -> str:
    """建立 ComfyUI SaveAudio/SaveImage 使用的 filename_prefix。"""
    line_id = safe_filename_part(line["line_id"])
    character_id = safe_filename_part(line["character_id"])
    emotion = safe_filename_part(line["emotion"])
    return f"{line_id}_{character_id}_{emotion}_take{take_number:02d}"


def build_existing_output_path(line: pd.Series, filename_prefix: str) -> Path:
    """建立本專案既有 out/voices 位置，用來避免覆蓋同名 wav。"""
    character_id = safe_filename_part(line["character_id"])
    return OUT_DIR / character_id / f"{filename_prefix}.wav"


def append_csv_row(path: Path, fieldnames: list[str], row: dict[str, Any]) -> None:
    """將一列資料追加到 CSV；檔案不存在時自動寫入表頭。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    should_write_header = not path.exists()

    with path.open("a", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if should_write_header:
            writer.writeheader()
        writer.writerow({fieldname: row.get(fieldname, "") for fieldname in fieldnames})


def write_manifest(line: pd.Series, take_number: int, output_path: str | Path, status: str) -> None:
    """成功或略過時寫入 manifest.csv。"""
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


def write_error(line: pd.Series | dict[str, Any], take_number: int | str, output_path: Path | str, error: Exception) -> None:
    """失敗時寫入 errors.csv，保留 traceback 方便回查。"""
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


def generate_take(server: str, workflow_template: dict[str, Any], line: pd.Series, take_number: int) -> None:
    """替換 workflow 欄位後，送到 ComfyUI 執行單一 take。"""
    filename_prefix = build_filename_prefix(line, take_number)
    existing_output_path = build_existing_output_path(line, filename_prefix)

    if existing_output_path.exists():
        print(f"略過已存在檔案：{existing_output_path}")
        write_manifest(line, take_number, existing_output_path, "skipped_exists")
        return

    text = str(line["text"]).strip()
    workflow = replace_workflow_fields(workflow_template, text=text, filename_prefix=filename_prefix)

    prompt_id, history = run_workflow(server, workflow)
    output_paths = extract_output_paths(history)
    if not output_paths:
        raise ComfyUIError(f"prompt_id={prompt_id} 完成但 history 沒有輸出檔")

    output_path_text = ";".join(output_paths)
    print(f"完成：{filename_prefix} -> {output_path_text}")
    write_manifest(line, take_number, output_path_text, "generated_comfy")


def generate_line(server: str, workflow_template: dict[str, Any], line: pd.Series) -> None:
    """針對 script.csv 的單一句台詞生成所有 take。"""
    take_count = int(line["take_count"])

    for take_number in range(1, take_count + 1):
        filename_prefix = build_filename_prefix(line, take_number)
        output_path = build_existing_output_path(line, filename_prefix)

        try:
            generate_take(server, workflow_template, line, take_number)
        except Exception as error:
            print(f"失敗：{line['line_id']} take{take_number:02d}，已寫入 logs/errors.csv")
            write_error(line, take_number, output_path, error)


def parse_args() -> argparse.Namespace:
    """解析命令列參數。"""
    parser = argparse.ArgumentParser(description="使用 ComfyUI API 批次生成 Qwen TTS 台詞")
    parser.add_argument("--server", default=DEFAULT_SERVER, help="ComfyUI server，預設 127.0.0.1:8188")
    return parser.parse_args()


def main() -> None:
    """批次讀取 script.csv，透過 ComfyUI API 生成語音。"""
    args = parse_args()
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    try:
        workflow_template = load_workflow()
        script = load_script()
    except Exception as error:
        print("初始化失敗，已寫入 logs/errors.csv")
        write_error({}, "", "", error)
        return

    for _, line in script.iterrows():
        generate_line(args.server, workflow_template, line)


if __name__ == "__main__":
    main()
