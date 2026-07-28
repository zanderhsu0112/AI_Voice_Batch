from __future__ import annotations

import argparse
import csv
import json
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from app_config import get_app_config
from comfy_client import DEFAULT_SERVER, set_execution_start_hook
from engines import DesignVoiceRequest, TTSEngine, get_active_engine
from pipeline_common import (
    build_voice_design_filename as build_filename,
    build_voice_design_seed as build_candidate_seed,
    finalize_engine_wav,
    safe_filename_part,
)
from voice_design_rules import normalize_voice_description, voice_description_length_error


# 專案根目錄與第一階段 Voice Design 相關路徑。
ROOT_DIR = Path(__file__).resolve().parents[1]
VOICE_DESIGN_CSV = ROOT_DIR / "data" / "voice_design.csv"
OUT_DIR = ROOT_DIR / "out" / "voice_design_candidates"
LOG_DIR = ROOT_DIR / "logs"
MANIFEST_CSV = LOG_DIR / "voice_design_manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"
# 生成參數改由 app_config 提供（v1.2 P1），內建預設與舊常數 64／20.0 相同。
DEFAULT_MAX_NEW_TOKENS = get_app_config().get("generation.max_new_tokens")
DEFAULT_MAX_DURATION_SECONDS = get_app_config().get("generation.max_duration_stage1")
PROGRESS_PREFIX = "@@PROGRESS "


def emit_progress(enabled: bool, event: str, **payload: Any) -> None:
    """旗標開啟時輸出一行機器可讀進度，不影響既有人類輸出。"""
    if not enabled:
        return
    message = {"event": event, **payload}
    print(PROGRESS_PREFIX + json.dumps(message, ensure_ascii=False, separators=(",", ":")))


def register_execution_phase_hook(progress: dict[str, Any]) -> None:
    """UX3.2：ComfyUI 開始執行第一張圖時回報一次相位事件；同一輪只回報一次。"""
    state = {"notified": False}

    def on_execution_start(_prompt_id: str) -> None:
        if state["notified"]:
            return
        state["notified"] = True
        emit_progress(progress["enabled"], "phase", phase="executing")

    set_execution_start_hook(on_execution_start)


def progress_output_path(path: Path) -> str:
    """將進度事件的輸出路徑正規化成專案相對 POSIX 路徑。"""
    try:
        return path.relative_to(ROOT_DIR).as_posix()
    except ValueError:
        return path.as_posix()


def report_candidate_progress(
    progress: dict[str, Any],
    row: dict[str, Any],
    output_path: Path,
    *,
    status: str = "",
    error: Exception | None = None,
) -> None:
    """為一個候選遞增 index，並且只輸出一筆完成或失敗事件。"""
    progress["index"] += 1
    common = {
        "index": progress["index"],
        "total": progress["total"],
        "character_id": str(row.get("character_id", "")),
        "output_path": progress_output_path(output_path),
    }
    if error is not None:
        progress["failed"] += 1
        emit_progress(progress["enabled"], "item_error", **common, error=str(error))
        return
    if status == "skipped_exists":
        progress["skipped"] += 1
    else:
        progress["generated"] += 1
    emit_progress(progress["enabled"], "item_done", **common, status=status)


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
        voice_design_prompt = normalize_voice_description(row.get("voice_design_prompt", ""))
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
        prompt_error = voice_description_length_error(voice_design_prompt)
        if prompt_error:
            raise ValueError(f"voice_design.csv 第 {row_number} 列 {prompt_error}")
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


def build_output_path(row: dict[str, Any], candidate_number: int) -> Path:
    """建立候選音色在 out/voice_design_candidates 底下的輸出路徑。"""
    character_id = safe_filename_part(row["character_id"])
    return OUT_DIR / character_id / build_filename(row, candidate_number)


