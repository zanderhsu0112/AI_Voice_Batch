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
from engines import SynthesizeRequest, TTSEngine, get_active_engine
from pipeline_common import (
    build_production_filename as build_filename,
    build_production_seed as build_take_seed,
    finalize_engine_wav,
    safe_filename_part,
)


# 專案根目錄與第二階段 Reference Voice 正式生成相關路徑。
ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT_CSV = ROOT_DIR / "data" / "script.csv"
VOICE_PROFILES_CSV = ROOT_DIR / "data" / "voice_profiles.csv"
OUT_DIR = ROOT_DIR / "out" / "production"
LOG_DIR = ROOT_DIR / "logs"
MANIFEST_CSV = LOG_DIR / "production_manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"
# 生成參數改由 app_config 提供（v1.2 P1），內建預設與舊常數完全相同；
# ref 上傳模式與 copy 模式的 input 目錄同樣走 app_config（v1.2 P2），於呼叫時讀取。
DEFAULT_MAX_NEW_TOKENS = get_app_config().get("generation.max_new_tokens")
DEFAULT_MAX_DURATION_SECONDS = get_app_config().get("generation.max_duration_stage2")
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


def report_take_progress(
    progress: dict[str, Any],
    line: dict[str, Any],
    output_path: Path,
    *,
    status: str = "",
    error: Exception | None = None,
) -> None:
    """為一個正式 take 遞增 index，並且只輸出一筆完成或失敗事件。"""
    progress["index"] += 1
    common = {
        "index": progress["index"],
        "total": progress["total"],
        "character_id": str(line.get("character_id", "")),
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


def load_script() -> list[dict[str, Any]]:
    """讀取 script.csv，並確認正式台詞需要的欄位都存在。"""
    with SCRIPT_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fieldnames = set(reader.fieldnames or [])
        script = [{key: value or "" for key, value in row.items()} for row in reader]

    required_columns = {"line_id", "character_id", "text", "emotion", "take_count"}
    missing_columns = required_columns - fieldnames
    if missing_columns:
        raise ValueError(f"script.csv 缺少欄位：{', '.join(sorted(missing_columns))}")

    for line in script:
        take_count = int(line["take_count"])
        if take_count < 1:
            raise ValueError("script.csv 的 take_count 必須大於 0")
        line["take_count"] = take_count
    return script


def load_profiles() -> list[dict[str, Any]]:
    """讀取 voice_profiles.csv，並確認 reference voice 需要的欄位都存在。"""
    with VOICE_PROFILES_CSV.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fieldnames = set(reader.fieldnames or [])
        profiles = [{key: value or "" for key, value in row.items()} for row in reader]

    required_columns = {"character_id", "profile_id", "ref_audio_path", "ref_text", "language"}
    missing_columns = required_columns - fieldnames
    if missing_columns:
        raise ValueError(f"voice_profiles.csv 缺少欄位：{', '.join(sorted(missing_columns))}")

    for profile in profiles:
        profile["character_id"] = str(profile["character_id"]).strip()
    return profiles


def find_profile(profiles: list[dict[str, Any]], character_id: str) -> dict[str, Any]:
    """依 character_id 找出第一筆可用的 voice profile。"""
    for profile in profiles:
        if profile["character_id"] == character_id:
            return profile
    raise KeyError(f"找不到 character_id 對應的 voice profile：{character_id}")


def resolve_ref_audio_path(ref_audio_path: str) -> Path:
    """把 voice_profiles.csv 的 ref_audio_path 轉成可傳給 ComfyUI 的絕對路徑。"""
    ref_audio_path = str(ref_audio_path).strip()
    if not ref_audio_path:
        raise ValueError("ref_audio_path 不可為空")

    path = Path(ref_audio_path)
    resolved = path if path.is_absolute() else ROOT_DIR / path
    if not resolved.exists():
        raise FileNotFoundError(f"找不到 reference audio：{resolved}")
    return resolved


def build_output_path(line: dict[str, Any], take_number: int) -> Path:
    """建立正式台詞 take 在 out/production 底下的輸出路徑。"""
    character_id = safe_filename_part(line["character_id"])
    return OUT_DIR / character_id / build_filename(line, take_number)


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
    line: dict[str, Any],
    profile: dict[str, Any],
    take_number: int | str,
    output_path: Path | str,
    source_output: str,
    status: str,
    engine_name: str = "qwen3_comfy",
) -> None:
    """把正式台詞成功或略過結果寫入 production_manifest.csv（E4 起含 engine 欄；舊檔沿用原表頭）。"""
    append_csv_row(
        MANIFEST_CSV,
        [
            "created_at",
            "line_id",
            "character_id",
            "profile_id",
            "emotion",
            "take",
            "text",
            "ref_audio_path",
            "ref_text",
            "language",
            "output_path",
            "source_output",
            "status",
            "engine",
        ],
        {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "line_id": line.get("line_id", ""),
            "character_id": line.get("character_id", ""),
            "profile_id": profile.get("profile_id", ""),
            "emotion": line.get("emotion", ""),
            "take": f"{take_number:02d}" if isinstance(take_number, int) else take_number,
            "text": line.get("text", ""),
            "ref_audio_path": profile.get("ref_audio_path", ""),
            "ref_text": profile.get("ref_text", ""),
            "language": profile.get("language", ""),
            "output_path": str(output_path),
            "source_output": source_output,
            "status": status,
            "engine": engine_name,
        },
    )


