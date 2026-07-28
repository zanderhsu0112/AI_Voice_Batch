# Phase 4 後端 Router／Service 拆分與 QA

> 完成日期：2026-07-28  
> 範圍：系統清理／重構任務 Phase 4  
> 狀態：實作與自動 gate 完成  
> 邊界：未開始 Phase 5 pipeline 共用骨架或 Phase 6～8 效能工作

## 1. 結果

原本集中於 `src/webui/app.py` 與單一 API router 的 WebUI 後端，已拆成 app factory、共用依賴、領域 routers 與可獨立測試的 services：

```text
src/webui/
├─ app.py                 # FastAPI factory、lifespan、靜態掛載、router include
├─ dependencies.py        # app factory 注入與正式／測試依賴解析
├─ routers/
│  ├─ api.py              # 依凍結順序組裝所有領域 router
│  ├─ system.py
│  ├─ projects.py
│  ├─ csv_data.py
│  ├─ characters.py
│  ├─ production.py
│  ├─ maintenance.py
│  ├─ logs.py
│  ├─ settings.py
│  ├─ engines.py
│  ├─ audio.py
│  ├─ jobs.py
│  └─ gallery.py
└─ services/
   ├─ audio.py
   ├─ character_lifecycle.py
   ├─ cache_invalidation.py
   ├─ csv_data.py
   ├─ logs.py
   ├─ production_plan.py
   ├─ project_summary.py
   └─ workspace_scope.py
```

`src/webui/app.py` 現為 96 行，僅處理 app 建立、lifespan、靜態資產、router include 與相容匯出；`routers/api.py` 為 53 行，只依原始順序註冊領域 routes。

## 2. 契約保全

Phase 4 開始前新增 `tests/test_webui_route_contract.py`，凍結：

- 47 個 HTTP method／path／endpoint name 與 WebSocket route 宣告。
- 41 個 OpenAPI paths。
- 排序後完整 OpenAPI JSON 的 SHA-256：

```text
706c44876d8429895f78b0a593eafa4956397cf3219eb4cfb2cff3fd506a219f
```

拆分完成後雜湊完全相同，表示 path、request／response schema、operation ID 與 status 宣告沒有非預期差異。前端檔案與 `fetch()` 呼叫方式均未修改。

## 3. Service 邊界

- `character_lifecycle.py`：角色名稱、rename、impact、delete、restore、CSV snapshot、membership rollback 與回收站協調。
- `cache_invalidation.py`：角色資料異動後統一失效候選／成品／音訊中繼資料共用掃描快取；摘要、plan 與 gallery 仍逐次請求重建。
- `production_plan.py`：script、profile 與 production 檔案的 exists／pending／missing-profile 規劃。
- `workspace_scope.py`：all／unassigned／project／character 解析，以及生成角色清單驗證。
- `project_summary.py`：角色流程與專案完成度摘要。
- `audio.py`、`csv_data.py`、`logs.py`：Range、CSV 顯示中繼資料與分頁紀錄查詢。

角色 router 只保留參數接收、service 呼叫與 `JSONResponse` 轉接。原有錯誤碼、錯誤文案、`errors.csv` 寫入時機、回收 batch、CSV 回復順序與 cache 失效旗標均由既有測試保護。

## 4. 自動 Gate

| 驗證 | 結果 |
|---|---|
| Python compile（完整 `src/webui`） | 通過 |
| Route method／path／endpoint name | 通過 |
| OpenAPI 41 paths 與凍結 SHA-256 | 通過 |
| 角色 rename／delete／restore／rollback | 通過 |
| 專案、jobs scope、storage、logs、reference audio | 通過 |
| Range／download／trash／音訊刪除靜態紅線 | 通過 |
| WebUI 靜態與呼叫契約 | 通過 |
| 六個 `run_pipeline.py <command> --help` | 全部 exit 0 |
| `python src/run_pipeline.py check` | exit 0；ComfyUI queue 0 |
| 完整 `python -m pytest tests` | 299 collected；296 passed、1 個既有失敗、2 skipped |
| `git diff --check` | 通過 |

唯一失敗仍是進場前 dirty `run_webui.bat` 不含舊測試要求的精確字串 `python -c "import fastapi, uvicorn"`；Phase 4 未修改或提交該檔，也沒有新增失敗。

## 5. 資料與音訊安全

完整測試前後比對 25 個受保護現場檔案的 SHA-256，changed 0：

- `projects.json`、四張核心 CSV、`character_labels.csv`
- `errors.csv`、兩張現行 manifest
- 使用者既有 `run_webui.bat`
- `data/ref_audio/` 內 15 個既有檔案

本輪未啟動生成、未移動或刪除正式音訊、未清 cache、未執行回收站永久刪除，也未修改使用者既有 dirty `data/`、`logs/`、`run_webui.bat`、`scripts/` 或 `.tmp/`。

## 6. 提交

- `f41117b`：`[Refactor-BE0] 凍結後端路由與 OpenAPI 契約`
- `baf3a8e`：`[Refactor-BE1] 建立後端 router 與依賴骨架`
- `13662fc`：`[Refactor-BE2] 拆分後端查詢與生命週期服務`
- `a0c7f8b`：`[Refactor-BE3] 依領域拆分後端路由`
- `b9ec72d`：`[Refactor-BE4] 完整抽出角色生命週期服務`

依任務書 §19.3，本輪在 Phase 4 文件與自動 gate 完成後停止；不開始 Phase 5。