def append_csv_row(path: Path, fieldnames: list[str], row: dict[str, Any]) -> None:
    """用 utf-8-sig 追加一列 CSV；新檔案會先寫入表頭。

    既有檔案沿用其原表頭欄序（additive 欄位不遷移舊檔，缺欄視為預設值），避免新舊列欄位錯位。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    should_write_header = not path.exists()
    if not should_write_header:
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            existing_header = next(csv.reader(file), None)
        if existing_header:
            fieldnames = existing_header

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
    engine_name: str = "qwen3_comfy",
) -> None:
    """把 Voice Design 成功或略過結果寫入專用 manifest（E4 起含 engine 欄；舊檔沿用原表頭）。"""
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
            "engine",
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
            "engine": engine_name,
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


def generate_candidate(engine: TTSEngine, row: dict[str, Any], candidate_number: int) -> str:
    """依單列 voice_design 設定產生一個候選音色。

    管線層職責：skip-exists、seed 與檔名計算、時長檢查、manifest；引擎只負責生成音訊。
    """
    output_path = build_output_path(row, candidate_number)
    engine_name = getattr(engine, "name", "") or "qwen3_comfy"
    if output_path.exists():
        print(f"略過已存在音檔：{output_path}")
        write_manifest(row, candidate_number, output_path, "", "skipped_exists", engine_name)
        return "skipped_exists"

    result = engine.design_voice(
        DesignVoiceRequest(
            text=str(row["audition_text"]).strip(),
            voice_prompt=str(row["voice_design_prompt"]).strip(),
            seed=build_candidate_seed(row, candidate_number),
            max_new_tokens=DEFAULT_MAX_NEW_TOKENS,
            filename_prefix=output_path.stem,
            output_path=output_path,
        )
    )
    finalize_engine_wav(result.temp_wav_path, output_path, DEFAULT_MAX_DURATION_SECONDS)
    print(f"完成候選音色：{output_path}")
    write_manifest(row, candidate_number, output_path, result.source_output or result.prompt_id, "generated_comfy", engine_name)
    return "generated"


def generate_row(
    engine: TTSEngine,
    row: dict[str, Any],
    progress: dict[str, Any] | None = None,
) -> None:
    """依 audition_count 連續產生同一角色的多個候選音色。"""
    for candidate_number in range(1, int(row["audition_count"]) + 1):
        output_path = build_output_path(row, candidate_number)
        try:
            status = generate_candidate(engine, row, candidate_number)
            if progress is not None:
                report_candidate_progress(progress, row, output_path, status=status)
        except Exception as error:
            print(f"失敗：{row.get('voice_id', '')} candidate{candidate_number:02d}，已寫入 logs/errors.csv")
            write_error(row, candidate_number, output_path, error)
            if progress is not None:
                report_candidate_progress(progress, row, output_path, error=error)


def parse_args() -> argparse.Namespace:
    """解析命令列參數。"""
    parser = argparse.ArgumentParser(description="第一階段：Qwen3-TTS Voice Design 候選音色批次生成")
    parser.add_argument(
        "--server",
        default=None,
        help="ComfyUI server；未指定時依 AVB_COMFY_SERVER／config/app_config.json，最後回到 127.0.0.1:8188",
    )
    parser.add_argument("--progress-json", action="store_true", help="額外輸出 Web UI 使用的機器可讀進度")
    parser.add_argument(
        "--character-id",
        action="append",
        default=[],
        help="只處理指定角色；可重複傳入。未指定時維持整批生成。",
    )
    args = parser.parse_args()
    if not args.server:
        # CLI 未指定時走設定層；設定為 auto（批次腳本不做探測）時沿用舊預設 8188。
        configured_server = get_app_config().get("comfy.server")
        args.server = configured_server if configured_server != "auto" else DEFAULT_SERVER
    return args


def main() -> None:
    """批次讀取 voice_design.csv 並透過 active 引擎（預設 qwen3_comfy）產生候選音色。"""
    args = parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    try:
        engine = get_active_engine(args.server)
        engine.ensure_ready("voice_design")
        voice_design = load_voice_design()
        scoped_character_ids = getattr(args, "character_id", [])
        if scoped_character_ids:
            # 專案層只展開成既有技術角色 ID；核心候選生成仍使用原本的設計列。
            selected_characters = set(scoped_character_ids)
            voice_design = [
                row for row in voice_design
                if str(row.get("character_id") or "").strip() in selected_characters
            ]
    except Exception as error:
        print("初始化失敗，已寫入 logs/errors.csv")
        write_error({}, "", "", error)
        return

    progress = {
        "enabled": args.progress_json,
        "index": 0,
        "total": sum(int(row["audition_count"]) for row in voice_design),
        "generated": 0,
        "skipped": 0,
        "failed": 0,
    }
    emit_progress(progress["enabled"], "run_start", total=progress["total"])
    # UX3.2：run_start 之後、第一筆結果之前這段沉默期，再細分成「已送出等待 ComfyUI 接手」
    # 與「ComfyUI 已開始執行」兩個相位，讓等待有依據可判斷而非全靠猜測。
    emit_progress(progress["enabled"], "phase", phase="queued")
    register_execution_phase_hook(progress)
    for row in voice_design:
        generate_row(engine, row, progress)
    set_execution_start_hook(None)
    emit_progress(
        progress["enabled"],
        "run_summary",
        generated=progress["generated"],
        skipped=progress["skipped"],
        failed=progress["failed"],
    )


if __name__ == "__main__":
    main()
