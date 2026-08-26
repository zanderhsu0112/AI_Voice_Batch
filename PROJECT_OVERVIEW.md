# AI_Voice_Batch 專案總覽

> 本文件是整個 repo 的完整說明（本機路徑用 `git rev-parse --show-toplevel` 取得，不寫死），目的是讓任何 AI（例如網頁版 Claude）在**看不到實際檔案**的情況下，也能完全掌握專案架構、資料格式與程式邏輯，並能直接產出可用的修改建議或完整程式碼。
> 最後更新：2026-07-28（清理重構 Phase 3 已把 WebUI CSS／JavaScript 原樣拆為本機靜態資產；不改 UX／API，人工 E2E 待可用瀏覽器環境驗收）

---

## 1. 專案是什麼

**Qwen3-TTS 角色語音批次生成器**：讀取 CSV 台詞表與角色設定，經由 ComfyUI API 批次生成遊戲/影片角色配音 wav 檔，Web 控制台與 HTML 試聽頁供人工挑選。

專案演進了三代；v1.2 平台化（Phase C 清理）後只保留 v3：

| 世代 | 進入點 | 生成方式 | 狀態 |
|---|---|---|---|
| v1 | `src/batch_generate.py` | 本機直接載入 `qwen-tts` 套件（CustomVoice 預設音色） | **已退役**（2026-07-16，C3；程式碼見 git 歷史，輸出保留於 `out/voices/`） |
| v2 | `src/batch_generate_comfy.py` | ComfyUI API，單一 workflow | **已退役**（同上；`logs/manifest.csv` 保留為歷史紀錄） |
| v3（現行唯一） | `src/run_pipeline.py` 總控 | ComfyUI API，**兩階段流程**：Voice Design 設計音色 → Reference Voice 克隆生成正式台詞 | **使用中** |

### v3 兩階段流程（核心概念）

```
①  data/voice_design.csv          ← 人工填：角色音色描述 prompt + 試音文本
        │ run_pipeline.bat voice-design
        ▼
    out/voice_design_candidates/<角色>/*.wav   ← 每列生成多個候選音色
    out/voice_design_candidates/index.html     ← HTML 試聽頁
    data/voice_selection.csv                   ← 自動產生的選音表（人工填 selected_candidate_path）
        │ run_pipeline.bat apply-selection
        ▼
②  data/voice_profiles.csv        ← 每個角色定案的 reference 音檔 + ref_text
    data/script.csv               ← 人工填：正式台詞表
        │ run_pipeline.bat production
        ▼
    out/production/<角色>/*.wav   ← 正式台詞，每句多個 take
    out/production/index.html     ← HTML 試聽頁
```

---

## 2. 目錄結構

```
D:\AI_Voice_Batch\
├── AGENTS.md                      # AI 協作規則（見 §3）
├── README.md                      # 快速啟動、安全摘要與文件入口
├── PROJECT_OVERVIEW.md            # 本文件
├── PLATFORM_TASKS.md              # v1.2 平台化任務書（清理／可攜性／多引擎）
├── CHARACTER_LIFECYCLE_TASKS.md   # v1.3 角色刪除／參考音檔克隆／UX 精煉任務書
├── STORAGE_TASKS.md               # v1.4 儲存空間盤點與安全回收任務書
├── UX_AUDIT_TASKS.md              # UX 全流程走查與優化任務書（2026-07-21，11 項已完成）
├── WEBUI_PROGRESS.md              # 進度與交接紀錄（活文件）
├── SETUP.md                       # 新電腦從零到聽見第一個 wav 的逐步指南
├── environment.yml                # conda 環境鎖版（Python 3.12＋直接依賴鎖版；torch CUDA 例外見 SETUP）
├── requirements.txt               # 不鎖版後備：qwen-tts, soundfile, torch, websocket-client, fastapi, uvicorn
│
├── run_pipeline.bat               # CLI 總控入口：check / voice-design / apply-selection / production / review
├── run_webui.bat                  # Web 控制台入口（見 §11）
│
├── config\
│   ├── app_config.example.json    # 機器層設定範本（複製為 app_config.json 後改本機值，見 §12；app_config.json 已 gitignore）
│   └── engines.json               # TTS 引擎註冊表（版控；active_engine 切換與 comfy_workflow 宣告式設定，見 §13）
│
├── src\
│   ├── app_config.py              # 機器層設定 loader：CLI > AVB_ 環境變數 > config/app_config.json > 內建預設（見 §12）
│   ├── engines\                   # TTS 引擎抽象層（base／qwen3_comfy／comfy_workflow／registry／stub，見 §13）
│   ├── run_pipeline.py            # v3 總控（見 §5.1）
│   ├── batch_voice_design.py      # v3 第一階段：候選音色生成（見 §5.2）
│   ├── batch_generate_from_profile.py  # v3 第二階段：正式台詞生成（見 §5.3）
│   ├── clone_preview.py           # v1.3 單句克隆試聽；只寫 preview_log，不進 production manifest
│   ├── comfy_client.py            # ComfyUI HTTP/WebSocket API 客戶端（見 §5.4）
│   ├── pipeline_common.py         # 兩階段共用檔名清理、組字與穩定 seed
│   ├── generation_runner.py       # 三支生成程式共用 item lifecycle、取消、計數與 summary
│   ├── progress_events.py         # 共用 @@PROGRESS 事件協議
│   ├── output_writer.py           # 不覆蓋落地、轉檔與暫存音訊回收
│   ├── manifest_writer.py         # manifest／errors 相容 CSV append
│   ├── audio_validation.py        # 共用音訊 header／格式／時長驗證
│   ├── speech_budget.py           # 依台詞長度推算 token 與時長上限（v1.5 L2，見 §12.1）
│   ├── test_one_line.py           # 單句冒煙測試（Dylan 音色，輸出 out/test_one_line.wav）
│   └── webui\                     # Web 控制台後端；projects.py 管理專案 membership（見 §11.3、§15）
│
├── webui\
│   ├── index.html                 # Web 控制台 DOM shell
│   └── static\
│       ├── css\                   # 6 個依原順序載入的本機樣式檔
│       └── js\                    # 11 個依原順序執行的本機腳本
├── tests\                         # pytest 自動測試（300+ 項）
│
├── data\
│   ├── projects.json              # 專案顯示資料與單一角色 membership；不含流程完成度
│   ├── voice_design.csv           # 【階段① 輸入】音色設計表
│   ├── voice_selection.csv        # 【階段①→② 橋接】選音表（voice-design 後自動產生/更新）
│   ├── voice_profiles.csv         # 【階段② 輸入】角色 reference voice 定案表
│   ├── script.csv                 # 【階段② 輸入】正式台詞表
│   ├── ref_audio\                 # v1.3 使用者上傳並正規化的克隆參考音檔
│   └── backups\                   # CSV 寫入前備份（每表保留 30 份）
│
├── workflows\                     # ComfyUI 匯出的 API 格式 workflow JSON（見 §6）
│   ├── qwen_tts_voice_design_api.json      # 階段① 用（Qwen3TTSVoiceDesign）
│   └── qwen_tts_reference_voice_api.json   # 階段② 用（Qwen3TTSVoiceClone）
│
├── logs\
│   ├── manifest.csv               # v1/v2 成功紀錄（歷史；v1/v2 已退役）
│   ├── voice_design_manifest.csv  # 階段① 成功/略過紀錄
│   ├── production_manifest.csv    # 階段② 成功/略過紀錄
│   └── errors.csv                 # 全部階段共用的失敗紀錄（含 traceback）
│
├── out\
│   ├── voices\<角色>\*.wav                    # v1/v2 歷史輸出（保留）
│   ├── voice_design_candidates\<角色>\*.wav   # 階段① 候選音色 + index.html
│   ├── production\<角色>\*.wav                # 階段② 正式台詞 + index.html
│   ├── clone_preview\*.wav                     # v1.3 克隆試聽 + preview_log.csv
│   ├── trash\                                  # v1.3 兩段式回收站 batch
│   └── test_one_line.wav
│
├── docs\INDEX.md                  # 文件唯一導覽入口與權威關係
├── docs\PROJECT_TREE_DESIGN_QA.md # 專案工作樹架構、API、資料格式、測試與人工 E2E
├── docs\qa\                       # 清理基線、盤點、前端拆分與後續回歸報告
├── docs\archive\                  # 已完成的歷史任務書
│   └── tasks\AUDITION_UX_TASKS.md # v1.1.1 G1～G5 試聽 UX 歷史規格
└── omega-control-room\            # 獨立子專案：Next.js 音訊企劃控制台（見 §8）
```

已退役項（2026-07-16，v1.2 Phase C；皆可從 git 歷史找回）：v1（`src/batch_generate.py`、`run_batch_generate.bat`、`data/characters.csv`＋範本）、v2（`src/batch_generate_comfy.py`、`workflows/qwen_tts_single_line_api.json`）、五支單指令 bat（`run_check`／`run_voice_design`／`run_apply_selection`／`run_production`／`run_review`）、`data/script_template.csv`。

文件權威關係、現行規格與歷史任務的完整導覽見 [`docs/INDEX.md`](docs/INDEX.md)。

---

## 3. 工作規則（來自 AGENTS.md，修改程式時必須遵守）

1. **不要覆蓋已存在的 wav**（程式遇到同名檔一律 skip 並記錄 `skipped_exists`）。
2. **不要刪除 `out/` 裡的音訊檔案**（含 v1/v2 歷史輸出 `out/voices`）。
3. **所有 Python 程式都要有中文註解**（docstring 與註解一律中文）。
4. 失敗時要寫入 `logs/errors.csv`；成功時要寫入對應 manifest CSV（階段① `voice_design_manifest.csv`、階段② `production_manifest.csv`）。
5. 所有 CSV 讀寫使用 **`utf-8-sig`** 編碼（讓 Excel 開啟不亂碼）。
6. 檔名一律先經過 `safe_filename_part()` 清理 Windows 不合法字元（`<>:"/\|?*` 與空白 → `_`）。

執行環境：Windows 11、Python 3.10/3.12、conda 環境名 `qwen3-tts`、ComfyUI 桌面版（input 目錄在 `~\Documents\ComfyUI\input`）。

