# 系統清理、重構與效能優化：Phase 0 不可退化基線

> 建立日期：2026-07-28
> 基線 commit：`21db27f`
> 作業系統：Windows 10 build 26200（專案使用情境為 Windows 11）
> Python：3.10.0
> Node.js：24.16.0
> 執行範圍：清理任務第一輪 Phase 0；不清理、不搬移、不刪除、不重構

## 1. 執行邊界

本文件是後續 Phase 2～8 的不可退化基線。第一輪依任務書 §19 只執行 Phase 0～1；Phase 2 以上只做證據與精確計畫，不實作。

本輪開始前已有下列使用者工作內容，全部視為受保護現場，不納入任務提交：

- 已修改：`data/projects.json`
- 已修改：四張核心 CSV
- 已修改：`logs/errors.csv`、兩張現行 manifest
- 已修改：`run_webui.bat`
- 未追蹤：`.tmp/`、`data/character_labels.csv`、`data/ref_audio/*.wav`、`scripts/`
- repository 根目錄另有兩個目前無權讀取的 `pytest-cache-files-*` 目錄

基線量測只執行讀取、測試暫存、可再生 hash cache 更新與既有 `check` 探測；未啟動生成、未搬移或刪除音訊、未清空回收站、未修改工作 CSV／manifest／errors。

## 2. 現行架構圖

```text
桌面入口
run_webui.bat
  └─ src/webui_app.py
       └─ Uvicorn / FastAPI
            └─ src/webui/app.py（47 條宣告路由；目前 2,015 行）
                 ├─ csv_store / settings / security
                 ├─ projects / character_rename
                 ├─ scan / storage / trash / ref_audio
                 ├─ jobs
                 └─ run_pipeline、engines

Web 前端
webui/index.html（493,018 bytes；10,638 行）
  ├─ HTML：276 個 id 字面值
  ├─ CSS：約 536 組規則
  └─ JavaScript：316 個具名函式、64 個 fetch 字面呼叫

CLI 入口
run_pipeline.bat
  └─ src/run_pipeline.py
       ├─ check / status
       ├─ voice-design ── batch_voice_design.py
       ├─ apply-selection
       ├─ production ──── batch_generate_from_profile.py
       └─ review

生成抽象
batch scripts / clone_preview
  └─ engines registry
       ├─ qwen3_comfy
       ├─ comfy_workflow
       └─ stub_api_engine
            └─ comfy_client ── ComfyUI HTTP + WebSocket
```

目前可維護性熱點：

| 檔案 | 現況 | Phase 0 判定 |
|---|---:|---|
| `webui/index.html` | 493,018 bytes／10,638 行 | 巨型單檔；符合 Phase 3 拆分候選，但本輪不可動 |
| `src/webui/app.py` | 86,112 bytes／2,015 行 | 47 條路由及大量 service 邏輯混合；符合 Phase 4 候選 |
| `src/run_pipeline.py` | 35,427 bytes | CLI、doctor、selection、review 混合 |
| `src/webui/scan.py` | 28,539 bytes | production 掃描為目前量測瓶頸 |
| `src/webui/projects.py` | 28,446 bytes | 資料層邊界相對清楚；先保留 |
| `src/webui/storage.py` | 28,252 bytes | 盤點與回收編排；音訊移動委派 trash |
| 兩支 batch＋clone preview | 三套進度／CSV append／錯誤骨架相似 | Phase 5 只可在對照測試後抽共用骨架 |

## 3. 現行資料流圖