def write_error(
    line: dict[str, Any],
    profile: dict[str, Any],
    take_number: int | str,
    output_path: Path | str,
    error: Exception,
) -> None:
    """把正式台詞生成失敗資訊寫入共用 errors.csv。"""
    append_csv_row(
        ERRORS_CSV,
        [
            "created_at",
            "stage",
            "line_id",
            "character_id",
            "profile_id",
            "emotion",
            "take",
            "output_path",
            "error",
            "traceback",
        ],
        {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "stage": "production",
            "line_id": line.get("line_id", ""),
            "character_id": line.get("character_id", ""),
            "profile_id": profile.get("profile_id", ""),
            "emotion": line.get("emotion", ""),
            "take": f"{take_number:02d}" if isinstance(take_number, int) else take_number,
            "output_path": str(output_path),
            "error": str(error),
            "traceback": traceback.format_exc(),
        },
    )


def generate_take(
    engine: TTSEngine,
    line: dict[str, Any],
    profile: dict[str, Any],
    take_number: int,
) -> str:
    """依單句台詞與角色 profile 產生一個正式 take。

    管線層職責：skip-exists、seed 與檔名計算、ref 路徑驗證、時長檢查、manifest；
    引擎負責 ref 上傳、workflow 替換與音訊生成。
    """
    output_path = build_output_path(line, take_number)
    engine_name = getattr(engine, "name", "") or "qwen3_comfy"
    if output_path.exists():
        print(f"略過已存在音檔：{output_path}")
        write_manifest(line, profile, take_number, output_path, "", "skipped_exists", engine_name)
        return "skipped_exists"

    result = engine.synthesize(
        SynthesizeRequest(
            text=str(line["text"]).strip(),
            ref_audio_path=resolve_ref_audio_path(str(profile["ref_audio_path"])),
            ref_text=str(profile["ref_text"]).strip(),
            language=str(profile["language"]).strip(),
            instruct=str(line.get("emotion", "")).strip(),
            seed=build_take_seed(line, profile, take_number),
            max_new_tokens=DEFAULT_MAX_NEW_TOKENS,
            filename_prefix=output_path.stem,
            output_path=output_path,
            profile_id=str(profile["profile_id"]),
        )
    )
    finalize_engine_wav(result.temp_wav_path, output_path, DEFAULT_MAX_DURATION_SECONDS)
    print(f"完成正式 take：{output_path}")
    write_manifest(line, profile, take_number, output_path, result.source_output or result.prompt_id, "generated_comfy", engine_name)
    return "generated"


def generate_line(
    engine: TTSEngine,
    profiles: list[dict[str, Any]],
    line: dict[str, Any],
    progress: dict[str, Any] | None = None,
) -> None:
    """依 script.csv 的一列台詞，使用角色 profile 產生多個 take。"""
    character_id = str(line["character_id"]).strip()
    profile: dict[str, Any] = {}
    try:
        profile = find_profile(profiles, character_id)
    except Exception as error:
        output_path = OUT_DIR / safe_filename_part(character_id)
        print(f"失敗：{line.get('line_id', '')} 找不到 voice profile，已寫入 logs/errors.csv")
        write_error(line, profile, "", output_path, error)
        if progress is not None:
            for take_number in range(1, int(line["take_count"]) + 1):
                report_take_progress(
                    progress,
                    line,
                    build_output_path(line, take_number),
                    error=error,
                )
        return

    for take_number in range(1, int(line["take_count"]) + 1):
        output_path = build_output_path(line, take_number)
        try:
            status = generate_take(engine, line, profile, take_number)
            if progress is not None:
                report_take_progress(progress, line, output_path, status=status)
        except Exception as error:
            print(f"失敗：{line.get('line_id', '')} take{take_number:02d}，已寫入 logs/errors.csv")
            write_error(line, profile, take_number, output_path, error)
            if progress is not None:
                report_take_progress(progress, line, output_path, error=error)


def parse_args() -> argparse.Namespace:
    """解析命令列參數。"""
    parser = argparse.ArgumentParser(description="第二階段：Qwen3-TTS Reference Voice 正式台詞批次生成")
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
    """批次讀取 script.csv 與 voice_profiles.csv，並透過 active 引擎（預設 qwen3_comfy）產生正式台詞。"""
    args = parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    try:
        engine = get_active_engine(args.server)
        engine.ensure_ready("production")
        script = load_script()
        profiles = load_profiles()
        scoped_character_ids = getattr(args, "character_id", [])
        if scoped_character_ids:
            # 專案層只展開成既有技術角色 ID；生成核心仍接收原本的台詞列與 profile。
            selected_characters = set(scoped_character_ids)
            script = [
                line for line in script
                if str(line.get("character_id") or "").strip() in selected_characters
            ]
    except Exception as error:
        print("初始化失敗，已寫入 logs/errors.csv")
        write_error({}, {}, "", "", error)
        return

    progress = {
        "enabled": args.progress_json,
        "index": 0,
        "total": sum(int(line["take_count"]) for line in script),
        "generated": 0,
        "skipped": 0,
        "failed": 0,
    }
    emit_progress(progress["enabled"], "run_start", total=progress["total"])
    # UX3.2：run_start 之後、第一筆結果之前這段沉默期，再細分成「已送出等待 ComfyUI 接手」
    # 與「ComfyUI 已開始執行」兩個相位，讓等待有依據可判斷而非全靠猜測。
    emit_progress(progress["enabled"], "phase", phase="queued")
    register_execution_phase_hook(progress)
    for line in script:
        generate_line(engine, profiles, line, progress)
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