---

## 4. 資料格式（CSV Schema）

所有 CSV 皆為 `utf-8-sig` 編碼、逗號分隔、第一列表頭。

### 4.1 `data/voice_design.csv`（階段① 輸入）

| 欄位 | 說明 |
|---|---|
| `voice_id` | 音色編號；**同角色連續多列可留空沿用上一列** |
| `character_id` | 角色 ID（會成為輸出子資料夾名，可為中文）；可留空沿用 |
| `voice_design_prompt` | 給 Qwen3TTS VoiceDesign 的音色描述（英文較穩）；可留空沿用 |
| `audition_text` | 試音文本（每列一句，**不可留空**） |
| `audition_count` | 每句要生成幾個候選（正整數，不可留空） |

實例：
```csv
voice_id,character_id,voice_design_prompt,audition_text,audition_count
1,獅鷲獸,"One short fatal griffin cry. Deep lion-like chest impact...",HRRRGH—KRAAAAW! SKRREEEAAAH—rrrgh... hh...,10
,,,RAAAGH! ...rrgh.,10
,,,HRRGH—KRAAAAW! ...rrrugh...,10
```
同一 `(voice_id, character_id)` 的第 N 列會編為 `sampleNN`，輸出檔名：
`out/voice_design_candidates/<character_id>/<voice_id>_<character_id>_sample{NN}_candidate{MM}.wav`

### 4.2 `data/voice_selection.csv`（自動產生，人工只填一欄）

| 欄位 | 說明 |
|---|---|
| `character_id` | 由 voice_design.csv 帶入 |
| `selected_candidate_path` | **人工填**：選中的候選 wav 相對路徑 |
| `ref_text` | 該候選音檔說的文字（預設帶入 audition_text，可改） |
| `language` | 預設 `Chinese` |
| `profile_id` | 預設 `<character_id>_PROFILE_001` |

`voice-design` 指令會產生/更新此檔並**保留人工已填的值**；`apply-selection` 讀它寫進 voice_profiles.csv。

### 4.3 `data/voice_profiles.csv`（階段② 輸入）

| 欄位 | 說明 |
|---|---|
| `character_id` | 角色 ID，對應 script.csv |
| `profile_id` | 如 `AKI_PROFILE_001` |
| `ref_audio_path` | reference wav 路徑（相對於專案根目錄或絕對路徑） |
| `ref_text` | reference wav 裡說的文字 |
| `language` | 如 `Chinese` |
| `engine` | 【v1.2 E4，additive】定音當下的 active 引擎；舊檔缺欄＝視為 `qwen3_comfy`，不需遷移 |
| `ref_source` | 【v1.3 R2，additive】參考音檔來源：`candidate`／`upload`；舊檔缺欄＝視為 `candidate`，不需遷移 |

### 4.4 `data/script.csv`（階段② 輸入）

| 欄位 | 說明 |
|---|---|
| `line_id` | 台詞編號，如 `S01_001` |
| `character_id` | 角色 ID |
| `text` | 台詞文字 |
| `emotion` | 情緒標籤（進檔名；階段②也會填入 workflow 的 `instruct` 欄位） |
| `take_count` | 每句生成幾個 take（正整數） |

實例：
```csv
line_id,character_id,text,emotion,take_count
S01_001,AKI,我們已經沒有退路了。,serious,3
S01_002,LUNA,等一下，你真的要進去嗎？,nervous,3
S01_003,BOSS,終於來到這裡了嗎。,dark,3
```
輸出檔名：`out/production/<character_id>/<line_id>_<character_id>_<emotion>_take{NN}.wav`

### 4.5 `data/characters.csv`（已退役）

僅 v1 使用的角色 → 內建 speaker 對照表，已隨 v1 於 v1.2 Phase C 退役；欄位定義見 git 歷史。

### 4.6 logs 欄位

- `voice_design_manifest.csv`：`created_at, voice_id, character_id, candidate, voice_design_prompt, audition_text, output_path, source_output, status, engine`（engine 為 v1.2 E4 新增；**既有舊檔沿用原表頭追加**、不遷移，缺欄視為 `qwen3_comfy`）
- `production_manifest.csv`：`created_at, line_id, character_id, profile_id, emotion, take, text, ref_audio_path, ref_text, language, output_path, source_output, status, engine`（同上）
- `manifest.csv`（v1/v2 歷史，功能已退役、檔案保留）：`created_at, line_id, character_id, emotion, take, text, output_path, status`
- `errors.csv`（共用，append）：`created_at, stage, line_id/voice_id, character_id, profile_id, emotion, take/candidate, output_path, error, traceback`
- status 值：`generated`（v1 歷史）、`generated_comfy`、`skipped_exists`

---

## 5. 程式碼細節

### 5.1 `src/run_pipeline.py` — v3 總控（約 400 行）

CLI：`python src/run_pipeline.py {check|status|voice-design|apply-selection|production|review} [--server 127.0.0.1:8188]`

- **server 偵測**：優先序 CLI `--server` ＞ 設定的 `comfy.server`（非 `auto` 時）＞ `comfy.probe_hosts` 探測清單（預設本機 8000/8188/8189/8190，見 §12），用 `GET /system_stats` 判斷存活。
- **`check`**：檢查 ComfyUI 連線與 queue、兩個 workflow JSON 是否存在、三個 CSV 欄位是否齊全、voice_profiles 的 ref wav 是否存在、輸出 wav 數量與 manifest 統計，以及**每一項機器層設定的生效值與來源層**（§12）。
- **`voice-design`**：`subprocess` 呼叫 `batch_voice_design.py --server <偵測到的server>` → `ensure_voice_selection()`（產生/合併 voice_selection.csv）→ 產生候選試聽頁 `out/voice_design_candidates/index.html`。
- **`apply-selection`**：讀 voice_selection.csv，驗證 `selected_candidate_path` 存在後，以 character_id 為 key upsert 進 voice_profiles.csv。
- **`production`**：`subprocess` 呼叫 `batch_generate_from_profile.py` → 產生 `out/production/index.html`。
- **`review`**：只重新產生兩個 HTML 試聽頁。
- **HTML 試聽頁**（`render_audio_table`）：表格含 檔案路徑 / `<audio controls>` / 長度 / 取樣率 / 聲道 / sha256 前12碼 hash / 重複標記（同 hash 出現多次標「是」）。

### 5.2 `src/batch_voice_design.py` — 階段①

- 讀 `voice_design.csv`（含留空沿用邏輯、逐列驗證，錯誤訊息帶列號）。
- 每列 × `audition_count` 個 candidate；輸出已存在 → skip 記 `skipped_exists`。
- **seed 穩定化**：`sha256(voice_id|character_id|candidate_number)` 前 15 hex 轉 int，確保重跑同 candidate seed 相同、不同 candidate seed 不同。
- 用 `replace_workflow_fields()` 把 workflow 裡的 `text`（=audition_text）、`filename_prefix`、`voice_instruction`/`voice_design_prompt`（=prompt）、`seed`、`max_new_tokens`（v1.5 L2 起依試音句逐句推算，見 §12.1）遞迴替換後送 ComfyUI。
- 下載結果：取 history 第一個 audio 輸出，若非 wav 用 `soundfile` 轉檔；**超過時長上限視為生成雜音直接報錯**（v1.5 L2 起依試音句推算，底線 20 秒；`AUTO_DURATION_FLOOR_SECONDS`）。先寫 `*.__comfy_tmp*` 暫存檔再 rename，失敗／取消時只允許把暫存音訊移入 `out/trash/`。

### 5.3 `src/batch_generate_from_profile.py` — 階段②

- 讀 `script.csv` + `voice_profiles.csv`；每句台詞用 `find_profile()` 找同 character_id 的第一筆 profile，找不到記 error 跳下一句。
- **reference 音檔上傳方式**（v1.2 P2 起雙模式，依 `comfy.ref_upload_mode`）：檔名規則統一為 `{profile_id}_{sha256(路徑)前10碼}{副檔名}`；**`http`（預設）**＝先以 `GET /view?type=input` 檢查同名檔（同大小→沿用不重傳、不同大小→報錯不覆蓋），再以 `POST /upload/image` 上傳進 input 目錄，本機與遠端 ComfyUI 一體適用（上傳後驗證回傳檔名一致，防 ComfyUI 重名自動改名）；**`copy`**＝複製到 `comfy.input_dir`（防呆語意相同），供離線或特殊安裝。
- workflow 替換：`text`/`target_text`（台詞）、`ref_text`/`reference_text`/`prompt_text`（多欄位名相容不同 workflow）、`language`/`target_language`、`instruct`（=emotion 欄位）、`seed`（`sha256(line_id|character_id|profile_id|take)`）、`max_new_tokens`（v1.5 L2 起依台詞逐句推算，見 §12.1）。另用 `replace_load_audio_filename()` 只改 **LoadAudio 節點**的 `audio` 欄位（避免破壞節點連線）。
- 音長上限 v1.5 L2 起依台詞推算、底線 **30 秒**（`AUTO_DURATION_FLOOR_SECONDS`），其餘下載/防覆蓋邏輯同階段①。
- workflow 的 `output_mode` 為 `"Concatenate (Merge)"`：節點會依換行與 `[pause:N]` 標記切段、逐段生成後串接成單一 wav。**這是長台詞的正確寫法**——分行寫可讓 token 上限逐句而非整段生效。（v1.5 L2 前為 `"Batch (Separate)"`，含換行的台詞只會保留第一行且不報錯。）
- 三支生成程式共用 `generation_runner.py` 的 item lifecycle／計數／取消／summary、`progress_events.py` 的事件協議、`output_writer.py` 的暫存與不覆蓋落地、`manifest_writer.py` 的 BOM／欄位相容 append，以及 `audio_validation.py` 的 header／長度檢查。各階段 workflow replacement、request 組裝、parser、上限與 preview 隔離仍留在原程式。

### 5.4 `src/comfy_client.py` — ComfyUI API 客戶端（約 245 行）

純標準庫 + `websocket-client`，無其他依賴。公開介面：

