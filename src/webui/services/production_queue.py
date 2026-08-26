"""協調「逐句暫存決定 → 右上生成一次執行」的待辦佇列排程。

排程模型（配合全站單任務的 JobManager）：
- 使用者在台詞頁逐句排入待辦，佇列只記意圖，完全不啟動任何生成。
- 按下「生成」→ begin_run → 取出第一筆待辦建立單句 batch → JobManager 執行。
- 每個任務結束時，jobs.py 的排空掛勾呼叫 advance()，收斂剛結束的那筆並取下一筆；
  待辦跑完後若本輪要求補缺，再接一個普通 production job 作結。
- 因此每句仍各自擁有完整的 batch reservation、舊 take snapshot 與 rollback 保護；
  佇列只負責「下一個輪到誰」，不碰音訊、不簡化任何既有安全路徑。
"""

from __future__ import annotations

from typing import Any, Mapping

from production_queue import (
    ProductionQueueStateError,
    ProductionQueueStore,
    QUEUE_MODES,
)
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.services.production_batches import (
    ProductionBatchRequestError,
    ProductionBatchService,
)
from webui.trash import TrashManager


class ProductionQueueRequestError(RuntimeError):
    """代表待辦輸入、目前狀態或執行時機不允許。"""

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


class ProductionQueueService:
    """管理待辦佇列的暫存、移除與依序執行。"""

    def __init__(
        self,
        *,
        store: CsvStore,
        manager: JobManager,
        queue_store: ProductionQueueStore | None = None,
        trash_manager: TrashManager | None = None,
    ) -> None:
        self.store = store
        self.manager = manager
        self.queue_store = queue_store or ProductionQueueStore(store.root_dir)
        self.batch_service = ProductionBatchService(
            store=store,
            manager=manager,
            trash_manager=trash_manager,
        )

    # ---- 暫存（不啟動任何生成）----

    def stage(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """驗證後排入一筆待辦；驗證條件與立即執行時完全一致，避免排到跑不動的項目。"""
        line_id = str(payload.get("line_id") or "").strip()
        character_id = str(payload.get("character_id") or "").strip()
        mode = str(payload.get("mode") or "").strip()
        if mode in {"append_batch"}:
            mode = "append"
        if mode in {"replace_batch"}:
            mode = "replace"
        if mode not in QUEUE_MODES:
            raise ProductionQueueRequestError("mode 必須是 append 或 replace")
        if not line_id or not character_id:
            raise ProductionQueueRequestError("line_id 與 character_id 不可為空")
        try:
            requested_count = ProductionBatchService._requested_count(
                payload.get("requested_count")
            )
            # 先跑一次與立即執行相同的身分／音色驗證，讓錯誤在排入時就浮現。
            self.batch_service._line_and_profile(line_id, character_id)
        except ProductionBatchRequestError as error:
            raise ProductionQueueRequestError(
                str(error), status_code=error.status_code
            ) from error
        try:
            return self.queue_store.stage(
                {
                    "line_id": line_id,
                    "character_id": character_id,
                    "mode": mode,
                    "requested_count": requested_count,
                }
            )
        except ProductionQueueStateError as error:
            raise ProductionQueueRequestError(str(error), status_code=409) from error

    def remove(self, entry_id: str) -> dict[str, Any]:
        """移除一筆尚未執行的待辦。"""
        try:
            return self.queue_store.remove(entry_id)
        except ProductionQueueStateError as error:
            raise ProductionQueueRequestError(str(error), status_code=409) from error

    def clear(self) -> int:
        """清空所有尚未執行的待辦。"""
        try:
            return self.queue_store.clear_pending()
        except ProductionQueueStateError as error:
            raise ProductionQueueRequestError(str(error), status_code=409) from error

    def state(self) -> dict[str, Any]:
        """回傳佇列現況供前端渲染每一句的待辦標記。"""
        try:
            payload = self.queue_store.read()
        except ProductionQueueStateError as error:
            raise ProductionQueueRequestError(str(error), status_code=500) from error
        entries = payload["entries"]
        pending = [
            entry for entry in entries if str(entry.get("status") or "") == "pending"
        ]
        return {
            "entries": entries,
            "pending_count": len(pending),
            "pending_take_count": sum(
                int(entry.get("requested_count") or 0) for entry in pending
            ),
            "run": payload["run"],
        }

    # ---- 執行（依序排空）----

    async def run(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """開始一輪執行：先跑完待辦，再視需要接普通補缺生成。"""
        if self.manager.current().get("state") in {"running", "cancelling"}:
            raise ProductionQueueRequestError("目前有任務執行中", status_code=409)
        pending = self.queue_store.pending_entries()
        include_backfill = bool(payload.get("include_backfill", True))
        if not pending and not include_backfill:
            raise ProductionQueueRequestError("沒有待辦可執行", status_code=409)
        self.queue_store.clear_settled()
        self.queue_store.begin_run(include_backfill=include_backfill)
        # 補缺所需的 server 與角色範圍要留到本輪最後才用，故一併記在 run state。
        self._remember_run_context(payload)
        started = await self.advance(None)
        return {"run": self.queue_store.read()["run"], "job": started}

    def _remember_run_context(self, payload: Mapping[str, Any]) -> None:
        """把補缺需要的 server／角色範圍寫進 run state，供排空掛勾稍後取用。"""

        def mutate(document: dict[str, Any]) -> dict[str, Any]:
            """只補 additive 欄位，不動既有 run 旗標。"""
            document["run"]["server"] = str(payload.get("server") or "").strip()
            document["run"]["character_ids"] = [
                str(item or "").strip()
                for item in (payload.get("character_ids") or [])
                if str(item or "").strip()
            ]
            return document["run"]

        self.queue_store._mutate(mutate)

    async def advance(self, settled_job: Mapping[str, Any] | None) -> dict[str, Any] | None:
        """收斂剛結束的待辦並啟動下一個；本輪無事可做時結束 run。

        settled_job 為 None 代表這是本輪的第一次啟動（尚無任務結束）。
        """
        document = self.queue_store.read()
        if not document["run"].get("active"):
            return None
        if settled_job is not None:
            self._settle_running(settled_job)
            document = self.queue_store.read()
            if str(settled_job.get("generation_mode") or "") == "queue_backfill":
                # 補缺是本輪最後一步，結束後整輪收工。
                self.queue_store.end_run()
                return None
        return await self._start_next(document["run"])

    def _settle_running(self, settled_job: Mapping[str, Any]) -> None:
        """依剛結束任務的狀態，把對應的 running 待辦收斂成 done／failed／cancelled。"""
        running = self.queue_store.running_entry()
        if running is None:
            return
        batch_id = str(settled_job.get("batch_id") or "").strip()
        if batch_id and batch_id != str(running.get("batch_id") or "").strip():
            # 結束的不是這筆待辦啟動的 batch，維持原狀等它自己的結束事件。
            return
        state = str(settled_job.get("state") or "")
        status = {"done": "done", "cancelled": "cancelled"}.get(state, "failed")
        self.queue_store.mark(
            str(running["entry_id"]),
            status,
            error=str(settled_job.get("error") or ""),
        )

    async def _start_next(self, run_state: Mapping[str, Any]) -> dict[str, Any] | None:
        """取下一筆待辦啟動；待辦跑完則視需要啟動補缺，否則結束本輪。"""
        server = str(run_state.get("server") or "")
        for entry in self.queue_store.pending_entries():
            entry_id = str(entry["entry_id"])
            request = {
                "line_id": entry.get("line_id"),
                "character_id": entry.get("character_id"),
                "requested_count": entry.get("requested_count"),
                "server": server,
            }
            try:
                if str(entry.get("mode")) == "replace":
                    started = await self.batch_service.start_replace(
                        {**request, "mode": "replace_batch"}
                    )
                else:
                    started = await self.batch_service.start_append(
                        {**request, "mode": "append_batch"}
                    )
            except ProductionBatchRequestError as error:
                # 單句排不動不該中斷整輪；標記原因後換下一句。
                self.queue_store.mark(entry_id, "skipped", error=str(error))
                continue
            except Exception as error:  # noqa: BLE001 - 任何啟動失敗都要留痕並續跑
                self.queue_store.mark(entry_id, "failed", error=str(error))
                self.manager.write_webui_error(
                    f"待辦 {entry_id} 啟動失敗：{error}"
                )
                continue
            self.queue_store.mark(
                entry_id,
                "running",
                batch_id=str(started.batch.get("batch_id") or ""),
            )
            return started.job
        return await self._start_backfill(run_state)

    async def _start_backfill(
        self, run_state: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        """待辦全部跑完後，接一個普通 production job 補齊尚缺的 take。"""
        if not run_state.get("include_backfill") or run_state.get("backfill_started"):
            self.queue_store.end_run()
            return None
        self.queue_store.mark_backfill_started()
        try:
            return await self.manager.start(
                "production",
                str(run_state.get("server") or ""),
                "",
                {
                    "character_ids": list(run_state.get("character_ids") or []),
                    "generation_mode": "queue_backfill",
                },
            )
        except Exception as error:  # noqa: BLE001 - 補缺失敗只結束本輪，不影響已完成待辦
            self.manager.write_webui_error(f"待辦補缺生成啟動失敗：{error}")
            self.queue_store.end_run()
            return None
