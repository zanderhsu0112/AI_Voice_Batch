# 系統清理、重構與效能優化：Phase 1 完整盤點與風險報告

> 建立日期：2026-07-28
> 盤點基線：Phase 0 commit `f40d883`
> 執行範圍：任務書 §19 第一輪 Phase 1
> 行動限制：只盤點、分類、分析與規劃；不清理、不搬移、不刪除、不重構

## 1. 結論

Phase 1 已對目前可讀工作樹建立逐檔案清冊、SHA-256、Git 狀態、用途分類、重複群組、Python import、FastAPI route、JavaScript 函式、CSS selector、文件引用與測試直接證據。

目前沒有任何項目同時滿足「可直接刪除」的高信心門檻：

- 高信心可刪除程式／資產：**0**
- 中信心待審候選：**3**
- 已確認應保留或需正式 deprecate 的相容項：**5 類**
- 可重新產生但本輪不刪除：測試暫存、cache、兩份 review HTML 等
- 受音訊紅線保護：所有 `.wav`／`.flac`／`.mp3`／`.m4a`／`.ogg`／`.aac`，即使位於 `.tmp/` 或被 Git 忽略，也不得由一般清理直接刪除

最大的即時風險不是磁碟容量，而是：

1. `.tmp/` 佔盤點檔案絕大多數，且其中含 2,783 個音訊檔，不能把「暫存」直接等同「可刪除」。
2. `webui/index.html` 與 `src/webui/app.py` 是巨型邊界，拆分前缺少真實 Browser E2E。
3. `src/webui/storage.py` 沒有直接測試證據，卻位於容量盤點與清理路徑。
4. production scan 基線約 2.61 秒；關閉 hash 仍慢，不能直接以「hash cache」作為未量測的效能修正。
5. 工作樹已有使用者修改與未追蹤音訊，任何廣域清理、stage 或 reset 都可能破壞現場。

因此本文件建議：**人工核准後才進入 Phase 2；Phase 2 仍只做低風險治理，不處理任何音訊實體。**

## 2. 盤點方法與完整性

盤點工具：`tools/cleanup_inventory.py`

對每個可讀檔案記錄：

- repository 相對路徑
- 副檔名與文字／二進位判定
- byte size、mtime、SHA-256
- Git tracked／untracked／ignored 與 porcelain 狀態
- A／B／C／D／F 分類
- 是否為音訊、是否可重新產生、分類理由

靜態關係分析包括：

- Python AST import 與主要執行入口
- FastAPI method／route、前端字面呼叫與測試路徑證據
- JavaScript 具名函式定義、呼叫與 HTML／事件字串證據
- CSS selector 在 HTML／JavaScript 中的字面證據
- Markdown backtick／link target 靜態檢查
- source module 與 tests 的直接引用圖

### 2.1 完整性範圍

| 項目 | 結果 |
|---|---:|
| 已掃描可讀檔案 | 12,298 |
| ignored | 3,681 |
| 已計算 SHA-256 | 12,298 |
| ≥ 1 MiB 檔案 | 4 |
| exact duplicate groups | 580 |
| duplicate group 內檔案 | 9,841 |

tracked／untracked 數是盤點執行瞬間的 Git index 狀態，Phase 1 staging 後必然改變，因此以 `reports/cleanup_inventory/summary.json` 為單一來源，不在本文件複製。

這是「目前可讀工作樹 100%」清冊，不把無法讀取或刻意排除的範圍假裝成已完成：

- `.git/**`：Git 內部 metadata，不屬於產品檔案盤點。
- `reports/cleanup_inventory/**`：排除報表本身，避免每次輸出改變自己的 hash 與檔案數。
- `pytest-cache-files-43hnuqwf/`、`pytest-cache-files-rn08x0jt/`：Windows 回報 access denied；Git 與 filesystem 掃描均記錄 warning。

若人工要求把兩個 access-denied 目錄納入，應先在作業系統層確認擁有者與權限，再重跑盤點；不得用取得權限為理由直接刪除。

### 2.2 可重現性

```powershell
python tools/cleanup_inventory.py
```

工具只讀取 repository 與 Git metadata，寫入 `reports/cleanup_inventory/`；不修改資料 CSV、manifest、errors、設定、音訊或輸出。報表 CSV 使用 UTF-8 BOM，便於 Windows Excel 開啟。

## 3. 分類結果

