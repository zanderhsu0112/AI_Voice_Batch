# AI_Voice_Batch — 平台化任務書（v1.2：清理・可攜性・多引擎）

> 定位：v1.0（Web 控制台）與 v1.1（UX 簡化）已完成。本檔規劃三個接續工作流：**C 清理**（移除多餘檔案與死碼）→ **P 可攜性**（換電腦、連任意位置的 ComfyUI）→ **E 引擎抽象**（換其他 TTS 模型也能用）。順序有依賴關係：清理先縮小重構面，P 的組態系統是 E 的地基。
> 權威關係：`AGENTS.md` 前六條與 `docs/archive/WEBUI_TASKS.md` §6 全域規則繼續有效；本檔 §5 延伸「允許修改清單」。執行第一步會在 `AGENTS.md` 增補區加第 10 條指向本檔。
> 版本：v1.2（2026-07-16）

---

## 0. 目標與非目標

**目標**：①專案只留「正在用的東西」，其餘可追溯地歸檔或退役；②在任何一台新電腦上，從 clone 到聽見第一個 wav 有一條被文件與 doctor 保障的路，ComfyUI 在本機不同埠、不同安裝位置、甚至區網另一台機器都能連；③TTS 引擎成為可抽換的模組——換 ComfyUI 上的其他 TTS 模型只需要一份 workflow＋一段對映組態，不需要改程式。

**非目標**：不做「每個角色用不同引擎」的混用（全專案單一 active 引擎）；不做模型下載與版本管理；不自動把舊成品跨引擎重新生成；不做多人／雲端部署（webui 仍只綁 127.0.0.1）。

---

## 1. Phase C — 清理（可回退、憑證據、需裁決的先問）

### C0 安全框架（所有清理動作的前提）

- 全程在分支 `platform-v1.2` 進行；刪除一律用 `git rm`（可回退），**絕不**直接在檔案總管刪。
- **保護清單（任何情況不得動）**：`out/**` 全部音訊、`data/` 五張核心 CSV、`logs/*.csv`、使用中的兩份 workflow JSON、`webui/`、`src/` 核心管線。
- 三分類制：
  - **甲類（可直接清）**：可再生的暫存與快取——`__pycache__/`、`*.pyc`、`webui_test.log`、`logs/.hash_cache.json`。
  - **乙類（歸檔不刪）**：已完成的任務書與交接文件 → `docs/archive/`。
  - **丙類（退役候選，逐項經使用者勾選才執行）**：仍可運作但疑似不再使用的功能與檔案。
- 每一項移除都要附證據：`grep` 全案無引用（或引用點已同步移除）、`git log` 佐證最後使用時間、對應測試與文件同步更新。

### C1 盤點與裁決清單（產出報告，等使用者勾選）

Codex 逐項補上引用證據後，把下表整理成裁決報告交使用者勾選。預填候選：

| 項目 | 分類建議 | 理由 | 退役時的連動更新 |
|---|---|---|---|
| v1：`batch_generate.py`、`run_batch_generate.bat`、`data/characters.csv`、`characters_template.csv` | 丙 | Web 化後是否還用內建 speaker 直跑？ | AGENTS.md「使用方式」段、jobs 的 `v1` type、工具抽屜舊版區、csv_store 的 characters schema、相關測試 |
| v2：`batch_generate_comfy.py`、`workflows/qwen_tts_single_line_api.json` | 丙 | 被階段①②取代；該 workflow 內容與①完全相同 | jobs 的 `v2` type、抽屜按鈕、manifest 檢視說明 |
| `review` 指令＋`out/*/index.html` 靜態試聽頁 | 丙 | Web 控制台已完整取代 | `run_review.bat`、run_pipeline 子命令、抽屜「重建靜態頁」、jobs 的 `review` type |
| 五支單指令 bat（`run_check`／`run_voice_design`／`run_apply_selection`／`run_production`／`run_review`） | 丙 | `run_pipeline.bat <子命令>` 已涵蓋 | PROJECT_OVERVIEW 目錄樹與 §11 |
| `data/script_template.csv` | 丙 | Web 表格建列已取代範本流 | 文件 |
| `omega-control-room/` | 丙 | 獨立早期骨架，與本管線無整合 | `.gitignore` 對應條目、PROJECT_OVERVIEW §8 |
| `WEBUI_TASKS.md`、`WEBUI_UX_TASKS.md`、`CODEX_HANDOFF.md` | 乙 | 已完成的任務書＝專案歷史 | AGENTS.md 第 7／8 條指標改寫（見 C2） |
| `__pycache__/`、`webui_test.log`、`logs/.hash_cache.json` | 甲 | 可再生 | 無 |

