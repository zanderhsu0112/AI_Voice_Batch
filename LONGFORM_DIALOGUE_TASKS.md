# AI_Voice_Batch — 長篇幅台詞與多人對話任務書（v1.5）

> 定位：解除「台詞可以寫很長、生成只有 5 秒」的硬限制（**Phase L 長篇幅**），並規劃多角色對話的產出路徑（**Phase M 多人對話**）。
> 前置閱讀：`AGENTS.md`、`PROJECT_OVERVIEW.md`（§5.3、§6、§12）、`PLATFORM_TASKS.md`（§4 機器層設定歸屬）、`WEBUI_PROGRESS.md`。
> 權威關係：`AGENTS.md` 前置紅線（不覆蓋／不刪音訊、中文註解、utf-8-sig、錯誤進 errors.csv）與 `docs/archive/WEBUI_TASKS.md` §6 全域規則繼續有效。`generation.*` 設定鍵的所有權仍屬 `PLATFORM_TASKS.md` §4，本檔只擴充其值域，不搬移歸屬。
> 版本：v1.5（2026-08-07）
> **狀態：Phase L 的 L1／L2 已完成**（2026-08-07，pytest 320 passed）。L3／L4 與 Phase M 未開始。

---

## 0. 目標與非目標

**目標**：①讓一句台詞能生成到它實際需要的長度，而不是被寫死的 token 上限截在 5 秒；②時長上限改為依台詞長度自動推算，不再是全域固定值；③盤點多人對話的兩條可行路徑並保留裁決點。

**非目標**：不改 `script.csv` 既有欄位語意；不動 skip-exists／manifest／errors 的既有契約；不重跑或覆寫任何既有成品（既有 wav 一律保留，行為變更只影響新生成）；不在本檔內裁決 Phase M 的 A／B 方案（見 M0）。

---

## 1. 根因鏈（已於 2026-08-07 逐項驗證）

現象：台詞工作區輸入框可以貼很長的文字，但生成出來的 wav 只有 5 秒左右。

**這不是輸入被截斷，是生成被寫死在 64 個 token。** 三個環節疊在一起，其中第 3 項會靜默丟資料：

| # | 環節 | 位置 | 現值 | 影響 |
|---|---|---|---|---|
| 1 | 生成 token 上限 | `src/app_config.py:41` | `64` | 硬截斷在 ≈5.3 秒 |
| 2 | 音長上限 | `src/app_config.py:42-43` | `20.0` / `30.0` 秒 | 超過即判定為生成雜音、整句失敗 |
| 3 | 節點輸出模式 | `workflows/qwen_tts_reference_voice_api.json:61` | `"Batch (Separate)"` | 多行文字只有**第一行**會被保留，其餘靜默丟棄 |

### 1.1 環節 1：`max_new_tokens = 64`

傳遞路徑：`src/app_config.py:41` → `src/batch_generate_from_profile.py:45` → 同檔 `:257` → `src/engines/qwen3_comfy.py:241` → workflow 節點 38 `Qwen3TTSVoiceClone`。

節點自己的定義（`~/Documents/ComfyUI/custom_nodes/qwen3-tts/nodes.py:418-427`）是 `default 2048, min 64, max 8192`。**專案把它釘在最小值。** 連當初從 ComfyUI 匯出的 workflow JSON 都還是 1024／2048（`qwen_tts_voice_design_api.json:36`、`qwen_tts_reference_voice_api.json:66` 為 64），是 `replace_workflow_fields` 依 key 名遞迴替換時蓋掉的。

換算：模型為 `Qwen3-TTS-12Hz-0.6B-Base`（`qwen_tts_reference_voice_api.json:28`），codec 為 12Hz，即每秒 12 個 token。`64 ÷ 12 ≈ 5.3 秒`，與實測現象相符。

**注意**：調高此值**不會**讓短句變長——它只是天花板，模型遇到 EOS 就停。既有短台詞的輸出不受影響。

### 1.2 環節 2：音長上限 20／30 秒

`src/audio_validation.py:19-27` 在 `finalize_engine_wav` 內檢查最終 wav 時長，超過即拋錯。階段① 20 秒（`batch_voice_design.py:45`）、階段② 30 秒（`batch_generate_from_profile.py:46,263`）。

這個上限的**原始用途是雜音偵測**——擋住模型跑飛、無限重複的胡言亂語。放寬它會等比削弱這層保護，因此不應直接拉到最大值（見 L2）。

### 1.3 環節 3：`output_mode = "Batch (Separate)"`（會靜默丟資料）