```python
DEFAULT_SERVER = "127.0.0.1:8188"
class ComfyUIError(RuntimeError)
run_workflow(server, workflow) -> (prompt_id, history)
    # 流程：先開 ws://{server}/ws?clientId={uuid}（timeout 3600 秒，模型首載很慢）
    # → POST /prompt {"prompt": workflow, "client_id": ...}
    # → 等 ws 訊息：type=executing 且 node=None 且 prompt_id 相符 = 完成
    #             type=execution_error = 拋 ComfyUIError
    # → GET /history/{prompt_id}
replace_workflow_fields(workflow, text, filename_prefix, extra_inputs=None) -> dict
    # deepcopy 後「遞迴依 key 名替換值」：任何節點 inputs 裡 key 名命中就換
extract_output_files(history) -> [{"filename","subfolder","type","kind"}]
    # 掃 history["outputs"]，收 audio/images/videos/gifs
download_output_file(server, output_file) -> bytes   # GET /view?filename=...
```

（v1.2 C4 已清掃：`DEFAULT_SERVER` 重複定義移除；`websocket` 型別改走 `TYPE_CHECKING`，執行期仍延遲匯入以保留缺套件時的中文指引；原 v2 專用的 `extract_output_paths` 已隨 v2 退役移除。）

### 5.5 / 5.6 v1・v2（已退役）

v1（本機直跑 qwen-tts）與 v2（ComfyUI 單 workflow）已於 v1.2 Phase C 退役；程式碼與說明見 git 歷史（commit `[C3]` 系列之前）。歷史輸出 `out/voices/` 與 `logs/manifest.csv` 保留。

---

## 6. ComfyUI Workflows（API 格式 JSON）

依賴 ComfyUI 自訂節點包（Qwen3-TTS 節點）。節點結構：

**`qwen_tts_voice_design_api.json`**：
- 節點 30 `Qwen3TTSLoader`：`model_repo="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"`, `download_source="ModelScope"`, `precision="bf16"`, `attn_mode="sdpa"`, `auto_download=true`
- 節點 38 `Qwen3TTSVoiceDesign`：inputs 含 `text`, `voice_instruction`, `language="Chinese"`, `output_mode="Concatenate (Merge)"`, `seed`, `max_new_tokens`, `temperature=1`, `top_p=0.85`, `top_k=50`, `repetition_penalty=1.05`, `subtalker_*` 等
- 節點 32 `SaveAudio`：輸出 **FLAC**（`filename_prefix` 會被腳本替換；因此 Python 端才需要 flac→wav 轉檔）

**`qwen_tts_reference_voice_api.json`**：
- 節點 6 `LoadAudio`（reference wav，檔名由 `replace_load_audio_filename()` 替換）
- 節點 33 `Qwen3TTSLoader`
- 節點 35 `Qwen3TTSVoiceClonePrompt`（吃 ref audio + ref_text）
- 節點 38 `Qwen3TTSVoiceClone`（吃 target text + instruct + seed）
- 節點 8 `SaveAudio`

注意：JSON 內的中文字串目前是亂碼（當初以錯誤編碼匯出），但欄位替換是靠 key 名，執行不受影響；重新從 ComfyUI 匯出可修復。

---

## 7. 目前專案狀態（2026-07-15）

- v1 測試輸出存在：`out/voices/` 有 AKI/LUNA/BOSS 各 3 takes（2026-06-11）。
- v3 production 跑過：`out/production/` 有 AKI/LUNA/BOSS 各 3 takes + index.html（2026-06-15）。
- 最近工作是「**獅鷲獸**」怪物叫聲設計：`data/voice_design.csv` 現有 3 句試音 × 10 candidates；`out/voice_design_candidates/獅鷲獸/` 已有部分輸出。
- `logs/errors.csv` 有 160KB 歷史錯誤紀錄（開發期累積，屬正常）。
- `data/voice_profiles.csv` 目前指向的 `VD_AKI_001_...` 等候選檔案是舊命名，**實際檔案可能已不存在**（`run_pipeline.bat check` 會回報）。
- 本資料夾自 2026-07-15 起是 git repository（baseline `95de081`；分支：`master`／`ux-v1.1`／`platform-v1.2`）。

---

## 8. 子專案：`omega-control-room/`（獨立，與 TTS pipeline 無程式相依）

Next.js + TypeScript + Tailwind + Vitest 的「音訊企劃控制台」，**尚在早期骨架階段**（只有 `lib/` 與 `data/`，還沒有 `app/` 頁面、沒有 node_modules）。

概念：管理音訊專案案件（case），依 案件階段（intake/design/production/qa）× 輸出目標（BGM/SFX/Vocal/Cubase/Suno/MJ/ComfyUI）套用規則，把 markdown 知識文件（constitution/navigator/patches）組合成給 AI 的「context pack」。

- `lib/types.ts`：核心型別（`ProjectCase`, `PatchManifest`, `StageRouter`, `OutputSchema`, `ContextPack`…）
- `lib/paths.ts` / `file-store.ts` / `csv.ts` / `context-generator.ts`：檔案存取與 context pack 組裝邏輯
- `data/constitution/main_constitution.md`、`data/navigator/system_navigator.md`：核心知識文件
- `data/patches/*.md`：可插拔知識模組（audio_design, comfyui_export, red_team, stage_intake, stage_production）
- `data/rules/*.yaml`：`patch_manifest.yaml`（patch 註冊表）、`stage_router.yaml`（階段→patch 路由）、`output_schema.yaml`（輸出格式定義）
- `package.json` scripts：`dev` / `build` / `test`（vitest）

Phase 2 決策：暫留同一 repository，但主專案沒有 import、FastAPI、CLI 或 pytest 依賴；`python -m pytest tests` 明確不執行此子專案，`node_modules/` 維持 ignored。未來拆 repo／submodule／`_incubator/` 需另行人工裁決。

---

## 9. 常用操作速查

```bat
:: 健康檢查（ComfyUI 連線、CSV 欄位、檔案存在性）
run_pipeline.bat check

:: 階段①：編輯 data\voice_design.csv 後生成候選音色 + 試聽頁 + 選音表
run_pipeline.bat voice-design

:: 人工：開 out\voice_design_candidates\index.html 試聽，
::       把選中的 wav 路徑填進 data\voice_selection.csv 的 selected_candidate_path

:: 套用選音 → 寫入 data\voice_profiles.csv
run_pipeline.bat apply-selection

:: 階段②：編輯 data\script.csv 後生成正式台詞
run_pipeline.bat production

:: 只重建 HTML 試聽頁
run_pipeline.bat review
```

前置條件：ComfyUI 已啟動（自動偵測 8000/8188/8189/8190 埠，或 `--server` 指定）且已安裝 Qwen3-TTS 自訂節點。

## 10. 給 AI 的修改指引

- 修改階段特有 workflow／request／parser → 動 `batch_voice_design.py`、`batch_generate_from_profile.py` 或 `clone_preview.py`；修改 item lifecycle、progress、CSV append、音訊驗證或輸出落地時，優先修改既有共用模組並回歸三支程式。
- 修改流程編排 / 檢查 / HTML 頁 → 動 `run_pipeline.py`。
- 修改 ComfyUI 通訊 → 動 `comfy_client.py`（注意 `replace_workflow_fields` 是「遞迴依 key 名全域替換」，新增欄位時只要 workflow 節點 inputs 有那個 key 名就會被換掉）。
- 新增 CSV 欄位 → 同步更新：對應 loader 的 `required_columns`、`run_pipeline.py` 的 `print_check` 檢查清單、相關 fieldnames；**additive 欄位**（如 `engine`／`ref_source`）不列入 required 或 check 必填，csv_store 以 `optional_columns` 宣告讓舊檔可讀；會重寫該 CSV 的 fieldnames 必須保留 additive 欄。
- 修改生成引擎 → 動 `src/engines/`（介面 `base.py`、內建 `qwen3_comfy.py`、泛用 `comfy_workflow.py`、註冊表 `registry.py`）；批次腳本只透過 `get_active_engine()` 與 request 物件互動（見 §13）。
- 永遠遵守 §3 規則（不覆蓋 wav、中文註解、utf-8-sig、錯誤進 errors.csv）。

---

## 11. Web 控制台

Web 控制台是既有 CLI 的本機操作層，採 FastAPI＋`webui/index.html` DOM shell＋`webui/static/{css,js}` 本機資產，不取代 `run_pipeline.bat`。伺服器只綁定 `127.0.0.1`，預設網址為 `http://127.0.0.1:8765/`；資產由同源 `/static` 提供，前端不引用任何外網資源，也不需要 npm、bundler 或 build step。Phase 3 拆分的檔案順序、凍結雜湊與 QA 見 [`docs/qa/FRONTEND_ASSET_SPLIT_QA.md`](docs/qa/FRONTEND_ASSET_SPLIT_QA.md)。

### 11.1 啟動

雙擊 `run_webui.bat`。啟動器會先嘗試 PATH 內的 conda，再搜尋 LOCALAPPDATA、USERPROFILE、ProgramData 下常見的 Anaconda／Miniconda 安裝位置，啟用 `qwen3-tts` 後才啟動伺服器；找不到環境或缺少 FastAPI／uvicorn 時會停止並顯示中文修復指引。

可選參數：

```bat
run_webui.bat --port 8766
run_webui.bat --no-browser
```

### 11.2 三個工作區＋工具抽屜（v1.1 UX 改版）

v1.1 依 `docs/archive/WEBUI_UX_TASKS.md` 完成 UX 簡化：角色為中心、一頁一主動作、引導層＋專家層、膠水自動化、就地呈現。一級導覽為頂部三分頁＋右上齒輪抽屜：