| 分類 | 檔案數 | 定義 | 目前處置 |
|---|---:|---|---|
| A. 現行核心 | 3,720 | 執行碼、測試、工作資料、設定、現行輸出或受保護音訊 | 保留 |
| B. 可重新產生 | 8,543 | cache、非音訊測試暫存、編譯產物或可重建報表 | 只列候選，本輪不刪 |
| C. 歷史與稽核 | 6 | archive、backup、歷史任務或稽核證據 | 保留至 retention 決策 |
| D. 機器專屬 | 1 | 本機 IDE／環境型檔案 | Phase 2 僅調整 ignore |
| E. 高信心未使用 | 0 | 必須滿足任務書全部刪除證據 | 無 |
| F. 不可判定 | 28 | 獨立子專案或需要產品決策 | 保留並審核 |

`.tmp/` 內有 11,229 個已掃描檔案，其中 2,783 個音訊已優先列為 A 類「受保護音訊」，其餘 8,446 個才是 B 類。排除 `.tmp/` 後：

| 分類 | 檔案數 |
|---|---:|
| A | 937 |
| B | 97 |
| C | 6 |
| D | 1 |
| F | 28 |

tracked 檔案則為 A 96、C 6、F 27。這表示「repository 正式內容」沒有大量可直接刪除物；容量噪音主要來自本機測試現場。

## 4. 容量、重複與產物

### 4.1 大檔案

| 檔案 | Bytes | 判定 |
|---|---:|---|
| `logs/voice_design_manifest.csv` | 6,278,886 | 現行階段①稽核資料，不動 |
| `data/backups/aux_logs_voice_design_manifest_*.csv` | 3,423,002 | backup／歷史稽核，依 retention 決策 |
| `logs/production_manifest.csv` | 2,395,248 | 現行階段②稽核資料，不動 |
| `data/backups/aux_logs_production_manifest_*.csv` | 1,675,462 | backup／歷史稽核，依 retention 決策 |

現有 storage reporter 讀取結果：

| 類別 | Bytes | 檔案數 |
|---|---:|---:|
| 核心 CSV | 32,806 | — |
| logs | 8,921,918 | — |
| trash | 10,061,198 | 116 |
| voice-design candidates | 9,135,084 | 81 |
| clone preview | 18,279 | 1 |
| reference audio | 3,627,324 | 14 |
| production | 74,954,860 | 463 |
| caches | 1,453,578 | 89 |
| backups | 5,650,361 | 153 |
| out 其他 | 1,222,477 | — |

報告所稱約 11.5 MB「立即可釋放」只是容量建議值，**不是本輪授權**。其中任何音訊都只能由既有 Phase D 回收站流程移入 `out/trash/`；永久刪除仍只可經 UI 雙重確認。

### 4.2 重複檔案

580 個 exact-hash duplicate groups 中，絕大多數來自 `.tmp/` 的測試 fixture。排除 `.tmp/` 後只有 17 個 duplicate rows，且沒有可證明安全的重複音訊。

重複 hash 只能證明內容相同，不能證明兩個路徑語意相同。manifest、backup、fixture、輸出與使用者匯入檔即使 byte-identical，也不可直接去重或硬連結。

### 4.3 已忽略／可重新產生項

- `out/production/index.html`
- `out/voice_design_candidates/index.html`
- Python／pytest cache
- `.tmp/` 內非音訊測試產物

兩份 HTML 可由 `review` CLI 重建，且目前已 ignored；Phase 2 可文件化其重建方式。本輪不刪除。

## 5. 引用與邊界分析

完整明細：

- `reports/cleanup_inventory/python_imports.md`
- `reports/cleanup_inventory/api_routes.md`
- `reports/cleanup_inventory/js_references.md`
- `reports/cleanup_inventory/css_references.md`
- `reports/cleanup_inventory/docs_links.md`
- `reports/cleanup_inventory/test_coverage_map.md`
- `reports/cleanup_inventory/dead_code_candidates.md`

### 5.1 Python

- 28 個 `src/**/*.py` 都能以 AST 解析。
- 主入口清楚：Web UI、六個 CLI 子指令、兩階段生成、clone preview。
- `src/comfy_client.py::wait_for_prompt` 只找到定義，無 repository 內 call／import／route／CLI／文件證據；列為 DC-01 中信心候選。
- `StubApiEngine` 未進 runtime registry，但它是 `docs/ADDING_ENGINES.md` 的正式引擎範本，且安全測試直接掃描；保留。
- `src/test_one_line.py` 目前缺 `qwen_tts`，但 AGENTS、SETUP、jobs 與工具入口仍把它當本機診斷；保留或正式標示 diagnostics，不以缺套件判死碼。

