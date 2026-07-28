# Phase 3 前端無行為拆分與 QA

> 完成日期：2026-07-28
> 範圍：系統清理／重構任務 Phase 3
> 狀態：實作與自動 gate 完成；人工瀏覽器 E2E 待可用 session
> 邊界：未開始 Phase 4 後端拆分、Phase 5 pipeline 共用骨架或 Phase 6～8 效能工作

## 1. 結果

原本 493,018 bytes、10,638 行的 `webui/index.html` 已縮為 38,915 bytes、667 行的 DOM shell；原 CSS 與 JavaScript 分別搬到 6 與 11 個本機靜態檔。這一輪只搬移連續原始碼區段：

- 不改函式內容、宣告順序或執行順序。
- 不合併盤點時發現的重複函式。
- 不改 DOM ID、class、API endpoint、事件、快捷鍵、localStorage key 或 `webui_config` schema。
- 不改播放、波形、下載、回收站、工作樹、一般／專家模式或台詞編輯行為。
- 不加入 framework、module、CDN、npm、bundler 或 build step。

對應提交：

- `1746b58`：`[Refactor-FE0] 建立本機靜態資產契約`
- `6c1f4d5`：`[Refactor-FE1] 原樣拆分前端 CSS`
- `4943280`：`[Refactor-FE2] 原樣拆分前端 JavaScript`

## 2. 靜態資產邊界

磁碟與 URL 對應：

```text
webui/
├─ index.html
└─ static/
   ├─ css/  ── GET /static/css/<name>.css
   └─ js/   ── GET /static/js/<name>.js
```

任務書的目標樹是示意結構，並允許依現況調整。本專案把資產放在 `webui/static/`，讓 FastAPI 只掛載資產目錄，不把 `webui/` 其他檔案一併暴露。`src/webui/app.py` 以 Starlette `StaticFiles` 提供 `/static`，仍只使用 repository 內檔案。

### 2.1 CSS 載入順序

| 順序 | 檔案 | 原連續區段 |
|---:|---|---|
| 1 | `core.css` | tokens、版面骨架、狀態列、抽屜、基礎卡片 |
| 2 | `workspaces.css` | 音色、總覽、精靈、台詞與就地錯誤 |
| 3 | `jobs-and-tables.css` | 任務抽屜、CSV 表格、紀錄查詢 |
| 4 | `settings.css` | 設定、回收站、儲存空間與工具 |
| 5 | `audio.css` | 成品、候選、播放器與 responsive 規則 |
| 6 | `project-tree.css` | 固定專案／角色樹與窄版抽屜 |

依 HTML 順序串接 6 檔後，跨平台正規化換行的 SHA-256 為：

```text
9a1843da88a3d080f2889482271cc7a8ed87b19e13a6ea5fed9b49376a08d2dc
```

此值與拆分前唯一 `<style>` 內容相同。

### 2.2 JavaScript 載入順序

| 順序 | 檔案 | 原連續區段 |
|---:|---|---|
| 1 | `core.js` | 小工具、角色名稱與基礎快照 |
| 2 | `workspace-context.js` | 專案／角色上下文與工作樹 |
| 3 | `jobs.js` | 全站單一播放停止規則與任務面板 |
| 4 | `settings-tools.js` | 設定、storage、trash、app config、引擎與克隆工具 |
| 5 | `csv-editor.js` | 通用 CSV 編輯器 |
| 6 | `overview.js` | 工作區切換、快捷鍵、健康檢查、總覽與紀錄 |
| 7 | `voice-design.js` | 音色設計頁 |
| 8 | `script-workspace.js` | 台詞、plan、line ID 與行內 takes |
| 9 | `gallery-downloads.js` | 畫廊、take 卡與下載 |
| 10 | `voice-workspace.js` | 候選、共用播放器、定音與 profile |
| 11 | `wizard.js` | 新增角色 A／B 精靈與啟動程序 |

11 檔均為傳統同源 script，沒有改成 ES module；瀏覽器依原順序同步執行。依 HTML 順序串接後的 SHA-256 為：

```text
6b8fef95c4b404d0ea7797eb53c23686740fc0e2847b13de9e8fa0f70ce413ba
```

此值與拆分前唯一 `<script>` 內容相同。具名函式仍為 316 個、`fetch(` 字面呼叫仍為 64 個，因此 API 呼叫、全域符號、事件與 bootstrap 原始碼沒有被重寫。

## 3. 自動驗證

新增 `tests/webui_source.py`，依 `index.html` 宣告順序讀取資產；既有前端契約測試因此仍檢查完整生效來源，不會因拆檔而降低覆蓋。

| 驗證 | 結果 |
|---|---|
| CSS 原始內容與順序 SHA-256 | 通過 |
| JavaScript 原始內容與順序 SHA-256 | 通過 |
| `/static` 本機資產 MIME 與 200 回應 | 通過 |
| `/static/%2e%2e/` 路徑穿越 | 404 |
| 11 個 JS 逐檔 `node --check` | 通過 |
| 合併 JS `node --check` | 通過 |
| 離線規則：無 HTTP(S)、CDN、module、npm、build | 通過 |
| 工作樹、音色一般／專家、台詞、畫廊、下載、回收站、快捷鍵契約 | 54 passed |
| 完整 `python -m pytest tests` | 295 collected；292 passed、1 個既有失敗、2 skipped |
| `git diff --check` | 通過 |

唯一失敗仍是進場前 dirty `run_webui.bat` 不含舊測試要求的精確字串 `python -c "import fastapi, uvicorn"`；Phase 3 未修改該檔，也沒有新增失敗。

## 4. 資料與音訊安全

完整測試前後，下列受保護現場的長度與 SHA-256 全數相同：

- `projects.json`、四張核心 CSV、`character_labels.csv`
- `errors.csv`、兩張現行 manifest
- 使用者既有 `run_webui.bat`

另以 Phase 1 清冊逐檔重算 3,466 個既有音訊 SHA-256：missing 0、changed 0。未啟動 ComfyUI 生成、review、回收站、cache 清理或正式資料寫入。

## 5. 人工 E2E 狀態

Browser 技能已依規則檢查 `http://127.0.0.1:8765/`，但 runtime 回報沒有可用 browser session，故本輪不能誠實宣告人工 E2E 或 UI 截圖通過，也未改用其他瀏覽器控制方式。

待 session 可用後依序驗證：

1. 斷網啟動首頁，Network 僅出現 `/`、`/static/**` 與既有 `/api/**`。
2. 專案樹搜尋、展開、拖放、窄版抽屜與鍵盤焦點。
3. 音色一般／專家模式、候選試聽、A/B、定音與克隆入口。
4. 台詞 dirty 編輯、line ID、plan、生成前阻擋與行內 takes。
5. 畫廊篩選、連續播放、seek、下載 picker 與 fallback。
6. storage、單檔回收、還原、永久刪除雙確認與全域快捷鍵。

人工 E2E 待驗不授權開始 Phase 4；依任務書 §19.3，本輪在 Phase 3 文件與自動 gate 完成後停止。
