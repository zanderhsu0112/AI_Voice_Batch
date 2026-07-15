# AI_Voice_Batch — Web 控制台 功能規劃與 Claude Code 任務書

> v1.1 UX 改版進行中：UI 規格自 U 系列任務起以 `WEBUI_UX_TASKS.md` §2 為準；本檔 §4–§6 規則繼續有效。

> 目的：把現有 Qwen3-TTS 批次生成系統的**全部功能**整合進單一 HTML 控制台，取代「Excel 改 CSV → 跑 bat → 開靜態 HTML 試聽」的工作流。
> 使用方式：將本檔存到專案根目錄（`D:\AI_Voice_Batch\WEBUI_TASKS.md`），讓 Claude Code 依 §7 的 Phase 順序實作。
> 前置閱讀（必讀）：`PROJECT_OVERVIEW.md`、`AGENTS.md`。
> 版本：v1.0（2026-07-15）

---

## 0. 目標與範圍

**一句話目標**：在本機提供一個「錄音室控制台」風格的單頁 Web UI，涵蓋：四張核心 CSV 的填寫與驗證、兩階段生成的執行與即時進度、候選與成品的試聽選音、紀錄查詢、健康檢查，以及 v1/v2 舊版工具。

**非目標**（明確不做，避免範圍蔓延）：

- 不重寫生成邏輯：所有生成仍由既有 Python 腳本執行，Web 只是編排與呈現。
- 不做多人 / 遠端存取、帳號權限（僅 `127.0.0.1` 本機使用）。
- 不動 `omega-control-room/` 子專案。
- 不做音訊剪輯、降噪等後製功能。

---

## 1. 架構決策（已定案，Claude Code 不需重新評估）

**單頁 HTML（前端）＋ 本機 FastAPI 小伺服器（後端）**，入口 `run_webui.bat`。

為什麼不能是「純 HTML 單檔、完全無伺服器」：

1. 需要寫入 `data/*.csv`（含自動備份）與掃描 `out/` 音檔中繼資料——瀏覽器沙盒做不到穩定的多目錄讀寫。
2. 階段②要把 reference wav 複製進 `~\Documents\ComfyUI\input`，只有本機程式做得到。
3. seed 計算、skip-exists、manifest / errors 記錄等核心邏輯都在 Python，重寫成 JS 會養出兩份需要同步的邏輯。
4. 即時進度需要伺服器端串流子行程輸出。

技術規格：

- 後端：FastAPI + uvicorn（新增依賴），僅綁定 `127.0.0.1`，預設埠 `8765`（避開 ComfyUI 常用的 8000 / 8188 / 8189 / 8190），可用參數覆寫。
- 前端：`webui/index.html` **單一檔案**（CSS / JS 全部內嵌），原生 JavaScript、無建置步驟、**不得引用任何外網資源**（本機可能離線）。
- 執行：`run_webui.bat` ＝ `conda activate qwen3-tts` 後啟動伺服器並自動開瀏覽器。
- 既有 CLI 入口（`run_pipeline.bat` 等）**全部保留且行為不變**；Web UI 是疊加，不是取代。

---

## 2. 功能覆蓋對照（現有能力 → UI 位置）