### 5.2 FastAPI

- source 有 47 條宣告 route；runtime 加上 framework schema 共 48 條。
- 前端使用到的 API 都能找到 route。
- WebSocket／根頁的靜態 fetch 數不是有意義的使用判準。
- `/api/storage` 在前端有使用證據，但 `src/webui/storage.py` 與 storage endpoints 找不到直接 tests；這是 Phase 2/4 前必補的測試缺口。
- Phase 4 拆 router 前必須凍結 OpenAPI method／path／status／response 契約。

### 5.3 JavaScript

靜態報表初步列出 18 個零 call 函式；人工複核後：

- 17 個其實是 `CsvEditor` 的 renderer／callback 等函式值，不能視為死碼。
- `refreshCharacterLabelViews` 只剩定義，列 DC-02 中信心候選。
- `$`、事件 handler、callback、DOM delegation 會使 regex 低估；不能單憑 call count 刪除。

### 5.4 CSS

初步零 HTML 字面命中的 selector 有：

- `.toast`、`.toast > span`、`.toast .toast-action`
- `.wizard-candidate`、`.wizard-candidate-head`
- `.project-drag-ghost`

人工複核：

- `toast-action` 與 `project-drag-ghost` 由 JavaScript `className` 動態建立，保留。
- plural `.wizard-candidates` 正在使用。
- singular `.wizard-candidate`／`.wizard-candidate-head` 無靜態建立證據，列 DC-03 中信心候選。

### 5.5 文件

靜態 link 報表中的多個「missing」其實是：

- AGENTS 中以 backtick 提及的歷史檔名，不是 Markdown hyperlink。
- 本任務書在 Downloads 的外部來源路徑。
- `omega-control-room` 文件以該子專案根目錄為相對基準。

目前未證實正式 Markdown hyperlink 已損壞。Phase 2 建立 `README.md` 與 `docs/INDEX.md` 時，應加入真正的 link checker，再決定 archive 搬移。

### 5.6 `omega-control-room/`

它有 27 個 tracked 檔案、自有 `package.json`、TypeScript／Vitest 設定與資料規則；主 `src`、API、CLI、tests 沒有依賴它，Overview 也明稱獨立子專案。

判定：不是死碼，而是 repository 邊界不清，歸 F 類。第一輪保持原位；Phase 2 先標示不屬主程式測試範圍。是否拆為獨立 repository、submodule 或 `_incubator/` 必須由人工決策。

## 6. 死碼候選與相容決策

| ID | 候選 | 信心 | 本輪決策 |
|---|---|---|---|
| DC-01 | `wait_for_prompt` | 中 | 保留，待外部 API 決策與模擬測試 |
| DC-02 | `refreshCharacterLabelViews` | 中 | 保留，待 rename surface 行為測試與 Browser E2E |
| DC-03 | singular wizard CSS 兩項 | 中 | 保留，待 A／B 精靈 DOM／視覺 E2E |

下列項目不可直接刪除：

- `StubApiEngine`：正式開發範本。
- `data/character_labels.csv` 與 alias compatibility：API、rename、delete／restore、測試仍依賴。
- `LEGACY_TABS`：Overview 承諾舊 URL hash 相容。
- `review` CLI：正式入口；輸出 HTML 才是可重建產物。
- `src/test_one_line.py`：人工診斷入口。
- `omega-control-room/`：獨立子專案，不是死碼。

未來任何候選必須一項一 commit，完整測試與 Browser E2E 後才能升為高信心；回復方式一律 `git revert`，不用 destructive reset。

## 7. 風險登錄

