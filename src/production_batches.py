"""保存互動式 Production generation batch 的可恢復交易狀態與 seed trace。"""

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


BATCH_STATE_VERSION = 1
OPEN_BATCH_STATES = {
    "queued",
    "running",
    "replacing",
    "replacement_incomplete",
}
_STATE_LOCK = threading.RLock()


class ProductionBatchStateError(RuntimeError):
    """代表 batch state 損壞、衝突或不允許的狀態轉移。"""


def utc_now() -> str:
    """產生含時區、可排序的 UTC ISO 時間。"""
    return datetime.now(timezone.utc).isoformat()


def new_batch_id() -> str:
    """建立不含路徑字元的唯一 batch identity。"""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"PB_{stamp}_{uuid.uuid4().hex[:10]}"


class ProductionBatchStore:
    """以原子 JSON 保存互動批次；不承擔 active production manifest 職責。"""

    def __init__(self, root_dir: Path, *, backup_limit: int = 30) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path = self.root_dir / "data" / "production_batches.json"
        self.backup_dir = self.root_dir / "data" / "backups"
        self.backup_limit = max(1, int(backup_limit))

    @staticmethod
    def _empty() -> dict[str, Any]:
        """建立尚未有互動批次的合法初始文件。"""
        return {"version": BATCH_STATE_VERSION, "batches": []}

    @staticmethod
    def _validate(payload: Any) -> dict[str, Any]:
        """驗證最低限度 schema，保留向後相容的未知 additive 欄位。"""
        if not isinstance(payload, Mapping):
            raise ProductionBatchStateError("production batch state 必須是 JSON object")
        version = payload.get("version")
        batches = payload.get("batches")
        if version != BATCH_STATE_VERSION or not isinstance(batches, list):
            raise ProductionBatchStateError("production batch state 版本或 batches 結構無效")
        seen: set[str] = set()
        normalized: list[dict[str, Any]] = []
        for raw in batches:
            if not isinstance(raw, Mapping):
                raise ProductionBatchStateError("production batch record 必須是 JSON object")
            batch = dict(raw)
            batch_id = str(batch.get("batch_id") or "").strip()
            if not batch_id or Path(batch_id).name != batch_id or batch_id in seen:
                raise ProductionBatchStateError("production batch_id 缺漏、重複或含路徑字元")
            seen.add(batch_id)
            normalized.append(batch)
        return {**dict(payload), "version": BATCH_STATE_VERSION, "batches": normalized}

    def read(self) -> dict[str, Any]:
        """讀取完整 state；缺檔視為尚未使用互動批次。"""
        with _STATE_LOCK:
            if not self.path.is_file():
                return self._empty()
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeError) as error:
                raise ProductionBatchStateError(
                    f"無法讀取 production batch state：{error}"
                ) from error
            return self._validate(payload)

    def replace_document(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """供角色生命週期交易替換完整文件；同樣走備份、驗證與原子寫入。"""
        with _STATE_LOCK:
            normalized = self._validate(payload)
            self._write(normalized)
            return deepcopy(normalized)

    def _backup(self) -> None:
        """每次改寫前保存一份可追溯備份，並只輪替本 state 的舊備份。"""
        if not self.path.is_file():
            return
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination = self.backup_dir / f"production_batches_{stamp}.json"
        shutil.copy2(self.path, destination)
        backups = sorted(
            self.backup_dir.glob("production_batches_*.json"),
            key=lambda item: item.stat().st_mtime_ns,
            reverse=True,
        )
        for stale in backups[self.backup_limit :]:
            # batch state 備份不是音訊；輪替只處理此固定命名的 JSON。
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

    def _mutate(
        self,
        callback: Callable[[dict[str, Any]], Any],
    ) -> Any:
        """在 process 內鎖住 read-modify-write，並回傳 callback 的隔離結果。"""
        with _STATE_LOCK:
            payload = self.read()
            result = callback(payload)
            self._write(payload)
            return deepcopy(result)

    @staticmethod
    def _find(payload: Mapping[str, Any], batch_id: str) -> dict[str, Any]:
        """從已驗證文件找出指定 batch；不存在時明確失敗。"""
        target = str(batch_id or "").strip()
        for batch in payload.get("batches", []):
            if batch.get("batch_id") == target:
                return batch
        raise ProductionBatchStateError(f"找不到 production batch：{target}")

    def create(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """建立新批次，拒絕同 line 尚有開放交易或 batch_id 重複。"""
        source = deepcopy(dict(record))
        source.setdefault("batch_id", new_batch_id())
        source.setdefault("created_at", utc_now())
        source["updated_at"] = source["created_at"]
        source.setdefault("status", "queued")

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """在同一 atomic mutation 內檢查 identity 與 line-level 衝突。"""
            batch_id = str(source.get("batch_id") or "")
            line_id = str(source.get("line_id") or "")
            for existing in payload["batches"]:
                if existing.get("batch_id") == batch_id:
                    raise ProductionBatchStateError(f"production batch_id 已存在：{batch_id}")
                if (
                    line_id
                    and existing.get("line_id") == line_id
                    and str(existing.get("status") or "") in OPEN_BATCH_STATES
                ):
                    raise ProductionBatchStateError("同一句已有進行中或待處理的 generation batch")
            payload["batches"].append(source)
            return source

        return self._mutate(mutate)

    def get(self, batch_id: str) -> dict[str, Any]:
        """讀取單一 batch 的隔離副本。"""
        with _STATE_LOCK:
            return deepcopy(self._find(self.read(), batch_id))

    def list(
        self,
        *,
        line_id: str = "",
        character_id: str = "",
        statuses: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """依 line／角色／status 篩選，最新建立者排在前面。"""
        target_line = str(line_id or "").strip()
        target_character = str(character_id or "").strip().casefold()
        records = [
            deepcopy(batch)
            for batch in self.read()["batches"]
            if (not target_line or batch.get("line_id") == target_line)
            and (
                not target_character
                or str(batch.get("character_id") or "").strip().casefold()
                == target_character
            )
            and (statuses is None or str(batch.get("status") or "") in statuses)
        ]
        return sorted(records, key=lambda item: str(item.get("created_at") or ""), reverse=True)

    def detach_character(self, character_id: str) -> list[dict[str, Any]]:
        """完整角色刪除時抽離已關閉批次；開放交易一律拒絕。"""
        target = str(character_id or "").strip().casefold()
        if not target:
            raise ProductionBatchStateError("角色 ID 不可為空")

        def mutate(payload: dict[str, Any]) -> list[dict[str, Any]]:
            """在同一次原子改寫內重新確認狀態並抽離紀錄。"""
            matched = [
                batch
                for batch in payload["batches"]
                if str(batch.get("character_id") or "").strip().casefold() == target
            ]
            open_batches = [
                batch
                for batch in matched
                if str(batch.get("status") or "") in OPEN_BATCH_STATES
            ]
            if open_batches:
                raise ProductionBatchStateError(
                    "角色仍有未關閉的 production batch，不可刪除"
                )
            payload["batches"] = [
                batch for batch in payload["batches"] if batch not in matched
            ]
            return matched

        return self._mutate(mutate)

    def restore_records(
        self,
        records: list[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """從角色回收站快照接回批次；同 ID 異內容永不覆寫。"""
        if not records:
            return {"restored": [], "already_present": [], "conflicts": []}
        normalized = self._validate(
            {"version": BATCH_STATE_VERSION, "batches": records}
        )["batches"]

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """只插入不存在的 ID，對完全相同紀錄做幂等處理。"""
            existing = {
                str(batch.get("batch_id") or ""): batch
                for batch in payload["batches"]
            }
            report: dict[str, list[str]] = {
                "restored": [],
                "already_present": [],
                "conflicts": [],
            }
            for record in normalized:
                batch_id = str(record.get("batch_id") or "")
                current = existing.get(batch_id)
                if current is None:
                    restored = deepcopy(record)
                    payload["batches"].append(restored)
                    existing[batch_id] = restored
                    report["restored"].append(batch_id)
                elif current == record:
                    report["already_present"].append(batch_id)
                else:
                    report["conflicts"].append(batch_id)
            return report

        return self._mutate(mutate)

    def doctor(
        self,
        valid_character_ids: list[str] | tuple[str, ...] | set[str] | None = None,
    ) -> dict[str, Any]:
        """檢查持久化批次可讀性與角色引用，不自動修改正式狀態。"""
        try:
            batches = self.read()["batches"]
        except (ProductionBatchStateError, OSError, UnicodeError) as error:
            return {
                "status": "fail",
                "batch_count": 0,
                "open_count": 0,
                "issues": [
                    {
                        "severity": "fail",
                        "code": "production_batches_invalid",
                        "message": str(error),
                    }
                ],
            }

        valid = (
            {
                str(character_id or "").strip().casefold()
                for character_id in valid_character_ids
                if str(character_id or "").strip()
            }
            if valid_character_ids is not None
            else None
        )
        issues: list[dict[str, str]] = []
        open_count = 0
        for batch in batches:
            batch_id = str(batch.get("batch_id") or "")
            character_id = str(batch.get("character_id") or "").strip()
            status = str(batch.get("status") or "")
            if status in OPEN_BATCH_STATES:
                open_count += 1
            if not character_id:
                issues.append(
                    {
                        "severity": "fail",
                        "code": "batch_character_missing",
                        "batch_id": batch_id,
                        "message": f"production batch {batch_id} 缺少 character_id",
                    }
                )
                continue
            if valid is not None and character_id.casefold() not in valid:
                severity = "fail" if status in OPEN_BATCH_STATES else "warn"
                issues.append(
                    {
                        "severity": severity,
                        "code": "batch_character_orphan",
                        "batch_id": batch_id,
                        "message": (
                            f"production batch {batch_id} 指向不存在的角色"
                            f"：{character_id}"
                        ),
                    }
                )
        status = (
            "fail"
            if any(issue["severity"] == "fail" for issue in issues)
            else "warn" if issues else "pass"
        )
        return {
            "status": status,
            "batch_count": len(batches),
            "open_count": open_count,
            "issues": issues,
        }

    def update(
        self,
        batch_id: str,
        changes: Mapping[str, Any],
        *,
        allowed_statuses: set[str] | None = None,
    ) -> dict[str, Any]:
        """以 additive patch 更新 batch，並可限制原狀態避免 stale request。"""
        patch = deepcopy(dict(changes))

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """套用狀態檢查與更新時間。"""
            batch = self._find(payload, batch_id)
            current = str(batch.get("status") or "")
            if allowed_statuses is not None and current not in allowed_statuses:
                raise ProductionBatchStateError(
                    f"batch 狀態 {current or 'unknown'} 不允許此操作"
                )
            batch.update(patch)
            batch["updated_at"] = utc_now()
            return batch

        return self._mutate(mutate)

    def mark_running(self, batch_id: str) -> dict[str, Any]:
        """子行程開始執行前把 queued／incomplete 批次標為 running。"""
        return self.update(
            batch_id,
            {"status": "running", "last_error": ""},
            allowed_statuses={"queued", "replacement_incomplete"},
        )

    def record_take_success(
        self,
        batch_id: str,
        take_number: int,
        output_path: str,
        seed: int,
    ) -> dict[str, Any]:
        """記錄成功落地 take；同號不同路徑視為交易衝突。"""
        number = int(take_number)

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """更新 reservation item 與去重後的成功路徑。"""
            batch = self._find(payload, batch_id)
            if str(batch.get("status") or "") != "running":
                raise ProductionBatchStateError("只有 running batch 可記錄成功 take")
            takes = batch.get("takes")
            if not isinstance(takes, list):
                raise ProductionBatchStateError("batch takes 結構無效")
            item = next(
                (entry for entry in takes if int(entry.get("take_number") or 0) == number),
                None,
            )
            if item is None:
                raise ProductionBatchStateError(f"take {number} 不在此 batch reservation")
            previous_path = str(item.get("output_path") or "")
            if item.get("status") == "success" and previous_path != output_path:
                raise ProductionBatchStateError(f"take {number} 已由另一個成功 WAV 使用")
            item.update(
                {
                    "status": "success",
                    "output_path": str(output_path),
                    "seed": int(seed),
                    "error": "",
                    "completed_at": utc_now(),
                }
            )
            successful = [
                str(entry.get("output_path") or "")
                for entry in takes
                if entry.get("status") == "success" and str(entry.get("output_path") or "")
            ]
            batch["successful_new_paths"] = list(dict.fromkeys(successful))
            batch["updated_at"] = utc_now()
            return batch

        return self._mutate(mutate)

    def record_take_failure(
        self,
        batch_id: str,
        take_number: int,
        error: str,
    ) -> dict[str, Any]:
        """保留未成功 reservation 與錯誤，供 replacement 補完重試。"""
        number = int(take_number)

        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """只更新指定 reservation，不碰其他已成功 take。"""
            batch = self._find(payload, batch_id)
            takes = batch.get("takes")
            if not isinstance(takes, list):
                raise ProductionBatchStateError("batch takes 結構無效")
            item = next(
                (entry for entry in takes if int(entry.get("take_number") or 0) == number),
                None,
            )
            if item is None:
                raise ProductionBatchStateError(f"take {number} 不在此 batch reservation")
            if item.get("status") != "success":
                item.update({"status": "failed", "error": str(error), "failed_at": utc_now()})
            batch["last_error"] = str(error)
            batch["updated_at"] = utc_now()
            return batch

        return self._mutate(mutate)

    def finish_generation(self, batch_id: str) -> dict[str, Any]:
        """依 mode 與成功數收斂生成階段；replace 完成後仍待 trash transaction。"""
        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """計算成功／失敗數並選擇可恢復狀態。"""
            batch = self._find(payload, batch_id)
            takes = batch.get("takes") if isinstance(batch.get("takes"), list) else []
            success_count = sum(entry.get("status") == "success" for entry in takes)
            requested = int(batch.get("requested_count") or 0)
            batch["successful_new_count"] = success_count
            batch["failed_take_numbers"] = [
                int(entry.get("take_number") or 0)
                for entry in takes
                if entry.get("status") != "success"
            ]
            mode = str(batch.get("mode") or "")
            if mode == "append":
                batch["status"] = "append_completed" if success_count == requested else "append_partial"
            elif mode == "replace":
                batch["status"] = "replacing" if success_count == requested else "replacement_incomplete"
            else:
                raise ProductionBatchStateError(f"未知 generation mode：{mode}")
            batch["updated_at"] = utc_now()
            return batch

        return self._mutate(mutate)

    def mark_replacement_incomplete(
        self,
        batch_id: str,
        error: str,
        *,
        recovery_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        """在生成或舊檔回收未完整結束時保留 transaction，供補完或人工復原。"""
        return self.update(
            batch_id,
            {
                "status": "replacement_incomplete",
                "last_error": str(error),
                "trash_recovery_required": list(recovery_paths or []),
            },
            allowed_statuses={
                "queued",
                "running",
                "replacing",
                "replacement_incomplete",
            },
        )

    def mark_replaced(self, batch_id: str, trash_batch_id: str) -> dict[str, Any]:
        """只在 snapshot 已完整進入單一 trash batch 後關閉 replacement。"""
        return self.update(
            batch_id,
            {
                "status": "replaced",
                "trash_batch_id": str(trash_batch_id),
                "replaced_at": utc_now(),
                "last_error": "",
                "trash_recovery_required": [],
            },
            allowed_statuses={"replacing", "replacement_incomplete"},
        )

    def mark_replacement_undone(self, batch_id: str) -> dict[str, Any]:
        """記錄舊 takes 已由既有 trash restore 復原；新 takes 仍保留。"""
        return self.update(
            batch_id,
            {
                "status": "replaced_undone",
                "undone_at": utc_now(),
                "last_error": "",
            },
            allowed_statuses={"replaced"},
        )

    def recover_interrupted(self, batch_id: str, *, cancelled: bool, error: str = "") -> dict[str, Any]:
        """父行程在子行程中斷後收斂仍卡在 queued/running 的 state。"""
        def mutate(payload: dict[str, Any]) -> dict[str, Any]:
            """已由子行程正常完成的 closed state 保持不變。"""
            batch = self._find(payload, batch_id)
            status = str(batch.get("status") or "")
            if status not in {"queued", "running", "replacing"}:
                return batch
            takes = batch.get("takes") if isinstance(batch.get("takes"), list) else []
            success_count = sum(entry.get("status") == "success" for entry in takes)
            batch["successful_new_count"] = success_count
            batch["failed_take_numbers"] = [
                int(entry.get("take_number") or 0)
                for entry in takes
                if entry.get("status") != "success"
            ]
            if batch.get("mode") == "replace":
                batch["status"] = "replacement_incomplete"
            else:
                batch["status"] = "append_cancelled" if cancelled else "append_partial"
            batch["last_error"] = str(error or ("任務已取消" if cancelled else "生成子行程中斷"))
            batch["updated_at"] = utc_now()
            return batch

        return self._mutate(mutate)

    def cancel(self, batch_id: str, *, reason: str = "使用者取消") -> dict[str, Any]:
        """關閉 reservation；成功新音訊與舊 snapshot 都保持原位。"""
        return self.update(
            batch_id,
            {"status": "cancelled", "cancelled_at": utc_now(), "last_error": reason},
            allowed_statuses={"queued", "replacement_incomplete", "append_partial"},
        )
