# Production 台詞再生成 QA

## Phase 0 基線（2026-08-11）

- 基線 commit：`2093ff08c3f22e2bfe0714b6b7d24a229bd70587`。
- 工作樹原先已有長篇台詞 L2、實際 CSV／manifest／reference WAV 等未提交修改；本任務不重設、不刪除、不納入音訊 commit。
- `python -m pytest tests -q --basetemp .tmp/regen-p0-baseline`：`320 passed, 1 failed, 2 skipped`。
- 唯一既有 failure：`tests/test_run_webui_bat.py` 仍要求 `import fastapi, uvicorn`，但未提交的 launcher 已改為檢查 `fastapi, uvicorn, websockets`；與 `WEBUI_PROGRESS.md` 既有紀錄一致。
- 指定 production plan、單檔 trash、rename/delete rollback、project tree、scan cache、audio safety：`63 passed, 1 skipped`。
- 六個 CLI 子命令 `--help` 全部 exit 0；實際 `run_pipeline.py check` exit 0、ComfyUI queue 0。
- WebUI 以暫用本機埠啟動，首頁回應 HTTP 200；測試完成後已關閉。

## Phase 0 架構決策

- `production_manifest.csv` 保持 append-only，作為永久成功 take 帳本；現場 7,505 筆生成／略過列，352 個可由目前 script 辨識的 active take 全部有 manifest 證據。
- 高水位同時合併 active production、manifest、trash 原始路徑與仍開放的 generation reservation。
- Trash 永久清空後 manifest 仍保留成功 take，因此不新增第二份永久 monotonic counter。
- 現有 manifest writer 會沿用舊表頭並忽略額外欄位；batch id／seed／replace transaction 改由獨立 batch state 保存，不改寫歷史 manifest 表頭。
- Scanner 已支援任意、不連續且大於 `take_count` 的 `takeNN`；只需讓 plan 與 generator 改用共用 take index。

## Phase 1：active-count 與永久遞增 take

實作：

- 新增 `src/production_takes.py`，一次掃描 active production，並建立 process/session manifest index。
- `take_count` 改為有效 take 數量目標；`missing_count = max(0, target_count - active_count)`。
- 下一號使用所有可信來源最大值加一，不回填低號缺口。
- Production plan additive 回傳 `target_count`、`active_count`、`missing_count`、`active_take_numbers`、`historical_max_take`、`next_take_number` 與 `planned_take_numbers`。
- CLI production 與 project summary 使用同一個 index；WebUI 狀態可顯示額外版本與尚缺數量。

自動 Gate：

- Case A–F、open reservation、malformed filename、duplicate evidence、CLI Take 5/6 → Take 7：`9 passed`。
- Production plan、flow status、project scope 相鄰回歸合計：`17 passed`。
- 現場 58 句／464 target／464 active：cold plan `0.4317s`、同 process warm plan `0.3285s`；manifest 不會逐 take 重讀。

## Phase 2：Generation Batch 與再生成一批

實作：

- `data/production_batches.json` 以版本化 schema、程序鎖、fsync、原子替換與最多 30 份備份保存 batch identity、reservation、實際 seed 與逐 take 結果；不改 `script.csv`、`voice_profiles.csv` 或 `projects.json`。
- 新增 `POST/GET /api/production/batches`；append batch 只接受明確 `line_id`、後端交叉驗證 `character_id`、正式 profile 與 ref audio，再由既有全站單一 `JobManager` 啟動。
- `batch_generate_from_profile.py --batch-id` 只處理持久化單句 reservation，拒絕既存目的路徑與輸入漂移；每筆成功／失敗立即回寫，部分成功 WAV 留在 active。
- 普通 CLI seed 不變；互動批次才把唯一 batch id 加入 seed salt。成功仍追加 `production_manifest.csv`，失敗仍追加 `errors.csv`，batch state 提供 batch/take/seed trace。
- 台詞 take 區新增「再生成」入口與對話框，預覽下一段永久 take range；實際編號由後端送出時重新配置。

自動 Gate：

- Batch store、同 line 衝突、CSV/reference/舊 take 不變、fresh seed、CLI 相容、Job command、部分成功保留與 REST round-trip：`7 passed`。
- Phase 1 allocator／plan、jobs 與 route/OpenAPI 契約合計：`34 passed`。
- Python `py_compile` 與變更 JavaScript `node --check` 通過；未連線 ComfyUI、未實際生成或移動任何正式音訊。

## Phase 3：安全 Replacement Transaction

實作：

- `replace_batch` 在送出當下保存每個舊 active take 的相對路徑、take number、大小與 SHA-256；新 take 一律配置歷史高水位之後的編號。
- 新批次未達 requested count 時保持 `replacement_incomplete`，舊 snapshot 完全不動；補完沿用原 batch id、reserved take 與 seed，取消則保留舊檔及所有成功新檔。
- 完整成功後重新驗證新檔與舊 snapshot，才透過既有 `TrashManager.move_to_trash()` 把全部舊檔移入單一 batch；中途失敗沿用 rollback 並阻止 `replaced` 狀態。
- 完成後 Undo 沿用既有 trash restore，只恢復舊 takes，新 takes 保留，狀態記為 `replaced_undone`。
- 台詞 take 區「更多」提供取代入口；reload/restart 可顯示「取代未完成」、補完、取消與完成 Toast 的「復原舊 takes」。

