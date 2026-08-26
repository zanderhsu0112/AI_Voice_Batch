from __future__ import annotations

import argparse
import csv
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from app_config import get_app_config
from comfy_client import DEFAULT_SERVER
from engines import SynthesizeRequest, TTSEngine, get_active_engine
from generation_runner import (
    create_progress,
    finish_run,
    run_items,
    start_run,
)
from manifest_writer import append_csv_row
from pipeline_common import (
    build_production_filename as build_filename,
    build_production_seed as build_take_seed,
    finalize_engine_wav,
    safe_filename_part,
)
from progress_events import (
    PROGRESS_PREFIX,
    emit_progress as emit_progress_event,
    register_execution_phase_hook as register_phase_hook,
    relative_output_path,
    report_item_progress,
)
from production_batches import ProductionBatchStateError, ProductionBatchStore
from production_takes import ProductionTakeIndex
from speech_budget import resolve_max_duration_seconds, resolve_max_new_tokens
from webui.services.production_replacement import finalize_replacement


# 專案根目錄與第二階段 Reference Voice 正式生成相關路徑。
ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT_CSV = ROOT_DIR / "data" / "script.csv"
VOICE_PROFILES_CSV = ROOT_DIR / "data" / "voice_profiles.csv"
OUT_DIR = ROOT_DIR / "out" / "production"
LOG_DIR = ROOT_DIR / "logs"
MANIFEST_CSV = LOG_DIR / "production_manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"
# 生成參數改由 app_config 提供（v1.2 P1）；ref 上傳模式與 copy 模式的 input 目錄
# 同樣走 app_config（v1.2 P2），於呼叫時讀取。
# v1.5 L2 起這兩個上限預設為 "auto"，實際值在 generate_take() 內依該句台詞逐句推算；
# 填明確數字時 resolve_* 會原樣沿用，行為與 v1.4 完全相同。
MAX_NEW_TOKENS_SETTING = get_app_config().get("generation.max_new_tokens")
MAX_DURATION_SETTING = get_app_config().get("generation.max_duration_stage2")
# auto 模式的時長底線＝v1.4 的固定上限，確保短台詞的雜音偵測嚴格度不變。
AUTO_DURATION_FLOOR_SECONDS = 30.0


def emit_progress(enabled: bool, event: str, **payload: Any) -> None:
    """旗標開啟時輸出一行機器可讀進度，不影響既有人類輸出。"""
    emit_progress_event(enabled, event, **payload)


def register_execution_phase_hook(progress: dict[str, Any]) -> None:
    """UX3.2：ComfyUI 開始執行第一張圖時回報一次相位事件；同一輪只回報一次。"""
    register_phase_hook(progress, emitter=emit_progress)


def progress_output_path(path: Path) -> str:
    """將進度事件的輸出路徑正規化成專案相對 POSIX 路徑。"""
    return relative_output_path(path, ROOT_DIR)


def report_take_progress(
    progress: dict[str, Any],
    line: dict[str, Any],
    output_path: Path,
    *,
    status: str = "",
    error: Exception | None = None,
) -> None:
    """為一個正式 take 遞增 index，並且只輸出一筆完成或失敗事件。"""
    report_item_progress(
        progress,
        character_id=str(line.get("character_id", "")),
        output_path=progress_output_path(output_path),
        status=status,
        error=error,
        emitter=emit_progress,
    )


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
    *,
    seed: int | None = None,
    allow_skip_existing: bool = True,
) -> str:
    """依單句台詞與角色 profile 產生一個正式 take。

    管線層職責：skip-exists、seed 與檔名計算、ref 路徑驗證、時長檢查、manifest；
    引擎負責 ref 上傳、workflow 替換與音訊生成。
    """
    output_path = build_output_path(line, take_number)
    engine_name = getattr(engine, "name", "") or "qwen3_comfy"
    if output_path.exists():
        if not allow_skip_existing:
            raise FileExistsError(f"批次保留路徑已存在，拒絕覆寫：{output_path}")
        print(f"略過已存在音檔：{output_path}")
        write_manifest(line, profile, take_number, output_path, "", "skipped_exists", engine_name)
        return "skipped_exists"

    text = str(line["text"]).strip()
    result = engine.synthesize(
        SynthesizeRequest(
            text=text,
            ref_audio_path=resolve_ref_audio_path(str(profile["ref_audio_path"])),
            ref_text=str(profile["ref_text"]).strip(),
            language=str(profile["language"]).strip(),
            instruct=str(line.get("emotion", "")).strip(),
            seed=seed if seed is not None else build_take_seed(line, profile, take_number),
            max_new_tokens=resolve_max_new_tokens(text, MAX_NEW_TOKENS_SETTING),
            filename_prefix=output_path.stem,
            output_path=output_path,
            profile_id=str(profile["profile_id"]),
        )
    )
    finalize_engine_wav(
        result.temp_wav_path,
        output_path,
        resolve_max_duration_seconds(
            text,
            MAX_DURATION_SETTING,
            minimum_seconds=AUTO_DURATION_FLOOR_SECONDS,
        ),
    )
    print(f"完成正式 take：{output_path}")
    write_manifest(line, profile, take_number, output_path, result.source_output or result.prompt_id, "generated_comfy", engine_name)
    return "generated"


