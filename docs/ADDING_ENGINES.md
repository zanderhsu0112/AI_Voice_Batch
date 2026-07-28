# ADDING_ENGINES — 新增 TTS 引擎指南

> 適用：想把兩階段配音管線換到 **ComfyUI 上的其他 TTS 模型**（主要路徑，不用改程式），
> 或接一個 **非 ComfyUI 的 API 型引擎**（進階，需要寫一個 Python 類別）。
> 前置閱讀：`PROJECT_OVERVIEW.md` §12（組態）與 §13（引擎）。

---

## 概念：引擎只管「文字（＋參考音）→ 音訊」

seed 計算、輸出檔名、skip-exists（不覆蓋）、manifest／errors 紀錄、時長檢查全部在**管線層**，
不管換什麼引擎都不變。引擎收到的請求裡 seed 與檔名已經算好；引擎的責任是把音訊落地成暫存 wav。

引擎註冊表＝`config/engines.json`（版控）。`active_engine` 決定全專案用哪個引擎（單一 active，不做逐角色混用）。

---

## 路徑 A：ComfyUI 上的新模型（不改程式）

### 第 1 步：從 ComfyUI 匯出 API workflow

1. 在 ComfyUI 把新模型的 TTS workflow 調到能手動跑通。
2. 選單 → `Export (API)`（開發者模式），存成 `workflows/<你的引擎名>_api.json`。

### 第 2 步：找節點 id 與輸入欄位

打開匯出的 JSON：頂層鍵就是**節點 id**（如 `"12"`），每個節點的 `inputs` 是可替換欄位。找出：

- 目標文字欄位（如 `target_text`／`text`／`prompt`）
- seed 欄位
- 參考音檔節點（通常 `class_type: "LoadAudio"`，欄位 `audio`）
- （可選）ref 文字、語言、情緒指令、`filename_prefix`（SaveAudio 節點）

### 第 3 步：在 config/engines.json 寫 mapping

複製檔內的 `_example_new_tts` 範例、改名成你的引擎名（拿掉底線）：

```jsonc
"my_new_tts": {
  "type": "comfy_workflow",
  "capabilities": { "voice_design": false, "ref_clone": true, "emotion_instruct": false },
  "stages": {
    "production": {
      "workflow": "workflows/my_new_tts_api.json",
      "map": {
        "by_key":  { "text": "target_text", "seed": "seed" },
        "by_node": { "12.inputs.prompt_wav": "@ref_audio_filename" }
      },
      "load_audio_node": "12",
      "output_format": "wav"
    }
  }
}
```

**對映語意**：

| 寫法 | 語意 | 適用 |
|---|---|---|
| `by_key` | 鍵＝管線欄位名，值＝workflow 輸入 key 名；**遞迴依 key 名替換**（所有節點同名欄位都會被換） | 欄位名唯一時最簡潔 |
| `by_node` | 鍵＝`節點id.inputs.欄位`，值＝`@保留字` 或字面值；**精準指定** | 新 workflow 首選，避免誤傷同名欄位 |

管線欄位名（by_key 的鍵／by_node 的 `@保留字`）：
`text`、`voice_prompt`（階段①）、`ref_text`、`language`、`instruct`、`seed`、`max_new_tokens`、`filename_prefix`，另有 `@ref_audio_filename`（ref 音檔上傳後在 ComfyUI input 的檔名，僅 by_node）。

其他欄位：
- `load_audio_node`：ref 音檔塞進哪個節點的 `audio` 欄；省略時會對所有 `class_type: "LoadAudio"` 節點泛替換。
- 支援 `voice_design` 能力時，在 `stages` 加 `"voice_design": {...}` 區塊（欄位相同，多了 `voice_prompt` 可用）。
- ref 音檔上傳沿用全域 `comfy.ref_upload_mode`（http／copy，見 §12），引擎不用管。

### 第 4 步：doctor 驗證

```powershell
run_pipeline.bat check
```

或 Web 控制台 → 工具抽屜 →「引擎」→ 該引擎 doctor。壞 mapping（節點不存在、欄位不存在、未知保留字）會在這裡就報中文錯誤，不會跑到生成一半才炸。mapping 沒對映 `text`／`seed` 時會出 warn 提醒。

### 第 5 步：切換並小量試跑

1. `config/engines.json` 把 `active_engine` 改成新引擎名（或在工具抽屜「引擎」區切換）。
2. 用 1 句台詞 × 1 take 小量跑 production，確認出聲、時長合理。
3. 切回 `qwen3_comfy` 應一切如常（兩邊 workflow 與 mapping 互不影響）。

> 驗證 mapping 機制本身可以不用新模型：把現有 `workflows/qwen_tts_reference_voice_api.json` 複製改名，
> 照上面寫一段設定即可跑通（模型相同、路徑不同）。

---

## 路徑 B：非 ComfyUI 的 API 型引擎（進階）

1. 複製 `src/engines/stub_api_engine.py` 範本，實作 `synthesize()`（必要）與 `design_voice()`（可選）。此檔是開發範本，刻意不在 runtime registry；選定實際供應商、補齊 request／timeout／doctor／no-overwrite／temp 回收測試後，才新增正式 engine type：
   - 呼叫你的 TTS API，把結果存成 `request.output_path.with_name(f"{stem}.__comfy_tmp.wav")` 暫存檔；
   - 回傳 `AudioResult(temp_wav_path, source_output)`；
   - 錯誤處理：逾時、HTTP 錯誤一律拋例外（中文訊息），管線層會寫 errors.csv；
   - `doctor()`：檢查 API 金鑰、連線與模型可用性。
2. 在 `engines/registry.py` 的 `create_engine()` 加一個 type 分支（這是目前唯一要動的既有程式）。
3. 紅線不變：暫存檔名必須含 `__comfy_tmp`（取消清理靠它）、不覆蓋既有 wav、中文註解。

---

## 常見錯誤排解

| 症狀 | 原因與處理 |
|---|---|
| doctor 報「目標 key 在 workflow 任何節點的 inputs 都找不到」 | by_key 值打錯；打開 workflow JSON 對照 `inputs` 的實際欄位名 |
| doctor 報「節點不存在」 | 重新匯出後節點 id 變了；以新 JSON 的頂層鍵為準 |
| 生成正常但每次結果相同/不同不受控 | seed 沒對映（doctor 有 warn）；把 seed 欄位加進 mapping |
| ref 聲音沒被使用 | `load_audio_node` 指錯節點，或 workflow 的 ref 走的不是 LoadAudio；用 by_node 精準指定 |
| 音訊過長報錯 | 屬管線層防呆（§12 的 max_duration）；確認模型輸出正常後可在 app_config 調高上限 |