驗收：報告內每一丙類項目都有「引用證據＋連動清單」；未經勾選不得執行任何丙類移除。

### C2 執行甲類＋文件整併

- 清甲類；確認 `.gitignore` 已涵蓋防再犯。
- 建 `docs/archive/`，三份任務書與交接文件移入；`WEBUI_PROGRESS.md` 留在根目錄（活文件）。
- **權威指標改寫**：`AGENTS.md` 第 7、8 條改為——「現行規格＝`PROJECT_OVERVIEW.md`（§11 起）＋`PLATFORM_TASKS.md`；全域規則收錄於 `docs/archive/WEBUI_TASKS.md` §6，效力不變；歷史任務書見 `docs/archive/`」。
- 驗收：全案 grep 無指向舊路徑的斷鏈；`run_webui.bat` 與測試不受影響。

### C3 執行丙類（僅限已勾選項）

- 逐項：`git rm` → 連動更新（UI 按鈕、jobs type、csv_store schema、check 項目、bat、文件、測試）→ 跑全部自動測試。
- 特別注意：若 v1 退役，`AGENTS.md` 前六條中「第一版不要接 ComfyUI API」與「使用方式」段一併改寫為現況描述（保留規則精神：manifest／errors 紀律不變）。
- 驗收：每移除一項後 66＋項測試全綠；webui 三工作區＋抽屜功能走查無死按鈕。

### C4 死碼與技術債清掃（行為零變化）

- `comfy_client.py`：移除重複的 `DEFAULT_SERVER` 定義；修正 `open_websocket` 的 import 位置技術債。
- 全 `src/` 掃未使用的 import、到不了的分支、被 v1.1 取代後殘留的前端死碼（舊 8 分頁殼層殘片、未引用的 CSS 區塊）。
- （選配，[人工]）workflows JSON 內中文亂碼：由使用者從 ComfyUI 重新匯出兩份 workflow 覆蓋，Codex 以 diff 確認節點結構不變。
- 驗收：測試全綠；`run_pipeline.bat check`／`apply-selection` CLI 輸出回歸不變。

---

## 2. Phase P — 可攜性（換電腦、連任意位置的 ComfyUI）

### P1 組態集中化（單一事實來源）

現況散落：`comfy_client.DEFAULT_SERVER`、探測埠清單寫死（8000/8188/8189/8190）、ComfyUI input 目錄寫死 `~\Documents\ComfyUI\input`、`max_new_tokens`／時長上限為程式常數、`webui_config.json` 只管 UI 偏好。收編為：

- 新增 `config/app_config.json`（**機器層設定，gitignore**）＋ `config/app_config.example.json`（版控範本，含每個欄位的中文註解說明）。內容：
  - `comfy.server`（`"auto"` 或 `"host:port"`）、`comfy.probe_hosts`（探測清單，預設 `["127.0.0.1:8000","127.0.0.1:8188","127.0.0.1:8189","127.0.0.1:8190"]`，可加區網位址）、`comfy.timeout_seconds`
  - `comfy.ref_upload_mode`（`"http"`｜`"copy"`）、`comfy.input_dir`（copy 模式用）
  - `generation.max_new_tokens`、`generation.max_duration_stage1`、`generation.max_duration_stage2`（覆寫用，預設同現值 64／20／30）
- 讀取優先序：**CLI 參數 ＞ 環境變數（前綴 `AVB_`，如 `AVB_COMFY_SERVER`）＞ `config/app_config.json` ＞ 內建預設**。loader 放 `src/app_config.py`，pipeline、webui、CLI 共用。
- `check`／doctor 報告每一項設定的**生效值與來源層**（讓「為什麼連到這台」一眼可查）。
- 驗收：pytest 覆蓋四層優先序；刪掉 config 檔後一切回到與現況相同的預設行為（回歸）。