| 風險 | 等級 | 證據 | 控制措施 |
|---|---|---|---|
| 暫存清理誤刪音訊 | Critical | `.tmp/` 有 2,783 個音訊檔 | ignore 與 delete 分離；一般清理永不處理音訊 |
| 使用者工作被混入 commit | Critical | data、logs、run_webui、scripts、ref audio 已 dirty | 明確 path staging；每次 commit 前審查 staged diff |
| 前端拆分破壞全域初始化順序 | High | 10,638 行單頁、316 函式、無 Browser session | 先加 static route 與載入測試；ordered classic scripts；人工 E2E 門檻 |
| router 拆分改變 API 契約 | High | `app.py` 有 47 宣告 route | OpenAPI snapshot、status／response contract、逐 router commit |
| storage 清理路徑缺測試 | High | storage module 直接測試數 0 | Phase 2 先補報告與拒絕音訊測試，才允許搬 service |
| pipeline 抽象改變 manifest／errors | High | 三條生成骨架類似但欄位／階段語意不同 | golden tests；先抽 append/event，再逐責任分離 |
| 錯誤的效能假設 | Medium | production scan hash off/on 都約 2.6 秒 | 分段 profiler；相同資料前後比較；無改善即 revert |
| 文件歸檔破壞現行權威鏈 | Medium | AGENTS 指定多份 root task 文件 | 建 authority map；同步連結與 AGENTS；不批次搬移 |
| 子專案誤判死碼 | Medium | omega 不被主程式引用但自成專案 | 人工決定 repository 邊界；先跑其 own test/build |
| 靜態引用漏掉動態使用 | Medium | callback／className 已出現假陽性 | 靜態結果只列候選；DOM／route／人工流程交叉驗證 |
| access-denied 造成盤點盲區 | Low | 兩個 pytest-cache-files 目錄 | 保留 warning；必要時先做權限與擁有者稽核 |

## 8. Phase 2～8 精確執行計畫

下列全部是待核准計畫，不代表已授權執行。

### Phase 2：低風險治理與文件

1. 補 storage reporter／`/api/storage` 測試：分類、容量、不可刪音訊、路徑越界拒絕、失敗紀錄。
2. `.gitignore` 只加入 `.pytest_cache/`、`.mypy_cache/`、`.ruff_cache/`、`.coverage`、`htmlcov/`、`.tmp/` 等機器產物規則。
3. 明確註記：ignore 不等於可刪；`.tmp/` 音訊永不由一般 cleanup 清除。
4. 建立 `README.md` 與 `docs/INDEX.md`，列出現行權威文件、歷史 archive、兩階段管線、Web／CLI 入口、review HTML 重建方式。
5. 先建立文件 authority map，再逐一評估歷史文件；`PLATFORM_TASKS.md`、`CHARACTER_LIFECYCLE_TASKS.md`、`STORAGE_TASKS.md`、`UX_AUDIT_TASKS.md` 依 AGENTS 留在 root。
6. `omega-control-room/` 先標為獨立、非主 tests 範圍；等人工選擇拆 repo／submodule／`_incubator/` 才搬。
7. 不刪 cache、不清 `.tmp/`、不回收音訊、不修改現行資料。

提交建議：

- `[Cleanup-P2A] 補齊 storage 盤點安全測試`
- `[Cleanup-P2B] 收斂機器產物忽略規則`
- `[Cleanup-P2C] 建立文件索引與權威地圖`

### Phase 3：前端拆分

前置條件：Browser runtime 可用且完成 Phase 0 的主要人工 E2E。現行 app 只以 `FileResponse` 送出 index，沒有 static mount，因此先做 additive local static route。

1. `[Refactor-FE0]` 加本機 `StaticFiles` mount、路徑安全、離線載入與 cache header 測試；不使用 CDN、Google Fonts、npm bundler。
2. `[Refactor-FE1]` 只拆 CSS，建議順序：tokens、base、layout、components、workspaces、responsive；保留 selector 與 cascade order。
3. `[Refactor-FE2]` 拆為 ordered classic scripts，避免一次改成 ES module 造成初始化語意改變。
4. JS 邊界建議：api、state/settings、workspace、project-tree、overview、voice、script、gallery、audio、download、jobs、trash、dialogs、keyboard、ui、app bootstrap。
5. 每個 commit 比對 DOM id、global function、event handler、fetch method/path、載入順序、離線行為、窄版與鍵盤流程。
6. 三個死碼候選仍獨立 commit，不和拆檔混做。

### Phase 4：後端路由與 service

1. 凍結 OpenAPI snapshot，以及每條 route 的 method／path／status／response 形狀。
2. 引入 `AppServices`／依賴容器，保留 `create_app()` 目前的測試注入能力。
3. 以 router factory 逐組搬移：projects、characters、csv、audio、gallery、jobs、engines、settings、logs、maintenance。
4. 再抽 service：character lifecycle、production plan、workspace scope、scan/cache、project summary。
5. `app.py` 最終只保留 app 建立、router include、static、lifespan 與全域 handler。
6. 每個 router／service 一個 commit，API snapshot 與全套測試通過才進下一組。