```text
階段①
data/voice_design.csv
  └─ batch_voice_design
       └─ engine.design_voice
            └─ ComfyUI workflow
                 ├─ out/voice_design_candidates/<角色>/*.wav
                 ├─ logs/voice_design_manifest.csv
                 └─ 失敗 → logs/errors.csv

選音橋接
voice_design_candidates
  └─ data/voice_selection.csv
       └─ apply-selection
            └─ data/voice_profiles.csv

階段②
data/script.csv + data/voice_profiles.csv
  └─ batch_generate_from_profile
       └─ engine.synthesize
            └─ ComfyUI workflow
                 ├─ out/production/<角色>/*.wav
                 ├─ logs/production_manifest.csv
                 └─ 失敗 → logs/errors.csv

Web 顯示
四張核心 CSV
  + projects.json
  + candidate／production scan
  + manifests／errors
  └─ flow、plan、專案樹、音色、台詞、畫廊
```

專案資料邊界：

- `projects.json` 只存 schema version、實體專案顯示資料及單一角色 membership。
- 專案完成度由既有 CSV／flow／磁碟現況即時計算，不寫回 JSON。
- `workspace_context` 只存 UI 選取與偏好，不保存 membership。
- 專案名稱或角色 membership 不進核心 CSV、manifest、WAV 檔名或輸出路徑。

## 4. 前端 state 圖

```text
settings API
  └─ workspaceContext
       ├─ selectedProjectId
       ├─ selectedCharacterId
       ├─ expandedProjectIds
       ├─ sidebarCollapsed / sidebarWidth
       ├─ overviewViewMode
       └─ lastCharacterByProject
              │
              ├─ projectTreeState
              ├─ overview flow / card / list
              ├─ voicesState + auditionState
              ├─ CsvEditor instances + dirty rows
              ├─ productionPlanState
              └─ productionAuditionState + galleryState

全域播放
auditionPlayer（單一 Audio）
  ├─ continuousState
  ├─ waveformPeaksCache
  └─ 候選／畫廊／行內 takes／精靈共用

其他主要 state
engineState
clonePreviewState
characterDeleteState
logState
wizardState
```

選取與 dirty 規則：

- 點專案會清角色；點角色同步其 project。
- 切換頁簽不重設 workspace context。
- CsvEditor row filter 保留原始 row index 與 dirty rows。
- 角色移動保持同一角色內容，不重讀 CSV 覆蓋草稿。
- 一般資料載入以 `loaded`／`loading`／`force` 防重，但尚無全域 request dedupe。
- `fetch()` 字面呼叫共 64 處，Phase 1 需建立 API 前端呼叫圖，不能直接判定為重複請求。

## 5. API 路由基線

`src/webui/app.py` 共有 47 條宣告路由，endpoint path 不得因重構改變。

### 5.1 首頁、健康與專案

- `GET /`
- `GET /api/check`
- `GET /api/projects`
- `POST /api/projects`
- `PATCH /api/projects/{project_id}`
- `POST /api/projects/{project_id}/archive`
- `POST /api/projects/{project_id}/unarchive`
- `DELETE /api/projects/{project_id}`
- `POST /api/projects/move-character`

### 5.2 CSV、角色與選音

- `GET /api/csv/{name}`
- `PUT /api/csv/{name}`
- `GET /api/character-labels`
- `PUT /api/character/{name}/display-name`
- `POST /api/selection/ensure`
- `POST /api/selection/apply`
- `GET /api/production/plan`
- `GET /api/character/{name}/impact`
- `POST /api/character/{name}/delete`

### 5.3 回收站、紀錄與設定

- `POST /api/trash/{batch_id}/restore`
- `GET /api/trash`
- `POST /api/trash/{batch_id}/purge`
- `POST /api/trash/clear`
- `POST /api/audio/trash`
- `GET /api/logs/{name}`
- `GET /api/settings`
- `PUT /api/settings`
- `GET /api/engines`
- `POST /api/engines/active`

### 5.4 參考音檔與機器設定

- `GET /api/audio-files`
- `POST /api/ref_audio/upload`
- `POST /api/profile/from_ref`
- `GET /api/app-config`
- `PUT /api/app-config`
- `POST /api/app-config/test`
- `POST /api/os/open-folder`

### 5.5 任務、掃描、儲存與音訊

