"""協調 WebUI 單句 Production 再生成 batch 的驗證、reservation 與 job 啟動。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import run_pipeline
from pipeline_common import build_production_seed
from production_batches import (
    ProductionBatchStateError,
    ProductionBatchStore,
    new_batch_id,
)
from production_takes import ProductionTakeIndex
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.security import PathSecurity, UnsafePathError
from webui.services.production_replacement import finalize_replacement
from webui.trash import TrashManager, sha256_file


class ProductionBatchRequestError(RuntimeError):
    """代表互動批次輸入、目前狀態或正式音色不允許啟動。"""

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class StartedProductionBatch:
    """回傳已持久化 batch 與既有 JobManager snapshot。"""

    batch: dict[str, Any]
    job: dict[str, Any] | None


class ProductionBatchService:
    """只為明確的單 line 互動操作建立 batch，不改普通 production API 語意。"""

    def __init__(
        self,
        *,
        store: CsvStore,
        manager: JobManager,
        batch_store: ProductionBatchStore | None = None,
        trash_manager: TrashManager | None = None,
    ) -> None:
        self.store = store
        self.manager = manager
        self.batch_store = batch_store or ProductionBatchStore(store.root_dir)
        self.trash_manager = trash_manager or TrashManager(store.root_dir)
        self.path_guard = PathSecurity(store.root_dir)

    @staticmethod
    def _requested_count(value: Any) -> int:
        """驗證這一次的臨時生成數量，不回寫 script.csv。"""
        if isinstance(value, bool):
            raise ProductionBatchRequestError("requested_count 必須是正整數")
        try:
            count = int(str(value).strip())
        except (TypeError, ValueError) as error:
            raise ProductionBatchRequestError("requested_count 必須是正整數") from error
        if count < 1 or count > 1000:
            raise ProductionBatchRequestError("requested_count 必須介於 1 與 1000")
        return count

    @staticmethod
    def _row_by_id(
        rows: list[dict[str, str]],
        column: str,
        value: str,
    ) -> dict[str, str] | None:
        """以核心 CSV 唯一鍵找出一列，避免 scope 取代真正 line identity。"""
        target = str(value or "").strip()
        return next(
            (
                dict(row)
                for row in rows
                if str(row.get(column) or "").strip() == target
            ),
            None,
        )

    def _line_and_profile(
        self,
        line_id: str,
        character_id: str,
    ) -> tuple[list[dict[str, str]], dict[str, str], dict[str, str]]:
        """重新讀取 script/profile，並驗證前端傳入角色與 line 真正身分一致。"""
        script_rows = self.store.read("script")
        profile_rows = self.store.read("voice_profiles")
        line = self._row_by_id(script_rows, "line_id", line_id)
        if line is None:
            raise ProductionBatchRequestError("找不到指定 line_id", status_code=404)
        actual_character = str(line.get("character_id") or "").strip()
        if actual_character != str(character_id or "").strip():
            raise ProductionBatchRequestError("character_id 與指定 line_id 不一致")
        profile = self._row_by_id(profile_rows, "character_id", actual_character)
        if profile is None:
            raise ProductionBatchRequestError("此角色尚未建立正式音色", status_code=409)
        try:
            self.path_guard.resolve_profile_ref_audio(
                str(profile.get("ref_audio_path") or "")
            )
        except UnsafePathError as error:
            raise ProductionBatchRequestError(
                f"正式音色參考檔目前不可用：{error}",
                status_code=409,
            ) from error
        return script_rows, line, profile

    def _build_record(
        self,
        *,
        line_id: str,
        character_id: str,
        requested_count: int,
        mode: str,
    ) -> dict[str, Any]:
        """建立 append／replace reservation；replace 同時凍結當下舊 take 精確快照。"""
        script_rows, line, profile = self._line_and_profile(line_id, character_id)
        take_index = ProductionTakeIndex(self.store.root_dir, script_rows)
        take_plan = take_index.line_plan(line)
        if take_plan.active_count < 1:
            raise ProductionBatchRequestError(
                "此句尚無成品；請先使用主生成按鈕補足 take",
                status_code=409,
            )
        batch_id = new_batch_id()
        reserved = list(
            range(
                take_plan.next_take_number,
                take_plan.next_take_number + requested_count,
            )
        )
        active_engine = run_pipeline.active_engine_name()
        takes = []
        for take_number in reserved:
            output_path = take_index.output_path(line, take_number)
            takes.append(
                {
                    "take_number": take_number,
                    "output_path": output_path.relative_to(self.store.root_dir).as_posix(),
                    "seed": build_production_seed(line, profile, take_number, batch_id),
                    "status": "reserved",
                    "error": "",
                }
            )
        old_active_files: list[dict[str, Any]] = []
        if mode == "replace":
            for active_take in take_plan.active_takes:
                path = active_take.path
                if path.is_symlink() or not path.is_file():
                    raise ProductionBatchRequestError(
                        "無法建立安全的舊 take snapshot",
                        status_code=409,
                    )
                old_active_files.append(
                    {
                        "take_number": active_take.take_number,
                        "path": path.relative_to(self.store.root_dir).as_posix(),
                        "sha256": sha256_file(path),
                        "size": path.stat().st_size,
                    }
                )
        return {
            "batch_id": batch_id,
            "mode": mode,
            "status": "queued",
            "line_id": str(line.get("line_id") or "").strip(),
            "character_id": str(line.get("character_id") or "").strip(),
            "profile_id": str(profile.get("profile_id") or "").strip(),
            "engine": active_engine,
            "requested_count": requested_count,
            "target_count_at_start": take_plan.target_count,
            "active_count_at_start": take_plan.active_count,
            "historical_max_take_at_start": take_plan.historical_max_take,
            "reserved_take_numbers": reserved,
            "takes": takes,
            "successful_new_paths": [],
            "failed_take_numbers": [],
            "line_snapshot": {
                key: str(line.get(key) or "")
                for key in ("line_id", "character_id", "text", "emotion", "take_count")
            },
            "profile_snapshot": {
                key: str(profile.get(key) or "")
                for key in (
                    "character_id",
                    "profile_id",
                    "ref_audio_path",
                    "ref_text",
                    "language",
                    "engine",
                )
            },
            "old_active_paths": [item["path"] for item in old_active_files],
            "old_active_files": old_active_files,
            "trash_batch_id": "",
        }

    async def _create_and_start(
        self,
        record: Mapping[str, Any],
        payload: Mapping[str, Any],
        *,
        generation_mode: str,
    ) -> StartedProductionBatch:
        """原子建立 reservation 後交給既有單任務 JobManager；啟動失敗即關閉 reservation。"""
        try:
            batch = self.batch_store.create(record)
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=409) from error
        try:
            job = await self.manager.start(
                "production",
                str(payload.get("server") or "").strip(),
                str(batch.get("character_id") or ""),
                {
                    "character_ids": [str(batch.get("character_id") or "")],
                    "batch_id": batch["batch_id"],
                    "generation_mode": generation_mode,
                    "line_id": str(batch.get("line_id") or ""),
                    "requested_count": int(batch.get("requested_count") or 0),
                },
            )
        except Exception as error:
            # 啟動前失敗不刪 state；關閉 reservation 並保留可追溯原因。
            self.batch_store.cancel(
                str(batch["batch_id"]),
                reason=f"生成任務未啟動：{error}",
            )
            raise
        return StartedProductionBatch(
            batch=self.batch_store.get(str(batch["batch_id"])),
            job=job,
        )

    @staticmethod
    def _batch_identity(payload: Mapping[str, Any]) -> tuple[str, str, int]:
        """抽出建立新 batch 共用的 line、角色與臨時數量。"""
        line_id = str(payload.get("line_id") or "").strip()
        character_id = str(payload.get("character_id") or "").strip()
        if not line_id or not character_id:
            raise ProductionBatchRequestError("line_id 與 character_id 不可為空")
        return line_id, character_id, ProductionBatchService._requested_count(
            payload.get("requested_count")
        )

    async def start_append(
        self,
        payload: Mapping[str, Any],
    ) -> StartedProductionBatch:
        """持久化 append reservation 後，以既有單任務 JobManager 啟動子行程。"""
        line_id, character_id, requested_count = self._batch_identity(payload)
        mode = str(payload.get("mode") or "append_batch").strip()
        if mode not in {"append", "append_batch"}:
            raise ProductionBatchRequestError("目前此端點只接受 append_batch mode")
        record = self._build_record(
            line_id=line_id,
            character_id=character_id,
            requested_count=requested_count,
            mode="append",
        )
        return await self._create_and_start(
            record,
            payload,
            generation_mode="append_batch",
        )

    async def start_replace(
        self,
        payload: Mapping[str, Any],
    ) -> StartedProductionBatch:
        """建立精確 old snapshot，再生成新高號 takes；此時完全不移動舊檔。"""
        line_id, character_id, requested_count = self._batch_identity(payload)
        mode = str(payload.get("mode") or "replace_batch").strip()
        if mode not in {"replace", "replace_batch"}:
            raise ProductionBatchRequestError("此操作只接受 replace_batch mode")
        record = self._build_record(
            line_id=line_id,
            character_id=character_id,
            requested_count=requested_count,
            mode="replace",
        )
        return await self._create_and_start(
            record,
            payload,
            generation_mode="replace_batch",
        )

    async def start(self, payload: Mapping[str, Any]) -> StartedProductionBatch:
        """依明確 mode 分派 append／replace，不改普通 production endpoint。"""
        mode = str(payload.get("mode") or "append_batch").strip()
        if mode in {"append", "append_batch"}:
            return await self.start_append(payload)
        if mode in {"replace", "replace_batch"}:
            return await self.start_replace(payload)
        raise ProductionBatchRequestError("不支援的 production batch mode")

    async def complete_replacement(
        self,
        batch_id: str,
        payload: Mapping[str, Any],
    ) -> StartedProductionBatch:
        """以同一 batch、原 reserved take 與 seed 補齊失敗項目，再重試 trash transaction。"""
        try:
            batch = self.batch_store.get(batch_id)
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=404) from error
        if batch.get("mode") != "replace" or batch.get("status") != "replacement_incomplete":
            raise ProductionBatchRequestError("此 replacement 目前不可補完", status_code=409)
        if run_pipeline.active_engine_name() != str(batch.get("engine") or ""):
            raise ProductionBatchRequestError("active engine 已變更，無法安全補完", status_code=409)
        self._line_and_profile(
            str(batch.get("line_id") or ""),
            str(batch.get("character_id") or ""),
        )
        pending = [
            item
            for item in (batch.get("takes") or [])
            if isinstance(item, Mapping) and item.get("status") != "success"
        ]
        if not pending:
            try:
                self.batch_store.update(
                    batch_id,
                    {"status": "replacing", "last_error": ""},
                    allowed_statuses={"replacement_incomplete"},
                )
                finished = finalize_replacement(
                    self.store.root_dir,
                    batch_id,
                    trash_manager=self.trash_manager,
                    batch_store=self.batch_store,
                )
            except Exception as error:
                raise ProductionBatchRequestError(str(error), status_code=409) from error
            return StartedProductionBatch(batch=finished, job=None)
        try:
            job = await self.manager.start(
                "production",
                str(payload.get("server") or "").strip(),
                str(batch.get("character_id") or ""),
                {
                    "character_ids": [str(batch.get("character_id") or "")],
                    "batch_id": batch_id,
                    "generation_mode": "complete_replacement",
                    "line_id": str(batch.get("line_id") or ""),
                    "requested_count": len(pending),
                },
            )
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=409) from error
        return StartedProductionBatch(batch=self.batch_store.get(batch_id), job=job)

    def cancel_replacement(self, batch_id: str) -> dict[str, Any]:
        """關閉 pending transaction；舊 snapshot 與已成功新 takes 全數留在 active。"""
        try:
            batch = self.batch_store.get(batch_id)
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=404) from error
        if batch.get("mode") != "replace":
            raise ProductionBatchRequestError("指定 batch 不是 replacement", status_code=409)
        current = self.manager.current()
        if current.get("batch_id") == batch_id and current.get("state") in {"running", "cancelling"}:
            raise ProductionBatchRequestError("請先取消目前生成任務，再取消取代", status_code=409)
        try:
            return self.batch_store.cancel(batch_id, reason="使用者取消取代")
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=409) from error

    def undo_replacement(self, batch_id: str) -> dict[str, Any]:
        """沿用 trash restore 復原舊 takes；新 takes 不動，也不重新啟動 replacement。"""
        try:
            batch = self.batch_store.get(batch_id)
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=404) from error
        if batch.get("mode") != "replace" or batch.get("status") != "replaced":
            raise ProductionBatchRequestError("此 replacement 目前不可復原舊 takes", status_code=409)
        trash_batch_id = str(batch.get("trash_batch_id") or "")
        old_paths = [
            str(item.get("path") or "")
            for item in (batch.get("old_active_files") or [])
            if isinstance(item, Mapping)
        ]
        report = self.trash_manager.restore_batch(
            trash_batch_id,
            self.store,
            source_paths=old_paths,
        )
        states = self.trash_manager.file_states(old_paths)
        complete = bool(old_paths) and all(state == "available" for state in states.values())
        final_batch = self.batch_store.mark_replacement_undone(batch_id) if complete else batch
        return {"batch": final_batch, "restore": report, "complete": complete}

    def list(self, *, line_id: str = "") -> list[dict[str, Any]]:
        """供 reload 後查詢 batch trace；一般 UI 只取需要的摘要欄位。"""
        return self.batch_store.list(line_id=line_id)