1. **總覽**：阻斷橫幅（僅在 ComfyUI 離線、音色缺檔等 A 級問題時出現，附修復動作與「查看完整檢查」）；流程訊號條（六格 LED 亮起段數＝目前 CSV 要求中已有實際檔案的完成比例，候選／take 顯示 `已完成 / 要求`，舊檔另列於提示、不冒充本次完成；選音與定音會驗證音檔實體，克隆角色明示「參考音檔建立／克隆免選音」；每段可點並直達該角色的對應路徑）；**角色卡片牆**（階段徽章 `未設計→已有候選→已定音→成品 N take`、來源徽章 `設計／克隆`、卡面只留 ⋯ 與唯一下一步 CTA、任務中就地進度環、需人工行動排前；⋯ 集中播放正式音色、更換參考音檔、克隆試聽、開啟資料夾與刪除角色）；「＋ 新增角色」開精靈；全空狀態只有一顆大按鈕。
2. **音色工作區**：左欄角色清單（來源徽章＋候選數）；右側保留原設計／候選／定音三段，另有共用「上傳參考音檔克隆」入口——上傳或選檔、逐字內容、克隆試聽、滿意後建立 profile。原路徑仍為：①設計區（角色為單位的音色描述＋試音句清單，落盤仍為 `voice_design.csv` 留空沿用格式，主按鈕「生成候選」）、②候選區（波形、全鍵盤、A/B、重複標記；**「設為正式音色」＝一步定音**：單一確認框〔ref_text 預填可改、profile_id/language 收進「進階」〕自動完成 selection 寫入＋單角色 apply）、③定音狀態列（來源徽章＋正式音色播放＋「重新選音／更換參考音檔」）。**專家模式**開關（記憶）切出 v1.0 完整表格層：voice_design 全欄表（沿用視覺化、檔名預覽、重排警告、貼上）、voice_profiles 直編（缺檔徽章、路徑檢查）、voice_selection 檢視＋手動「套用選音」。
3. **台詞工作區**：引導層欄位只有 台詞｜角色（下拉）｜情緒（chips）｜狀態；新列自動帶入上一列角色與情緒；line_id 於儲存／生成時依前綴自動補齊（專家層可手改）；take 數用表頭全域預設（記憶）。**狀態欄＝行內成品**：`草稿→待生成→✓N takes（點擊行內展開試聽）→⚠（點擊展開最近一筆錯誤）`；主按鈕「生成」旁常駐預估，完整預估預設收為「共 N take・略過 M・缺音色 K」並可展開；**缺音色 K>0 時**（v1.4 UX2.1）常駐摘要以琥珀警示色顯示「⚠ N 角色未定音（M 個 take 生不出來）」、預估卡自動展開，按「生成」或「重試失敗」會**先擋下並把游標定位到第一列缺音色台詞**，另出現非主色的「仍要生成其餘台詞」讓步鈕（缺音色歸零或任務啟動即收回；不新增任何確認對話框）；「重試失敗」按鈕（skip-exists 補洞）；**畫廊檢視**（v1.1.1 規格）：列首＝line_id＋台詞單行截斷（hover 顯全文）＋情緒＋角色，takes 為橫排**緊湊卡（約 72px 固定高）**——播放鍵｜波形條（即進度條，點按拖曳 seek）｜時長｜重複徽章｜聽過小圓點，**中繼資料（路徑／取樣率／聲道／hash）按需展開**（`Enter`／`i`，絕對定位浮層不擠壓版面）；篩選列含角色／關鍵字／重複／**只看未聽過**；**連續播放**（`C`）播畢自動接下一個＋預載消除間隙＋「第 n／N 個 take」進度；列數 >60 時以列視窗分頁。
4. **工具抽屜**（齒輪／`Alt+0`）收為四組：**連線與檢查**（session server 覆寫、機器設定、round-trip、完整 doctor 報告）／**引擎**（active 切換、能力一覽、逐引擎 doctor）／**紀錄**（單頁類型 chips、伺服器端分頁、traceback、最近錯誤）／**維護**（回收站、開資料夾、重建靜態頁、冒煙系統診斷、唯讀常數）。Phase C 舊版操作區不重建；舊網址相容映射與 append-only 歷史紀錄保留。

2026-07-21 整合補強：音色工作區桌面左欄改為 sticky 且角色清單獨立垂直捲動，窄視窗退回單欄；選角與方向鍵只把目標捲入左欄可視範圍。一般／專家模式共用同一份 voice-design state、dirty 狀態與音色描述驗證；描述上限由後端單一常數提供（2,000 個 Unicode code point），兩側都即時計數且不截斷。角色移入回收站後會清除該角色播放／A-B／聽過／畫廊索引與掃描 hash 快取，強制重掃候選、production 與 plan；還原亦循同一路徑重建。歷史 manifest／errors 不動，詳細對照與人工驗收見 `docs/VOICE_WORKSPACE_INTEGRATION_QA.md`。

2026-08-11 已清空歷史顯示契約：仍在回收站的音訊會在成品畫廊、台詞行內 take 與音訊型紀錄中顯示「已移除（回收站）」並可還原；永久刪除或清空後，下一次重新整理會從上述操作畫面、數量、篩選與播放清單移除。`production_manifest.csv` 等 append-only 帳本仍完整保留，Take 高水位不得因 UI 隱藏而重用。

**2026-07-21 UX 全流程走查優化（任務書 `UX_AUDIT_TASKS.md`，11 項全數完成）**：

- **候選卡版面**：「設為正式音色」原本會撐成整張卡寬並把同列控制擠出卡外——成因是 v1.1.1 改 72px 橫排卡時，舊直式卡的 `.finalize-button { width:100%; margin-top:8px }` 沒被作用域規則覆寫。已移除該遺留規則；主 CTA 尺寸一律由文字＋padding 決定、不截字，卡片改 `min-height` ＋ `flex-wrap`（極窄時整列換行而非溢出），次要檔名先收縮截斷以保住主 CTA。畫廊 take 卡共用同一基底，一併受惠。
- **等待預期**：任務抽屜與膠囊顯示**經過時間**（用既有 `job.started_at` 換算，重整頁面後仍正確），並在「已開跑但還沒有任何一筆結果」期間顯示首載提示，文案依 §11.3 的相位事件切換為「已送出，等待 ComfyUI 接手」或「ComfyUI 已開始執行；首次載入模型較久」。只設預期、不承諾 ETA。
- **上傳指引**：上傳面板的可用格式改為**依 doctor 實測的 ffmpeg 有無動態顯示**（缺 ffmpeg 時以琥珀色明示 mp3／m4a 暫時不能上傳）；每個拒絕理由對應單一下一步，訊息自陳「上傳參考音檔失敗」而不再套「無法試聽」前綴混淆階段。註：**立體聲與非 PCM16 並非拒絕理由**，`ref_audio.py` 會自動混單聲道並重編碼、只回 warnings，因此介面刻意不提供「請自行轉檔」的指引。
- **候選收斂（UX6.1）**：候選卡新增 ☆／★ 標記（鍵位 `F`）與「只看已標記」篩選，供多候選時先收斂再定音。標記存於 `localStorage`（**不是** `webui_config.json`——settings store 走小而受驗證路線且會丟棄未知鍵，不宜塞入無界路徑清單），純呈現層、不進任何 CSV 或 API，不影響生成／選音／apply。
- **可逆性（UX7.1）**：CSV 編輯器工具列新增「復原上一步」持久入口，與既有 Toast **共用同一個還原閉包**，Toast 消失後仍可救回；有效至下一次變更或儲存為止（儲存、重新載入、新增／複製列、編輯任一儲存格皆歸零）。**未新增任何確認對話框**，破壞性確認框仍只有刪除角色影響預覽與清空回收站兩個。
- **打磨**：切換 active 引擎時以非阻斷摘要列出「N 個角色的正式音色是用 Y 引擎定音」；任務抽屜在部分失敗時**逐筆列出**哪一項與原因（沿用 `item_error` 既有欄位，非只有總數）。

**能力感知（v1.2 E4；v1.3 R3 擴充）**：active 引擎無 `voice_design` 能力時，音色工作區設計區降級顯示說明，替代路徑「**上傳參考音檔克隆**」成為主要入口；此面板對所有引擎常駐開放。流程為上傳或選擇白名單音檔→填逐字內容→產生單句克隆試聽→滿意後才寫入正式 profile，手上已有錄音時不必跑階段①。台詞工作區常駐預估在 profile 的 engine 與 active 引擎不符時顯示 ⚠ 警告（可續跑，由使用者判斷 ref 通用性）。

**新增角色精靈**：四步 stepper 的第 2 步分成 A／B：A「文字描述設計」維持命名→描述＋試音句〔模板句一鍵套用〕→生成並內嵌候選→定音；B「上傳音檔克隆」為命名→上傳／逐字內容→內嵌克隆試聽→完成建立。兩路完成 CTA 都是「去寫台詞」，B 路不建立 voice_design 列，正式 profile 寫入前不會提前定案；落盤與工作區 API 完全一致。

全站微交互（§2.6）：一頁最多一顆琥珀主按鈕；可逆破壞動作＝Toast＋復原，CSV 列的刪除與重排另有工具列「復原上一步」持久入口（v1.4 UX7.1，與 Toast 共用同一還原閉包）；破壞性確認框只保留刪除角色影響預覽與清空回收站；全站單一播放＋聽過標記；驗證於送出時阻擋並定位；候選數／take 數／情緒 chips／專家模式記憶於 `webui_config.json`，候選標記則存於瀏覽器 `localStorage`；引導層文案不出現 selection／profile／apply／manifest 等管線詞。

快捷鍵：`?` 總表、`Alt+1～3` 切工作區、`Alt+0` 開關工具抽屜、`Ctrl+S` 儲存、`Esc` 關閉浮層／抽屜。總覽角色卡以方向鍵 roving focus、Enter 下一步、Del 開刪除流程、Shift+F10 開 ⋯ 選單。**試聽鍵位（v1.1.1 起候選區與畫廊統一；v1.4 UX5.1 校正跨列語意）**：Space 播放／暫停、←→ 換 take、↑↓ 換列、`Shift+←/→` 快退快進 3 秒、`0–9` 跳至 0%–90%、Enter（候選區＝定音表單；畫廊＝展開中繼資料）、`i` 中繼資料、A／B 釘選比對、`F` 候選區標記／取消標記、`C` 連續播放、Del 移入回收站、Esc 停止並清除釘選。

**跨列語意（v1.4 UX5.1 統一）**：←→ 與 `C` 一律**在目前清單範圍內**依序移動——列尾接下一列、到清單頭尾**停住不回捲**；↑↓ 換列同樣到頭尾停住。「第 n／N 個 take」的 N 以目前清單範圍計，候選區與畫廊都顯示。開著「只看已標記」時清單範圍即為已標記的候選，導航與連播自動跟著篩選走。（v1.4 前候選區的 ←→ 其實是在**同一個 sample 內迴繞**、並不跨列，與本文件舊敘述及畫廊行為皆不符，已於 UX5.1 對齊。）