- `POST /api/jobs`
- `GET /api/jobs/current`
- `POST /api/jobs/current/cancel`
- `WS /ws/jobs`
- `GET /api/scan/candidates`
- `GET /api/scan/production`
- `GET /api/storage/report`
- `POST /api/storage/reclaim/caches`
- `POST /api/storage/reclaim/candidates`
- `POST /api/storage/reclaim/clone-previews`
- `GET /api/audio`
- `GET /api/audio/download`

## 6. Python import 關係

```text
app_config
  ├─ comfy_client
  ├─ qwen3_comfy
  ├─ batch scripts / clone_preview
  ├─ run_pipeline
  └─ webui.app

pipeline_common
  ├─ batch scripts / clone_preview
  ├─ engines
  ├─ webui.app / character_rename / scan / ref_audio / trash
  └─ 暫存音訊回收時延遲委派 TrashManager

engines.base
  ├─ qwen3_comfy
  ├─ comfy_workflow
  ├─ stub_api_engine
  └─ engines.registry

webui.app
  ├─ run_pipeline
  └─ csv_store / character_rename / jobs / ref_audio / projects
     / scan / storage / security / settings / trash
```

目前沒有 router package；所有 endpoint closure 都在 `create_app()` 內。Phase 4 必須先鎖 OpenAPI／route 契約，再引入 router dependency，避免形成 circular import。

## 7. 快取與失效關係

| 快取／載入旗標 | Key／內容 | 現行失效 |
|---|---|---|
| `logs/.hash_cache.json` | `絕對路徑|size|mtime_ns → sha256` | scanner 明確 `invalidate_cache()`；rename、delete／restore、音訊 trash 等路由呼叫 |
| `AudioScanner._hash_cache` | 程序內 hash map | 同上；掃描補 hash 後原子寫 cache |
| `projectTreeState.payload` | 專案樹與角色摘要 | CRUD、生命週期；一般 move 局部更新來源／目標 branch |
| `auditionState.loaded` | 候選 scan | 生成、定音、rename、trash／restore 等操作後 force reload |
| `productionAuditionState.loaded` | production scan | production、rename、delete／restore、單檔回收後 force reload |
| `productionPlanState` | script + profile + exists plan | script/profile/engine/production 變更後 reload |
| `waveformPeaksCache` | 音訊 path → decode promise | 程序記憶體；失敗移除；目前未見集中生命週期失效矩陣 |
| CsvEditor | columns、rows、dirty、undo | 明確 load/save；範圍切換只 render filter |

已知風險：

- `AudioScanner` 即使 `with_hash=false` 仍逐檔呼叫 `soundfile.info()`。
- production scan 每次重建全部 462 個 item 與 removed-state 關聯，現場約 2.6 秒。
- 前端各 workspace 以局部 loaded flag 防重，但 64 個 fetch 呼叫尚未統一 in-flight promise。
- cache invalidation 分散在 route closure 與前端操作完成分支，Phase 4／7 前應先形成可測矩陣。

## 8. 音訊生命週期圖

```text
ComfyUI output
  └─ 引擎暫存 wav
       ├─ 長度／header 驗證成功
       │    └─ 不覆寫 rename → 正式 candidate／production／preview 路徑
       └─ 失敗／取消
            └─ TrashManager temporary_audio batch → out/trash/

正式音訊
  ├─ 播放／Range／下載：只讀，路徑須通過 PathSecurity
  ├─ 單檔或角色移除：TrashManager move → out/trash/<batch>/
  ├─ restore：hash／衝突預檢後不覆寫移回
  └─ permanent purge／clear：只允許 src/webui/trash.py，
       且由 UI 雙重確認觸發
```

不可退化：

- 一般程式不得對音訊 `unlink`／`remove`／覆寫開檔。
- role move、project rename 不碰 WAV。
- rename 只用不覆寫搬移，任一步驟失敗需 rollback。
- manifest／errors 不因 trash 或 restore 改寫歷史。

