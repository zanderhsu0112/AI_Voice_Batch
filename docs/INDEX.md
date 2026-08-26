# AI Voice Batch 文件索引

> 更新日期：2026-08-11
> 原則：本頁是文件導覽；功能事實以 `PROJECT_OVERVIEW.md` 與各現行規格為準。

## 現行唯一入口

| 文件 | 定位 |
|---|---|
| [README](../README.md) | 快速啟動、常用指令與安全摘要 |
| [AGENTS](../AGENTS.md) | 全專案不可違反的協作與音訊安全規則 |
| [PROJECT_OVERVIEW](../PROJECT_OVERVIEW.md) | 現行架構、資料格式、功能、API 與版本狀態 |
| [WEBUI_PROGRESS](../WEBUI_PROGRESS.md) | 最近工作、測試、人工驗收與交接 |
| [SETUP](../SETUP.md) | Windows 新機、ComfyUI 與環境安裝 |

## 現行規格

| 文件 | 範圍 |
|---|---|
| [平台化任務書](../PLATFORM_TASKS.md) | 可攜性、機器設定、多引擎與既有清理裁決 |
| [角色生命週期任務書](../CHARACTER_LIFECYCLE_TASKS.md) | 角色 rename／delete／restore、參考音檔克隆與 UX |
| [儲存空間任務書](../STORAGE_TASKS.md) | 唯讀盤點、安全回收與回收站整合 |
| [UX 全流程任務書](../UX_AUDIT_TASKS.md) | 現行 WebUI 流程、人工走查與優化規格 |
| [長篇幅與多人對話任務書](../LONGFORM_DIALOGUE_TASKS.md) | 5 秒截斷根因、生成上限自動推算（L1／L2 **已完成**）與多角色對話方案（**未實作**） |

上述五份仍由 `AGENTS.md` 指定為有效規格，因此保留在 repository 根目錄，不因文件整理任務搬入 archive。

## 架構與 API

| 文件 | 內容 |
|---|---|
| [現行架構邊界](ARCHITECTURE.md) | 前端、routers、services、pipeline、資料與音訊安全責任 |
| [專案工作樹設計與 QA](PROJECT_TREE_DESIGN_QA.md) | `projects.json`、workspace context、project API、角色生命週期與 E2E |
| [音色工作區整合 QA](VOICE_WORKSPACE_INTEGRATION_QA.md) | 音色 state、rename／delete／restore 與掃描失效 |
| [引擎擴充指南](ADDING_ENGINES.md) | Qwen3 ComfyUI、泛用 workflow 與 API 型引擎 |
| [ADR-0001：Production take 與 replacement](adr/0001-production-take-and-replacement-semantics.md) | active-count、永久遞增 take、batch state 與安全取代決策 |

FastAPI endpoint 摘要與現行後端責任見 `PROJECT_OVERVIEW.md` §11.3；Phase 1 靜態 route map 見 [cleanup API report](../reports/cleanup_inventory/api_routes.md)。

## QA、清理與效能

| 文件 | 狀態 |
|---|---|
| [清理前基線](qa/CLEANUP_BASELINE.md) | Phase 0 架構、測試、效能與不可退化清單 |
| [完整盤點與風險報告](qa/CLEANUP_INVENTORY.md) | Phase 1 檔案分類、死碼候選、Phase 2～8 計畫 |
| [完整回歸報告](qa/CLEANUP_REGRESSION.md) | Phase 0～8 pytest、CLI、API、音訊／工作資料不變與未測項目 |
| [Production 台詞再生成 QA](qa/PRODUCTION_REGENERATION_QA.md) | active take、high-water、append／replacement、生命週期與 E2E |
| [音訊 Ctrl 多選與批次回收 QA](qa/AUDIO_MULTISELECT_QA.md) | 共用 selection、protected ref、partial batch trash、Undo 與 scope reset |
| [前端資產拆分與 QA](qa/FRONTEND_ASSET_SPLIT_QA.md) | Phase 3 CSS／JS 搬移、凍結雜湊、自動 gate 與人工 E2E |
| [後端 Router／Service 拆分與 QA](qa/BACKEND_ROUTER_SERVICE_QA.md) | Phase 4 route／OpenAPI 契約、領域邊界、rollback 與完整 gate |
| [相容層、Stub 與歷史程式稽核](qa/COMPATIBILITY_AUDIT.md) | Phase 6 character labels、舊 hash、引擎範本與 v1／v2 保留決策 |
| [效能總報告](qa/PERFORMANCE_REPORT.md) | 基線、瓶頸證據、前後數據、風險、回復與 UI 不變決策 |
| [效能優化與回歸紀錄](qa/PERFORMANCE_OPTIMIZATION_QA.md) | Phase 7 增量 WAV metadata 快取、失效矩陣、前後量測與保留決策 |
| [儲存空間盤點與安全建議](qa/STORAGE_INVENTORY_PHASE8.md) | Phase 8 out／trash／backups／logs／ref／duplicate／歷史輸出唯讀盤點 |
| [盤點報表索引](../reports/cleanup_inventory/README.md) | 逐檔 hash、duplicate、引用與測試證據 |

上述文件均已有實際驗證內容，不是空白占位文件。

## 回收站與儲存清理

- 規格：[STORAGE_TASKS.md](../STORAGE_TASKS.md)
- 角色與單檔回收生命週期：[CHARACTER_LIFECYCLE_TASKS.md](../CHARACTER_LIFECYCLE_TASKS.md)
- 安全原則：音訊只可移入 `out/trash/`，永久刪除只可由 UI 雙重確認。
- cache ignore 不等於清除授權；`.tmp/` 內音訊同樣受保護。

## 歷史任務

| 文件 | 歷史範圍 |
|---|---|
| [WebUI v1.0 任務書](archive/WEBUI_TASKS.md) | 初版 Web 控制台 |
| [WebUI v1.1 UX 任務書](archive/WEBUI_UX_TASKS.md) | 三工作區與工具抽屜 |
| [v1.1.1 試聽 UX 任務書](archive/tasks/AUDITION_UX_TASKS.md) | G1～G5，共用播放與畫廊 |

歷史文件只供稽核，不覆蓋現行規格。

## 獨立子專案

`omega-control-room/` 暫時保留在同一 repository，但具有自己的 `package.json`、TypeScript／Vitest 設定與資料規則。它：

- 不被主 `src/` import。
- 不掛入 FastAPI 或 CLI。
- 不屬 `python -m pytest tests` 範圍。
- `node_modules/` 維持 ignored。

未來若要拆成獨立 repository、submodule 或 `_incubator/`，必須另做人工裁決與獨立 commit。