四個試聽場景（候選區／畫廊／台詞行內展開／精靈）共用同一套**播放核心**（單一播放、波形 seek、聽過標記）；但**鍵盤導航層目前只存在於候選區與畫廊**兩處，台詞行內展開與精靈沒有 keydown 監聽，僅能以滑鼠操作——補齊屬獨立的鍵盤任務，尚未進行。

### 11.3 後端結構

- `src/webui/app.py`：FastAPI app factory、lifespan、同源靜態資產掛載與領域 router include；不再承擔業務端點。
- `src/webui/dependencies.py`：集中解析正式執行與測試注入的 CSV、掃描器、路徑守門、任務、專案、回收站、設定與參考音檔服務。
- `src/webui/routers/`：依 projects、characters、csv_data、audio、gallery、jobs、engines、settings、logs、maintenance 等領域保存 HTTP／WebSocket 轉接；`api.py` 只依凍結順序組裝。
- `src/webui/services/`：角色生命週期與 rollback、production plan、workspace scope、cache invalidation、project summary、Range、CSV 顯示資料與紀錄查詢。
- `src/webui/csv_store.py`：四張 CSV schema（voice_design／voice_selection／voice_profiles／script）、`utf-8-sig` 驗證、寫入前備份、原子替換。
- `src/webui/scan.py`：候選／成品掃描、soundfile header、sha256 快取與重複標記。
- `src/webui/jobs.py`：五種任務的單一併發子行程、2000 行日誌 ring、WebSocket 進度與取消。
- `src/webui/security.py`：audio／open-folder 的 `out`、`data`、`logs` 路徑白名單與穿越防護。
- `src/webui/settings.py`：`webui_config.json` 的首次建立、驗證與原子寫入。
- `src/webui/trash.py`：回收站 batch 的移入、還原、列表與永久清空；音訊刪除一律先進 `out/trash/`。
- `src/voice_design_rules.py`：一般 UI、專家 UI、CSV API 與階段①共用的音色描述正規化、Unicode 計數與長度上限。
- `src/webui/ref_audio.py`：multipart 參考音檔上傳、格式驗證、單聲道／PCM16 正規化、hash 去重與不覆寫落地。
- `src/clone_preview.py`：讀取正式 profile 或未定案 ref 參數，經 active 引擎產生 30 秒內單句試聽，只寫 `out/clone_preview/preview_log.csv`。
- `src/pipeline_common.py`：兩階段共用檔名清理、檔名組字、穩定 seed 與相容 re-export。
- `src/generation_runner.py`：共用 run start／逐項執行／取消／generated、skipped、failed 計數與 summary。
- `src/progress_events.py`：共用 `@@PROGRESS` 的 run／phase／item／summary 事件。
- `src/output_writer.py`：Comfy 輸出下載、轉檔、暫存、原子 rename、skip-exists 與暫存音訊移入回收站。
- `src/manifest_writer.py`：保留既有欄位順序與 BOM 的 manifest／errors CSV append。
- `src/audio_validation.py`：WAV／音訊 header、格式、時長與可讀性驗證。
- `src/speech_budget.py`：依台詞長度推算 `max_new_tokens`（逐段）與時長上限（整檔）；`"auto"` 哨兵值的唯一事實來源，三支生成程式與 app_config 共用（見 §12.1）。

任務 API 支援 `voice_design`、`production`、`clone_preview`、`test_one_line`、`review`（`v1`／`v2` 已於 v1.2 Phase C 退役）；同時間只執行一個任務。生成任務以 `@@PROGRESS` 協議回報 generated／skipped／failed；取消會中斷 ComfyUI、停止子行程並把 `__comfy_tmp` 移入回收站。`test_one_line.wav` 已存在時拒絕覆蓋。

**相位事件（v1.4 UX3.2，additive）**：三支生成腳本（`batch_voice_design`／`batch_generate_from_profile`／`clone_preview`）在 `run_start` 之後另發 `{"event":"phase","phase":"queued"}`，並在 ComfyUI 送來該 prompt 的第一則 `executing` 時發 `phase:"executing"`。這是**疊加事件**：`run_start`／`item_done`／`item_error`／`run_summary` 的順序、欄位與 generated／skipped／failed 語意完全不變，未知事件在 `jobs.py` 本來就會安全併入 progress（`_merge_progress` 以 `current.update(payload)` 疊加），因此後端無需改動。實作以 `comfy_client.set_execution_start_hook()` 模組級掛鉤完成，**`src/engines/*` 不受影響**，回呼自身的例外一律吞掉、絕不中斷生成。<br>注意語意界線：ComfyUI 的 `executing` 只代表「已接手並開始跑這張圖」，**模型載入其實發生在 TTS 節點內部**，收到 `executing` 不等於模型已載完——所以相位刻意命名為 queued／executing，而非「模型載入中／生成中」。它要解決的是「ComfyUI 沒接手／佇列塞住」與「ComfyUI 正在忙」分不出來的問題。

v1.1 新增式後端擴充（CSV 格式與 CLI 相容性零改動）：`/api/selection/apply` 接受可選 `character_id`（一步定音只套用單一角色；`run_pipeline.apply_selection` 支援 `character_ids` 子集，CLI 全表行為不變）；`/api/production/plan` 回應含 `lines[]` 逐列彙總（exists／pending／missing_profile，供台詞狀態欄）；`/api/logs/{name}` 支援 `line_id`／`voice_id` 篩選（errors.csv 的 line_id 欄同時承載 voice_design 的 voice_id）；`webui_config.json` 增 `expert_mode` 與 `last_defaults`（候選數、take 數、常用情緒）。

v1.3 R1～R3 新增式後端擴充：`POST /api/ref_audio/upload` 把 wav／flac／ogg（有 ffmpeg 時另含 mp3／m4a）正規化至 `data/ref_audio/`；`POST /api/profile/from_ref` 以白名單音檔＋必填逐字稿 upsert `voice_profiles.csv`，寫入 active `engine` 與 `ref_source`。更換 ref 只改 profile 指標，舊上傳檔保留並列於角色 impact。`clone_preview` 可用既有 profile，或在正式 profile 尚未寫入前接收暫存 ref 參數；輸出可經共用 Range 播放／波形／seek 元件試聽，但不納入 production 統計、畫廊或 manifest。

v1.3 R5 doctor 沿用原六大面向並同步供 CLI `check` 與 Web 卡片：環境區檢查 `data/ref_audio/` 存在且可寫、ffmpeg 有無（缺少只 warn，影響 mp3／m4a）；CSV 區的缺 ref 訊息區分 `candidate`／`upload` 並提供對應下一步；Outputs 增 `clone preview wav` 與 `clone preview log` 統計。

### 11.4 安全與效能

- wav 一律不覆蓋；既存輸出記 `skipped_exists`。
- CSV 寫入前備份至 `data/backups/`，每張表保留最近 30 份。
- `/api/audio` 支援 HTTP Range，解析後路徑必須在白名單內且為音訊檔。
- 波形進入視窗後才解碼；候選超過 200 張時每窗只渲染 60 張。
- 候選與成品掃描結果保留於前端頁面快取，只由「重新掃描／重新整理」強制刷新。
- 後端 WAV header 以 `relative_path + size + mtime_ns` 增量快取於 `logs/.scan_cache.json`；指紋改變時重讀 metadata 並在需要時重新計算真實內容 hash。角色改名／刪除／還原只失效該角色，缺少路徑則按候選或 production 領域修剪；`out/trash/` 不在掃描根內。
- UI 使用系統字體、完整鍵盤焦點框與 `prefers-reduced-motion`，斷網仍可完整載入。

#### 11.4.1 台詞畫廊單檔下載

台詞工作區的畫廊卡片，以及狀態欄 `✓ N takes` 展開後的每一個行內 take，都提供相同的「下載」按鈕，單次只處理該卡對應的正式成品。兩個入口共用同一 take 物件、事件委派、檔名解析與下載流程；行內重新展開不會累積 listener，下載也不會改變播放、聽過、A/B 或連播狀態。支援 File System Access API 的本機 Chrome／Edge 會直接開啟儲存檔案選擇器，預填原始檔名；使用者取消視為正常操作。其他瀏覽器會退回 Blob URL 與 `<a download>` 的一般下載，實際儲存位置取決於瀏覽器的下載設定（啟用「每次下載前詢問位置」時仍可選擇位置）。

後端使用唯讀 `GET /api/audio/download?path=...`；只接受掃描器提供的專案相對路徑，解析後必須仍在 `out/production/`，並拒絕完整磁碟路徑、`..` 穿越、離開根目錄的符號連結、回收站項目、非一般檔案與非音訊副檔名。回應以 attachment 傳輸，Unicode 檔名使用 RFC 5987，下載不移動、覆寫或刪除原始音檔，也不改變畫廊狀態。端點白名單為 `.wav`、`.flac`、`.mp3`、`.ogg`、`.m4a`、`.aac`；現行階段②與 production 掃描器實際產生／列出的格式仍以 WAV 為主。已知限制是 File System Access API 的可用性受瀏覽器與安全來源政策影響，fallback 的目的地則受瀏覽器設定控制。

### 11.5 驗收狀態（2026-07-16）

v1.0 Phase 0～5 已完成並通過 §8 E2E（62 項自動測試）。v1.1 UX 改版（`docs/archive/WEBUI_UX_TASKS.md` U1.1～U2.5）已完成：自動測試 66 項通過（新增 apply 子集、logs 篩選、plan lines[]、settings v1.1 欄位）、CLI `check`／`apply-selection` 回歸不變；`docs/archive/WEBUI_UX_TASKS.md` §5 的 E2E v1.1 腳本中涉及實際生成與瀏覽器操作的項目待人工執行。Phase 6 成品定案屬選配，目前未實作。