節點在 `nodes.py:960-965` 依 `output_mode` 決定回傳合併音檔或 batch；ComfyUI 的 `SaveAudio` 對 batch 是**逐項存成獨立檔案**（`comfy_extras/nodes_audio.py:159` → `comfy_api/latest/_ui.py:286` 的 `for batch_number, waveform in enumerate(audio["waveform"].cpu())`）；而專案在 `src/engines/qwen3_comfy.py:106` 只取 `audio_files[0]`。

結果：只要台詞含換行，**第 2 行以後的音訊會被丟掉且不報錯**。

階段① 的 voice design workflow 已是 `"Concatenate (Merge)"`（`qwen_tts_voice_design_api.json:34`），不受此問題影響。

---

## 2. 節點既有能力（已存在、目前被環節 3 擋住）

`Qwen3TTSVoiceClone` 的 `_parse_text_with_pauses`（`nodes.py:365-389`）會：

- **依換行切段**，每段各自呼叫 `generate_voice_clone` 後串接（`nodes.py:933-947`）。
- 支援 `[pause:0.8]` / `[p:0.8]` 顯式停頓標記，插入對應長度靜音。

而台詞 `text` 欄位早就是 textarea（`webui/static/js/script-workspace.js:466` 的 `multiline: ["text"]`），CSV 也能保存換行。

**因此長獨白的正確寫法是分行＋停頓標記，而不是塞成一整段**：

```
我早就知道你會來。[pause:0.8]
只是沒想到，是這種樣子。
```

這樣 token 上限是**逐句**生效而不是整段生效，斷句與語氣也自然得多。前提是環節 3 必須先修好。

---

## 3. 使用者裁決（2026-08-07）

1. **時長上限依台詞長度自動推算**，不採用「全域填一個固定值」的做法。
2. 其餘項目先記錄，擇期處理。

---

## 4. Phase L — 長篇幅台詞

### L1 解除三道關卡 — ✅ 已完成（2026-08-07）

實作與原規劃的差異：**沒有建立 `config/app_config.json`**。因為 L2 直接把三個上限的內建預設改成 `"auto"`，關卡 1、2 已由推算機制解除，不需要機器層設定檔；使用者要固定上限時才填數字。關卡 3（`output_mode`）依原規劃改為 `"Concatenate (Merge)"`。

<details><summary>原規劃內容</summary>

#### L1 解除三道關卡（最小可用，純設定＋一詞 JSON）

1. 建立 `config/app_config.json`（目前**不存在**，全專案走內建預設）：`generation.max_new_tokens` 提高至節點預設 `2048`、`generation.max_duration_stage2` 提高至實際需要的秒數。
2. `workflows/qwen_tts_reference_voice_api.json:61` 的 `output_mode` 改為 `"Concatenate (Merge)"`。

**單行台詞行為完全等價**：單一 segment 時 `concat=True` 與 `concat=False` 產出的張量形狀與內容相同（`nodes.py:330-363`），既有輸出不受影響。

**驗收**：一句 30 字以上的中文台詞生成後時長明顯超過 5.3 秒；一段含兩行＋`[pause:1.0]` 的台詞產出單一 wav 且兩行都在；既有短台詞重跑（新 line_id）的時長與音質無感知差異。

</details>

### L2 依台詞長度自動推算 — ✅ 已完成（2026-08-07）

落地檔案：`src/speech_budget.py`（新增，估算器與 `"auto"` 哨兵的唯一事實來源）、`src/app_config.py`（值域擴充）、三支生成程式（模組常數 → 逐項推算）、`src/webui/routers/settings.py` 與 `webui/static/js/settings-tools.js`（顯示）、`config/app_config.example.json`、`tests/test_speech_budget.py`（新增 11 項）。

**與原規劃的兩處偏差（皆為實作時發現的問題，已寫入 `PROJECT_OVERVIEW.md` §12.1）**：

1. **模組位置**：估算器獨立為 `src/speech_budget.py`，而非併入 `pipeline_common.py`。理由是它被三支生成程式、`app_config` 與 webui 共同使用，且不依賴任何音訊套件，獨立後可單獨測試；比照 `voice_design_rules.py` 的既有做法。
2. **時長係數由 1.5 改為 2.0**：原規劃的 1.5 在實測中太緊——101 字的四行台詞只給到 33.4 秒，但慢速情緒演出（約 3 字/秒，是估算基準 4.5 字/秒的 1.5 倍）實際需要 30.4 秒，幾乎沒有餘裕。改為與 token 相同的 2.0，兩個上限才彼此一致：token 已允許每段跑到估算的 2 倍，時長不該更嚴，否則會出現「每段都在 token 預算內、合起來卻被判定為雜音」的假陽性。

**實測值**（`AUTO_DURATION_FLOOR_SECONDS = 30.0` 的階段②）：

