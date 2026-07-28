# AI Voice Batch 現行架構

日期：2026-07-28  
適用版本：ComfyUI 兩階段管線、FastAPI WebUI、單一角色 membership。

本文件描述程式責任邊界；完整操作、資料格式與 API 細節仍以 [`PROJECT_OVERVIEW.md`](../PROJECT_OVERVIEW.md) 為準，文件入口以 [`docs/INDEX.md`](INDEX.md) 為準。

## 1. 系統邊界

```text
WebUI / CLI
    │
    ├─ 專案、CSV、角色、回收站、掃描、下載
    │      └─ FastAPI routers → services → domain stores
    │
    └─ 生成任務
           └─ JobManager → run_pipeline.py
                    ├─ voice-design
                    └─ production
                         └─ engine registry → ComfyUI HTTP/WebSocket API
```

現行生成只有：

1. 階段① voice-design：文字描述產生候選。
2. 套用定音：selection 寫入 profile。
3. 階段② production：profile reference 加台詞產生正式 take。

v1 本機直跑與 v2 程式已退役；歷史輸出與 manifest 仍保留。

## 2. 前端

`webui/index.html` 是 DOM shell，依固定順序載入：

- `webui/static/css/`：6 個樣式檔。
- `webui/static/js/`：11 個 classic scripts。

沒有 npm、bundler、module loader 或外部 CDN。工作區共用單一 workspace context 與 project tree：

- overview
- voices
- lines
- settings／tools drawers

效能邊界：

- project 收合時不建立角色子列。
- 波形進入 viewport 後才載入。
- 候選大量時分窗渲染。
- gallery request 使用 loaded／loading／request id 防重與拒絕過期回應。

## 3. FastAPI 後端

`src/webui/app.py` 只負責：

- app factory 與 lifespan。
- 靜態資產掛載。
- 依賴容器建立。
- router include。
- 舊 import 相容匯出。

`src/webui/routers/` 依領域拆分：

- system
- projects
- csv_data
- characters
- production
- maintenance
- logs
- settings
- engines
- audio
- jobs
- gallery

Router 只處理 HTTP／WebSocket 轉接；可重用規則放在 `src/webui/services/`：

- workspace scope
- project summary
- production plan
- CSV display data
- logs page
- character lifecycle
- audio Range／download
- cache invalidation

FastAPI 契約凍結為 47 個 method／path／endpoint name（含 WebSocket）、41 個 OpenAPI paths。

## 4. Domain stores

| 模組 | 責任 |
|---|---|
| `csv_store.py` | 核心 CSV schema、驗證、BOM、備份、原子寫入 |
| `projects.py` | `projects.json`、單一角色 membership、archive、備份與復原 |
| `trash.py` | 音訊移入回收站、batch manifest、還原與 UI 永久清空 |
| `scan.py` | candidate／production 列舉、metadata、hash、duplicate、歷史移除狀態 |
| `jobs.py` | 單一併發、subprocess、progress merge、取消與 WebSocket |
| `settings.py` | 使用者 WebUI 設定 |
| `ref_audio.py` | 上傳音訊驗證、正規化、hash 命名與不覆寫落地 |

角色生命週期由 service 協調 CSV snapshot、檔案搬移、projects membership、rollback 與 cache invalidation；router 不自行拼交易。

## 5. 生成 Pipeline

階段特有程式：

- `batch_voice_design.py`
- `batch_generate_from_profile.py`
- `clone_preview.py`

共用骨架：

| 模組 | 責任 |
|---|---|
| `generation_runner.py` | run start、逐項生命週期、取消、generated／skipped／failed 計數與 summary |
| `progress_events.py` | `@@PROGRESS` 的 run／phase／item／summary 事件 |
| `output_writer.py` | Comfy 輸出下載、轉檔、暫存、不覆蓋 rename、暫存音訊移入回收站 |
| `manifest_writer.py` | 保留既有 fieldnames 與 BOM 的 manifest／errors append |
| `audio_validation.py` | header、格式、duration、可讀性與最大長度 |
| `pipeline_common.py` | 檔名、文字組合、穩定 seed 與相容 re-export |

不得抽入共用層的內容：

- 各階段 CSV parser。
- workflow replacement。
- engine request 建構。
- 階段上限。
- clone preview 與 production 的紀錄隔離。

共用骨架不改變 seed、檔名、輸出位置、skip-exists、manifest／errors schema、progress 核心欄位或 CLI。

## 6. Engine 與 ComfyUI

`src/engines/` 提供：

- engine request／result 介面。
- `qwen3_comfy` 內建引擎。
- 宣告式 `comfy_workflow` 引擎。
- registry 與 active engine 選擇。
- 未註冊的 `stub_api_engine` 開發範本。

`comfy_client.py` 統一處理：

- server 探測。
- workflow queue。
- WebSocket 執行狀態。
- history 與輸出下載。
- reference upload／copy 相容模式。

## 7. 資料與紀錄

核心工作資料：

- `data/projects.json`
- `data/voice_design.csv`
- `data/voice_selection.csv`
- `data/voice_profiles.csv`
- `data/script.csv`
- `data/character_labels.csv`

成功紀錄：

- 階段①：`logs/voice_design_manifest.csv`
- 階段②：`logs/production_manifest.csv`
- clone preview：`out/clone_preview/preview_log.csv`

失敗紀錄：

- `logs/errors.csv`

active manifests 與 errors 為 append-only。每張 CSV 與 projects 都有 30 份自動輪替備份。

## 8. 音訊安全

音訊檔的允許生命週期：

```text
生成暫存 → 驗證 → 不覆蓋 rename → 正式路徑
      │
      └─ 失敗／取消 → out/trash/

正式／候選／ref → UI 影響預覽 → out/trash/
out/trash/ → UI 還原
out/trash/ → UI 雙重確認 → 永久清空
```

除 `src/webui/trash.py` 的永久清空路徑外，不得直接刪除音訊；任何輸出都不得覆蓋既存音訊。

## 9. 掃描與快取

- `.hash_cache.json`：舊版相容的真實內容 sha256。
- `.scan_cache.json`：`relative_path + size + mtime_ns` 對應 WAV metadata 與已計算 hash。

失效原則：

- 指紋改變只重讀該檔。
- 掃描路徑消失只修剪 candidate 或 production 領域。
- 角色改名／刪除／還原只失效相關角色。
- CSV／manifest 每次重新讀取，不被音訊 header cache 遮蔽。
- `out/trash/` 不在 gallery scanner 根目錄。

## 10. 文件與歷史

現行入口：

- [`README.md`](../README.md)
- [`docs/INDEX.md`](INDEX.md)
- [`PROJECT_OVERVIEW.md`](../PROJECT_OVERVIEW.md)
- [`WEBUI_PROGRESS.md`](../WEBUI_PROGRESS.md)
- 根目錄四份現行任務書。

歷史任務書只放在 `docs/archive/`；歷史文件不再作為修改規格。Omega control room 是同 repository 內的隔離工具，不參與主 Python import、FastAPI、CLI 或 pytest。