v1.2 平台化 C／P／E 與 v1.1.1 試聽 UX G1～G5 已合併為 v1.3 基線；v1／v2／五支單指令 bat／script_template 已退役，G1～G5 任務書歸檔於 `docs/archive/tasks/AUDITION_UX_TASKS.md`。v1.3 D／R 自動驗收完成，R3 已做一次實機克隆預覽；S0～S4 已完成，自動收尾與人工 E2E 狀態見 §14.4 與 `WEBUI_PROGRESS.md`。

## 12. 機器層組態（v1.2 P1 起）

所有「跟這台電腦有關」的設定收編到單一事實來源 `src/app_config.py`，pipeline、webui、CLI 共用。

**讀取優先序**：CLI 參數 ＞ 環境變數（前綴 `AVB_`，如 `AVB_COMFY_SERVER`、`AVB_COMFY_PROBE_HOSTS`）＞ `config/app_config.json`（機器層，gitignore）＞ 內建預設。config 檔內以底線開頭的鍵是註解；值為 `null` 或空字串視同未設定往下層 fallback，因此範本 `config/app_config.example.json` 可整份照抄不改變行為。

| 鍵 | 內建預設 | 用途 |
|---|---|---|
| `comfy.server` | `auto` | `auto`＝依探測清單自動偵測；或指定 `host:port` |
| `comfy.probe_hosts` | 本機 8000/8188/8189/8190 | 自動偵測探測清單，可加區網位址（env 層逗號分隔） |
| `comfy.timeout_seconds` | `30` | ComfyUI HTTP JSON 呼叫逾時 |
| `comfy.ref_upload_mode` | `http` | 階段② ref 音檔進 input 的方式：`http`＝走 ComfyUI `POST /upload/image` 上傳端點（本機與遠端一體適用）；`copy`＝直接複製到本機 input 目錄（離線或特殊安裝用） |
| `comfy.input_dir` | `~\Documents\ComfyUI\input` | `copy` 模式的 ComfyUI input 目錄 |
| `generation.max_new_tokens` | `auto` | 兩階段 workflow 的 max_new_tokens；`auto`＝依台詞逐句推算（見 §12.1），或填明確正整數固定 |
| `generation.max_duration_stage1` | `auto` | 階段① 時長上限（秒），超過視為雜音報錯；`auto` 不低於 20 秒 |
| `generation.max_duration_stage2` | `auto` | 階段② 時長上限（秒）；`auto` 不低於 30 秒 |

### 12.1 生成上限的自動推算（v1.5 L2）

三個 `generation.*` 上限的內建預設是 **`"auto"`**——依該句台詞長度逐句推算，實作在 `src/speech_budget.py`。填明確數字即回到 v1.4 的固定上限行為（舊值 64／20／30），兩種模式都受測試保護。

**背景**：舊預設 `max_new_tokens = 64` 是節點允許的**最小值**（節點自身預設 2048、上限 8192）。模型為 12Hz codec，`64 ÷ 12 ≈ 5.3 秒`——任何台詞都被硬截斷在約 5 秒。同時階段② workflow 的 `output_mode` 曾是 `"Batch (Separate)"`，會使含換行的台詞只保留第一行且不報錯；已改為 `"Concatenate (Merge)"`（單段輸出等價，既有行為不變）。

**兩個上限的作用域不同，因此分開推算**：

| | 作用域 | 用途 | 推算基準 |
|---|---|---|---|
| `max_new_tokens` | **逐段**（節點依換行與 `[pause:]` 切段，每段各自生成） | 生成天花板，太低會**靜默截斷** | **最長一段**估算秒數 × 2 × 12，clamp `[512, 8192]` 且取 64 倍數 |
| `max_duration_stage1/2` | **整個合併 wav** | 雜音偵測，太高會放行胡言亂語 | **全部段落加總 ＋ `[pause:]` 秒數** × 2 ＋ 3 秒，且不低於階段底線（① 20 秒、② 30 秒） |

語速基準：中日韓 4.5 字/秒、拉丁語系 2.8 詞/秒，連續標點各計 0.25 秒換氣。

**兩個設計約束**（改動係數前務必理解）：

- 兩者係數同為 2.0。token 已允許每段跑到估算的 2 倍，時長就不能更嚴，否則會出現「每段都在 token 預算內、合起來卻被判定為雜音」的假陽性。2 倍同時涵蓋語速誤差（慢速情緒演出約 3 字/秒＝基準的 1.5 倍）；真正的跑飛生成是數十倍，雜音偵測能力並未實質削弱。
- token 底線取 **512**（≈42 秒）而非節點最小值 64，是因為它必須高於任何階段的時長底線——確保異常生成「先被時長檢查擋下」而不是「被靜默截斷」。

時長底線＝v1.4 的固定上限，因此**短文本的嚴格度完全不變**，只有長文本才會把上限往上帶；這個改動對既有內容是純粹加法。長篇幅寫作方式與多人對話規劃見 [`LONGFORM_DIALOGUE_TASKS.md`](LONGFORM_DIALOGUE_TASKS.md)。

`run_pipeline.bat check`（與 webui 完整檢查報告）的「設定」分區會列出每一鍵的生效值與來源層（CLI 參數／環境變數／config 檔／內建預設），供排查「為什麼連到這台」。批次腳本 `--server` 未指定時依 env→config 解析，設定為 `auto` 時沿用舊預設 `127.0.0.1:8188`（批次腳本不做探測）。

**安全註記（遠端 ComfyUI）**：webui 本身仍只綁定 `127.0.0.1`，不對外提供服務；把 `comfy.server`／`probe_hosts` 指向另一台機器屬於**對外連線**，ComfyUI API 無認證，僅建議在可信任的區網內使用。

## 13. TTS 引擎抽象（v1.2 Phase E 起）

引擎是可抽換模組：**管線層**（seed 計算、檔名、skip-exists、manifest／errors、時長檢查）引擎無關；**引擎層**只負責「文字（＋參考音）→ 暫存 wav」（檔名含 `__comfy_tmp` 供取消清理）。

- `src/engines/base.py`：介面（`TTSEngine`、`EngineCapabilities`、`DesignVoiceRequest`／`SynthesizeRequest`／`AudioResult`／`CheckItem`）。
- `src/engines/qwen3_comfy.py`：內建引擎＝現行兩階段（封裝 workflow 欄位替換、LoadAudio 檔名、flac→wav、ref 上傳 http/copy 雙模式）。
- `src/engines/comfy_workflow.py`：**泛用引擎**——換 ComfyUI 上的其他 TTS 模型只要在 `config/engines.json` 加一段設定＋放一份 API workflow，宣告式 mapping：`by_key`（依 key 名遞迴替換）＋`by_node`（`節點id.inputs.欄位` 精準指定，值可用 `@text`／`@seed`／`@ref_audio_filename` 等保留字）；壞 mapping 在 doctor 就報中文錯誤。指南：`docs/ADDING_ENGINES.md`。
- `src/engines/registry.py`：讀 `config/engines.json`（缺檔＝內建 qwen3_comfy）；`active_engine` 決定全專案引擎（單一 active，不做逐角色混用）。
- `src/engines/stub_api_engine.py`：非 ComfyUI 的 API 型引擎 TODO 範本（E5）。
- webui API：`GET /api/engines`（清單＋能力＋doctor）、`POST /api/engines/active`（切換）、`GET /api/audio-files`（白名單選檔）。
- 資料欄位：`voice_profiles.csv` 的 `engine`／`ref_source` 與兩份 manifest 的 `engine` 均為 additive（見 §4.3／§4.6）。

## 14. v1.3 角色生命週期與 UX 精煉

### 14.1 確認框與復原盤點（S2）

應用內只保留兩個破壞性確認框：刪除角色的影響預覽，以及輸入「清空」才可執行的清空回收站。其他動作依下表處理：

| 原動作 | v1.3 去向 | 復原／安全路徑 |
|---|---|---|
| 刪除角色 | 保留影響預覽確認框 | 先進回收站，完成 toast 可復原 batch |
| 清空回收站 | 保留輸入「清空」確認框 | 唯一全站清空入口，明示不可復原 |
| 單一 batch 永久刪除 | 不開對話框，8 秒內需按兩次 | 明示永久；只作用於已在回收站的單一 batch |
| 候選／成品單檔刪除 | 不開對話框 | 先進回收站，toast 可復原；profile ref 會阻擋 |
| CSV 刪列 | 不開對話框 | 儲存前只改前端列，toast 可復原 |
| 放棄未儲存內容並重新載入 | 不開對話框 | 重新載入後 toast 可回復剛才的前端列 |
| 拖曳重排試音句 | 不開對話框 | toast 可反向重排；既有 wav 不改名 |
| 手動套用所有選音 | 不開對話框 | 套用前讀取正式音色快照，toast 可原子寫回 |
| 重新選音 | 不開對話框 | 只捲動到候選區；下一次定音前不改正式音色 |
| 切換工作區時有未儲存列 | 不開對話框 | 變更保留在記憶體，回原工作區可續編 |
| 取消生成任務 | 不開對話框 | 屬執行控制，不刪已完成輸出；先中斷 ComfyUI 再停子行程 |
| 瀏覽器關頁／重整 | 保留瀏覽器原生離頁守門 | 非應用破壞性動作；只在有未儲存列時觸發 |
| 定音、精靈、快捷鍵說明 | 保留工作流程表單／說明 dialog | 不是破壞性確認框；定音表單可編 ref_text 與進階欄位 |

### 14.2 術語與文案抽查（S3）

全站使用下列使用者術語；CSV 欄名、API 欄位、檔案路徑與專家模式的技術資訊不翻譯：

| 術語 | 統一定義 | 避免混用 |
|---|---|---|
| 角色 | 跨音色、台詞與成品使用的角色名稱，也是現行跨 CSV 鍵 | 人物、speaker |
| 音色 | 一個角色已定案、可供生成台詞的聲音設定 | profile（僅技術欄位可見） |
| 參考音檔 | 階段②或克隆時用來提供聲音特徵的錄音 | ref、reference（僅技術欄位可見） |
| 候選 | 由文字描述設計後產生、尚待選音的試聽音檔 | sample、candidate（僅檔名／欄位可見） |
| 成品 take | 指定台詞實際生成的一個版本 | 正式檔、production（僅路徑／欄位可見） |
| 回收站 | 所有音訊刪除後先移入的本機兩段式暫存區 | 垃圾桶、直接刪除 |
| 克隆 | 從上傳或既有參考音檔建立同音色語音 | 複製聲音、clone（僅技術識別字可見） |

