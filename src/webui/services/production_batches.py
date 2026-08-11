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


class ProductionBatchRequestError(RuntimeError):
    """代表互動批次輸入、目前狀態或正式音色不允許啟動。"""

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class StartedProductionBatch:
    """回傳已持久化 batch 與既有 JobManager snapshot。"""

    batch: dict[str, Any]
    job: dict[str, Any]


class ProductionBatchService:
    """只為明確的單 line 互動操作建立 batch，不改普通 production API 語意。"""

    def __init__(
        self,
        *,
        store: CsvStore,
        manager: JobManager,
        batch_store: ProductionBatchStore | None = None,
    ) -> None:
        self.store = store
        self.manager = manager
        self.batch_store = batch_store or ProductionBatchStore(store.root_dir)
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

    def _build_append_record(
        self,
        *,
        line_id: str,
        character_id: str,
        requested_count: int,
    ) -> dict[str, Any]:
        """建立 append batch reservation 與 fresh seed trace，但不搬移任何舊 take。"""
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
        return {
            "batch_id": batch_id,
            "mode": "append",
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
            "old_active_files": [],
            "trash_batch_id": "",
        }

    async def start_append(
        self,
        payload: Mapping[str, Any],
    ) -> StartedProductionBatch:
        """持久化 append reservation 後，以既有單任務 JobManager 啟動子行程。"""
        line_id = str(payload.get("line_id") or "").strip()
        character_id = str(payload.get("character_id") or "").strip()
        if not line_id or not character_id:
            raise ProductionBatchRequestError("line_id 與 character_id 不可為空")
        requested_count = self._requested_count(payload.get("requested_count"))
        mode = str(payload.get("mode") or "append_batch").strip()
        if mode not in {"append", "append_batch"}:
            raise ProductionBatchRequestError("目前此端點只接受 append_batch mode")
        record = self._build_append_record(
            line_id=line_id,
            character_id=character_id,
            requested_count=requested_count,
        )
        try:
            batch = self.batch_store.create(record)
        except ProductionBatchStateError as error:
            raise ProductionBatchRequestError(str(error), status_code=409) from error

        try:
            job = await self.manager.start(
                "production",
                str(payload.get("server") or "").strip(),
                character_id,
                {
                    "character_ids": [character_id],
                    "batch_id": batch["batch_id"],
                    "generation_mode": "append_batch",
                    "line_id": line_id,
                    "requested_count": requested_count,
                },
            )
        except Exception as error:
            # 啟動前失敗不刪 state；關閉 reservation 並保留可追溯原因。
            self.batch_store.cancel(
                batch["batch_id"],
                reason=f"生成任務未啟動：{error}",
            )
            raise
        return StartedProductionBatch(batch=self.batch_store.get(batch["batch_id"]), job=job)

    def list(self, *, line_id: str = "") -> list[dict[str, Any]]:
        """供 reload 後查詢 batch trace；一般 UI 只取需要的摘要欄位。"""
        return self.batch_store.list(line_id=line_id)