## 9. 角色生命週期圖

```text
建立角色
  └─ 既有 A／B 精靈寫入核心資料
       └─ 若由專案啟動，成功後加入 membership

角色重新命名
  └─ PUT /api/character/{name}/display-name
       └─ CharacterRenamer
            ├─ 預檢角色／路徑／衝突
            ├─ snapshot CSV + projects.json
            ├─ 更新核心／輔助 CSV 與索引
            ├─ 不覆寫搬移 candidate／production WAV
            ├─ 更新 membership
            └─ 任一步失敗：CSV、音訊、membership 全部 rollback

角色刪除
  └─ impact preview → trash batch
       ├─ 完整刪除：移除 membership，metadata 記原 project_id
       └─ 部分刪除：角色仍在核心資料，membership 保留

角色還原
  ├─ 原專案存在：恢復 membership
  ├─ 原專案封存：仍可恢復原 membership
  └─ 原專案不存在：回未分類
```

## 10. 專案樹生命週期圖

```text
projects.json 缺檔
  └─ 建立 version 1 空結構；既有角色自然成為未分類

建立專案
  └─ 穩定 proj_<uuid>，不自動移動角色

專案改名
  └─ 只改 name；project_id、membership、CSV、WAV、manifest 不變

角色移動
  └─ 單次原子 membership 更新
       ├─ target project
       └─ null → 未分類

封存
  └─ membership 保留；一般移動不可選封存目標

刪除
  └─ 只允許空專案

損壞／多重 membership
  └─ 409 阻斷，不靜默清空；回報 issues 與 backups
```

## 11. 自動測試基線

### 11.1 完整 pytest

命令：

```powershell
python -m pytest tests --basetemp=.tmp\cleanup-p0-baseline
```

結果：

| 項目 | 數值 |
|---|---:|
| 收集 | 283 |
| Passed | 280 |
| Failed | 1 |
| Skipped | 2 |
| Pytest 內部時間 | 51.45 秒 |
| 外層總時間 | 52.492 秒 |

唯一失敗：

`tests/test_run_webui_bat.py::test_run_webui_finds_common_conda_locations_and_stops_on_failure`

原因是使用者既有未提交的 `run_webui.bat` 將依賴探測改成含 `websockets`，不再包含測試要求的精確字串 `python -c "import fastapi, uvicorn"`。這是修改前既有失敗，本輪不修、不覆蓋該檔。

兩個 skip：

- Windows 路徑／Range 相關環境條件既有 skip
- scan 的環境條件既有 skip

### 11.2 CLI、startup 與健康檢查

- `check --help`：exit 0
- `status --help`：exit 0
- `voice-design --help`：exit 0
- `apply-selection --help`：exit 0
- `production --help`：exit 0
- `review --help`：exit 0
- `cmd /c run_pipeline.bat check`：exit 0
- FastAPI `create_app()`：成功，runtime route count 48
- 宣告 route decorators：47
- ComfyUI：`127.0.0.1:8000` 可達，queue running 0／pending 0
- workflow、三張生成輸入 CSV、ffmpeg、FastAPI、Uvicorn、soundfile、websocket、torch：通過
- `qwen_tts`：缺少，只影響已退役生成主線之外的既有本機單句冒煙工具
- `config/app_config.json`：未建立，使用內建預設

`check` 現場資料量：

- candidate WAV：81
- production WAV：462
- clone preview WAV：0
- voice manifest：590 generated／4304 skipped
- production manifest：468 generated／6839 skipped
- errors：125

### 11.3 靜態與安全基線

完整 pytest 已涵蓋：

- Python import／主要 API startup
- 內嵌 JavaScript Node syntax
- 無外部 CDN 的單檔前端
- 音訊直接刪除紅線
- project store／tree／scope／100 角色
- rename rollback
- delete／restore
- download／Range／路徑白名單
- trash／storage
- jobs／progress JSON
- pipeline filename／seed

## 12. 人工 E2E 基線