S3 抽查 20 處：

| # | 位置／動作 | 合規結果 |
|---:|---|---|
| 1 | 總覽「建立第一個角色」 | 動詞開頭，直接開建立精靈 |
| 2 | 角色卡「播放正式音色」 | 使用「音色」，不把 profile 暴露在卡面 |
| 3 | 角色卡「更換參考音檔」 | 使用統一術語並直達共用面板 |
| 4 | 角色卡「刪除角色」 | 原因與影響先在預覽列明，完成提示為「已移入回收站」 |
| 5 | 回收站「還原」 | 完成提示同為「已還原」，衝突時指出仍留在回收站 |
| 6 | 回收站「永久刪除」 | 第二次按鈕明示永久，完成提示列出釋放空間 |
| 7 | 回收站空狀態 | 說明「這裡會保存你刪除的內容」，工具列仍可重新整理 |
| 8 | 連線「儲存設定」 | 完成提示「已儲存連線設定」 |
| 9 | 機器設定「測試連線與上傳」 | 失敗顯示原因，結果區指出需查看項目 |
| 10 | 開啟資料夾 | 完成提示「已開啟」，失敗補「請確認資料夾仍存在」 |
| 11 | 單句冒煙測試 | 副標固定為「系統診斷」，不與角色驗貨混用 |
| 12 | 克隆試聽 | 副標固定為「角色驗貨」，完成後才可「完成建立」 |
| 13 | 克隆上傳失敗 | 顯示上傳／格式／長度原因，提示依錯誤修正後重試 |
| 14 | CSV「儲存」 | 完成提示「已儲存」並列出列數；欄位錯誤會定位 |
| 15 | CSV「刪除列」 | 完成提示「已刪除」且提供「復原」 |
| 16 | 生成前預估 | 預設摘要為「共 N take・略過 M・缺音色 K」，失敗可展開原因 |
| 17 | 成品空狀態 | 提供「回到台詞表格」動作 |
| 18 | 畫廊篩選無結果 | 提供「清除畫廊篩選」動作 |
| 19 | 紀錄無結果 | 提供「清除紀錄篩選」或「重新整理紀錄」動作 |
| 20 | 載入／掃描失敗 | 訊息包含失敗原因，並指向檔案可讀性或重新整理下一步 |

### 14.3 功能保全對照（v1.2 → v1.3）

| v1.2 功能／位置 | v1.3 位置或狀態 |
|---|---|
| 總覽阻斷橫幅與完整 check 入口 | 原位保留；完整內容位於工具抽屜「連線與檢查」 |
| 總覽流程訊號條 | 原位保留，可點直達角色當前階段 |
| 總覽角色卡片牆 | 原位；卡面收為階段／來源徽章、⋯、唯一下一步 CTA，增加 roving focus |
| 總覽「新增角色」 | 保留為唯一直接新增入口；空狀態同一入口 |
| 新增角色 A：文字描述設計 | 精靈 A 路，原生成→候選→定音→台詞流程不變 |
| 音色設計引導區 | 音色工作區「① 設計區」，能力感知與生成候選保留 |
| `voice_design.csv` 全欄、沿用、重排、貼上 | 音色工作區專家模式；重排改 toast 可復原 |
| 候選試聽、波形、seek、聽過、A/B、重複 hash | 音色工作區「② 候選區」，功能不減；⋯／Del 可移入回收站 |
| 一步定音、selection、自動 apply | 候選區「設為正式音色」表單；手動套用仍在專家模式且可復原 |
| `voice_profiles.csv` 編輯、缺 ref、正式音色播放 | 音色工作區專家模式＋定音狀態列；卡片 ⋯ 也可播放 |
| script 引導表、全欄、貼上、line_id 產生器 | 台詞工作區表格／專家模式，原位保留 |
| 生成前預估與缺音色直達 | 台詞工作區；常駐摘要保留，完整卡預設收合可展開（v1.4 起缺音色 K>0 時自動展開並前置示警、阻擋送出） |
| production 正式生成、重試失敗、skip-exists | 台詞工作區主 CTA 與全域任務抽屜，行為不變 |
| 行內成品與畫廊試聽 | 台詞工作區兩種檢視；篩選、虛擬窗、連播、中繼資料全保留 |
| 全域任務抽屜、WS、取消 | 頂部任務膠囊與抽屜；取消改即時狀態控制，不刪既有輸出 |
| 四類紀錄、分頁、篩選、排序、traceback | 工具抽屜「紀錄」單頁＋四個類型 chips，資訊與伺服器分頁不減 |
| server 覆寫、app config、round-trip、doctor | 工具抽屜「連線與檢查」 |
| active 引擎、能力 chips、引擎 doctor | 工具抽屜「引擎」原位保留 |
| 開資料夾、review、冒煙、唯讀常數 | 工具抽屜「維護」；冒煙標為系統診斷，常數併入同組 |
| `?`、Alt、Ctrl+S、試聽快捷鍵 | 全域總表保留，新增角色卡、Del、⋯ 與精靈 B 路說明 |
| CSV 備份、原子替換、UTF-8 BOM | 後端規則不變；新增依鍵刪列與原序回插亦走相同規則 |
| `/api/audio` Range 與路徑白名單 | 保留；新增 `data/ref_audio`／`out/clone_preview`，排除 trash 播放 |
| CLI 六指令與兩階段生成核心 | 行為不變；`--progress-json` 既有事件的順序、欄位與語意不變，v1.4 僅**疊加** `phase` 事件（見 §11.3）；`clone_preview.py` 純疊加 |
| Phase C 舊網址相容映射 | 保留映射；不重建已退役 v1／v2 UI |
| append-only manifest／errors | 帳本保留全部歷史且不改寫；回收站項目顯示可還原狀態，永久清空後從操作型畫面隱藏 |
| — | 角色 ⋯「刪除角色」：impact→範圍→回收站→toast 復原 |
| — | 候選／成品／行內／精靈音檔 ⋯ 或 Del：單檔移入回收站；ref 阻擋 |
| — | 工具抽屜「維護→回收站」：列表、還原、永久刪除、清空、自動清理 |
| — | 上傳參考音檔：格式／長度／單聲道／PCM16／靜音裁切／hash 去重 |
| — | 從參考音檔建立或更換正式音色，寫入 `ref_source`／active `engine` |
| — | 克隆試聽：獨立 preview log、共用播放卡、不進 production 統計 |
| — | 新增角色 B：上傳→逐字內容→克隆試聽→建立→台詞 |
| — | `設計／克隆` 來源徽章與 R5 上傳／ffmpeg／clone preview doctor |
| — | 確認框最少化：可逆動作 toast＋復原，完整盤點見 §14.1 |
| — | 全站術語、空狀態與四組工具資訊架構，見 §14.2 |

### 14.5 角色顯示名稱（2026-07-27）

- 畫面上的角色名稱可由總覽角色卡 ⋯ 選單就地重新命名；儲存後會同步四張核心 CSV 的 `character_id`、系統產生的 profile ID、take selection、manifest／errors 索引及各工作頁草稿，不再只建立畫面別名。
- `out/voice_design_candidates/{角色}` 與 `out/production/{角色}` 內既有 wav 會連同檔名搬到新角色目錄，所有引用路徑一併更新。搬移前逐檔預檢，目標檔或不明同名角色只要有衝突就整批拒絕；全程只用不覆寫 rename，失敗會回復已寫 CSV 與已搬音訊。
- `data/character_labels.csv` 自 CN1-F02 起只保留舊版相容用途：若偵測到「舊 ID → 新顯示名稱」且使用者已手動改過部分核心表，重新命名 API 會進入修復模式完成剩餘同步並移除該別名。重新命名完成後舊 ID 會真正釋放，可建立同名新角色。

### 14.6 克隆試聽重新生成（2026-07-27）

- 工作區完成第一次克隆試聽後，按鈕會改為「再生成一版」；新增角色精靈 B 路也提供相同入口。
- Web 每次啟動克隆試聽都由後端產生新的 seed，因此同一段參考音檔與同一句文字可得到不同版本；直接使用 CLI 且未指定 `--seed` 時仍維持既有可重現結果。
- 生成新版期間上一版播放器與正式音色草稿繼續保留；新版失敗或取消也不會清空上一版，只有新版成功才切換目前結果。
- 每個成功版本各自保留 wav 並追加 `out/clone_preview/preview_log.csv`；不覆寫舊檔，也不進入 production manifest 或正式成品統計。

### 14.4 S5 走查狀態（2026-07-17）

| 項目 | 狀態 | 結果 |
|---|---|---|
| 全套 pytest | ✅ | 184 passed；另 1 fail 是使用者既有、未提交的 `run_webui.bat` 缺少舊測試要求的精確依賴探測字串，本次未修改該檔 |
| 還原衝突不覆寫 | ✅ | 隔離測試驗證同名原位保留、衝突項留在 trash，其餘檔案與 CSV 正常回位 |
| profile 參考音檔單檔刪除阻擋 | ✅ | 隔離 API 測試回 409，訊息指向更換參考音檔或刪除角色 |
| manifest／errors append-only 與已移除狀態 | ✅ | 刪除／還原前後 hash 與歷史列保留；trash／已清空兩種狀態不暴露播放路徑 |
| 上傳格式、長度、hash 去重與 Range | ✅ | wav／flac／ogg、ffmpeg 分支、2～60 秒邊界、PCM16 mono、同內容重傳與 206 seek 全通過 |
| clone preview 隔離與協議 | ✅ | 不進 production 統計／manifest；preview log、30 秒上限、取消／失敗暫存回收與 progress JSON 全通過 |
| CLI 六指令 `--help` 與 `--progress-json` | ✅ | `check/status/voice-design/apply-selection/production/review` 六指令及兩支 batch 協議回歸通過 |
| 音訊刪除紅線 | ✅ | runtime 無 `unlink`／`os.remove`／`sf.write`；全 `src` 的 `os.remove` 只允許 trash 清空路徑 |
| 實際 CLI `check` | ✅ 有警告 | exit 0、ComfyUI `127.0.0.1:8000` queue 0、HTTP ref upload ready、ffmpeg 可用、clone preview 1 wav／1 log；現況另提示 AKI／LUNA candidate ref 原檔缺失，需使用者更換參考音檔或重新定音 |
| AKI／LUNA／BOSS impact 實料直算 | ✅ | API 邏輯與磁碟直接計數一致：AKI 0 候選／3 成品、LUNA 0／3、BOSS 0／0 |
| D 階段瀏覽器刪除／復原 | ✅ 使用者已確認 | 使用者於 D Gate 回覆全部正常；角色刪除跨列繼承 bug 修正後亦已重測 |
| B 路音質、全鍵盤、斷網與清空空間 | ⏳ 人工 | 必須由使用者操作，清單如下，不由自動測試代填 |