| 現有能力 | 對應 UI 位置 |
|---|---|
| `check`（連線 / queue / workflow / CSV schema / ref wav / 輸出統計） | 儀表板 |
| 人工編輯 `voice_design.csv` | 「音色設計」分頁表格 |
| `voice-design` 生成候選 | 「音色設計」→ 開始生成（即時進度） |
| `out/voice_design_candidates/index.html` 試聽頁 | 「試聽選音」分頁（波形、鍵盤操作、重複標記） |
| 人工填 `voice_selection.csv` 的 `selected_candidate_path` | 「試聽選音」點卡片即寫入 |
| `apply-selection` → upsert `voice_profiles.csv` | 「試聽選音」→ 套用選音按鈕 |
| 人工編輯 `voice_profiles.csv` | 「角色檔案」分頁 |
| 人工編輯 `script.csv` | 「台詞生成」分頁表格 |
| `production` 正式生成 | 「台詞生成」→ 開始生成（即時進度） |
| `out/production/index.html` 試聽頁 | 「成品試聽」分頁 |
| `review` 重建靜態頁 | 「設定與工具」→ 重建靜態試聽頁 |
| manifest × 3 ＋ `errors.csv` | 「紀錄」分頁（分頁載入、篩選、traceback 展開） |
| `test_one_line.py` 冒煙測試 | 「設定與工具」→ 冒煙測試（完成後行內播放） |
| v1（`characters.csv` ＋ `batch_generate.py`） | 「設定與工具」→ 舊版區（表格編輯＋執行） |
| v2（`batch_generate_comfy.py`） | 「設定與工具」→ 舊版區（執行） |

新增的輔助能力（原系統沒有、為 UX 補上，皆為疊加、不影響既有行為）：

| 新能力 | 說明 |
|---|---|
| CSV 自動備份 | 每次寫入前備份到 `data/backups/`，保留最近 30 份 |
| 剪貼簿貼上匯入 | 從 Excel / 試算表直接貼多列進表格 |
| 生成前預估 | production 前顯示「共 N take、M 個已存在將略過、K 個角色缺 profile」 |
| 任務取消 | 生成中可安全中止（不留半成品） |
| 開啟資料夾 | 一鍵用檔案總管開 `out/`、`data/`、`logs/` |
| （選配 Phase 6）成品定案 | take 星標 → `take_selection.csv` → 匯出 `out/final/` |

---

## 3. 頁面與互動規格

### 3.0 全域殼層

- 左側窄導覽，共 8 個分頁：儀表板／音色設計／試聽選音／角色檔案／台詞生成／成品試聽／紀錄／設定與工具。
- 頂部狀態列：
  - ComfyUI 連線膠囊：綠＝已連線（顯示埠號與 queue 數）、灰＝離線；點擊重新偵測（8000 / 8188 / 8189 / 8190）。
  - 目前任務膠囊：閒置／執行中（顯示百分比）；點擊展開全域任務面板。
- 全域任務面板（右側抽屜）：進度條、統計（已生成／略過／失敗）、即時日誌（等寬字、自動捲動可暫停）、取消按鈕。任何分頁觸發的任務都在這裡呈現。
- Toast 通知（成功／警告／錯誤三色）；破壞性操作（刪列、取消任務、套用選音覆寫既有 profile）一律確認對話框。
- 表格有未儲存變更時：分頁標籤顯示圓點；切換分頁與關閉頁面攔截提醒；`Ctrl+S` 儲存目前表格。

### 3.1 儀表板

- 渲染 `GET /api/check` 的結構化報告：ComfyUI 連線、workflow 檔存在、CSV schema、`voice_profiles` 的 ref wav 存在性、輸出數量與 manifest 統計——每項一張「通過／警告／失敗」卡片，失敗卡片附「怎麼修」的具體文案（例如 ref wav 缺檔 → 「到試聽選音重新選音，或到角色檔案修正路徑」）。
- **流程訊號條**（本站簽名元素，見 §3.9）：①音色設計 → 選音 → 套用 → ②正式生成，四段 LED 分段條顯示各階段完成度與計數（例：「獅鷲獸：30 候選／未選音」），點擊跳到對應分頁。
- 最近 5 筆 errors 摘要，連到紀錄分頁。

### 3.2 音色設計（`voice_design.csv`）

