"""提供兩階段批次生成共用的逐項執行與 run lifecycle 骨架。"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, TypeVar

from progress_events import (
    ProgressEmitter,
    clear_execution_phase_hook,
    emit_progress,
    register_execution_phase_hook,
)


ItemT = TypeVar("ItemT")


def create_progress(enabled: bool, total: int) -> dict[str, Any]:
    """建立與既有 Web job 協議完全相同的統計容器。"""
    return {
        "enabled": enabled,
        "index": 0,
        "total": total,
        "generated": 0,
        "skipped": 0,
        "failed": 0,
    }


def start_run(
    progress: dict[str, Any],
    *,
    emitter: ProgressEmitter = emit_progress,
) -> None:
    """依既有順序發出 run_start、queued 並註冊 executing hook。"""
    emitter(
        progress["enabled"],
        "run_start",
        total=progress["total"],
    )
    emitter(
        progress["enabled"],
        "phase",
        phase="queued",
    )
    register_execution_phase_hook(progress, emitter=emitter)


def run_items(
    items: Iterable[ItemT],
    handler: Callable[[ItemT], None],
    *,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    """依原順序執行項目；可選取消檢查供長批次安全停止。"""
    for item in items:
        if cancelled is not None and cancelled():
            break
        handler(item)


def finish_run(
    progress: dict[str, Any],
    *,
    emitter: ProgressEmitter = emit_progress,
) -> None:
    """解除 hook 後發出 generated／skipped／failed 最終摘要。"""
    clear_execution_phase_hook()
    emitter(
        progress["enabled"],
        "run_summary",
        generated=progress["generated"],
        skipped=progress["skipped"],
        failed=progress["failed"],
    )