def _matching_batch_inputs(
    batch: dict[str, Any],
    script: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """取得 batch 指定的 line/profile，並拒絕建立 reservation 後發生的輸入漂移。"""
    line_id = str(batch.get("line_id") or "").strip()
    character_id = str(batch.get("character_id") or "").strip()
    line = next(
        (
            row
            for row in script
            if str(row.get("line_id") or "").strip() == line_id
        ),
        None,
    )
    if line is None or str(line.get("character_id") or "").strip() != character_id:
        raise ProductionBatchStateError("batch 指定的台詞已不存在或角色不一致")
    profile = find_profile(profiles, character_id)

    line_snapshot = batch.get("line_snapshot") or {}
    profile_snapshot = batch.get("profile_snapshot") or {}
    for key in ("line_id", "character_id", "text", "emotion", "take_count"):
        if str(line.get(key) or "") != str(line_snapshot.get(key) or ""):
            raise ProductionBatchStateError(f"batch 建立後 script.csv 已變更：{key}")
    for key in (
        "character_id",
        "profile_id",
        "ref_audio_path",
        "ref_text",
        "language",
        "engine",
    ):
        if str(profile.get(key) or "") != str(profile_snapshot.get(key) or ""):
            raise ProductionBatchStateError(f"batch 建立後 voice_profiles.csv 已變更：{key}")
    return line, profile


def generate_interactive_batch(
    engine: TTSEngine,
    batch_store: ProductionBatchStore,
    batch: dict[str, Any],
    script: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    *,
    progress_json: bool,
) -> None:
    """依持久化 reservation 生成單句互動批次；每個結果立即回寫以便 restart recovery。"""
    batch_id = str(batch.get("batch_id") or "").strip()
    if str(batch.get("mode") or "") not in {"append", "replace"}:
        raise ProductionBatchStateError("batch mode 不支援 production generation")
    engine_name = getattr(engine, "name", "") or "qwen3_comfy"
    if str(batch.get("engine") or "") != engine_name:
        raise ProductionBatchStateError(
            f"batch 建立後 active engine 已變更：{batch.get('engine')} → {engine_name}"
        )
    line, profile = _matching_batch_inputs(batch, script, profiles)
    takes = batch.get("takes")
    if not isinstance(takes, list):
        raise ProductionBatchStateError("batch takes 結構無效")
    pending_takes = [item for item in takes if item.get("status") != "success"]
    batch_store.mark_running(batch_id)
    progress = create_progress(progress_json, len(pending_takes))
    start_run(progress, emitter=emit_progress)

    for item in pending_takes:
        take_number = int(item.get("take_number") or 0)
        output_path = build_output_path(line, take_number)
        expected_path = str(item.get("output_path") or "").replace("\\", "/")
        actual_path = output_path.relative_to(ROOT_DIR).as_posix()
        seed = int(item.get("seed"))
        if take_number < 1 or actual_path != expected_path:
            error = ProductionBatchStateError(
                f"batch take reservation 與輸出路徑不一致：take {take_number}"
            )
            write_error(line, profile, take_number, output_path, error)
            batch_store.record_take_failure(batch_id, take_number, str(error))
            report_take_progress(progress, line, output_path, error=error)
            continue
        try:
            status = generate_take(
                engine,
                line,
                profile,
                take_number,
                seed=seed,
                allow_skip_existing=False,
            )
            batch_store.record_take_success(
                batch_id,
                take_number,
                actual_path,
                seed,
            )
            report_take_progress(progress, line, output_path, status=status)
        except Exception as error:
            print(
                f"失敗：{line.get('line_id', '')} take{take_number:02d}，"
                "已寫入 logs/errors.csv"
            )
            write_error(line, profile, take_number, output_path, error)
            batch_store.record_take_failure(batch_id, take_number, str(error))
            report_take_progress(progress, line, output_path, error=error)

    finished = batch_store.finish_generation(batch_id)
    if finished.get("status") == "replacing":
        # 只有 requested_count 全數成功才會到這裡；舊 snapshot 由共用 trash
        # transaction 一次移動，任何失敗都保留 incomplete 狀態。
        finalize_replacement(
            ROOT_DIR,
            batch_id,
            batch_store=batch_store,
        )
    finish_run(progress, emitter=emit_progress)


def generate_line(
    engine: TTSEngine,
    profiles: list[dict[str, Any]],
    line: dict[str, Any],
    progress: dict[str, Any] | None = None,
) -> None:
    """依 active deficit 規劃出的永久編號，為單句補足有效 take。"""
    character_id = str(line["character_id"]).strip()
    raw_take_numbers = line.get("_planned_take_numbers")
    if raw_take_numbers is None:
        # 單元測試或外部直接呼叫時仍走同一 helper；正式 main 會先建立全表索引，
        # 避免每句重掃 production 與歷史帳本。
        inferred_root = OUT_DIR.resolve().parents[1]
        take_numbers = ProductionTakeIndex(inferred_root, [line]).line_plan(
            line
        ).planned_take_numbers
    else:
        take_numbers = tuple(int(number) for number in raw_take_numbers)
    if not take_numbers:
        return

    profile: dict[str, Any] = {}
    try:
        profile = find_profile(profiles, character_id)
    except Exception as error:
        output_path = OUT_DIR / safe_filename_part(character_id)
        print(f"失敗：{line.get('line_id', '')} 找不到 voice profile，已寫入 logs/errors.csv")
        write_error(line, profile, "", output_path, error)
        if progress is not None:
            for take_number in take_numbers:
                report_take_progress(
                    progress,
                    line,
                    build_output_path(line, take_number),
                    error=error,
                )
        return

    for take_number in take_numbers:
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
    parser.add_argument(
        "--batch-id",
        default="",
        help="只執行 WebUI 已持久化的單句 generation batch；普通 CLI 不需指定。",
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
    # 舊測試／內部呼叫可能注入尚無 batch_id 的 Namespace，維持 additive CLI 相容。
    batch_id = str(getattr(args, "batch_id", "") or "").strip()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    try:
        engine = get_active_engine(args.server)
        engine.ensure_ready("production")
        script = load_script()
        profiles = load_profiles()
        if batch_id:
            batch_store = ProductionBatchStore(ROOT_DIR)
            batch = batch_store.get(batch_id)
            generate_interactive_batch(
                engine,
                batch_store,
                batch,
                script,
                profiles,
                progress_json=args.progress_json,
            )
            return
        scoped_character_ids = getattr(args, "character_id", [])
        if scoped_character_ids:
            # 專案層只展開成既有技術角色 ID；生成核心仍接收原本的台詞列與 profile。
            selected_characters = set(scoped_character_ids)
            script = [
                line for line in script
                if str(line.get("character_id") or "").strip() in selected_characters
            ]
        take_index = ProductionTakeIndex(ROOT_DIR, script)
        for line in script:
            line["_planned_take_numbers"] = list(
                take_index.line_plan(line).planned_take_numbers
            )
    except Exception as error:
        print("初始化失敗，已寫入 logs/errors.csv")
        write_error({}, {}, "", "", error)
        if batch_id:
            try:
                ProductionBatchStore(ROOT_DIR).recover_interrupted(
                    batch_id,
                    cancelled=False,
                    error=str(error),
                )
            except ProductionBatchStateError:
                # 原始錯誤已進 errors.csv；state 本身損壞時不可再覆寫更多內容。
                pass
            raise SystemExit(1) from error
        return

    progress = create_progress(
        args.progress_json,
        sum(len(line.get("_planned_take_numbers", ())) for line in script),
    )
    start_run(progress, emitter=emit_progress)
    run_items(
        script,
        lambda line: generate_line(engine, profiles, line, progress),
    )
    finish_run(progress, emitter=emit_progress)


if __name__ == "__main__":
    main()