- 可編輯表格，欄位：`voice_id`／`character_id`／`voice_design_prompt`／`audition_text`／`audition_count`。
- **留空沿用視覺化**：`voice_id`、`character_id`、`voice_design_prompt` 留空時，以淡色顯示繼承值（如「↳ 獅鷲獸」）；同一 `(voice_id, character_id)` 群組以左側色帶聚合；每列即時預覽 `sampleNN` 編號與輸出檔名（規則：`<voice_id>_<character_id>_sample{NN}_candidate{MM}.wav`）。
- 列操作：新增／複製列／刪除；**拖曳重排要跳警告**——sample 編號依列序而定，重排後已生成檔案不會重生，會造成編號與檔案錯位。
- 剪貼簿貼上匯入（解析 Excel 的 TSV 與一般 CSV）。
- 驗證：`audition_text` 不可為空、`audition_count` 為正整數；錯誤格標紅、儲存時擋下並定位到第一個錯誤。
- 「儲存」→ `PUT`（自動備份）；「開始生成」→ 若有未存變更先儲存 → 建 voice-design 任務；完成後 toast 引導前往「試聽選音」。

### 3.3 試聽選音（候選 → `voice_selection.csv`）

- 資料來源：`GET /api/scan/candidates`（依 角色 → voice_id → sample 分組）＋進頁時 `POST /api/selection/ensure` 保證選音表已就緒且保留人工已填值。
- 左欄：角色清單（顯示 已選✓／未選、候選數）。
- 主區：候選卡片網格。卡片＝播放鍵＋波形（前端 WebAudio 解碼繪製、懶載入）＋時長／取樣率／聲道＋sha256 前 12 碼＋「重複」徽章（同 hash 出現多次）。
- **鍵盤優先**：`Space` 播放/停、`←`/`→` 換候選、`↑`/`↓` 換 sample 群、`Enter` 選為該角色定案、`A`/`B` 釘選兩張卡快速切換比對、`?` 開快捷鍵說明。
- 選定後：右側定案面板顯示 `selected_candidate_path`（唯讀）、`ref_text`（預填該 sample 的 `audition_text`，可改）、`language`（預設 Chinese）、`profile_id`（預設 `<character_id>_PROFILE_001`），即時寫回 `voice_selection.csv`。
- 「套用選音」＝`POST /api/selection/apply`：逐角色驗證選檔存在，成功者 upsert 進 `voice_profiles.csv` 並顯示結果清單；失敗列出缺檔角色與原因，**不寫入**。
- 空狀態：無候選 → 「先到『音色設計』生成候選」引導按鈕。

### 3.4 角色檔案（`voice_profiles.csv`）

- 表格＋每列 ref 音檔行內播放器、檔案存在性徽章（綠＝存在、紅＝找不到；對應 check 已知的舊 `VD_AKI_001_...` 缺檔狀況）。
- 可手動新增／編輯列；`ref_audio_path` 輸入框附「檢查」鈕即時驗證存在性。
- 刪除需確認；提示文案明確說明：刪除只影響 CSV，不會動到任何 wav 檔。

### 3.5 台詞生成（`script.csv`）

- 可編輯表格：`line_id`／`character_id`（下拉＝`voice_profiles` 現有角色，可自由輸入但標「無 profile」警告）／`text`／`emotion`（chips：從歷史 manifest 蒐集常用情緒＋自由輸入）／`take_count`（步進器）。
- `line_id` 產生器：設定前綴（如 `S01_`）與起始號，一鍵補齊空白 `line_id`。
- 剪貼簿貼上匯入（同 §3.2）。
- **生成前預估**：`GET /api/production/plan` 顯示「共 N 個 take，其中 M 個已存在將略過、K 個角色缺 profile」——按「開始生成」前一定看得到。
- 執行與進度同 §3.2；完成後引導前往「成品試聽」。

### 3.6 成品試聽（`out/production/`）

- 依 角色 → line 分組；每 line 顯示台詞全文＋emotion 標籤，各 take 卡片橫排（播放＋波形＋中繼資料＋重複徽章）。
- 篩選：角色、關鍵字、只看含重複 hash 的 line。
- 資訊密度不低於舊靜態頁（路徑／時長／取樣率／聲道／hash／重複標記），確保功能不退化。
- （Phase 6 選配）take 星標定案 → `data/take_selection.csv` ＋ 匯出 `out/final/`。

### 3.7 紀錄

