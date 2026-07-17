from __future__ import annotations

import argparse
import csv
import hashlib
import html
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import uuid
import wave
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from app_config import get_app_config


# 專案根目錄與常用資料夾。
ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
LOG_DIR = ROOT_DIR / "logs"
OUT_DIR = ROOT_DIR / "out"
WORKFLOW_DIR = ROOT_DIR / "workflows"

VOICE_DESIGN_CSV = DATA_DIR / "voice_design.csv"
VOICE_SELECTION_CSV = DATA_DIR / "voice_selection.csv"
VOICE_PROFILES_CSV = DATA_DIR / "voice_profiles.csv"
SCRIPT_CSV = DATA_DIR / "script.csv"
REF_AUDIO_DIR = DATA_DIR / "ref_audio"

VOICE_DESIGN_WORKFLOW = WORKFLOW_DIR / "qwen_tts_voice_design_api.json"
REFERENCE_WORKFLOW = WORKFLOW_DIR / "qwen_tts_reference_voice_api.json"

VOICE_DESIGN_OUT = OUT_DIR / "voice_design_candidates"
PRODUCTION_OUT = OUT_DIR / "production"
CLONE_PREVIEW_OUT = OUT_DIR / "clone_preview"
CLONE_PREVIEW_LOG = CLONE_PREVIEW_OUT / "preview_log.csv"

VOICE_DESIGN_MANIFEST = LOG_DIR / "voice_design_manifest.csv"
PRODUCTION_MANIFEST = LOG_DIR / "production_manifest.csv"
ERRORS_CSV = LOG_DIR / "errors.csv"

# 探測清單與指定 server 改由 app_config 提供（v1.2 P1），預設值與舊常數完全相同。


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    """用 utf-8-sig 讀取 CSV，缺檔時回傳空清單。"""
    if not path.exists():
        return []

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return [{key: value or "" for key, value in row.items()} for row in reader]