| 台詞 | 估算總長 | max_new_tokens | 時長上限 |
|---|---|---|---|
| 10 字單行 | 2.2s | 512 | 30.0s（底線） |
| 33 字兩行含 `[pause:0.8]` | 5.5s | 512 | 30.0s（底線） |
| 101 字四行含 `[pause:1.5]` | 20.3s | 512 | 43.6s |
| 300 字單行 | 66.7s | 1600 | 136.3s |

注意第 2、3 列：多行台詞的 token 預算維持 512（逐段生效，每段都短），但時長上限跟著總長成長——這正是兩個作用域分開推算的目的。

<details><summary>原規劃內容</summary>

#### L2 依台詞長度自動推算（本檔核心）

新增共用估算器（建議置於 `src/pipeline_common.py`，三支生成程式共用）：

```
estimate_speech_seconds(text) -> float
  ・CJK 字元 ÷ 4.5 字/秒
  ・拉丁語系詞數 ÷ 2.8 詞/秒
  ・句末標點各 +0.25 秒（不發音但貢獻停頓）
  ・[pause:N] / [p:N] 的 N 直接加總
```

**兩個上限的作用域不同，必須分開推算——這是本任務最容易做錯的地方：**

| | 作用域 | 目的 | 推算基準 | 係數 |
|---|---|---|---|---|
| `max_new_tokens` | **逐段**（節點每段各自 generate） | 生成天花板，太低會截斷 | **最長一行** | 估算秒數 × 12 × **2.0**（寬鬆），clamp 至 `[64, 8192]`、向上取 64 的倍數（節點 `step=64`） |
| `max_duration` | **整個合併檔**（驗最終 wav） | 雜音偵測，太高會放行胡言亂語 | **全部行加總 ＋ 全部 pause 秒數** | 估算秒數 × **1.5** ＋ 底線 3 秒（收緊） |

用錯作用域的典型症狀：長獨白每一行都生得好好的，但總長超過上限，整句被判定為雜音而失敗。

**設定介面**：`generation.max_new_tokens` 與 `generation.max_duration_stage1/2` 的值域擴充為 `"auto"`（新預設）或明確數字（手動覆寫）。`src/app_config.py:136-138` 的 parser 需接受 `"auto"` 哨兵值；`run_pipeline.bat check` 的設定分區需能顯示 `auto` 及其對某句台詞的實際推算值。

**注意時序**：三支生成程式目前在 **import 時**把這兩個值讀成模組級常數（`batch_generate_from_profile.py:45-46`、`batch_voice_design.py:44-45`、`clone_preview.py:35-36`），改成逐項推算需要把它們移進 item 迴圈。這會動到 `generation_runner.py` 的 item lifecycle 邊界，是本 Task 的主要改動風險。

**驗收**：同一批台詞中，短句與長句各自拿到不同的 token 與時長上限；填明確數字時行為與 L1 完全一致（回歸保護）；`auto` 下人為製造的跑飛生成仍會被時長檢查擋下。

</details>

**驗收結果**：`pytest tests` 320 passed / 2 skipped（唯一失敗 `test_run_webui_bat.py` 源自使用者未提交的 `run_webui.bat` 編輯，與本任務無關）。`run_pipeline.py check` 的設定分區正確顯示三鍵為 `auto`。**尚未做實機生成驗收**——需要 ComfyUI 在線跑一次長台詞。

### L3 寫作方式的 UI 揭露

換行切段與 `[pause:N]` 目前**完全沒有在介面上說明**，使用者不會知道可以這樣寫。至少於台詞工作區加上就地提示（不新增對話框，符合 §11.2 微交互規則）；`[pause:N]` 標記不應計入台詞字數統計。

### L4 文件與檢查

同步 `PROJECT_OVERVIEW.md` §5.2／§5.3／§12 的常數敘述與 `config/app_config.example.json` 的註解鍵；`doctor`／`check` 增加一項「`max_new_tokens` 是否被釘在最小值 64」的警示。

---

## 5. Phase M — 多人對話

### M0 方案裁決（gate，未決）

節點包已內建三塊拼圖：

- `Qwen3TTSScriptProcessor`（`nodes.py:1254-1302`）：解析 `角色A: [開心] 你好！` / `[pause:1.0]` 腳本語法，輸出 `texts` / `instructs` / `roles` / `pauses` 四個 LIST。
- `Qwen3TTSRoleBank`（`nodes.py:1221-1251`）：角色名 → clone prompt 對照表，單節點 3 個角色，可用 `prev_role_bank` 串接擴充。
- `Qwen3TTSAdvancedDialogue`（`nodes.py:1305-1385`）：依 `roles` 逐句切換音色生成，合併為單一音檔。

**方案 A（建議）— 維持逐句生成，新增「對話合併」匯出**