- 四個子頁籤：`voice_design_manifest`／`production_manifest`／`manifest`（v1/v2）／`errors`。
- **伺服器端分頁**（`errors.csv` 已 160KB，不可一次全載）、欄位排序、篩選（角色／狀態／關鍵字）。
- errors 列可展開完整 traceback（等寬字），附「複製 traceback」按鈕。

### 3.8 設定與工具

- 連線：伺服器位址覆寫＋「重新偵測」。
- 工具：冒煙測試（跑 `test_one_line.py`，完成後行內播放 `out/test_one_line.wav`）、重建靜態試聽頁（`review`）、開啟資料夾（`out/`、`data/`、`logs/`）。
- 舊版（收合區，明確標示「v1／v2 保留功能」）：`characters.csv` 簡易表格編輯＋執行 v1；執行 v2。皆走全域任務面板。
- 唯讀資訊：專案根路徑、ComfyUI input 目錄、關鍵常數（`max_new_tokens=64`、音長上限 階段①20s／階段②30s）。

### 3.9 視覺設計方向（給 Claude Code 的設計 brief）

主題：**類比錄音室的母帶工作台**。介面語彙取自混音台與 VU 表，不是通用 admin dashboard 模板。

- 色票（全部以 CSS 變數定義成 design tokens）：
  - `--bg` 深炭藍 `#14181D`、`--panel` `#1C2229`、`--line` `#2A323B`
  - `--ink` `#E8ECF0`、`--ink-dim` `#97A3AD`
  - `--accent`（全站唯一強調色）VU 琥珀 `#F0A63C`：播放、進度、選中態
  - 語意色：成功 `#46B37E`、警告 `#D9A036`、錯誤 `#E5484D`——僅用於狀態，不做裝飾
- 字體（離線環境、只用系統字族）：內文 `"Noto Sans TC","Microsoft JhengHei",sans-serif`；`line_id`／檔名／hash／日誌一律等寬 `"Cascadia Mono",Consolas,monospace`。等寬字是這個介面的「資料語感」，要用得徹底一致。
- 簽名元素：儀表板頂部的**流程訊號條**——channel-strip 式 LED 分段條，亮起段數＝該階段完成度；全站進度條沿用同一 LED 分段語彙，讓「生成進度」看起來像錄音室電平表。
- 波形：琥珀細線波形置於卡片深色底，播放時掃描線移動。這是唯一的動效重點；其餘動效克制（hover 過渡 120ms，不做進場動畫），並尊重 `prefers-reduced-motion`。
- 佈局：生產工具、資訊密度偏高；卡片 8px 圓角、間距用 4 的倍數；鍵盤焦點框必須清楚可見（鍵盤操作是一級公民）。
- 文案：全繁體中文；按鈕動詞開頭（「開始生成」「套用選音」）且與完成 toast 用同一動詞；錯誤訊息說明原因＋下一步；空狀態給行動指引而非只說「沒有資料」。

---

## 4. 後端規格

### 4.1 模組結構（新增檔案）

```
src/
├── webui_app.py            # 入口：python src/webui_app.py（內部 uvicorn.run；自行處理 sys.path，Windows 直跑）
├── webui/
│   ├── __init__.py
│   ├── app.py              # FastAPI 組裝、靜態頁、路由掛載
│   ├── csv_store.py        # 五張 CSV 的 schema、utf-8-sig 讀寫、驗證、備份、原子替換
│   ├── scan.py             # out/ 掃描、soundfile 中繼資料、sha256 快取、重複偵測
│   ├── jobs.py             # 任務佇列（單一併發）、subprocess 逐行串流、WebSocket 廣播、取消
│   ├── security.py         # 路徑白名單解析（防目錄穿越）
│   └── settings.py         # webui_config.json 讀寫
├── pipeline_common.py      # 從兩支 batch 腳本抽出的共用：safe_filename_part、候選/正式檔名組字、seed 計算
webui/index.html            # 單檔前端（CSS/JS 內嵌）
run_webui.bat
```