人工收尾清單：

1. 上傳約 8 秒且確有授權的錄音，填逐字內容，完成克隆試聽與正式音色；到台詞工作區生成 3 takes，確認音色與參考一致。
2. 全程只用鍵盤重走一次：總覽新增角色→精靈 B 路→生成 1 take→試聽→回總覽方向鍵選卡→Del→確認→toast 復原。
3. 對該角色的一個成品 take 執行 Del→復原→再 Del，確認回收站可見；角色整體刪除後確認紀錄顯示「已移除」，再還原。
4. 輸入「清空」清空回收站，確認列表歸零與磁碟空間釋放。
5. 中斷外網後重新整理，確認上傳、試聽、回收站與四組工具抽屜仍可使用；逐項確認 S0 已勾選功能的新位置。

---

## 15. 全站專案／角色工作樹（2026-07-28）

### 15.1 定位與資料邊界

- 左側工作樹是總覽、音色、台詞與台詞畫廊共用的唯一角色導航；桌面為固定側欄，窄版為有焦點圈限的抽屜。
- 專案只是可同步的邏輯分類，不是磁碟資料夾。專案建立、改名、封存與角色移動都不改 WAV、核心 CSV、manifest、輸出路徑或 ComfyUI workflow。
- `data/projects.json` 使用 schema version 1。每個實體專案保存穩定 `project_id`、顯示 `name`、`archived`、`sort_order` 與 `character_ids`；一個角色最多只能屬於一個專案。
- 「全部角色」「未分類」「已封存」是 UI 衍生節點，不寫入 JSON；完成度、候選數與 take 數也只由現有 flow／scan 資料即時計算。
- 專案資料由 `src/webui/projects.py` 驗證並寫入；每次正式變更先備份至 `data/backups/projects_*.json`，再以同目錄暫存檔、flush、fsync 與原子替換完成。損壞或不一致的正式檔會阻斷寫入，不會被靜默清空。

### 15.2 API 與全域工作上下文

| API | 用途 | 安全界線 |
|---|---|---|
| `GET /api/projects` | 專案樹、有效角色、未分類、真實流程摘要與 doctor issues | 不寫入、不掃描 WAV bytes／hash |
| `POST /api/projects` | 建立空專案 | 不自動搬移既有角色 |
| `PATCH /api/projects/{project_id}` | 修改專案顯示名稱 | `project_id` 與所有工作資料不變 |
| `POST /api/projects/{project_id}/archive` | 封存專案 | membership 與角色資料保留 |
| `POST /api/projects/{project_id}/unarchive` | 取消封存 | 不改角色資料 |
| `DELETE /api/projects/{project_id}` | 刪除空專案 | 非空專案回 409；不進音訊回收站 |
| `POST /api/projects/move-character` | 移至專案或 `null` 未分類 | 單次原子 membership 更新，不改 WAV／CSV／manifest |

`webui_config.json` 的 `workspace_context` 是跨頁簽單一 UI 狀態來源，保存目前專案／角色、展開節點、側欄寬度與收合、總覽卡片／清單模式，以及各專案最後角色。membership 不存於此設定，也不存於 localStorage。失效、刪除或封存選取會套用安全 fallback，不讓右側工作區停在空白狀態。

### 15.3 工作區與生命週期整合

- 總覽：全部角色維持逐角色流程；專案／未分類範圍顯示一條彙總流程與同資料來源的角色卡片或七欄清單。
- 音色：舊的重複角色側欄隱藏，角色選取只來自全域樹；一般／專家內容、草稿與播放狀態沿用原流程。
- 台詞：以非破壞 row filter 顯示專案或角色列，仍保留原 CSV row index、dirty state、貼上、儲存、line ID、plan 與行內 takes。
- 畫廊：篩選、波形、seek、下載與連續播放佇列服從同一專案／角色範圍。
- Web 兩階段生成會先把目前範圍展開成已驗證的 `character_ids`；未指定範圍時 CLI 舊行為不變，專案物件不進生成核心、manifest 或輸出路徑。
- 角色改名仍委派既有全系統 rename 交易，並把 projects snapshot／membership 納入 rollback。完整刪除才移除 membership 並把原 `project_id` 寫入 trash metadata；還原優先回原專案，原專案封存仍可回復，已不存在則進未分類。

### 15.4 效能、驗證與交接

- 收合專案不 render 角色子列；搜尋採 160ms debounce；一般角色移動只更新來源與目標分支，不重新 fetch、不掃 WAV、不算 hash、不觸發 ComfyUI。
- 100 角色自動效能案例確認：收合為 0 個角色子列，展開為 100；後端摘要使用 casefold 索引，完成時間低於測試門檻。
- 專案資料層、全域 state、樹 UI、移動／復原、改名 rollback、刪除／還原、全站範圍、窄版／鍵盤、音訊紅線與 CLI 回歸均已有自動測試。
- 最終資料格式、API payload、復原程序、測試矩陣與 A～H 人工驗收表，以 [`docs/PROJECT_TREE_DESIGN_QA.md`](docs/PROJECT_TREE_DESIGN_QA.md) 為準。2026-07-28 執行環境沒有可用瀏覽器工作階段，人工項目保留為「未測」，不得以自動測試代填。

---

## 16. 台詞再生成、安全取代與全站音訊多選（2026-08-11）

### 16.1 Take 語意與計畫

- `script.csv.take_count` 是這句台詞希望目前保有的 active take 數目標。普通 Production 只補 `missing_count = max(0, target_count - active_count)`，不再假設必須存在 Take 1～N。
- `takeNN` 是曾成功落地的歷史版本序號，成功使用後永不重用。下一號合併 active production、append-only production manifest、trash 原始路徑與 open generation reservation 的最大值加一。
- Production plan additive 回傳 `target_count`、`active_count`、`missing_count`、`active_take_numbers`、`historical_max_take`、`next_take_number` 與 `planned_take_numbers`。CLI production 與 WebUI 使用同一 `production_takes.py` 索引。
- 刪除 take 只整理音訊，不改 `take_count`；專案改名或角色移動不影響 line ID、take 號、production path 或歷史高水位。

### 16.2 互動 Generation Batch

- `POST /api/production/batches` 以 `append_batch` 或 `replace_batch` 建立單句互動批次；`GET /api/production/batches?line_id=...` 供 reload／restart 重建畫面狀態。補完、取消與 Undo 使用同 batch identity 的專用端點。
- `data/production_batches.json` 保存 schema version、batch ID、line／profile snapshot、requested count、take reservation、seed、成功／失敗結果與 replacement recovery state。每次寫入先備份、fsync 後原子替換，最多保留 30 份。
- 「再生成一批」保留舊 takes，臨時數量不寫回 script；profile、reference、text、emotion、engine 必須與送出時 snapshot 一致。只有互動批次把 batch ID 加入 seed salt，普通 CLI deterministic seed 不變。
- 「取代現有 takes」在送出時記錄全部 old active path／size／SHA-256。新批未達目標時舊檔不動；只在完整成功且重驗 snapshot 後，才透過既有 TrashManager 將所有舊檔移入同一 batch。
- 部分成功會保留舊檔與已成功新檔，可重試未成功 reservation 或取消取代。Undo 只還原舊 snapshot，新 takes 保留。

### 16.3 Ctrl 多選與 Batch Trash

- `webui/static/js/audio-selection.js` 集中管理短期 selection、Ctrl 點擊、protected state、ARIA、浮動操作列、`Esc`／`Delete` 與 scope reset。Voice candidate、Production 行內／畫廊、Clone Preview 與新增角色精靈都只提供共用 DOM contract。
- 正式 profile 正在引用的 reference 顯示鎖定且不可選。普通 click／play／seek／metadata 不變；切 workspace、專案、角色、主要 view、filter 或 dialog 會清除離開可見集合的 selection。
- `POST /api/audio/trash/batch` 一次接收最多 500 個相對路徑，後端逐檔重驗 root、canonical path、一般檔、副檔名、symlink、存在性、profile ref、take selection 與 open replacement。合法項目共用一個 trash batch，無效項以 `skipped[].reason` 部分成功回報。
- 單檔回收、Ctrl 批次回收與 replacement old snapshot 共用 `AudioTrashService`／`TrashManager` 安全邊界。Undo 不覆寫；只失效受影響的 candidate／production／clone preview 範圍。

### 16.4 角色生命週期與診斷

- 角色 rename transaction 現在同步 `production_batches.json` 與所有 trash manifest 的角色／profile／復原來源路徑。trash 實體 WAV 位置不動；任一清單改寫失敗會回復本輪清單與整個 rename transaction。
- 角色有 open batch 時 impact 與 delete 都回報阻擋。完整刪除會將 closed batch 快照放入同一角色 trash metadata，並在還原且角色核心列已恢復後冪等接回；衝突 ID 不覆寫。
- `/api/check` 的 `production_batches` 欄位回報 state 可讀性、batch／open 數與 orphan 引用。完整技術與 QA 見 [`docs/qa/PRODUCTION_REGENERATION_QA.md`](docs/qa/PRODUCTION_REGENERATION_QA.md)、[`docs/qa/AUDIO_MULTISELECT_QA.md`](docs/qa/AUDIO_MULTISELECT_QA.md) 與 [ADR-0001](docs/adr/0001-production-take-and-replacement-semantics.md)。