照 `script.csv` 順序把選定的 take 串接、句間插靜音。不動生成路徑，逐句 wav／take／skip-exists／manifest／畫廊全部保留；改一句台詞不必重跑整段對話。

**方案 B — 改用 `Qwen3TTSAdvancedDialogue` 單圖產出**

兩個實質障礙：

1. **只輸出一條合併音檔**（`nodes.py:1383-1385`），沒有逐句檔 → 逐句 wav、take、skip-exists、manifest、畫廊試聽整套失效。遊戲配音通常需要逐句檔。
2. `texts` / `instructs` / `roles` / `pauses` 是 `LIST` 型別、不是 widget，API 格式必須靠上游 `ScriptProcessor` 餵；而每個角色需要一組 `LoadAudio` → `VoiceClonePrompt` → `RoleBank`，**節點數隨角色數變動**。專案現行的 `replace_workflow_fields`（依 key 名全域替換）與 `replace_load_audio_filename`（`qwen3_comfy.py:155-163`，會把**所有** LoadAudio 換成同一個檔）都撐不住，必須改成動態組圖。

另註：`AdvancedDialogue` 內部把語言寫死為 `["auto"]`（`nodes.py:1368`），不吃 `script.csv` 的 language。

**裁決建議**：走 A；B 僅在「就是要一條連續對話、且不需要逐句檔」時才划算。兩者不互斥，A 落地後仍可另加 B 作為獨立匯出模式。

### M1（採 A 時）對話合併匯出

依 `script.csv` 列序合併選定 take，句間靜音長度可設定；輸出至獨立目錄，不進 production manifest（比照 `clone_preview` 的隔離做法）。需先確認 take 選用機制的現況——`STORAGE_TASKS.md` §2 提及 `take_selection.selected_take_path`，須查證該表是否已實作。

### M2（採 B 時）動態組圖

新增可變節點數的 workflow builder，不沿用 `replace_workflow_fields` 的全域替換。屬引擎層改動，依 `docs/ADDING_ENGINES.md` 走新引擎或既有引擎的新 stage。

---

## 6. 環境待辦（非程式碼）

### E1 custom_nodes 重複註冊

`~/Documents/ComfyUI/custom_nodes/` 下 `qwen3-tts` 與 `comfyui-Qwen3-TTS-Multi-character` **註冊了完全相同的 12 個類別名**（兩者 `__init__.py:18-31` 的 `NODE_CLASS_MAPPINGS` 一致），但 `nodes.py` 內容不同（53207 bytes / 2026-03-06 vs 46950 bytes / 2026-02-25）。ComfyUI 按字母序載入，後載的 `qwen3-tts` 覆蓋前者。

**本檔所有節點行為的分析均以實際生效的 `qwen3-tts`（較新那份）為準。** 建議移除或停用重複的一份，否則載入順序一改，行為就跟著變。

另有 `qwen3-tts-comfyui` 使用 `FB_` 前綴、不衝突；其 `example/Multi-character dialogue.json` 可作為 Phase M 的參考範例。

---

## 7. 允許修改清單

| 檔案 | Task | 改動性質 |
|---|---|---|
| `config/app_config.json` | L1 | 新建（gitignore，不進版控） |
| `workflows/qwen_tts_reference_voice_api.json` | L1 | `output_mode` 一詞 |
| `src/pipeline_common.py` | L2 | 新增估算器 |
| `src/app_config.py` | L2 | 值域擴充 `"auto"` |
| `src/batch_generate_from_profile.py`／`batch_voice_design.py`／`clone_preview.py` | L2 | 模組常數 → 逐項推算 |
| `src/run_pipeline.py` | L2/L4 | `check` 設定分區顯示 |
| `webui/static/js/script-workspace.js` | L3 | 就地提示 |
| `PROJECT_OVERVIEW.md`／`config/app_config.example.json` | L4 | 文件同步 |

Phase M 的允許清單待 M0 裁決後補。

---

## 8. 風險

- **雜音保護削弱**（L1/L2）：時長上限是唯一擋跑飛生成的機制，放寬即等比削弱。L2 的收緊係數就是為此保留的。
- **既有輸出不受影響但也不會更新**（L1）：skip-exists 保護既有 wav；要聽到差異需新 line_id。台詞工作區在改寫已生成的台詞時會清空 `line_id`（`script-workspace.js:480-491`），此路徑自然成立。
- **生成時間拉長**（L1/L2）：token 上限提高後單句耗時上升，長獨白按行分段會逐段生成，總時間隨行數線性增加。任務進度回報的 item 粒度不變（仍為一句一 item），使用者可能感覺單一 item 卡很久。
- **L2 的 import 時序改動**（L2）：模組級常數移進迴圈會碰到 `generation_runner.py` 的 lifecycle 邊界，需完整回歸三支生成程式。