### 4.2 API 端點

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/` | 回 `webui/index.html` |
| GET | `/api/check` | 結構化健康檢查報告（重用 run_pipeline 抽出的函式） |
| GET / PUT | `/api/csv/{name}` | name ∈ voice_design、voice_selection、voice_profiles、script、characters；PUT 驗證＋備份＋原子寫入，驗證錯誤回 422 帶 `{row, column, message}` |
| GET | `/api/scan/candidates` | 候選音檔清單＋中繼資料＋dup 標記；`?with_hash=1` 強制補算 hash |
| GET | `/api/scan/production` | 成品清單，同上 |
| GET | `/api/audio?path=...` | 白名單內音檔串流，支援 HTTP Range |
| GET | `/api/production/plan` | 生成前預估（總 take／將略過／缺 profile 角色） |
| POST | `/api/selection/ensure` | 產生／合併 voice_selection.csv（保留人工值） |
| POST | `/api/selection/apply` | 驗證＋upsert voice_profiles，回逐角色結果 |
| POST | `/api/jobs` | body `{type}`，type ∈ voice_design、production、v1、v2、test_one_line、review；執行中回 409 |
| GET | `/api/jobs/current` | 目前任務狀態（前端重連對齊用） |
| POST | `/api/jobs/current/cancel` | 取消目前任務 |
| WS | `/ws/jobs` | 廣播 `state`／`log`／`progress` 訊息 |
| GET | `/api/logs/{name}` | manifest／errors 伺服器端分頁：`?offset&limit&character_id&status&q` |
| POST | `/api/os/open-folder` | body `{path}`，白名單內以檔案總管開啟（Windows `os.startfile`） |
| GET / PUT | `/api/settings` | server 覆寫等設定（存 webui_config.json） |

### 4.3 任務模型與進度協議

- 同時間**僅一個**任務（六種 type 共用同一佇列）；重複啟動回 409＋「目前有任務執行中」。
- 任務＝subprocess 執行既有腳本（`python -u`），stdout / stderr 逐行進 ring buffer（保留 2000 行）並經 WebSocket 廣播。
- `--progress-json`（對兩支 batch 腳本新增的旗標，**預設關閉**，關閉時輸出與現況完全相同）：開啟時在人類可讀輸出之外，另印機器可讀行：

```
@@PROGRESS {"event":"run_start","total":30}
@@PROGRESS {"event":"item_done","index":12,"total":30,"status":"generated","character_id":"獅鷲獸","output_path":"out/voice_design_candidates/..."}
@@PROGRESS {"event":"item_done","index":13,"total":30,"status":"skipped_exists","character_id":"獅鷲獸","output_path":"..."}
@@PROGRESS {"event":"item_error","index":14,"total":30,"character_id":"獅鷲獸","error":"..."}
@@PROGRESS {"event":"run_summary","generated":25,"skipped":4,"failed":1}
```

  伺服器解析 `@@PROGRESS ` 前綴行轉為 WS `progress` 訊息；無法解析的行照常當日誌轉發。
- 取消：`Popen(creationflags=CREATE_NEW_PROCESS_GROUP)` 啟動；取消＝送 `CTRL_BREAK_EVENT` → 等 10 秒 → `terminate()`；同時 best-effort `POST http://{server}/interrupt` 請 ComfyUI 中斷當前節點。腳本既有的暫存檔機制（先寫 `__comfy_tmp` 再 rename）保證不留半成品。
- WS 訊息：`state`（idle／running／cancelling／done／failed／cancelled）、`log`、`progress`；前端斷線自動重連並以 `GET /api/jobs/current` 對齊。

### 4.4 安全與邊界

