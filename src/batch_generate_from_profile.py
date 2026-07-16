from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import traceback
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

from app_config import get_app_config
from comfy_client import (
    DEFAULT_SERVER,
    ComfyUIError,
    download_output_file,
    extract_output_files,
    get_input_file_size,
    replace_workflow_fields,
    run_workflow,
    upload_input_file,
)
from pipeline_common import (
    build_production_filename as build_filename,
    build_production_seed as build_take_seed,
    safe_filename_part,
)


# 專案根目錄與第二階段 Reference Voice 正式生成相關路徑。
ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT_CSV = ROOT_DIR / "data" / "script.csv"
VOICE_PROFILES_CSV = ROOT_DIR / "data" / "voice_profiles.csv"
WORKFLOW_JSON = ROOT_DIR / "workflows" / "qwen_tts_reference_voice_api.json"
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


def load_workflow() -> dict[str, Any]:
    """讀取 ComfyUI 匯出的 Reference Voice API workflow JSON。"""
    if not WORKFLOW_JSON.exists():
        raise FileNotFoundError(f"找不到 workflow：{WORKFLOW_JSON}")

    with WORKFLOW_JSON.open("r", encoding="utf-8") as file:
        workflow = json.load(file)

    if not isinstance(workflow, dict):
        raise ValueError(f"workflow 必須是 JSON object：{WORKFLOW_JSON}")
    return workflow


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


def build_ref_input_name(source_path: Path, profile: dict[str, Any]) -> str:
    """組出 reference 在 ComfyUI input 目錄的檔名：{profile_id}_{sha256(路徑)前10碼}{副檔名}。"""
    profile_id = safe_filename_part(str(profile["profile_id"]))
    digest = hashlib.sha256(str(source_path).encode("utf-8")).hexdigest()[:10]
    return f"{profile_id}_{digest}{source_path.suffix.lower() or '.wav'}"


def copy_ref_audio_to_comfy_input(profile: dict[str, Any]) -> str:
    """copy 模式：把 reference wav 複製到本機 ComfyUI input 目錄，回傳 LoadAudio 需要的檔名。"""
    source_path = resolve_ref_audio_path(str(profile["ref_audio_path"]))
    target_name = build_ref_input_name(source_path, profile)
    input_dir = Path(get_app_config().get("comfy.input_dir"))
    target_path = input_dir / target_name

    input_dir.mkdir(parents=True, exist_ok=True)
    if target_path.exists():
        if target_path.stat().st_size != source_path.stat().st_size:
            raise FileExistsError(f"ComfyUI input 已有同名但大小不同的 reference audio：{target_path}")
        return target_name

    shutil.copy2(source_path, target_path)
    return target_name


def upload_ref_audio_via_http(profile: dict[str, Any], server: str) -> str:
    """http 模式：經 ComfyUI 上傳端點把 reference 送進 input 目錄（本機與遠端一體適用）。

    防呆語意與 copy 模式一致：同名同大小→沿用不重傳；同名不同大小→報錯不覆蓋。
    """
    source_path = resolve_ref_audio_path(str(profile["ref_audio_path"]))
    target_name = build_ref_input_name(source_path, profile)
    source_size = source_path.stat().st_size

    existing_size = get_input_file_size(server, target_name)
    if existing_size is not None:
        if existing_size != source_size:
            raise FileExistsError(
                f"ComfyUI input 已有同名但大小不同的 reference audio：{target_name}"
                f"（遠端 {existing_size} bytes，本機 {source_size} bytes）"
            )
        return target_name

    upload_input_file(server, target_name, source_path.read_bytes())
    return target_name


def prepare_ref_audio(profile: dict[str, Any], server: str) -> str:
    """依 comfy.ref_upload_mode 選擇 http（預設，支援遠端）或 copy（本機直塞 input 目錄）。"""
    mode = get_app_config().get("comfy.ref_upload_mode")
    if mode == "http":
        return upload_ref_audio_via_http(profile, server)
    return copy_ref_audio_to_comfy_input(profile)