### P2 遠端 ComfyUI 支援（關鍵改動）

現況階段②把 reference wav **複製**進本機 ComfyUI 的 input 目錄——ComfyUI 在別台機器就斷了。改為雙模式：

- **`http` 模式（新預設）**：改走 ComfyUI 的 `POST /upload/image` 上傳端點（音訊檔同樣進 input 目錄），本機與遠端一體適用。沿用既有檔名規則 `{profile_id}_{sha256前10碼}{副檔名}`；上傳前先以 `GET /view?type=input&filename=...` 檢查同名檔——存在且大小一致→沿用不重傳；大小不一致→報錯（與現行 copy 模式的防呆語意一致，不覆蓋）。
- **`copy` 模式（保留）**：行為與現況完全相同，供離線或特殊安裝使用；`input_dir` 改由組態提供，不再寫死使用者目錄。
- 探測邏輯支援 `probe_hosts` 多主機（含區網 IP）；`comfy_client` 其餘介面（`/prompt`、ws、`/view` 下載）本來就是 HTTP，天然支援遠端。
- 安全註記寫入文件：webui 仍只綁 127.0.0.1；連遠端 ComfyUI 屬對外連線，僅建議可信區網。
- 已知限制如實記錄：v2（若未退役）的輸出留在 ComfyUI 端目錄，遠端時不可用——標示為 legacy 限制，不修。
- 驗收：pytest 以本機 ComfyUI 模擬「遠端」（用非預設埠＋http 模式）完成 ref 上傳 round-trip（上傳→view 讀回比對 bytes）；同名同大小重跑不重傳；`copy` 模式回歸與現況逐位元一致。

### P3 絕對路徑稽核