自動 Gate：

- 完整成功、部分成功、同 reservation 補完、取消、舊 snapshot 漂移、trash 第二檔失敗 rollback、Undo、同 line 衝突與 REST dispatch：`8 passed`。
- Batch／allocator／plan／jobs／trash／單檔 trash／route 契約相鄰 gate：`54 passed`。
- 三支變更 JavaScript `node --check` 與 Python `py_compile` 通過；測試只使用隔離 tmp fixture，未移動任何正式音訊。

## Phase 4：角色生命週期與專案邊界

實作：

- 角色 rename 同一交易會預讀核心／輔助 CSV、`projects.json`、`production_batches.json` 與全部 trash manifest；active WAV 仍只做不覆寫 rename。
- batch 內的 `character_id`、自動 profile ID、old snapshot、successful output、reservation recovery path 與嵌套 line snapshot 會同步。trash 只改原始復原目標，`trash_relative_path` 與回收站實體 WAV 保持不動。
- 任一 trash manifest 寫入失敗時，先回復本輪已改 manifest，再由 rename transaction 回復 batch state、membership、CSV 與 active WAV。
- 未關閉的 append／replacement batch 會在刪除 impact 與真正 delete 兩層阻擋；前端停用範圍勾選與確認鍵，並導引先完成或取消。
- 完整角色刪除時，已關閉 batch 從正式 state 原子抽離到同一角色 trash metadata；還原後才冪等接回。同 `batch_id` 異內容只回報衝突，永不覆寫。
- `/api/check` additive 提供 production batch doctor：損壞 JSON、缺角色、open orphan 為 fail，已關閉 legacy orphan 為 warn，不自動修復。
- 專案改名／移動仍只改 `projects.json` membership；batch JSON、line ID、take number、WAV、trash 與 manifest 雜湊不變。

自動 Gate：

- rename 跨重啟、trash restore 目標、high-water 延續、batch／manifest rollback、delete block、closed-state delete／restore、doctor 與 project hash 不變已新增專用測試。
- take／plan／replacement／rename／delete／project／trash／batch trash／scan／Range／assets／route／audio safety 跨功能 Gate：`140 passed, 3 skipped`。

## 架構契約

- `take_count` 是 active take 數目標，不是編號槽位。
- `takeNN` 是曾成功落地的歷史版本序號；active、production manifest、trash source 與 open reservation 共同形成高水位。
- `production_manifest.csv` 維持 append-only 的成功歷史帳本；`production_batches.json` 只保存互動批次與可恢復交易，不是第二份 active manifest。
- replacement 的邊界是「送出當下的 old snapshot」，不是完成當下重掃出的所有舊檔。
- 不覆寫、音訊只進既有回收站、失敗寫 `errors.csv`、成功追加 production manifest 的全域規則不變。

正式決策記錄見 [`docs/adr/0001-production-take-and-replacement-semantics.md`](../adr/0001-production-take-and-replacement-semantics.md)。

## 最終驗證狀態

| 項目 | 狀態 | 說明 |
|---|---|---|
| 普通補缺、append、replace partial／complete／cancel／undo | ✅ 自動 | 隔離 fixture 不碰正式音訊 |
| reload／restart pending state | ✅ 自動 | 新建 store instance 讀回正式 JSON |
| rename／delete／restore／project membership | ✅ 自動 | 含失敗 rollback 與 hash 不變 |
| WebUI dialog／阻擋／status 顯示 | ⏳ 人工待驗 | WebUI HTTP 200，但瀏覽器控制環境為 0 個可用 session |
| 實際 ComfyUI 新表演聽感 | ⏳ 未執行 | 會生成正式 WAV，留給使用者人工驗收 |
| 實際完整取代與 Undo | ⏳ 未執行 | 會移動正式 WAV，本輪不代為操作 |

## Phase 7 最終 Gate（2026-08-11）

- 完整 `python -m pytest tests -q`：`367 passed, 1 failed, 3 skipped`；唯一 failure 仍是基線已知 `tests/test_run_webui_bat.py`，測試要求舊字串 `import fastapi, uvicorn`，使用者未提交 launcher 已擴成 `import fastapi, uvicorn, websockets`。
- 第二次完整回歸曾有一次 Windows 瞬間鎖住隔離 trash WAV；同案例在全新 basetemp 單獨重跑通過，第三次完整回歸也未重現。
- 六個 CLI 子命令 `--help` 全部 exit 0；實際 `python src/run_pipeline.py check` exit 0，ComfyUI `127.0.0.1:8000` queue running 0／pending 0。
- WebUI 以臨時 port 啟動並回應 HTTP 200；測試後已關閉。瀏覽器 runtime 列出 0 個 session，因此點擊式 E2E 誠實保留未測。
- 完整回歸前後 1,175 個正式 data／logs／out CSV／JSON／音訊檔聚合 SHA-256 均為 `b7b9e5b9…eccf57d86`，數量、大小與內容未變。
- Python `py_compile`、所有變更 JavaScript `node --check`、文件連結、route／assets 契約與全 `src/` 音訊刪除紅線通過。
