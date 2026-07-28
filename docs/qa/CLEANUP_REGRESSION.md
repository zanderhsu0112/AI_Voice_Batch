# 系統清理、重構與效能優化回歸報告

日期：2026-07-28  
範圍：Phase 0～8  
結論：自動 gate 無新增失敗；1 個進場前 dirty 啟動檔契約失敗維持不變，2 個 Windows symlink 測試因權限跳過。

## 1. 最終結果

- 基線建立：完成。
- 檔案盤點：完成。
- 低風險清理：完成。
- 前端拆分：完成。
- 後端拆分：完成。
- Pipeline 共用骨架：完成。
- 相容層整理：完成。
- 效能優化：完成。
- 儲存空間盤點：完成。
- 文件整理：完成。

人工瀏覽器 E2E：未測。本執行環境沒有可用 browser session；沒有以自動測試冒充真人操作。

## 2. Pytest

| Gate | collected | passed | failed | skipped |
|---|---:|---:|---:|---:|
| Phase 0 修改前基線 | 283 | 280 | 1 | 2 |
| Phase 3 | 295 | 292 | 1 | 2 |
| Phase 4 | 299 | 296 | 1 | 2 |
| Phase 5～8 最終 | 308 | 305 | 1 | 2 |

最終命令：

```powershell
$env:PYTHONPATH='.;src'
pytest -q --basetemp=.tmp\pytest-phase8-full-20260728b tests
```

唯一失敗：

```text
tests/test_run_webui_bat.py::test_run_webui_finds_common_conda_locations_and_stops_on_failure
```

原因：使用者進場前已修改且尚未提交的 `run_webui.bat` 不含測試凍結字串 `python -c "import fastapi, uvicorn"`。Phase 0 即存在；本任務沒有修改、stage 或回復該檔。

兩個 skipped：

- `test_scan_rejects_symlink_that_resolves_outside_gallery_root`
- `test_audio_download_rejects_symlink_escape`

原因都是目前 Windows 權限不允許建立測試用 symlink；對應白名單／resolve 防護仍有非 symlink 自動測試。

自 Phase 0 後新增 26 個具名 test function，另有參數化案例；涵蓋 storage、文件連結、前端靜態資產、route／OpenAPI、service 邊界、pipeline 骨架、相容層、metadata cache 與定向失效。

## 3. CLI 與診斷

以下全部 exit 0：

- `run_pipeline.py check --help`
- `run_pipeline.py status --help`
- `run_pipeline.py voice-design --help`
- `run_pipeline.py apply-selection --help`
- `run_pipeline.py production --help`
- `run_pipeline.py review --help`
- `batch_voice_design.py --help`
- `batch_generate_from_profile.py --help`
- `clone_preview.py --help`

實際 `python src/run_pipeline.py check` exit 0：

- ComfyUI `127.0.0.1:8000` 可達。
- queue running 0／pending 0。
- 兩份 workflow 存在。
- 三張生成輸入 CSV 通過。
- reference HTTP probe 通過。
- `qwen_tts` 仍缺少，只影響退到 diagnostics 的單句本機冒煙測試；不影響現行 ComfyUI 兩階段生成。

沒有執行 voice-design、production、clone preview 或 test-one-line 實際生成。

## 4. API 與前端契約

- 47 個 method／path／endpoint name（含 WebSocket）順序不變。
- OpenAPI paths：41。
- 完整排序 OpenAPI JSON SHA-256：`706c44876d8429895f78b0a593eafa4956397cf3219eb4cfb2cff3fd506a219f`。
- 11 個前端 JavaScript 檔全部通過 `node --check`。
- 前端載入仍為同源 `/static`，無 CDN、npm、bundler 或 module runtime。
- 文件顯式 Markdown 連結測試通過。

## 5. Pipeline 相容性

已凍結並回歸：

- voice-design 與 production seed。
- candidate／take 檔名。
- 輸出路徑。
- skip-exists。
- `voice_design_manifest.csv`、`production_manifest.csv`、`errors.csv` 欄位與 BOM。
- `@@PROGRESS` 的 run_start／phase／item_done／item_error／run_summary。
- 取消後暫存音訊只移入 `out/trash/`。
- clone preview 不進 production manifest。
- engine request 與 workflow replacement 仍由各階段控制。

## 6. 音訊與工作資料安全

最終 gate 前後聚合 SHA-256：

