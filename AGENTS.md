# Qwen3-TTS 角色語音批次生成器工作規則

- 不覆蓋、不就地刪除任何音訊檔。唯一的刪除路徑＝回收站兩段式：程式僅允許把音訊「移入」`out/trash/`；永久刪除只存在於回收站的「永久刪除／清空」動作，且必須由 UI 雙重確認觸發。除 `src/webui/trash.py` 的清空路徑外，全專案不得對音訊檔使用 `unlink`／`remove`／覆寫開檔。
  - **唯一例外——`.tmp/`（pytest 測試工作區）**：該目錄內的音訊是測試執行期由 `tmp_path` 產生的合成素材，不進 manifest、不屬生成史、不可能是使用者資產，得由 `src/webui/storage.py` 的 `prune_test_workspace()` 直接刪除。此例外**嚴格限於 `.tmp/` 第一層子目錄**，不擴及 `out/`、`data/`、`logs/` 任何路徑；`clear_caches()` 既有的音訊防呆不得因此放寬。
- 所有 Python 程式都要有中文註解。
- 失敗時要寫入 `logs/errors.csv`。
- 成功時要寫入對應 manifest CSV（階段① `logs/voice_design_manifest.csv`、階段② `logs/production_manifest.csv`）。
- 生成一律經 ComfyUI API 的兩階段管線（voice-design → production）；v1 本機直跑已於 v1.2 退役（歷史見 git）。

## 使用方式

安裝依賴：

```powershell
pip install -r requirements.txt
```

Web 控制台（主要入口）：雙擊 `run_webui.bat`。

CLI 總控：

```powershell
run_pipeline.bat {check|voice-design|apply-selection|production|review}
```

測試單句：

```powershell
python src/test_one_line.py
```

回歸測試：

```powershell
python -m pytest tests
```

**不要加 `--basetemp`**——明確指定會停用 `pytest.ini` 的 `tmp_path_retention_count` 輪替，`.tmp/` 會無限累積並拖慢所有走檔案樹的工具。僅在需要保留 QA 證據時才用 `--basetemp=.tmp\<name>`，事後於 WebUI「儲存空間 → 測試工作區」輪替回收。

## Web 控制台增補規則（2026-07 起）

7. 現行規格＝`PROJECT_OVERVIEW.md`（§11 起）＋`PLATFORM_TASKS.md`；全域規則收錄於 `docs/archive/WEBUI_TASKS.md` §6，效力不變。
8. 歷史任務書（v1.0 `WEBUI_TASKS.md`、v1.1 `WEBUI_UX_TASKS.md`）見 `docs/archive/`；對既有檔案的修改範圍以 `PLATFORM_TASKS.md` §4 允許清單為準。
9. 進度、偏差與交接紀錄一律更新 `WEBUI_PROGRESS.md`；每個 Task 完成即 commit（訊息格式 `[T1.4] 摘要`）。
10. 平台化（清理／可攜性／多引擎）任務以 `PLATFORM_TASKS.md` 為準。
11. 角色刪除、參考音檔克隆、UX 精煉任務以 `CHARACTER_LIFECYCLE_TASKS.md` 為準。
12. 儲存空間盤點與安全回收任務以 `STORAGE_TASKS.md` 為準；音訊回收一律複用 Phase D 回收站（移入 `out/trash/`），不新增任何直接刪除音訊的路徑。
13. UX 全流程走查與優化任務以 `UX_AUDIT_TASKS.md` 為準；與 `CHARACTER_LIFECYCLE_TASKS.md` Phase S 重疊者以 Phase S 為準並於 `WEBUI_PROGRESS.md` 註記。
14. 長篇幅台詞與多人對話任務以 `LONGFORM_DIALOGUE_TASKS.md` 為準（調查完成、實作未開始）；其中 `generation.*` 設定鍵的所有權仍屬 `PLATFORM_TASKS.md` §4，該檔只擴充值域、不搬移歸屬。

## Agent skills

### Issue tracker

工作項目採用版本庫內既有任務文件管理，不使用外部 issue tracker 或 `.scratch/`。詳見 `docs/agents/issue-tracker.md`。

### Domain docs

本專案採 single-context 配置：領域詞彙位於根目錄 `CONTEXT.md`，架構決策位於 `docs/adr/`；需要時才建立。詳見 `docs/agents/domain.md`。
