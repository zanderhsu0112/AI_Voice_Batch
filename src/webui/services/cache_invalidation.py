"""集中處理角色資料變更後的後端掃描快取失效。"""

from __future__ import annotations

from dataclasses import dataclass

from webui.jobs import JobManager
from webui.scan import AudioScanner


@dataclass(frozen=True)
class CacheInvalidationResult:
    """描述快取失效是否成功，失敗時保留原始例外供既有文案使用。"""

    invalidated: bool
    error: OSError | None = None


def invalidate_character_caches(
    scanner: AudioScanner,
    manager: JobManager,
    *,
    failure_log: str,
) -> CacheInvalidationResult:
    """清除候選、成品與音訊中繼資料共用的掃描快取。

    專案摘要、production plan 與 gallery 都是逐次請求重建，沒有另一份
    後端持久快取；清除掃描器的 hash 狀態即可讓它們讀到最新檔案集合。
    """
    try:
        scanner.invalidate_cache()
    except OSError as error:
        manager.write_webui_error(f"{failure_log}：{error}")
        return CacheInvalidationResult(False, error)
    return CacheInvalidationResult(True)