- 僅綁 `127.0.0.1`；本機工具、無帳號驗證。
- `/api/audio` 與 open-folder 的 path：`resolve()` 後必須位於白名單根（專案下 `out/`、`data/`、`logs/`）內，否則 400；單元測試必須涵蓋 `..\` 穿越案例。
- CSV 寫入：先寫暫存檔再原子替換；寫入前備份至 `data/backups/{name}.{YYYYMMDD_HHMMSS}.csv`，每張表僅保留最近 30 份。

### 4.5 掃描與快取

- 中繼資料（時長／取樣率／聲道）由 soundfile 讀 header，成本低。
- sha256 較貴 → 快取 `logs/.hash_cache.json`，key＝`路徑|size|mtime`；掃描 API 預設回快取值。
- 前端候選卡片清單超過 200 張時啟用虛擬清單；波形一律懶載入（卡片進視窗才解碼）。

---

## 5. 檔案異動清單

**新增**：§4.1 全部檔案、`run_webui.bat`、`data/backups/`（自動建立）、`webui_config.json`（首次執行生成）、（Phase 6）`data/take_selection.csv`。

**修改（僅允許以下新增式修改，其餘既有檔案一律不碰）**：

- `requirements.txt`：加 `fastapi`、`uvicorn[standard]`。
- `src/batch_voice_design.py`、`src/batch_generate_from_profile.py`：
  - (a) 改為 `from pipeline_common import ...`（純搬移，輸出檔名與 seed 必須與現況**完全一致**，以既有 manifest 逐筆比對驗證）；
  - (b) 新增 `--progress-json` 旗標（預設關）。
- `src/run_pipeline.py`：把 check 蒐集、`ensure_voice_selection`、apply-selection 核心抽成**可匯入、回傳結構化資料**的函式；CLI 印出行為不變（重構前後以輸出 diff 驗證）。
- `PROJECT_OVERVIEW.md`：Phase 5 完成時新增「§11 Web 控制台」章節。

---

## 6. 全域規則（Claude Code 每個任務都必須遵守）

1. **不覆蓋已存在的 wav**；不刪 `out/voices` 內任何檔案（AGENTS.md）。
2. 所有 Python 程式碼**中文 docstring 與註解**（AGENTS.md）。
3. 成功寫對應 manifest、失敗 append `logs/errors.csv`（AGENTS.md）。
4. 所有 CSV 讀寫一律 **`utf-8-sig`**（AGENTS.md）。
5. 檔名先經 `safe_filename_part()` 清理（AGENTS.md）。
6. 伺服器僅綁 `127.0.0.1`；`index.html` 不得引用任何外網資源（可完全離線）。
7. 音檔／資料夾存取一律經 `security.py` 白名單檢查。
8. 既有 CLI（`run_pipeline.bat` 等）行為不變；對既有腳本的修改僅限 §5 列出項目。
9. 同時間僅允許一個生成任務。
10. 每次 CSV 寫入前先備份到 `data/backups/`。
11. Web UI 造成的重大失敗（如任務啟動失敗），除了 toast，也 append `logs/errors.csv`（stage=`webui`）。
12. 介面文字一律繁體中文；id／路徑／hash 欄位一律等寬字。
13. 每個 Task 完成後依「驗收」自測並回報；每個 Phase 結束總結變更檔案清單，經使用者確認再進下一個 Phase。

---

## 7. 任務分解（依序執行）

### Phase 0 — 骨架與健康檢查（先讓它跑起來）

**T0.1 伺服器骨架**
`src/webui_app.py`＋`src/webui/app.py`＋`run_webui.bat`＋`requirements.txt` 追加依賴；GET `/` 回殼頁。
驗收：`run_webui.bat` 可啟動並自動開瀏覽器；埠被占用時給中文錯誤訊息與改埠指引。

**T0.2 重構 check**
`run_pipeline.py` 抽出 `collect_check_report() -> dict`（每項含 pass／warn／fail、訊息、修復建議），CLI `check` 改為呼叫後照舊列印；掛上 `GET /api/check`。
驗收：重構前後 `run_pipeline.bat check` 輸出逐行一致；API 回完整 JSON。

**T0.3 前端殼層＋儀表板**
導覽、頂部狀態列、design tokens（§3.9）、check 報告卡片、流程訊號條。
驗收：ComfyUI 開／關兩情境下儀表板狀態正確；拔網路重新整理頁面仍完整載入（無外網資源）。

### Phase 1 — CSV 編輯核心

**T1.1 `csv_store.py`**：五張表 schema、驗證規則、備份輪替、原子寫入。
驗收：pytest 覆蓋驗證失敗案例、備份保留 30 份、寫出檔案以 UTF-8 BOM 開頭（Excel 直開不亂碼）。

**T1.2 `GET/PUT /api/csv/{name}`**：驗證錯誤回 422 帶 `{row, column, message}`。

**T1.3 前端通用表格元件**：編輯、增／刪／複製列、髒狀態、`Ctrl+S`、剪貼簿貼上匯入（TSV／CSV）、逐格錯誤顯示。

**T1.4 音色設計分頁**（§3.2 全部行為，含留空沿用視覺化、sample 編號與檔名預覽、重排警告）。
驗收：對現有 `voice_design.csv`（獅鷲獸 3 列）編輯往返，儲存後 diff 僅含預期變更；檔名預覽與 `out/voice_design_candidates/獅鷲獸/` 既有檔名一致。

**T1.5 台詞生成分頁**（§3.5；「生成前預估」區塊先做 UI 佔位，Phase 3 接上）。

**T1.6 角色檔案分頁**（§3.4）。
驗收：對目前指向已不存在檔案的舊 `VD_AKI_001_...` profile，正確顯示紅色缺檔徽章。

### Phase 2 — 掃描、試聽選音、套用

**T2.1 `pipeline_common.py` 抽出**（§5）；兩支 batch 腳本改為 import。
驗收：以 `logs/` 既有 manifest 的 `output_path` 逐筆比對新函式組出的檔名完全相同；seed 函式對固定輸入回固定值（寫成 pytest）。

**T2.2 `scan.py`＋`/api/scan/*`**（中繼資料、hash 快取、dup 標記）。
驗收：對 `out/voice_design_candidates` 現有檔案的掃描結果，欄位與舊靜態試聽頁一致；連續兩次掃描第二次不重算 hash（以耗時斷言）。

**T2.3 `/api/audio`**（白名單＋Range）。
驗收：`..\` 穿越測試回 400；瀏覽器內拖曳播放進度正常。

**T2.4 試聽選音分頁**（§3.3 全部：分組卡片、波形、鍵盤、A/B 釘選、即時寫回 selection）。
驗收：可全程不碰滑鼠完成一次選音；`voice_selection.csv` 寫入內容正確。

**T2.5 selection 函式化＋API**：`run_pipeline.py` 抽出 `ensure_voice_selection` / `apply_selection` 可匯入版本；掛上 `/api/selection/ensure`、`/api/selection/apply`；UI 接按鈕與結果呈現。
驗收：ensure 保留人工已填值（用現有檔驗證）；apply 對缺檔角色回報且不寫入；成功 upsert 後的 `voice_profiles.csv` 與 CLI `apply-selection` 跑出的結果一致。

### Phase 3 — 任務執行與即時進度

**T3.1 `--progress-json`**：兩支 batch 腳本加旗標（協議見 §4.3）。
驗收：旗標關閉時輸出與現況逐位元相同；開啟時每個 item 恰好一行 `@@PROGRESS`。

**T3.2 `jobs.py`**：單一併發佇列、subprocess 逐行串流、WS 廣播、取消（CTRL_BREAK → terminate → ComfyUI `/interrupt`）。
驗收：取消後 10 秒內子行程消失、`out/` 無 `__comfy_tmp` 殘留、可立即再啟動新任務。

**T3.3 前端全域任務面板**＋各分頁「開始生成／套用選音／重建」接上。
驗收：以小量測試（`audition_count=1`）跑 voice-design：進度條／統計／日誌即時更新；完成統計與 manifest 增量一致；重跑同批時統計正確顯示 skipped。

**T3.4 `/api/production/plan`**＋台詞分頁預估區塊。
驗收：預估的「已存在將略過」數字，與實際執行後 manifest 的 `skipped_exists` 筆數一致。

### Phase 4 — 紀錄、工具、舊版

**T4.1 `/api/logs/{name}`** 伺服器端分頁／篩選＋紀錄分頁 UI（traceback 展開、複製）。
驗收：載入 160KB 的 `errors.csv` 首屏 <1 秒；以 `character_id` 篩選結果正確。

**T4.2 設定與工具**：server 覆寫與重新偵測、開啟資料夾、重建靜態頁（review）、常數唯讀展示。

**T4.3 冒煙測試＋舊版**：test_one_line（完成後行內播放）、v1（characters.csv 編輯＋執行）、v2 執行，皆走全域任務面板。
驗收：冒煙測試完成後頁面內可直接播放 `out/test_one_line.wav`。

### Phase 5 — 打磨與總驗收

**T5.1 視覺總校**：對照 §3.9 逐項檢查（tokens、等寬一致性、焦點框、reduced-motion、空／錯誤狀態文案）。
**T5.2 鍵盤快捷總表**＋`?` 說明浮層。
**T5.3 效能**：候選卡虛擬化、波形懶載入、分頁切換不重複掃描（快取＋手動「重新整理」鈕）。
**T5.4 執行 §8 E2E 驗收腳本**，全數通過後在 `PROJECT_OVERVIEW.md` 新增「§11 Web 控制台」章節。

### Phase 6（選配，須經使用者同意才實作）— 成品定案

**T6.1** `data/take_selection.csv`（`line_id, character_id, selected_take_path, note`）＋成品試聽頁星標。
**T6.2** 匯出 `out/final/`：複製選定 take（沿用不覆蓋規則，同名 skip 並記錄）＋產出 `final_list.csv`。

---

## 8. E2E 手動驗收腳本（Phase 5 執行，逐項打勾）

1. 關閉 ComfyUI → 開控制台 → 儀表板顯示離線與修復指引；開啟 ComfyUI → 點重新偵測變綠。
2. 音色設計新增一列（`audition_count=1`）→ 儲存 → `data/backups/` 出現時間戳備份。
3. 開始生成 → 任務面板進度／日誌即時 → 完成 toast → 試聽選音出現新候選。
4. 全鍵盤完成一次選音（不碰滑鼠）→ `voice_selection.csv` 內容正確。
5. 套用選音 → `voice_profiles.csv` 更新、角色檔案分頁徽章轉綠。
6. 台詞分頁從 Excel 貼上 3 列 → 預估顯示正確 → 生成 → 成品試聽可逐 take 比對。
7. 重跑同批 production → 全數 skipped、無任何既有檔被覆蓋（以檔案 mtime 驗證）。
8. 生成中按取消 → 子行程結束、無 `__comfy_tmp` 殘留、可再啟動。
9. 紀錄分頁以 stage=production 篩 errors，traceback 可展開複製。
10. 冒煙測試跑通並可行內播放。
11. 拔網路重新整理頁面 → 一切正常（證明無外網資源）。
12. 回歸：`run_pipeline.bat check` 與 `voice-design` 在 CLI 照常可用。

---

## 9. 給 Claude Code 的啟動提示詞（複製即用）

```
請先完整閱讀專案根目錄的 PROJECT_OVERVIEW.md、AGENTS.md 與 WEBUI_TASKS.md。

接著依 WEBUI_TASKS.md §7 的順序，從 Phase 0 開始實作。要求：
1. 嚴格遵守 §6 全域規則；對既有檔案的修改僅限 §5 列出的項目。
2. 每個 Task 完成後，先依該 Task 的「驗收」條件自行測試並回報結果，通過才進下一個 Task。
3. 每個 Phase 結束時，總結本 Phase 變更的檔案清單與驗收結果，等我確認後再開始下一個 Phase。
4. 遇到規格模糊處，先提出你的預設做法再繼續，不要停下來等待。

現在從 Phase 0 開始。
```
