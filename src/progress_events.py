"""集中建立生成腳本的逐行 JSON 進度事件。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from comfy_client import set_execution_start_hook


PROGRESS_PREFIX = "@@PROGRESS "
ProgressEmitter = Callable[..., None]


def emit_progress(enabled: bool, event: str, **payload: Any) -> None:
    """旗標開啟時輸出既有格式的單行 JSON 事件。"""
    if not enabled:
        return
    message = {"event": event, **payload}
    print(
        PROGRESS_PREFIX
        + json.dumps(
            message,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )


def register_execution_phase_hook(
    progress: dict[str, Any],
    *,
    emitter: ProgressEmitter = emit_progress,
) -> None:
    """ComfyUI 第一次開始執行時只回報一筆 executing 相位。"""
    state = {"notified": False}

    def on_execution_start(_prompt_id: str) -> None:
        if state["notified"]:
            return
        state["notified"] = True
        emitter(progress["enabled"], "phase", phase="executing")

    set_execution_start_hook(on_execution_start)


def clear_execution_phase_hook() -> None:
    """結束一輪生成後解除共用 ComfyUI execution hook。"""
    set_execution_start_hook(None)


def relative_output_path(path: Path, root_dir: Path) -> str:
    """把事件中的輸出路徑轉成專案相對 POSIX 路徑。"""
    try:
        return path.relative_to(root_dir).as_posix()
    except ValueError:
        return path.as_posix()


def report_item_progress(
    progress: dict[str, Any],
    *,
    character_id: str,
    output_path: str,
    status: str = "",
    error: Exception | None = None,
    emitter: ProgressEmitter = emit_progress,
) -> None:
    """遞增單一項目的 generated／skipped／failed 並發出既有事件。"""
    progress["index"] += 1
    common = {
        "index": progress["index"],
        "total": progress["total"],
        "character_id": character_id,
        "output_path": output_path,
    }
    if error is not None:
        progress["failed"] += 1
        emitter(
            progress["enabled"],
            "item_error",
            **common,
            error=str(error),
        )
        return
    if status == "skipped_exists":
        progress["skipped"] += 1
    else:
        progress["generated"] += 1
    emitter(
        progress["enabled"],
        "item_done",
        **common,
        status=status,
    )
