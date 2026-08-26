"""保存「逐句暫存決定、右上生成一次執行」的待辦佇列狀態。

設計取捨（與 production_batches.py 的關係）：
- 本檔只記「使用者想做什麼」（意圖），不含 reservation、seed 或舊 take snapshot。
  真正的交易狀態仍由 ProductionBatchStore 負責——佇列每取出一筆，才去建立一個
  完整的單句 batch，因此每句仍走原本的 rollback 與安全回收保護，不另闢捷徑。
- 佇列是 pending 意圖的暫存區，可自由增刪；一旦送進 batch 就交棒，狀態改由
  batch 那邊權威決定。
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping


QUEUE_STATE_VERSION = 1

# 佇列項目的合法模式；與 ProductionBatchService 的 append／replace 對應。
QUEUE_MODES = {"append", "replace"}

# 尚未交棒給 batch 的狀態；只有這些可以被使用者自由移除或覆寫。
PENDING_QUEUE_STATES = {"pending"}

# 已結束、可在下一次排程時清掉的狀態。
SETTLED_QUEUE_STATES = {"done", "failed", "cancelled", "skipped"}

_STATE_LOCK = threading.RLock()


class ProductionQueueStateError(RuntimeError):
    """代表佇列 state 損壞、衝突或不允許的狀態轉移。"""


def utc_now() -> str:
    """產生含時區、可排序的 UTC ISO 時間。"""
    return datetime.now(timezone.utc).isoformat()


def new_entry_id() -> str:
    """建立不含路徑字元的唯一佇列項目 identity。"""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"PQ_{stamp}_{uuid.uuid4().hex[:10]}"


class ProductionQueueStore:
    """以原子 JSON 保存待辦佇列；不承擔 batch 交易或 manifest 職責。"""

    def __init__(self, root_dir: Path, *, backup_limit: int = 30) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path = self.root_dir / "data" / "production_queue.json"
        self.backup_dir = self.root_dir / "data" / "backups"
        self.backup_limit = max(1, int(backup_limit))

    @staticmethod
    def _empty() -> dict[str, Any]:
        """建立尚未排入任何待辦的合法初始文件。"""
        return {
            "version": QUEUE_STATE_VERSION,
            "entries": [],
            "run": {
                "active": False,
                "include_backfill": False,
                "backfill_started": False,
                "started_at": "",
                "ended_at": "",
            },
        }

    @staticmethod
    def _validate(payload: Any) -> dict[str, Any]:
        """驗證最低限度 schema，保留向後相容的未知 additive 欄位。"""
        if not isinstance(payload, Mapping):
            raise ProductionQueueStateError("production queue state 必須是 JSON object")
        version = payload.get("version")
        entries = payload.get("entries")
        if version != QUEUE_STATE_VERSION or not isinstance(entries, list):
            raise ProductionQueueStateError("production queue state 版本或 entries 結構無效")
        seen: set[str] = set()
        normalized: list[dict[str, Any]] = []
        for raw in entries:
            if not isinstance(raw, Mapping):
                raise ProductionQueueStateError("production queue entry 必須是 JSON object")
            entry = dict(raw)
            entry_id = str(entry.get("entry_id") or "").strip()
            if not entry_id or Path(entry_id).name != entry_id or entry_id in seen:
                raise ProductionQueueStateError("queue entry_id 缺漏、重複或含路徑字元")
            if str(entry.get("mode") or "") not in QUEUE_MODES:
                raise ProductionQueueStateError("queue entry mode 必須是 append 或 replace")
            seen.add(entry_id)
            normalized.append(entry)
        run = payload.get("run")
        if run is not None and not isinstance(run, Mapping):
            raise ProductionQueueStateError("production queue run 必須是 JSON object")
        merged_run = {**ProductionQueueStore._empty()["run"], **dict(run or {})}
        return {
            **dict(payload),
            "version": QUEUE_STATE_VERSION,
            "entries": normalized,
            "run": merged_run,
        }

    def read(self) -> dict[str, Any]:
        """讀取完整 state；缺檔視為尚未使用待辦佇列。"""
        with _STATE_LOCK:
            if not self.path.is_file():
                return self._empty()
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeError) as error:
                raise ProductionQueueStateError(
                    f"無法讀取 production queue state：{error}"
                ) from error
            return self._validate(payload)

    def _backup(self) -> None:
        """每次改寫前保存一份可追溯備份，並只輪替本 state 的舊備份。"""
        if not self.path.is_file():
            return
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination = self.backup_dir / f"production_queue_{stamp}.json"
        shutil.copy2(self.path, destination)
        backups = sorted(
            self.backup_dir.glob("production_queue_*.json"),
            key=lambda item: item.stat().st_mtime_ns,
            reverse=True,
        )
        for stale in backups[self.backup_limit :]:
            # queue state 備份不是音訊；輪替只處理此固定命名的 JSON。
            stale.unlink()

    def _write(self, payload: Mapping[str, Any]) -> None:
        """備份後以同目錄暫存檔原子替換，避免 WebUI restart 讀到半份 JSON。"""
        normalized = self._validate(payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._backup()
        temporary = self.path.parent / f".{self.path.name}.{uuid.uuid4().hex}.tmp"
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as file:
                json.dump(normalized, file, ensure_ascii=False, indent=2)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                # 暫存 JSON 可直接移除；音訊安全紅線不適用於未發布的 state tmp。
                temporary.unlink()

    def _mutate(self, callback: Callable[[dict[str, Any]], Any]) -> Any:
        """在 process 內鎖住 read-modify-write，並回傳 callback 的隔離結果。"""
        with _STATE_LOCK:
            payload = self.read()
            result = callback(payload)
            self._write(payload)
            return deepcopy(result)

    def stage(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """排入一筆待辦；同一句已有 pending 時直接覆寫，避免累積互相矛盾的意圖。"""
        source = deepcopy(dict(record))
        source.setdefault("entry_id", new_entry_id())
        source.setdefault("created_at", utc_now())
        source["updated_at"] = source["created_at"]
        source.setdefault("status", "pending")
        source.setdefault("batch_id", "")
        source.setdefault("error", "")

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """同一 atomic mutation 內做覆寫，避免併發下同句出現兩筆 pending。"""
            line_id = str(source.get("line_id") or "").strip()
            payload["entries"] = [
                entry
                for entry in payload["entries"]
                if not (
                    str(entry.get("line_id") or "").strip() == line_id
                    and str(entry.get("status") or "") in PENDING_QUEUE_STATES
                )
            ]
            payload["entries"].append(source)
            return source

        return self._mutate(mutate)

    def remove(self, entry_id: str) -> dict[str, Any]:
        """移除一筆尚未執行的待辦；已交棒給 batch 者不得移除。"""
        target = str(entry_id or "").strip()

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """找到後檢查狀態再移除，避免撤掉正在跑的項目。"""
            for index, entry in enumerate(payload["entries"]):
                if str(entry.get("entry_id") or "") != target:
                    continue
                if str(entry.get("status") or "") not in PENDING_QUEUE_STATES:
                    raise ProductionQueueStateError("此待辦已開始執行，無法移除")
                return payload["entries"].pop(index)
            raise ProductionQueueStateError(f"找不到待辦項目：{target}")

        return self._mutate(mutate)

    def clear_pending(self) -> int:
        """清掉所有尚未執行的待辦，回傳清掉的筆數。"""

        def mutate(payload: dict[str, Any]) -> int:
            """只移除 pending，保留已結束項目的可追溯紀錄。"""
            before = len(payload["entries"])
            payload["entries"] = [
                entry
                for entry in payload["entries"]
                if str(entry.get("status") or "") not in PENDING_QUEUE_STATES
            ]
            return before - len(payload["entries"])

        return self._mutate(mutate)

    def clear_settled(self) -> int:
        """清掉已結束的歷史項目，回傳清掉的筆數。"""

        def mutate(payload: dict[str, Any]) -> int:
            """保留 pending 與 running，其餘視為可丟棄的歷史。"""
            before = len(payload["entries"])
            payload["entries"] = [
                entry
                for entry in payload["entries"]
                if str(entry.get("status") or "") not in SETTLED_QUEUE_STATES
            ]
            return before - len(payload["entries"])

        return self._mutate(mutate)

    def mark(self, entry_id: str, status: str, **fields: Any) -> dict[str, Any]:
        """更新單筆待辦狀態與附加欄位（batch_id、error 等）。"""
        target = str(entry_id or "").strip()

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """就地更新並蓋上 updated_at，維持可追溯的狀態轉移。"""
            for entry in payload["entries"]:
                if str(entry.get("entry_id") or "") != target:
                    continue
                entry["status"] = str(status)
                entry["updated_at"] = utc_now()
                for key, value in fields.items():
                    entry[key] = value
                return entry
            raise ProductionQueueStateError(f"找不到待辦項目：{target}")

        return self._mutate(mutate)

    def pending_entries(self) -> list[dict[str, Any]]:
        """依排入順序回傳尚未執行的待辦。"""
        return [
            deepcopy(entry)
            for entry in self.read()["entries"]
            if str(entry.get("status") or "") in PENDING_QUEUE_STATES
        ]

    def running_entry(self) -> dict[str, Any] | None:
        """回傳目前已交棒給 batch 的待辦（單任務下最多一筆）。"""
        for entry in self.read()["entries"]:
            if str(entry.get("status") or "") == "running":
                return deepcopy(entry)
        return None

    def begin_run(self, *, include_backfill: bool) -> dict[str, Any]:
        """標記一輪執行開始；include_backfill 決定跑完待辦後是否接普通補缺。"""

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """記錄本輪意圖，讓排空掛勾在任務結束後知道下一步該做什麼。"""
            payload["run"] = {
                "active": True,
                "include_backfill": bool(include_backfill),
                "backfill_started": False,
                "started_at": utc_now(),
                "ended_at": "",
            }
            return payload["run"]

        return self._mutate(mutate)

    def mark_backfill_started(self) -> dict[str, Any]:
        """標記補缺任務已啟動，避免排空掛勾重複觸發。"""

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """補缺只跑一次，故以旗標而非計數控制。"""
            payload["run"]["backfill_started"] = True
            return payload["run"]

        return self._mutate(mutate)

    def end_run(self) -> dict[str, Any]:
        """標記一輪執行結束；殘留的 running 一併收斂成 failed 以免卡住下一輪。"""

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """收斂中斷狀態，確保下一次按生成不會被幽靈 running 擋住。"""
            for entry in payload["entries"]:
                if str(entry.get("status") or "") == "running":
                    entry["status"] = "failed"
                    entry["error"] = entry.get("error") or "任務結束時待辦仍在執行中"
                    entry["updated_at"] = utc_now()
            payload["run"]["active"] = False
            payload["run"]["ended_at"] = utc_now()
            return payload["run"]

        return self._mutate(mutate)