def build_output_path(line: dict[str, Any], take_number: int) -> Path:
    """建立正式台詞 take 在 out/production 底下的輸出路徑。"""
    character_id = safe_filename_part(line["character_id"])
    return OUT_DIR / character_id / build_filename(line, take_number)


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
    line: dict[str, Any],
    profile: dict[str, Any],
    take_number: int | str,
    output_path: Path | str,
    source_output: str,
    status: str,
) -> None:
    """把正式台詞成功或略過結果寫入 production_manifest.csv。"""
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


def build_reference_inputs(profile: dict[str, Any]) -> dict[str, str]:
    """組出常見 Reference Voice workflow 可能使用的文字欄位名稱。"""
    ref_text = str(profile["ref_text"]).strip()
    language = str(profile["language"]).strip()

    return {
        "ref_text": ref_text,
        "reference_text": ref_text,
        "prompt_text": ref_text,
        "language": language,
        "target_language": language,
    }


def replace_load_audio_filename(workflow: dict[str, Any], audio_filename: str) -> None:
    """只替換 LoadAudio 節點的 audio 檔名，避免破壞 ref_audio 節點連線。"""
    for node in workflow.values():
        if not isinstance(node, dict) or node.get("class_type") != "LoadAudio":
            continue
        inputs = node.get("inputs")
        if isinstance(inputs, dict) and "audio" in inputs:
            inputs["audio"] = audio_filename
            inputs["audioUI"] = ""


def generate_take(
    server: str,
    workflow_template: dict[str, Any],
    line: dict[str, Any],
    profile: dict[str, Any],
    take_number: int,
) -> str:
    """依單句台詞與角色 profile 產生一個正式 take。"""
    output_path = build_output_path(line, take_number)
    if output_path.exists():
        print(f"略過已存在音檔：{output_path}")
        write_manifest(line, profile, take_number, output_path, "", "skipped_exists")
        return "skipped_exists"

    workflow = replace_workflow_fields(
        workflow_template,
        text=str(line["text"]).strip(),
        filename_prefix=output_path.stem,
        extra_inputs={
            **build_reference_inputs(profile),
            "target_text": str(line["text"]).strip(),
            "instruct": str(line.get("emotion", "")).strip(),
            "seed": build_take_seed(line, profile, take_number),
            "max_new_tokens": DEFAULT_MAX_NEW_TOKENS,
        },
    )
    replace_load_audio_filename(workflow, prepare_ref_audio(profile, server))

    prompt_id, history = run_workflow(server, workflow)
    source_output = save_comfy_audio_as_wav(server, extract_output_files(history), output_path)
    print(f"完成正式 take：{output_path}")
    write_manifest(line, profile, take_number, output_path, source_output or prompt_id, "generated_comfy")
    return "generated"


def generate_line(
    server: str,
    workflow_template: dict[str, Any],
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
            status = generate_take(server, workflow_template, line, profile, take_number)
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
    args = parser.parse_args()
    if not args.server:
        # CLI 未指定時走設定層；設定為 auto（批次腳本不做探測）時沿用舊預設 8188。
        configured_server = get_app_config().get("comfy.server")
        args.server = configured_server if configured_server != "auto" else DEFAULT_SERVER
    return args


def main() -> None:
    """批次讀取 script.csv 與 voice_profiles.csv，並透過 ComfyUI 產生正式台詞。"""
    args = parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    try:
        workflow_template = load_workflow()
        script = load_script()
        profiles = load_profiles()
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
    for line in script:
        generate_line(args.server, workflow_template, profiles, line, progress)
    emit_progress(
        progress["enabled"],
        "run_summary",
        generated=progress["generated"],
        skipped=progress["skipped"],
        failed=progress["failed"],
    )


if __name__ == "__main__":
    main()