def write_csv_rows(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    """用 utf-8-sig 寫入 CSV，供人工用 Excel 開啟時不亂碼。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({fieldname: row.get(fieldname, "") for fieldname in fieldnames})


def csv_fieldnames(path: Path) -> set[str]:
    """讀取 CSV 表頭，用於 preflight 檢查欄位。"""
    if not path.exists():
        return set()

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return set(reader.fieldnames or [])


def request_json(server: str, path: str, timeout: int = 5) -> dict[str, Any]:
    """呼叫 ComfyUI JSON API。"""
    with urlopen(f"http://{server}{path}", timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def active_engine_name() -> str:
    """取得 active 引擎名稱（config/engines.json；缺檔或壞檔時回預設 qwen3_comfy）。"""
    try:
        from engines.registry import load_engines_config

        return str(load_engines_config().get("active_engine", "qwen3_comfy"))
    except Exception:
        return "qwen3_comfy"


def detect_server(preferred_server: str | None = None) -> str:
    """自動偵測可用的 ComfyUI server；優先序：CLI 指定 ＞ 設定的 comfy.server ＞ 探測清單。"""
    config = get_app_config()
    servers = [preferred_server] if preferred_server else []
    configured_server = config.get("comfy.server")
    if configured_server and configured_server != "auto" and configured_server not in servers:
        servers.append(configured_server)
    servers.extend(server for server in config.get("comfy.probe_hosts") if server not in servers)

    for server in servers:
        if not server:
            continue
        try:
            stats = request_json(server, "/system_stats")
        except (OSError, URLError, TimeoutError, json.JSONDecodeError):
            continue

        if "system" in stats:
            return server

    raise RuntimeError("找不到可連線的 ComfyUI，請確認已啟動，或加上 --server 127.0.0.1:8000")


def count_manifest_status(path: Path) -> Counter[str]:
    """統計 manifest 裡各 status 的數量。"""
    return Counter(row.get("status", "") for row in read_csv_rows(path))


def audio_info(path: Path) -> dict[str, Any]:
    """讀取 wav 基本資訊，失敗時回傳錯誤字串。"""
    try:
        with wave.open(str(path), "rb") as wav_file:
            frames = wav_file.getnframes()
            sample_rate = wav_file.getframerate()
            channels = wav_file.getnchannels()
            duration = frames / sample_rate if sample_rate else 0
    except Exception as error:
        return {"error": str(error)}

    return {
        "sample_rate": sample_rate,
        "channels": channels,
        "duration": duration,
        "size": path.stat().st_size,
        "hash": hashlib.sha256(path.read_bytes()).hexdigest()[:12],
    }


def validate_csv_columns(name: str, path: Path, required_columns: set[str]) -> list[str]:
    """檢查 CSV 是否存在且欄位完整。"""
    messages: list[str] = []
    if not path.exists():
        messages.append(f"[缺檔] {name}: {path}")
        return messages

    missing = required_columns - csv_fieldnames(path)
    if missing:
        messages.append(f"[缺欄位] {name}: {', '.join(sorted(missing))}")
    else:
        messages.append(f"[OK] {name}")
    return messages


def check_profiles() -> list[str]:
    """檢查 voice_profiles.csv 的 reference wav 是否存在。"""
    messages: list[str] = []
    for row in read_csv_rows(VOICE_PROFILES_CSV):
        character_id = row.get("character_id", "")
        ref_audio_path = row.get("ref_audio_path", "").strip()
        ref_source = row.get('ref_source', '').strip()
        if not ref_source:
            normalized = ref_audio_path.replace('\\', '/').casefold()
            ref_source = 'upload' if normalized.startswith('data/ref_audio/') else 'candidate'
        source_label = 'upload' if ref_source == 'upload' else 'candidate'
        path = Path(ref_audio_path)
        resolved_path = path if path.is_absolute() else ROOT_DIR / path
        if not ref_audio_path:
            messages.append(f"[缺 ref_audio_path] {character_id}（{source_label}）")
        elif not resolved_path.exists():
            messages.append(
                f"[找不到 {source_label} reference wav] {character_id}: {resolved_path}"
            )
    return messages


def _check_item(status: str, cli_line: str, message: str = "", fix: str = "") -> dict[str, str]:
    """組出健康檢查單項結果；cli_line 是 CLI 逐行輸出用的原文。"""
    return {
        "status": status,
        "cli_line": cli_line,
        "message": message or cli_line,
        "fix": fix,
    }


def collect_ref_upload_items(server: str) -> list[dict[str, str]]:
    """檢查 ref 上傳模式就緒度：http 走一次探測檔 round-trip，copy 檢查 input 目錄可寫。"""
    import comfy_client

    config = get_app_config()
    mode = config.get("comfy.ref_upload_mode")
    items: list[dict[str, str]] = []
    if mode == "http":
        probe_name = "avb_doctor_probe.bin"
        probe_data = b"AVB-doctor-probe"
        try:
            existing_size = comfy_client.get_input_file_size(server, probe_name)
            if existing_size is None:
                comfy_client.upload_input_file(server, probe_name, probe_data)
                verified_size = comfy_client.get_input_file_size(server, probe_name)
                if verified_size != len(probe_data):
                    raise comfy_client.ComfyUIError(
                        f"探測檔上傳後大小不符：預期 {len(probe_data)}，實際 {verified_size}"
                    )
                items.append(_check_item("pass", f"[OK] ref 上傳（http）round-trip 正常（已上傳探測檔 {probe_name}）"))
            elif existing_size == len(probe_data):
                items.append(_check_item("pass", "[OK] ref 上傳（http）就緒（探測檔已存在且大小一致）"))
            else:
                items.append(
                    _check_item(
                        "fail",
                        f"[失敗] input 已有同名探測檔但大小不符：{probe_name}",
                        f"input 已有同名探測檔但大小不符：{probe_name}",
                        "請到 ComfyUI input 目錄移除該探測檔後重新檢查。",
                    )
                )
        except Exception as error:
            items.append(
                _check_item(
                    "fail",
                    f"[失敗] ref 上傳（http）round-trip 失敗：{error}",
                    str(error),
                    "請確認 ComfyUI 版本支援 /upload/image 端點，或改用 copy 模式（comfy.ref_upload_mode）。",
                )
            )
    else:
        input_dir = Path(config.get("comfy.input_dir"))
        if not input_dir.exists():
            items.append(
                _check_item(
                    "fail",
                    f"[失敗] copy 模式的 input 目錄不存在：{input_dir}",
                    f"copy 模式的 input 目錄不存在：{input_dir}",
                    "請確認 ComfyUI 安裝位置並在設定的 comfy.input_dir 填入正確路徑。",
                )
            )
        else:
            probe_path = input_dir / f".avb_doctor_probe_{uuid.uuid4().hex}.tmp"
            try:
                probe_path.write_bytes(b"probe")
                probe_path.unlink()
                items.append(_check_item("pass", f"[OK] ref 上傳（copy）input 目錄可寫：{input_dir}"))
            except OSError as error:
                items.append(
                    _check_item(
                        "fail",
                        f"[失敗] copy 模式的 input 目錄不可寫：{error}",
                        str(error),
                        "請檢查目錄權限，或改用 http 模式（comfy.ref_upload_mode）。",
                    )
                )
    return items


def collect_comfyui_section(preferred_server: str | None) -> dict[str, Any]:
    """蒐集 ComfyUI 連線與 queue 狀態，連線成功時一併檢查 ref 上傳就緒度。"""
    items: list[dict[str, str]] = []
    server = ""
    try:
        server = detect_server(preferred_server)
        queue = request_json(server, "/queue")
        running = len(queue.get("queue_running", []))
        pending = len(queue.get("queue_pending", []))
        items.append(_check_item("pass", f"[OK] server: {server}", f"已連線 ComfyUI：{server}"))
        items.append(
            _check_item(
                "pass",
                f"[OK] queue: running={running} pending={pending}",
                f"佇列狀態：執行中 {running}、等待中 {pending}",
            )
        )
        items.extend(collect_ref_upload_items(server))
    except Exception as error:
        items.append(
            _check_item(
                "fail",
                f"[失敗] {error}",
                str(error),
                "請先啟動 ComfyUI，或在設定與工具指定正確的伺服器位址後重新偵測。",
            )
        )
    return {"id": "comfyui", "title": "ComfyUI", "server": server, "items": items}


def collect_workflows_section() -> dict[str, Any]:
    """蒐集 workflow JSON 檔案存在性。"""
    items: list[dict[str, str]] = []
    for path in (VOICE_DESIGN_WORKFLOW, REFERENCE_WORKFLOW):
        exists = path.exists()
        relative = path.relative_to(ROOT_DIR)
        items.append(
            _check_item(
                "pass" if exists else "fail",
                f"[{'OK' if exists else '缺檔'}] {relative}",
                f"{relative}{'' if exists else '（缺檔）'}",
                "" if exists else "請從 ComfyUI 以 API 格式重新匯出 workflow 並放到 workflows/ 資料夾。",
            )
        )
    return {"id": "workflows", "title": "Workflows", "items": items}


def collect_csv_section() -> dict[str, Any]:
    """蒐集 CSV 欄位完整性與 voice_profiles 的 reference wav 存在性。"""
    items: list[dict[str, str]] = []
    checks = [
        ("voice_design.csv", VOICE_DESIGN_CSV, {"voice_id", "character_id", "voice_design_prompt", "audition_text", "audition_count"}),
        ("voice_profiles.csv", VOICE_PROFILES_CSV, {"character_id", "profile_id", "ref_audio_path", "ref_text", "language"}),
        ("script.csv", SCRIPT_CSV, {"line_id", "character_id", "text", "emotion", "take_count"}),
    ]
    for name, path, columns in checks:
        for message in validate_csv_columns(name, path, columns):
            failed = not message.startswith("[OK]")
            items.append(
                _check_item(
                    "fail" if failed else "pass",
                    message,
                    message,
                    "請檢查 data/ 底下的 CSV 是否存在且表頭欄位完整。" if failed else "",
                )
            )

    for message in check_profiles():
        upload_source = 'upload reference wav' in message
        items.append(
            _check_item(
                "warn",
                message,
                message,
                (
                    "到音色工作區重新上傳參考音檔，或修正 ref_audio_path。"
                    if upload_source
                    else "到「試聽選音」重新選音後套用，或到「角色檔案」修正 ref_audio_path。"
                ),
            )
        )
    return {"id": "csv", "title": "CSV", "items": items}


def collect_outputs_section() -> dict[str, Any]:
    """蒐集輸出 wav 數量與 manifest / errors 統計。"""
    voice_design_count = len(list(VOICE_DESIGN_OUT.rglob("*.wav"))) if VOICE_DESIGN_OUT.exists() else 0
    production_count = len(list(PRODUCTION_OUT.rglob("*.wav"))) if PRODUCTION_OUT.exists() else 0
    clone_preview_count = (
        len(
            [
                path
                for path in CLONE_PREVIEW_OUT.rglob('*.wav')
                if '__comfy_tmp' not in path.name
            ]
        )
        if CLONE_PREVIEW_OUT.exists()
        else 0
    )
    clone_preview_log_count = len(read_csv_rows(CLONE_PREVIEW_LOG))
    voice_manifest = dict(count_manifest_status(VOICE_DESIGN_MANIFEST))
    production_manifest = dict(count_manifest_status(PRODUCTION_MANIFEST))
    error_count = len(read_csv_rows(ERRORS_CSV))

    items = [
        _check_item("pass", f"voice design wav: {voice_design_count}"),
        _check_item("pass", f"production wav: {production_count}"),
        _check_item("pass", f"clone preview wav: {clone_preview_count}"),
        _check_item("pass", f"clone preview log: {clone_preview_log_count}"),
        _check_item("pass", f"voice manifest: {voice_manifest}"),
        _check_item("pass", f"production manifest: {production_manifest}"),
        _check_item("pass", f"errors: {error_count}"),
    ]
    return {
        "id": "outputs",
        "title": "Outputs",
        "items": items,
        "stats": {
            "voice_design_wav": voice_design_count,
            "production_wav": production_count,
            "clone_preview_wav": clone_preview_count,
            "clone_preview_log": clone_preview_log_count,
            "voice_design_manifest": voice_manifest,
            "production_manifest": production_manifest,
            "errors": error_count,
        },
    }


def collect_environment_section() -> dict[str, Any]:
    """蒐集執行環境：Python／conda、必要與選用依賴、config 檔存在性（P4 doctor）。"""
    items: list[dict[str, str]] = []
    items.append(_check_item("pass", f"[OK] Python {sys.version.split()[0]}：{sys.executable}"))

    # v1.3 R5：上傳目錄是克隆入口的必要本機資源；用非音訊 probe 驗證可寫後立即清理。
    if not REF_AUDIO_DIR.exists():
        items.append(
            _check_item(
                'fail',
                f'[缺目錄] 參考音檔上傳目錄不存在：{REF_AUDIO_DIR}',
                fix='請建立 data/ref_audio/，並確認目前使用者可寫入。',
            )
        )
    elif not REF_AUDIO_DIR.is_dir():
        items.append(
            _check_item(
                'fail',
                f'[失敗] 參考音檔上傳路徑不是資料夾：{REF_AUDIO_DIR}',
                fix='請移開同名檔案並建立 data/ref_audio/ 資料夾。',
            )
        )
    else:
        probe_path = REF_AUDIO_DIR / f'.avb_write_probe_{uuid.uuid4().hex}.tmp'
        try:
            probe_path.write_bytes(b'probe')
            probe_path.unlink()
            items.append(_check_item('pass', f'[OK] 參考音檔上傳目錄可寫：{REF_AUDIO_DIR}'))
        except OSError as error:
            items.append(
                _check_item(
                    'fail',
                    f'[失敗] 參考音檔上傳目錄不可寫：{error}',
                    fix='請檢查 data/ref_audio/ 的檔案系統權限。',
                )
            )

    # ffmpeg 只擴充 mp3/m4a；缺少時是明確降級，不阻斷 wav/flac/ogg 主流程。
    ffmpeg_path = shutil.which('ffmpeg')
    if ffmpeg_path:
        items.append(_check_item('pass', f'[OK] ffmpeg：{ffmpeg_path}（可上傳 mp3／m4a）'))
    else:
        items.append(
            _check_item(
                'warn',
                '[未偵測] ffmpeg（mp3／m4a 上傳停用；wav／flac／ogg 仍可用）',
                fix='需要 mp3／m4a 時請安裝 ffmpeg 並加入 PATH。',
            )
        )

    conda_env = os.environ.get("CONDA_DEFAULT_ENV", "")
    if conda_env:
        items.append(_check_item("pass", f"[OK] conda 環境：{conda_env}"))
    else:
        items.append(
            _check_item(
                "warn",
                "[未偵測] 未在 conda 環境內執行",
                "未在 conda 環境內執行",
                "建議依 SETUP.md 建立並啟用 qwen3-tts 環境後再執行。",
            )
        )

    # 必要依賴：缺少即無法跑 webui 或兩階段管線。
    required_packages = {
        "fastapi": "Web 控制台",
        "uvicorn": "Web 控制台",
        "soundfile": "兩階段音訊轉檔",
        "websocket": "ComfyUI WebSocket（websocket-client）",
    }
    for module_name, purpose in required_packages.items():
        if importlib.util.find_spec(module_name) is not None:
            items.append(_check_item("pass", f"[OK] 依賴 {module_name}（{purpose}）"))
        else:
            items.append(
                _check_item(
                    "fail",
                    f"[缺依賴] {module_name}（{purpose}）",
                    f"缺少依賴 {module_name}（{purpose}）",
                    "請在 qwen3-tts 環境執行 pip install -r requirements.txt。",
                )
            )

    # 選用依賴：只影響單句冒煙測試（本機直跑 Qwen3-TTS）。
    for module_name in ("torch", "qwen_tts"):
        if importlib.util.find_spec(module_name) is not None:
            items.append(_check_item("pass", f"[OK] 依賴 {module_name}（單句冒煙測試）"))
        else:
            items.append(
                _check_item(
                    "warn",
                    f"[缺依賴] {module_name}（僅影響單句冒煙測試）",
                    f"缺少依賴 {module_name}（僅影響單句冒煙測試，兩階段管線不受影響）",
                    "需要冒煙測試時再安裝：pip install -r requirements.txt。",
                )
            )

    config_path = get_app_config().config_path
    if config_path.exists():
        items.append(_check_item("pass", f"[OK] 機器設定檔：{config_path.relative_to(ROOT_DIR) if config_path.is_relative_to(ROOT_DIR) else config_path}"))
    else:
        items.append(
            _check_item(
                "pass",
                "[未建立] config/app_config.json（使用內建預設）",
                "尚未建立機器設定檔，目前全部使用內建預設",
                "如需指定 ComfyUI 位址或路徑，可複製 config/app_config.example.json 或在工具抽屜「連線與路徑」設定。",
            )
        )
    return {"id": "environment", "title": "環境與依賴", "items": items}


def collect_settings_section() -> dict[str, Any]:
    """蒐集每一項機器層設定的生效值與來源層（讓「為什麼連到這台」一眼可查）。"""
    source_labels = {"cli": "CLI 參數", "env": "環境變數", "config": "config/app_config.json", "default": "內建預設"}
    items: list[dict[str, str]] = []
    for entry in get_app_config().report():
        value = entry["value"]
        rendered = ", ".join(value) if isinstance(value, list) else str(value)
        source = source_labels.get(entry["source"], entry["source"])
        items.append(
            _check_item(
                "pass",
                f"{entry['key']} = {rendered}（來源：{source}）",
                f"{entry['key']} = {rendered}（來源：{source}）",
            )
        )
    return {"id": "settings", "title": "設定", "items": items}


def collect_check_report(preferred_server: str | None = None) -> dict[str, Any]:
    """蒐集整體流程健康檢查，回傳結構化報告供 CLI 列印與 Web API 使用。"""
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "sections": [
            collect_comfyui_section(preferred_server),
            collect_workflows_section(),
            collect_csv_section(),
            collect_outputs_section(),
            collect_environment_section(),
            collect_settings_section(),
        ],
    }


def print_check(args: argparse.Namespace) -> None:
    """輸出整體流程健康檢查。"""
    report = collect_check_report(args.server)
    for index, section in enumerate(report["sections"]):
        prefix = "" if index == 0 else "\n"
        print(f"{prefix}== {section['title']} ==")
        for item in section["items"]:
            print(item["cli_line"])


def run_subprocess(script_name: str, server: str) -> None:
    """呼叫既有批次腳本，避免重複維護生成邏輯。"""
    command = [sys.executable, str(ROOT_DIR / "src" / script_name), "--server", server]
    subprocess.run(command, cwd=ROOT_DIR, check=True)


def ensure_voice_selection(
    design_csv: Path | None = None,
    selection_csv: Path | None = None,
    *,
    write: bool = True,
    announce: bool = True,
) -> dict[str, Any]:
    """合併選音表並回傳結構化結果；既有人工欄位一律保留。"""
    design_path = design_csv or VOICE_DESIGN_CSV
    selection_path = selection_csv or VOICE_SELECTION_CSV
    design_rows = read_csv_rows(design_path)
    original_rows = read_csv_rows(selection_path)
    existing_rows = {row.get("character_id", ""): row for row in original_rows}
    rows: list[dict[str, Any]] = []
    seen_characters: set[str] = set()
    inherited_character = ""
    preserved = 0

    for design in design_rows:
        explicit_character = design.get("character_id", "").strip()
        if explicit_character:
            inherited_character = explicit_character
        character_id = inherited_character
        if not character_id or character_id in seen_characters:
            continue
        seen_characters.add(character_id)

        existing = existing_rows.get(character_id, {})
        if existing:
            preserved += 1
        rows.append(
            {
                "character_id": character_id,
                "selected_candidate_path": existing.get("selected_candidate_path", ""),
                "ref_text": existing.get("ref_text", design.get("audition_text", "")),
                "language": existing.get("language", "Chinese"),
                "profile_id": existing.get("profile_id", f"{character_id}_PROFILE_001"),
            }
        )

    changed = rows != original_rows
    if write:
        write_csv_rows(
            selection_path,
            ["character_id", "selected_candidate_path", "ref_text", "language", "profile_id"],
            rows,
        )
    if announce:
        try:
            shown_path = selection_path.relative_to(ROOT_DIR)
        except ValueError:
            shown_path = selection_path
        print(f"已更新 {shown_path}")
    return {
        "rows": rows,
        "count": len(rows),
        "preserved": preserved,
        "created": len(rows) - preserved,
        "changed": changed,
        "written": write,
    }


def apply_selection(
    design_csv: Path | None = None,
    selection_csv: Path | None = None,
    profiles_csv: Path | None = None,
    root_dir: Path | None = None,
    *,
    write: bool = True,
    ensure: bool = True,
    announce: bool = False,
    character_ids: set[str] | None = None,
) -> dict[str, Any]:
    """驗證全部選檔後原子式套用；任一缺檔時不寫入 profile。

    character_ids 提供時只套用指定角色（子集），其他角色的選音狀態完全不受影響；
    留空（None）時維持既有全表行為，CLI 入口不受影響。
    """
    design_path = design_csv or VOICE_DESIGN_CSV
    selection_path = selection_csv or VOICE_SELECTION_CSV
    profiles_path = profiles_csv or VOICE_PROFILES_CSV
    project_root = (root_dir or ROOT_DIR).resolve()
    ensured_rows: list[dict[str, str]] | None = None
    if ensure:
        ensure_result = ensure_voice_selection(
            design_path,
            selection_path,
            write=write,
            announce=announce,
        )
        ensured_rows = ensure_result["rows"]
    selection_rows = ensured_rows if ensured_rows is not None else read_csv_rows(selection_path)
    profile_rows = read_csv_rows(profiles_path)
    profiles_by_character = {row.get("character_id", ""): row for row in profile_rows}
    pending_profiles: dict[str, dict[str, str]] = {}
    results: list[dict[str, str]] = []

    for row in selection_rows:
        character_id = row.get("character_id", "").strip()
        selected_candidate_path = row.get("selected_candidate_path", "").strip()
        if not character_id:
            continue
        if character_ids is not None and character_id not in character_ids:
            continue
        if not selected_candidate_path:
            results.append(
                {"character_id": character_id, "status": "skipped", "message": "尚未選擇候選音檔"}
            )
            continue

        candidate_path = Path(selected_candidate_path)
        resolved_path = candidate_path if candidate_path.is_absolute() else project_root / candidate_path
        if not resolved_path.is_file():
            results.append(
                {
                    "character_id": character_id,
                    "status": "failed",
                    "message": f"找不到選中的候選音檔：{resolved_path}",
                }
            )
            continue

        profile = {
            "character_id": character_id,
            "profile_id": row.get("profile_id", "").strip() or f"{character_id}_PROFILE_001",
            "ref_audio_path": selected_candidate_path,
            "ref_text": row.get("ref_text", ""),
            "language": row.get("language", "Chinese"),
            # E4：定音當下以 active 引擎戳記（候選就是它生成的）；舊列缺欄視為預設 qwen3_comfy。
            "engine": active_engine_name(),
            # R2：階段①候選套用一律是 candidate；上傳建立的 upload 列由 API 保留。
            "ref_source": "candidate",
        }
        pending_profiles[character_id] = profile
        results.append(
            {
                "character_id": character_id,
                "status": "applied",
                "message": f"將套用 {profile['profile_id']}",
            }
        )

    failed = [item for item in results if item["status"] == "failed"]
    if failed:
        for item in results:
            if item["status"] == "applied":
                item["status"] = "blocked"
                item["message"] = "因其他角色驗證失敗，本次未寫入"
    applied_count = sum(item["status"] == "applied" for item in results)
    written = bool(write and applied_count and not failed)
    if not failed:
        profiles_by_character.update(pending_profiles)
    final_rows = list(profiles_by_character.values())
    if written:
        write_csv_rows(
            profiles_path,
            [
                "character_id",
                "profile_id",
                "ref_audio_path",
                "ref_text",
                "language",
                "engine",
                "ref_source",
            ],
            final_rows,
        )
    if announce and not failed:
        try:
            shown_path = profiles_path.relative_to(ROOT_DIR)
        except ValueError:
            shown_path = profiles_path
        print(f"已套用 {applied_count} 個角色到 {shown_path}")
    return {
        "ok": not failed,
        "written": written,
        "applied": applied_count,
        "blocked": sum(item["status"] == "blocked" for item in results),
        "skipped": sum(item["status"] == "skipped" for item in results),
        "failed": len(failed),
        "results": results,
        "profile_rows": final_rows,
    }


def apply_voice_selection(_: argparse.Namespace) -> None:
    """保留既有 CLI 入口，缺檔時仍以 FileNotFoundError 結束。"""
    result = apply_selection(announce=True)
    failed = [item for item in result["results"] if item["status"] == "failed"]
    if failed:
        raise FileNotFoundError(failed[0]["message"])


def relative_audio_src(index_path: Path, audio_path: Path) -> str:
    """產生 HTML audio src 使用的相對路徑。"""
    return html.escape(audio_path.relative_to(index_path.parent).as_posix())


def render_audio_table(title: str, index_path: Path, files: list[Path]) -> str:
    """把 wav 清單轉成可試聽的 HTML 表格。"""
    rows = []
    hash_counter = Counter()
    info_by_file: dict[Path, dict[str, Any]] = {}

    for wav_path in files:
        info = audio_info(wav_path)
        info_by_file[wav_path] = info
        if "hash" in info:
            hash_counter[info["hash"]] += 1

    for wav_path in files:
        info = info_by_file[wav_path]
        duplicate = "是" if info.get("hash") and hash_counter[info["hash"]] > 1 else ""
        duration = f"{info.get('duration', 0):.2f}s" if "duration" in info else html.escape(info.get("error", "讀取失敗"))
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(wav_path.relative_to(ROOT_DIR)))}</td>"
            f"<td><audio controls src=\"{relative_audio_src(index_path, wav_path)}\"></audio></td>"
            f"<td>{duration}</td>"
            f"<td>{html.escape(str(info.get('sample_rate', '')))}</td>"
            f"<td>{html.escape(str(info.get('channels', '')))}</td>"
            f"<td>{html.escape(str(info.get('hash', '')))}</td>"
            f"<td>{duplicate}</td>"
            "</tr>"
        )

    return f"""
<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 24px; line-height: 1.5; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #ddd; padding: 8px; vertical-align: middle; }}
    th {{ background: #f4f4f4; text-align: left; }}
    audio {{ width: 260px; }}
    code {{ background: #f4f4f4; padding: 2px 4px; }}
  </style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  <p>產生時間：{html.escape(datetime.now().isoformat(timespec="seconds"))}</p>
  <table>
    <thead>
      <tr><th>檔案</th><th>試聽</th><th>長度</th><th>取樣率</th><th>聲道</th><th>Hash</th><th>重複</th></tr>
    </thead>
    <tbody>
      {''.join(rows)}
    </tbody>
  </table>
</body>
</html>
"""


def generate_voice_design_review() -> None:
    """產生候選音色 HTML 試聽頁。"""
    files = sorted(VOICE_DESIGN_OUT.rglob("*.wav")) if VOICE_DESIGN_OUT.exists() else []
    index_path = VOICE_DESIGN_OUT / "index.html"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(render_audio_table("Voice Design Candidates", index_path, files), encoding="utf-8")
    print(f"已產生 {index_path}")


def generate_production_review() -> None:
    """產生正式台詞 HTML 試聽頁。"""
    files = sorted(PRODUCTION_OUT.rglob("*.wav")) if PRODUCTION_OUT.exists() else []
    index_path = PRODUCTION_OUT / "index.html"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(render_audio_table("Production Takes", index_path, files), encoding="utf-8")
    print(f"已產生 {index_path}")


def run_voice_design(args: argparse.Namespace) -> None:
    """執行第一階段並產生選音輔助檔。"""
    server = detect_server(args.server)
    run_subprocess("batch_voice_design.py", server)
    ensure_voice_selection()
    generate_voice_design_review()


def run_production(args: argparse.Namespace) -> None:
    """執行第二階段並產生正式台詞試聽頁。"""
    server = detect_server(args.server)
    run_subprocess("batch_generate_from_profile.py", server)
    generate_production_review()


def run_review(_: argparse.Namespace) -> None:
    """重新產生所有 HTML 試聽頁。"""
    generate_voice_design_review()
    generate_production_review()


def parse_args() -> argparse.Namespace:
    """解析總控命令列參數。"""
    parser = argparse.ArgumentParser(description="Qwen3-TTS 兩階段角色聲音流程總控")
    parser.add_argument(
        "command",
        choices=["check", "status", "voice-design", "apply-selection", "production", "review"],
        help="要執行的流程步驟",
    )
    parser.add_argument("--server", default="", help="ComfyUI server；留空時自動偵測")
    return parser.parse_args()


def main() -> None:
    """依命令執行對應流程。"""
    args = parse_args()
    args.server = args.server or None

    if args.command in {"check", "status"}:
        print_check(args)
    elif args.command == "voice-design":
        run_voice_design(args)
    elif args.command == "apply-selection":
        apply_voice_selection(args)
    elif args.command == "production":
        run_production(args)
    elif args.command == "review":
        run_review(args)


if __name__ == "__main__":
    main()