### Phase 5：兩階段生成管線整理

1. 先為 path、seed、workflow request、manifest 欄位、errors、progress event、temporary cleanup 建 golden tests。
2. 先抽 `manifest_writer` 與 `progress_events`，保持階段①／②各自 CSV schema。
3. 再依序抽 `generation_runner`、`output_writer`、`audio_validation`。
4. stage-specific parser、request builder、voice-design／production 規則保持分離。
5. 測試不得啟動真實生成；協議以 fake engine／ComfyUI response fixture 驗證。
6. 任一失敗仍寫 `logs/errors.csv`，成功仍只寫對應 manifest。

### Phase 6：相容與死碼收斂

1. `character_labels.csv` 保留至 migration audit 證明 alias 已完整遷移、空檔可辨識且 rollback 測試完成。
2. `StubApiEngine` 保留，或連同指南與安全測試一起移到 example 位置。
3. `LEGACY_TABS` 先 deprecate／觀察使用量並公告版本，下一版才考慮移除。
4. DC-01／02／03 各自做 removal test、全套測試、Browser E2E，再一候選一 commit。
5. v1／v2 歷史音訊、manifest、errors、backup 不做內容遷移或去重。

### Phase 7：效能優化

1. 先把 production scan 分段量測：glob、resolve／path safety、removed-state、`soundfile.info`、grouping、JSON assembly。
2. 因 hash off/on 都約 2.6 秒，不預設 hash 是瓶頸。
3. 若 metadata I/O 為瓶頸，cache key 使用 relative path＋size＋`mtime_ns`；header 與 hash 分開快取。
4. 建 invalidation matrix：rename、trash、restore、generate、upload、設定切換、專案 scope。
5. 只有 Browser network／timing 證明重複請求時，才加 request dedupe／in-flight reuse。
6. 只有真實 DOM 指標證明需要時，才做 incremental UI／virtualization。
7. 全部使用相同資料做前後比較；未達可觀測改善或增加複雜度者 revert。

### Phase 8：容量建議與最終 QA

1. 只產出容量／回收候選報告，不自動搬移或刪除音訊。
2. candidate、clone preview、reference audio 只提供建議；若使用者決定回收，仍複用 `out/trash/`。
3. 永久刪除仍只存在於 `src/webui/trash.py` 的 UI 雙重確認流程。
4. backup 預設保留 30 份；logs 不加入 rotation，除非有明確 retention 規格與稽核需求。
5. 跑完整 regression、CLI、API contract、offline Web、Browser E2E、效能對照與音訊安全稽核。
6. 完成 `CLEANUP_REGRESSION.md`、`PERFORMANCE_REPORT.md`、`ARCHITECTURE.md` 與最終文件索引；這些依任務書 §19 是後續交付，不在第一輪偽造完成。

## 9. 人工審查門檻

進入 Phase 2 前需要人工確認：

1. 是否核准 Phase 2A～2C 的順序與邊界。
2. 是否接受把 `.tmp/` 加入 `.gitignore`，同時明文禁止用 cache cleanup 刪除其中音訊。
3. `omega-control-room/` 暫留原位，或選擇獨立 repository／submodule／`_incubator/`。
4. root 現行任務書維持原位；歷史文件只在 authority map 完成後逐一歸檔。
5. 三個中信心候選先保留，等 Browser E2E 可用後再審。

在人工核准前，依任務書停止，不執行 Phase 2～8。

## 10. Phase 2 人工審查結果

2026-07-28 使用者指示「繼續完成」，視為核准任務書 §19.2 的第二輪低風險整理；採用 Phase 1 建議的保守預設：

- `.tmp/` 加入 ignore，但不刪除或清空，內含音訊仍受回收站紅線保護。
- `omega-control-room/` 暫留同一 repository，明確排除主 Python／FastAPI／CLI／pytest 範圍。
- 四份由 `AGENTS.md` 指定的現行任務書留在根目錄。
- 已完成的 `AUDITION_UX_TASKS.md` 移入 `docs/archive/tasks/`。
- DC-01～DC-03 三個中信心候選繼續保留，不在 Phase 2 移除。
- 兩份 review HTML 維持 ignored，並以隔離測試證明可重建且不改變來源音訊。

Phase 2 完成後依 §19.2 再次停止；Phase 3 前端拆分須另輪執行。
