# PROGRESS

> 這一頁只寫**現況**與**為什麼停在這裡**。規則看 `AGENTS.md`，逐項任務看各任務書。
> 逐次的經過看 `git log`——那是這個專案的 handoff log。

## 現況（2026-08-26）

| 項目 | 狀態 |
|---|---|
| 活的分支 | `master`。其餘四支（`ux-v1.1`／`platform-v1.2`／`audition-ux`／`lifecycle-v1.3`）停在 2026-07-16～17，是已收斂的功能分支 |
| 測試 | **390 passed／3 skipped／1 failed**（`python -m pytest tests`，394 collected） |
| 那個 failed | `tests/test_run_webui_bat.py` 的契約檢查。**2026-07-28 起就是紅的**，記在 `docs/qa/CLEANUP_REGRESSION.md`，不是新問題 |
| 生成管線 | ComfyUI API 兩階段（voice-design → production）。v1 本機直跑已於 v1.2 退役 |

## 為什麼停在這裡

**三批工作在 2026-08-26 才補進版控。** git 的前一筆是 08-11，而 08-07 與 08-12
有三批做完卻沒提交的東西——兩個 agent（Codex 與 Claude Code）交錯工作，其中一邊
的成果一直只存在於這台機器的工作區。這正是搬到 GitHub 要解決的問題。

**卡住的都不是程式，是實機驗證。**

| 卡點 | 誰能解 |
|---|---|
| v1.5 長台詞的實機音檔驗收 | 需要 ComfyUI 在線並實際生成 |
| Queue 多句依序排空的真實生成 | 同上 |
| 儲存面板「輪替快照」按鈕 | 人工點擊 |
| 各項 UI E2E | 需要可用的瀏覽器 session |

**未開始的項目**：v1.5 的 L3（在台詞工作區揭露換行切段與 `[pause:N]` 寫法）與
L4（doctor 增加「`max_new_tokens` 被釘在最小值」警示）；Phase M 多人對話——
它的 M0 裁決還沒做，要在「逐句生成＋對話合併匯出」與「`Qwen3TTSAdvancedDialogue`
動態組圖」之間二選一，M1 另需先查證 `take_selection` 表是否已實作。

## 下一步

1. ComfyUI 在線時，跑一次長台詞與多句佇列的實機生成驗收
2. Phase M 的 M0 裁決（多人對話走 A 還是 B）
3. L3／L4

## 詳細去哪看

| 想知道什麼 | 去哪 |
|---|---|
| 紅線與工作規則 | `AGENTS.md`（權威） |
| 專案架構、資料格式、程式邏輯 | `PROJECT_OVERVIEW.md` |
| 逐項任務狀態與證據 | `WEBUI_PROGRESS.md` |
| 平台任務 | `PLATFORM_TASKS.md` |
| 角色生命週期與克隆 | `CHARACTER_LIFECYCLE_TASKS.md` |
| 儲存空間與安全回收 | `STORAGE_TASKS.md` |
| UX 全流程走查 | `UX_AUDIT_TASKS.md` |
| 長篇幅台詞與多人對話 | `LONGFORM_DIALOGUE_TASKS.md` |
| 已知回歸與那個既有失敗 | `docs/qa/CLEANUP_REGRESSION.md` |
| 架構 | `docs/ARCHITECTURE.md` |