狀態：**未測**。

2026-07-28 已依 Browser 技能嘗試連線，runtime 回報 0 個可用 browser session。沒有使用其他瀏覽器控制方式，也沒有以自動測試代填人工操作。

待實機項目維持任務書 §3.3 的 22 項：專案 CRUD／封存、角色新增／移動／復原／rename／delete／restore、音色一般／專家、候選／定音、ref upload、clone preview、台詞／plan、行內 takes、畫廊、下載、trash、窄版、鍵盤及跨頁 selection。

## 13. 效能基線

### 13.1 測試方法

- API：FastAPI TestClient，同一程序、現場資料、每項 7 samples。
- `with_hash=true`：每項 3 samples，沿用現有 `logs/.hash_cache.json`；這是 UI 實際使用路徑。
- 冷啟動：每次新 Python process import `webui.app` 並呼叫 `create_app()`，7 samples。
- 熱啟動：同一程序重建 app，9 samples。
- 大量資料：非音訊合成資料，100 角色；500 台詞 × 2 takes＝1000 takes，21 samples。
- 所有數值為單機基線，只用於同一環境的前後相對比較。

### 13.2 結果

| 項目 | 資料量／cache | 平均 | 中位數 | 最大 |
|---|---|---:|---:|---:|
| WebUI 冷啟動近似 | 新 Python process | 885.240ms | 869.434ms | 959.079ms |
| `create_app()` 熱建立 | 同一 process | 28.384ms | 24.428ms | 61.718ms |
| `GET /api/projects` | 現場角色／專案 | 98.343ms | 97.278ms | 104.822ms |
| `GET /api/production/plan` | 現場資料；回應 91,697 bytes | 43.226ms | 42.069ms | 51.183ms |
| candidate scan | 81 WAV；`with_hash=false` | 94.823ms | 94.378ms | 101.154ms |
| candidate scan | 81 WAV；`with_hash=true` warm cache | 100.180ms | 89.837ms | 123.709ms |
| production scan | 462 WAV；`with_hash=false` | 2,593.171ms | 2,555.004ms | 2,686.670ms |
| production scan | 462 WAV；`with_hash=true` warm cache | 2,609.965ms | 2,531.251ms | 2,826.408ms |
| project summary | 100 角色合成資料 | 1.901ms | 1.681ms | 3.012ms |
| project tree 純字串 render | 收合 0 子列／展開 100 子列 | ≤1ms | — | ≤1ms |
| production plan | 500 台詞／1000 takes | 64.569ms | 63.893ms | 73.567ms |

### 13.3 尚無法可靠量測的瀏覽器項目

下列項目需要實際 DOM、layout、paint、scroll 與 audio 行為；目前無 browser session，故不以 Node 純函式冒充：

- 專案樹首次 DOM render
- 切換專案／角色的互動到穩定畫面時間
- 台詞表 500 列首次 DOM render
- 畫廊 1,000 takes 首屏 render
- 左欄搜尋包含 paint 的延遲
- 卡片／清單切換包含 layout 的延遲
- 冷／熱瀏覽器載入

Phase 7 前應在同一瀏覽器、相同 viewport、停用外掛干擾的條件下補 Performance API 或 user timing 基線。

### 13.4 初步瓶頸判定

有量測證據的第一優先瓶頸是 production scan：

- 462 WAV 時平均約 2.61 秒。
- `with_hash=false` 與 warm `with_hash=true` 幾乎相同，表示主要成本不是 sha256，而較可能是逐檔 `soundfile.info()`、路徑安全 resolve、removed-state／CSV 關聯或整體資料組裝。
- 不能直接假設增量 hash cache 就能改善；Phase 7 應拆解 profile 各子步驟，再決定是否加入 metadata cache。

不構成目前瓶頸：

- 100 角色 backend summary 約 1.9ms。
- 500 lines／1000 takes plan 約 65ms。
- project tree 100 角色純 render 小於 Date.now 1ms 解析度。