- 全案 grep `Documents`、`C:\`、`D:\`、家目錄展開等硬編碼路徑，逐一改經 `app_config` 或專案相對路徑；報告列出「找到→處置」對照。
- 驗收：把專案整包搬到另一個磁碟路徑（如 `E:\tmp\AVB_test`）後，check／webui／小量生成全部正常（路徑無殘留假設）。

### P4 新機器引導

- `SETUP.md`：從 `git clone` → conda 環境（附 `environment.yml` 鎖版，或 `requirements.txt` 完整鎖版擇一，說明理由）→ 複製 `app_config.example.json` 改機器值 → `doctor` 全綠 → 冒煙測試 的逐步指南（繁體中文、每步含失敗排解）。
- doctor 擴充（併入既有 check）：conda 環境與依賴齊備、config 缺項與來源層、ComfyUI 可達性、上傳模式 round-trip、workflow 檔在位。
- webui 工具抽屜「連線」升級為「**連線與路徑**」：server／探測清單／上傳模式／input 目錄的表單＋「測試連線與上傳」按鈕（跑 round-trip 並回報）；首次啟動偵測到 config 缺失時，總覽顯示引導橫幅直達此處。
- 驗收：[人工] 在第二台電腦（或乾淨使用者帳戶）依 SETUP.md 從零走通到聽見冒煙 wav，過程不需要查任何文件以外的資訊。

---

## 3. Phase E — TTS 引擎抽象（換模型也能用）

### E1 引擎介面定義

- 新增 `src/engines/base.py`：
  - `EngineCapabilities`：`voice_design`（支援用文字描述設計音色）、`ref_clone`（支援參考音檔克隆）、`emotion_instruct`、`languages`、`native_output_format`、`max_text_len`。
  - `TTSEngine` 介面：`design_voice(request) -> AudioResult`、`synthesize(request) -> AudioResult`、`doctor() -> CheckReport`。request 內含文本、seed、參數；回傳落地暫存 wav 路徑。
- **分工原則**：seed 計算、檔名、skip-exists、manifest／errors、時長檢查全部留在管線層（引擎無關）；引擎只負責「文字（＋參考音）→ 音訊」。
- 驗收：介面有完整中文 docstring 與型別；mock 引擎 pytest 驗證管線層與引擎層職責切分。

### E2 現行引擎搬入（行為零變化）

- 新增 `src/engines/qwen3_comfy.py`：封裝現行 comfy_client 呼叫、workflow 欄位替換、LoadAudio 檔名替換、flac→wav 轉檔、ref 上傳（P2 的雙模式）。
- `batch_voice_design.py`、`batch_generate_from_profile.py` 改為透過引擎介面呼叫（本檔 §5 已把兩腳本列入允許修改）。
- 驗收：**逐位元回歸**——對既有 manifest 抽樣比對檔名與 seed 完全一致；66＋項測試全過；CLI 回歸不變；`--progress-json` 協議不變。

### E3 泛用 ComfyUI workflow 引擎（換模型的主要路徑）

- 新增 `config/engines.json`（版控，含中文註解的範例）：宣告式定義引擎，換模型＝加一段設定＋放一份 workflow，**不改程式**：

```jsonc
{
  "active_engine": "qwen3_comfy",
  "engines": {
    "qwen3_comfy": { "type": "builtin" },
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
  }
}
```

- 對映語意：`by_key`＝沿用現行「依 key 名遞迴替換」；`by_node`＝`節點id.inputs.欄位` 精準指定（新 workflow 首選，避免誤傷）；`@ref_audio_filename` 等保留字由管線注入。
- 附 `docs/ADDING_ENGINES.md`：從 ComfyUI 匯出 API workflow → 找節點 id → 寫 mapping → doctor 驗證 → 小量試跑 的完整指南。
- 驗收：以「複製現有 workflow 改名」作為示範引擎設定，跑通小量生成（不需下載新模型即可驗證 mapping 機制）；`by_key`／`by_node` 各有 pytest；壞 mapping（節點不存在、欄位不存在）在 doctor 階段就報中文錯誤而不是跑到一半炸。

### E4 能力感知 UI 與資料欄位

- `voice_profiles.csv` 與兩份 manifest 增加 `engine` 欄（**新增式**：預設 `qwen3_comfy`，同步 PROJECT_OVERVIEW §10 的三個 sync 點——loader `required_columns`、check 清單、manifest fieldnames；舊檔缺欄時視為預設值，不需手動遷移）。
- 工具抽屜新增「**引擎**」區：active 引擎切換、能力一覽、該引擎 doctor。
- 能力感知：引擎無 `voice_design` 能力時，音色工作區的設計區改顯示替代路徑——「**從既有音檔建立正式音色**」（選檔→填 ref_text→建 profile）；此功能對所有引擎開放（本來就有價值：手上已有錄音時不必跑階段①）。選檔範圍限白名單目錄，沿用 security.py。
- production 前置檢查：profile 的 `engine` 與 active 引擎不符→預估區顯示警告（可續跑，因為部分引擎間 ref 音檔可通用，由使用者判斷）。
- 驗收：切到「無 voice_design 能力」的示範引擎後，UI 正確降級且從既有 wav 建 profile→生成整段可走通；engine 欄 additive 回歸（舊 CSV 直接可讀）。

### E5（選配）非 ComfyUI 引擎擴充點

- 不實作任何特定供應商；交付 `docs/ADDING_ENGINES.md` 的「API 型引擎」章節＋`engines/` 內一個帶 TODO 的 stub 範本（含錯誤處理、逾時、doctor 的樣板）。

---

## 4. 允許修改清單（v1.2 延伸；其餘既有檔案照舊不碰）

- 新增：`src/app_config.py`、`src/engines/`（base、qwen3_comfy、stub）、`config/app_config.example.json`、`config/engines.json`、`SETUP.md`、`docs/ADDING_ENGINES.md`、`docs/archive/`、`environment.yml`。
- 修改（新增式或本檔指定的重構）：`src/batch_voice_design.py`、`src/batch_generate_from_profile.py`（改呼叫引擎介面）、`src/comfy_client.py`（C4 死碼、P2 上傳端點）、`src/run_pipeline.py`（doctor 擴充）、`src/pipeline_common.py`、`src/webui/*`（連線與路徑頁、引擎區、能力感知）、`webui/index.html`、`AGENTS.md`（第 7／8 條改寫＋第 10 條）、`PROJECT_OVERVIEW.md`（目錄樹、§11、新增 §12 組態與引擎）、`.gitignore`、`requirements.txt`（如需）。
- 丙類退役造成的刪除以 C1 勾選結果為準。
- 不變的紅線：不覆蓋 wav、CSV `utf-8-sig`、寫入前備份、中文註解、成功進 manifest／失敗進 errors.csv、webui 僅綁 127.0.0.1、路徑過白名單。

---

## 5. 執行順序與關卡

1. 分支 `platform-v1.2`；`WEBUI_PROGRESS.md` 登錄 C／P／E 全部任務。
2. **C1 先行**：裁決報告交使用者勾選（此為第一個 gate，未勾選不得動丙類）。
3. C2→C3→C4 完成後回報，測試全綠才進 P。
4. P1→P2→P3→P4；P4 的 [人工] 新機驗證由使用者執行回報。
5. E1→E2（零變化回歸是硬關卡）→E3→E4（→E5 選配）。
6. 全程沿用既有紀律：每 Task 自測驗收＋commit（`[C3] 摘要`）＋更新 PROGRESS；[人工] 項列清單給使用者，不代填；不執行會生成 wav 的命令除非使用者同意（E2／E3 的小量驗證屬人工協作項）。

---

## 6. E2E 總驗收（三個 Phase 完成後）

1. 清理後回歸：三工作區＋抽屜全功能走查；退役項的 UI 入口與 jobs type 乾淨消失；測試全綠。
2. 路徑搬遷：整包搬到另一磁碟路徑，check／小量生成正常。
3. 「遠端」模擬：ComfyUI 換非預設埠、`ref_upload_mode=http`，完整跑一輪階段②，上傳 round-trip 與 skip 邏輯正確。
4. [人工] 新電腦：依 SETUP.md 從 clone 到冒煙 wav 走通。
5. 引擎切換：切到示範引擎（無 voice_design 能力）→ UI 降級正確 → 從既有 wav 建 profile → 小量生成走通 → 切回 qwen3_comfy 一切如常；`engine` 欄寫入 manifest。
6. CLI 回歸：`run_pipeline.bat check`／`voice-design`／`apply-selection` 行為與文件一致。

---

## 7. 給 Codex 的啟動提示詞（複製即用）

```
請先重讀 PROJECT_OVERVIEW.md 與 AGENTS.md，再完整閱讀 PLATFORM_TASKS.md。

任務：依 PLATFORM_TASKS.md 執行 v1.2 平台化（清理→可攜性→引擎抽象）。步驟：
1. 在 AGENTS.md 增補區加入第 10 條：「10. 平台化（清理／可攜性／多引擎）任務以 `PLATFORM_TASKS.md` 為準。」並在 WEBUI_PROGRESS.md 登錄 C/P/E 任務列；建立分支 platform-v1.2。
2. 執行 C0–C1：產出裁決報告（每個丙類項目附引用證據與連動清單）交給我勾選。未經勾選不得移除任何丙類項目；甲類與乙類歸檔可先執行。
3. 我勾選後依序完成 C3–C4、Phase P、Phase E；每個 Task 自測驗收＋commit＋更新 PROGRESS；每個 Phase 結束等我確認再繼續。
4. E2 的「行為零變化」是硬關卡：檔名、seed、manifest、CLI、--progress-json 必須逐位元回歸，未過不得進 E3。
5. [人工] 項目（新機驗證、實際生成、ComfyUI 重匯出 workflow）列清單給我操作回報，不得代填；會生成 wav 的驗證先徵得我同意。

紅線不變：不覆蓋 wav、CSV utf-8-sig、寫入前備份、中文註解、manifest／errors 紀律、webui 僅綁 127.0.0.1。
現在從步驟 1 開始。
```

---

## 8. 風險與回退

- 全程單一分支 `platform-v1.2`，main 隨時可用；C／P／E 三段各自可獨立合併（C 完成即有價值，P、E 可另議）。
- 清理誤刪的保險＝git 可回退＋C0 保護清單＋C1 裁決 gate；引擎重構的保險＝E2 逐位元回歸關卡。
- 若 E3 的 mapping 機制在真實新模型 workflow 上遇到未預期節點結構，允許擴充 mapping 語法（新增式），不得回頭改壞 qwen3_comfy 的回歸。