| 集合 | 檔案 | bytes | gate 前 | gate 後 |
|---|---:|---:|---|---|
| 核心 data／logs／labels／run_webui／14 ref WAV | 24 | 12,584,638 | `b5ba7a9…26e99` | `b5ba7a9…26e99` |
| `out/`＋`data/ref_audio/` 全部音訊 | 683 | 98,704,591 | `79c4be44…6d82` | `79c4be44…6d82` |

Phase 1 `files.csv` 所記錄的 3,466 個既有音訊再次逐檔核對：

- missing：0。
- changed：0。
- unreadable：0。

本任務：

- 沒有直接刪除音訊。
- 沒有覆寫音訊。
- 沒有自動搬移 candidate、production、clone preview 或 ref audio。
- 沒有清空回收站。
- 沒有回寫或清除 append-only manifest／errors。
- 沒有 stage 使用者既有 data／logs／音訊／`run_webui.bat`／`scripts/`／`.tmp/`。

## 7. 高風險流程

自動測試通過：

- 回收站移入、列表、部分／完整還原、衝突拒絕與永久清空雙重確認契約。
- 角色 rename dry-run、交易、衝突、rollback、delete／restore 與 project membership。
- storage report 唯讀、cache 非音訊防呆、錯誤寫 `logs/errors.csv`。
- audio path traversal、白名單、Range、download、attachment filename。
- project tree archive／unarchive／move／delete、100 角色收合效能。
- 一般／專家模式共用 state、dirty、顯示名稱與角色生命週期清理。
- 台詞 plan、gallery、removed history placeholder、clone preview 隔離。
- 掃描器損壞音訊略過、有效角色過濾、metadata／hash cache 與定向失效。

## 8. 效能

唯一保留的優化是增量 WAV metadata cache：

| 路徑 | 修改前 warm | 修改後 warm | 改善 |
|---|---:|---:|---:|
| 71 候選 | 0.0475s／71 headers | 0.0233s／0 headers | 50.9% |
| 462 production WAV／448 有效項目 | 2.3545s／462 headers | 0.9994s／0 headers | 57.6% |

前端 request dedupe 與 script virtualization 沒有量測瓶頸證據，因此未加入。

## 9. 清理摘要

- 直接移除檔案：0。
- 歸檔任務書：1，`AUDITION_UX_TASKS.md` 移至 `docs/archive/tasks/`。
- 新增 ignore 類別：Python／pytest／typing／coverage cache、`.tmp/`、IDE／OS、`.scan_cache.json`、Omega `node_modules`。
- 移除未使用函式：0；沒有候選達到高信心十項條件。
- 保留相容項：`character_labels.csv`、8 個 legacy hash、`stub_api_engine` 範本、review CLI、test-one-line diagnostics。
- 未處理高風險候選：`wait_for_prompt`、`refreshCharacterLabelViews`、兩個 wizard singular CSS selectors、Omega repository 邊界。

## 10. 未處理與人工項目

| 項目 | 原因／風險 | 建議 |
|---|---|---|
| Browser A～H 人工 E2E | 無可用 session；鍵盤、播放、下載位置選擇器與視覺 diff 無法由 pytest 完全替代 | 下一次有 Chrome／Edge session 時依各 QA 文件勾選 |
| `run_webui.bat` 契約失敗 | 使用者既有 dirty 修改，無權擅自覆蓋 | 使用者決定保留新 launcher 語意並更新測試，或恢復測試要求 |
| `qwen_tts` | 只供退役本機單句 diagnostics | 若仍需要 `test_one_line.py` 再安裝；現行 ComfyUI 不需要 |
| 3 組 dead-code 候選 | 無人工 E2E、可能有外部 import／runtime DOM 用途 | 下一版本一候選一 commit |
| 58 個未選候選 | 可回收 6.400 MiB，但全部不到一天 | 先人工定音／驗貨，再經 UI 回收站 |
| 2 個無 profile ref | 無引用不是刪除證據 | 顯示角色 impact 後才允許 UI 回收 |
| 回收站 115 個暫存 FLAC | 永久清空不可復原 | 使用者在 WebUI 審閱後雙重確認 |

## 11. Git

本任務沒有 push。Phase 0～8 每個主要階段都有獨立 commit，可用 `git revert <commit>` 個別回復；沒有使用 destructive reset。

非本任務既有修改維持未 stage，詳見最終 `git status --short` 與 `WEBUI_PROGRESS.md`。