## 14. 清理前不可退化清單

後續每個 commit 都必須確認：

1. ComfyUI 兩階段生成仍是唯一正式管線。
2. CLI 六指令 path、參數與核心語意不變。
3. seed、檔名、output path、skip-exists 不變。
4. manifest／errors schema 與 append-only 歷史不變。
5. 四張核心 CSV schema 與 utf-8-sig 不變。
6. `projects.json` version 1 與單一 membership 不變。
7. workspace context schema 與跨頁選取不變。
8. project／character tree CRUD、搜尋、鍵盤、窄版不變。
9. 角色移動不改 WAV／CSV／manifest。
10. 角色 rename 全交易與 membership rollback 不變。
11. 角色 delete／restore、原 project metadata 與 fallback 不變。
12. 一般／專家模式及 dirty state 不變。
13. 候選播放、定音、ref upload、clone preview 不變。
14. 台詞新增／貼上／line ID／plan／inline takes 不變。
15. 畫廊 filter、waveform、seek、continuous play 不變。
16. audio download、Range 206 與 path whitelist 不變。
17. 音訊移除只進 `out/trash/`。
18. permanent purge／clear 只在 `src/webui/trash.py` 的 UI 雙確認路徑。
19. 任何音訊寫入都不得覆蓋既有檔。
20. candidate／production／preview／ref audio 不因清理被搬移。
21. WebUI 只綁 `127.0.0.1`。
22. 前端無外部 CDN，離線可載入。
23. OpenAPI endpoint path、status 與 response shape 不變。
24. progress JSON 核心事件與欄位不變。
25. doctor/check 的安全驗證不得因效能被省略。
26. `omega-control-room` 在人工裁決前不搬移。
27. `character_labels.csv` 在相容性調查前不刪除。
28. `stub_api_engine.py` 在引用與 roadmap 調查前不刪除。
29. 歷史 v1/v2 音訊與 manifest 不刪除。
30. 使用者本輪開始前的 dirty／untracked 內容不覆蓋、不還原、不提交。

## 15. 現行已知問題與 Phase 1 調查重點

| 項目 | 證據 | Phase 0 處置 |
|---|---|---|
| `run_webui.bat` 契約測試 1 fail | 基線完整 pytest | 保留既有失敗，不修改使用者檔 |
| production scan 約 2.61 秒 | 462 WAV、7+3 samples | Phase 7 優先 profile；本輪不優化 |
| `webui/index.html` 巨型單檔 | 10,638 行、316 functions | Phase 3 分拆候選；先建立引用表 |
| `app.py` 巨型路由檔 | 2,015 行、47 routes | Phase 4 router/service 候選 |
| pipeline 重複骨架 | 三支腳本各有 progress／CSV append／errors | Phase 5 先做協議對照測試 |
| 全域 fetch 分散 | 64 個 fetch 字面呼叫 | Phase 1 建立 API 呼叫圖 |
| cache invalidation 分散 | route closure＋前端完成分支 | Phase 1 建矩陣，不先合併 |
| 根目錄文件多且歷史混雜 | 現行與歷史任務書同層 | Phase 2 候選；先查斷鏈與權威關係 |
| `omega-control-room` 獨立性 | Overview 聲稱無程式相依 | Phase 1 以 import／文件／測試證據確認 |
| `character_labels.csv` 相容層 | 現場未追蹤且 rename repair 可能讀取 | 高風險，不得直接移除 |
| `stub_api_engine.py` | 有 registry／文件／測試可能引用 | 先分類，不直接移除 |
| 根目錄不可讀 pytest cache dirs | `rg`／git status warning | inventory 明列 inaccessible，不繞過或刪除 |

Phase 0 結論：系統功能基線可重現，唯一既有測試失敗已隔離；目前最值得後續優化的是 production scan，而前後端拆分必須先完成 Phase 1 的引用證據，不能直接搬檔。
