# AI_Voice_Batch — 角色生命週期・參考音檔克隆・UX 精煉 任務書（v1.3）

> 定位：規劃三個接續工作流——**D 角色刪除與回收站**、**R 上傳參考音檔克隆（Qwen3）**、**S UX 精煉**。D 與 R 互相獨立，S 收尾整合兩者，因此執行順序 D → R → S（D、R 可對調，S 必須最後）。
> 權威關係：`AGENTS.md` 前置紅線與 `WEBUI_TASKS.md` §6 全域規則繼續有效；`PLATFORM_TASKS.md`（C/P/E）與 `AUDITION_UX_TASKS.md`（G）若尚未完成或未合併，依本檔 §1「現況適配」處理。執行第一步會在 `AGENTS.md` 增補區加入第 11 條指向本檔，並套用 §2 的紅線增修。
> 版本：v1.3（2026-07-17）

---

## 0. 目標與非目標

**目標**：

1. **可刪**：任何角色可以被安全地整體移除——角色卡、四張 CSV 的相關列、候選與成品音檔一次處理；同時支援試聽面上的單檔刪除。所有刪除走**回收站兩段式**（先移入 `out/trash/`，永久刪除是另一個需要雙重確認的獨立動作），與「不覆蓋 wav」紅線精神一致。
2. **可克隆**：手上已有錄音時，直接**上傳參考音檔 → 填參考文字 → 克隆試聽 → 建立正式音色**，不必經過階段①的文字描述設計，即可在台詞工作區生成同音色的任意台詞。
3. **更精簡**：在「功能一項不減」的預設下打磨全站 UX；任何「降級收納或合併」都必須經過 S0 裁決清單由使用者勾選（對應需求中「盡可能不影響功能（或核心功能）」——要減什麼，由使用者決定，不由執行代理決定）。

**設計原則（三句話）**：刪除＝兩段式，永遠先進回收站；克隆＝補「入口」而不是補「引擎」（Qwen3 階段②本來就是 ref 克隆）；精簡＝裁決制，未勾選一律保留原位。

**非目標**（明確不做）：

- 不做角色**改名**（現行系統以角色名為跨 CSV 的鍵，改名牽涉全鏈路重寫，另議）。
- 不做音訊編輯（降噪、剪輯、變速）；僅提供上傳時的自動去頭尾靜音。
- 不做語音辨識自動填 `ref_text`（逐字稿由使用者填寫）。
- 不改寫 manifest 歷史：manifest／errors 是 append-only 的生成史，刪角色**不刪紀錄**，紀錄頁改以「檔案已移除」狀態呈現。
- 不主動刪除 ComfyUI input 目錄內的暫存參考音檔副本（外部程式目錄，只在影響預覽中「列出、不動作」）。
- 不做雲端回收站、跨機同步、多人權限。

---

## 1. 現況適配（執行前必做，gate）

本檔撰寫時無法確知 `platform-v1.2`（C/P/E）與 `audition-ux`（G1–G5）的合併狀態，因此：

1. 執行代理第一步**回報 git 分支現況**：`main` 上已合併哪些版本、哪些分支尚在途，提出基底建議，**等使用者確認後**再建分支 `lifecycle-v1.3`。
2. 相容規則（照此適配，不需回頭改本檔）：
   - **R 不依賴 Phase P**：profile 的 ref wav 只是一個路徑，階段②現行的「複製進 ComfyUI input」或 P2 的「HTTP 上傳」機制對上傳來源的 ref 一體適用，零改動。
   - **R 不依賴 Phase E**：若 E 已落地，`profile/from_ref` 建立的 profile 寫入 `engine=active_engine`；未落地則不寫該欄（additive，缺欄視為預設）。E4 規劃的「從既有音檔建立正式音色」由本檔 R 系列**升級為「上傳＋選檔」並提前獨立交付**，E4 屆時直接複用本檔的 API 與 UI，不重做。
   - **S 對 G 的依賴**：Del 鍵與 ⋯ 選單只接到「當下已存在」的試聽面（候選區必有；畫廊／行內／精靈依 G 合併狀態而定），G 之後合併時由共用元件自然帶入。
   - **D 對 Phase C 的依賴**：`characters.csv`（v1）若已退役則 D 的影響範圍自動略過該檔；「舊版區 UI 殘留移除」（S0 第 6 項）僅當 C 已執行才做。

### 1.1 現況適配結果（2026-07-17）

- 專案主要分支名為 `master`，不存在 `main`；`master@c9a7383` 尚未包含 v1.2 或 G。
- `platform-v1.2@23013e4` 比 `master` 多 29 commits，Phase C／P／E 已完成。
- `audition-ux@117472c` 直接建立於 `platform-v1.2`，另含 G1–G5 自動部分；人工 E2E 尚待使用者走查。
- 使用者已確認以 `audition-ux@117472c` 為基底建立 `lifecycle-v1.3`。
- Phase C 已退役 `characters.csv` 與舊版區，因此 D 略過該 CSV，S0 第 6 項只需稽核是否仍有殘留。
- Git 未設定 remote，無遠端分支可供比對。

---

## 2. 紅線增修（寫入 AGENTS.md 增補區）

1. 原紅線「**不覆蓋 wav**」增修為：「**不覆蓋、不就地刪除任何音訊檔。唯一的刪除路徑＝回收站兩段式：程式僅允許把音訊『移入』`out/trash/`；永久刪除只存在於回收站的『永久刪除／清空』動作，且必須由 UI 雙重確認觸發。**」程式碼稽核標準：除 `trash.py` 的清空路徑外，全專案不得對音訊檔出現 `unlink`／`remove`／覆寫開檔。
2. 新增第 11 條：「角色刪除、參考音檔克隆、UX 精煉任務以 `CHARACTER_LIFECYCLE_TASKS.md` 為準。」
3. 其餘照舊：CSV utf-8-sig、寫入前備份、原子替換；webui 僅綁 `127.0.0.1`；中文註解與 docstring；manifest／errors 紀律；既有 CLI 行為不變（本檔新增腳本皆為疊加）。

---

## 3. Phase D — 角色刪除與回收站

### D0 回收站基礎建設

- 新增目錄 `out/trash/`。**一次刪除動作＝一個 batch 資料夾**：`out/trash/<UTC時間戳>_<safe_name>__<動作類型>/`，內部**保留原相對路徑結構**，並含 `trash_manifest.json`：動作類型（character／files）、每個檔案的「原絕對路徑 ↔ trash 相對路徑」對照與 sha256、被刪 CSV 列的完整快照（含來源檔名與鍵值）、時間、觸發來源（webui）、app 版本。
- `security.py` 白名單擴充：移動**來源**限 `out/` 與 `data/ref_audio/`（見 R1）之下；移動**目的地**限 `out/trash/` 之下；防目錄穿越邏輯沿用，新增路徑對加 pytest。
- `csv_store.py` 新增「依鍵刪列」與「列回插」原子操作（寫入前備份照舊）；刪列快照即 trash_manifest 的 CSV 區塊。
- 同名衝突：trash 內若已存在同名，依現行防覆蓋語意加序號，絕不覆蓋。
- 驗收：單元測試涵蓋 移動／快照／衝突命名／hash 一致；`trash_manifest.json` 可完整重建「刪了什麼、從哪來」。

### D1 影響預覽 API

- `GET /api/character/{name}/impact` 回傳結構化統計：候選 wav N 個（`out/voice_design_candidates/`）、成品 take M 個（`out/production/`，其中已入 `take_selection.csv`／已匯出 `out/final/` 的 K 個**紅字標示**）、ref 音檔與來源（candidate｜upload）、四張核心 CSV（voice_design／voice_selection／voice_profiles／script）各自的列數、以及兩個**唯讀提示**：manifest 歷史列數（不會被刪）、ComfyUI input 目錄內疑似該角色的暫存副本清單（僅列出，不動作）。
- 掃描邏輯重用 `scan.py`；角色鍵＝角色名（與現行跨 CSV 的鍵一致）。
- 守門：任務佇列中有**進行中或排隊**的生成任務涉及該角色 → 回 409 與中文訊息「請先等待或取消任務」。
- 驗收：以現有實料（AKI／LUNA／BOSS）人工計數比對，各項統計一致；任務進行中確實被擋。

### D2 角色整體刪除

- `POST /api/character/{name}/delete`，body 為範圍勾選（預設全選）：`candidates`／`production`（含 final 匯出物）／`ref_and_profile`／`script_rows`／`design_rows`（voice_design＋voice_selection）。回傳 trash batch id。
- 行為：勾選範圍內的檔案移入 trash（保結構）；對應 CSV 刪列（備份＋原子）；**manifest 一律不動**；ref 若為上傳來源，`data/ref_audio/` 內該檔一併入 trash。部分勾選造成的「孤兒」屬合法狀態（例：留 script 列刪 profile → 台詞工作區沿用既有「角色缺 profile」警告）。
- UI：總覽角色卡 ⋯ 選單「刪除角色…」→ **影響預覽對話框**（D1 統計＋範圍勾選＋take_selection 命中紅字提醒）→ 確認 → toast「已移入回收站」附**復原**按鈕（session 內點按＝restore 該 batch）。這是全站唯二保留確認框的地方之一（另一處是清空回收站），其餘破壞性動作一律 undo 化（見 S2）。
- 驗收：刪除後卡片消失、各工作區列表與儀表板統計即時更新；復原後檔案回原位（**不覆蓋**：原位被占用者留在 trash 並逐項回報）、CSV 列回插（鍵重複者略過並回報）；全程 manifest 檔 sha256 前後不變。

### D3 單檔刪除（試聽面）

- 候選卡／畫廊卡／行內試聽卡的 ⋯ 選單「移至回收站」＋ **Del 鍵**（輸入框聚焦時不攔截）→ 移入當日彙整 batch `files_<date>` → undo toast。
- 守護：該檔是任一 profile 的 ref → **阻擋**並說明「此檔為角色 X 的參考音檔，請先更換參考音檔或刪除整個角色」；該檔已入 take_selection → 警告後可續行。
- 驗收：全鍵盤完成「選卡→Del→undo」；ref 引用阻擋正確；undo 後清單、波形、聽過標記即時回復。

### D4 回收站面板

- 工具抽屜新增「**回收站**」：batch 列表（時間、動作、角色、筆數、大小）、展開檔案明細、**還原**、**永久刪除**（單 batch，確認框）、**清空全部**（需在輸入框輸入「清空」二字才啟用按鈕）；頂部顯示總占用空間。
- 設定：`webui_config.json` 新增「自動清理超過 N 天的回收站項目」（**預設關閉**）。
- 驗收：還原衝突報告正確呈現；清空後磁碟空間釋放且列表歸零；設定持久化並被啟動時的清理排程尊重。

### D5 紀錄與畫廊的「已移除」相容

- 紀錄頁與各試聽面對「manifest 有列、檔案已入回收站或已清空」的呈現：播放器位置改為狀態標籤「已移除（回收站）」或「已移除（已清空）」，不再出現 404 紅錯或破圖；trash 內檔案**不提供**試聽（避免又養出第二個播放面）。
- 驗收：刪除角色後開紀錄四類頁籤與畫廊，console 零錯誤；標籤狀態與回收站實況一致。

---

## 4. Phase R — 上傳參考音檔克隆（Qwen3）

**背景認知（寫給執行代理）**：Qwen3-TTS 的階段②本來就是 ref 克隆——`voice_profiles.csv` 的 ref wav＋`ref_text` 就是克隆源，只是現行的 ref 一律來自階段①的候選。本 Phase 只補上「**ref 來源＝使用者上傳**」這個入口，因此**不需要新引擎、不修改兩支批次生成腳本的核心**，也不需要外接其他 TTS 服務。

### R1 上傳與驗證 API

- `POST /api/ref_audio/upload`（multipart）→ 落地 `data/ref_audio/<safe_character>_<hash8>.wav`（`safe_filename_part` 沿用 `pipeline_common`；hash8＝內容 sha256 前 8 碼，天然防覆蓋、天然去重——同內容重傳直接沿用既有檔）。
- 格式：wav／flac／ogg 由 soundfile 原生處理；mp3／m4a **僅當系統有 ffmpeg**（doctor 新增偵測，缺少時回中文錯誤並列出目前可用格式清單，不阻斷主流程）。
- 正規化：轉 PCM16 wav、保留取樣率、多聲道自動混為單聲道（回應中附警告）；預設開啟自動去頭尾靜音（門檻 -40 dBFS，可於設定關閉）。
- 長度規則：<2s 或 >60s 拒收（中文說明）；5–15s 為建議區間，區間外（2–5s、15–60s）接受但附建議訊息。
- 回傳：正規化後路徑、時長、取樣率、hash、警告清單。`security.py` 白名單納入 `data/ref_audio/` 供 `/api/audio` 試聽播放。
- 驗收：各格式與長度邊界的單元測試；同檔重傳 hash 命中不重複落地；上傳後可經 `/api/audio` 播放且支援 Range seek。

### R2 建立／更新克隆 profile

- `POST /api/profile/from_ref`：`character`、`ref_path`（限白名單）、`ref_text`（**必填**，需為參考音檔的逐字內容）、情緒等現行 profile 欄位 → upsert `voice_profiles.csv`。
- `voice_profiles.csv` 新增 additive 欄 **`ref_source`**（`candidate`｜`upload`，預設 `candidate`；同步 PROJECT_OVERVIEW §10 的三個 sync 點——loader required_columns、check 清單、相關 fieldnames；舊檔缺欄視為預設，不需遷移）。E 已落地則同時寫 `engine` 欄。
- 既有角色卡 ⋯ 選單新增「**更換參考音檔…**」：上傳新檔 → profile 指標改指新檔；**舊 ref 檔不動**（列於該角色 impact 統計，日後可經回收站機制處理）。
- 驗收：CSV 落列正確且備份存在；缺 `ref_text` 被 422 阻擋（中文欄位級錯誤）；additive 欄回歸——舊 CSV 直讀不炸。

### R3 克隆試聽（先驗貨，再寫台詞）

- 新增疊加腳本 `src/clone_preview.py`：讀取指定 profile＋單句文本 → 走現行 ComfyUI 呼叫路徑（E2 已完成則改走引擎介面）→ 輸出 `out/clone_preview/<safe_character>_<ts>_<seed>.wav`。**不寫 production manifest**（避免污染生成史），改記 `out/clone_preview/preview_log.csv`；時長上限沿用階段②的 30s；檔名與 seed 紀律沿用 `pipeline_common`。
- `jobs.py` 新增任務型別 `clone_preview`：單一併發佇列、逐行串流、可取消，全部照現行協議。
- UI：上傳流程末端提供「克隆試聽」——預設試聽句（可改）＋執行按鈕＋共用試聽元件的播放卡；滿意 →「完成建立」寫入 profile，不滿意 → 重新上傳或改 ref_text。
- 驗收：既有 CLI 六指令 `--help`／行為全回歸（新腳本純疊加）；預覽檔不進 production 統計與畫廊；試聽卡的鍵盤與 seek 行為與全站一致。

### R4 精靈與工作區整合

- **新增角色精靈**第 2 步分岔：**A 文字描述設計**（原路徑，零回歸）／**B 上傳音檔克隆**（上傳 → 填 ref_text → 克隆試聽 → 定案建 profile）。B 路完成後角色直接進入「可生成台詞」階段，總覽卡的下一步按鈕指向台詞工作區。
- 音色工作區加「上傳參考音檔」入口卡（與精靈 B 路共用同一組面板）。
- 角色卡與音色工作區顯示**來源徽章**：「設計」（candidate）／「克隆」（upload）。
- 上傳面板固定一行提示文案：「請確認你擁有此音檔的使用授權。」
- 驗收：B 路從上傳到台詞工作區生成第一個 take，跨越畫面數 ≤3；A 路全流程零回歸；來源徽章與 `ref_source` 欄一致。

### R5 doctor／健康檢查增補

- 新增檢查：`data/ref_audio/` 存在且可寫；ffmpeg 有無（warn 級，附影響說明）；profile ref 存在性檢查涵蓋 upload 來源；`out/clone_preview/` 統計併入輸出統計面向。
- 驗收：check 原六大面向一項不減；新增項皆有 pass／warn／fail 與中文訊息；CLI `check` 與 Web 卡片同步呈現。

---

## 5. Phase S — UX 精煉（功能不減；要減，必經裁決）

### S0 精簡裁決清單（gate）

執行代理先產出候選表（以下為預填，可依現況增補），每項附證據（點擊路徑長度、與其他功能的重疊、使用頻率推定），**使用者勾選後才執行**；未勾選一律保留原位：

1. 紀錄四子頁籤 → 合併為單頁＋類型篩選 chips（voice_design／production／v1v2／errors；伺服器端分頁與 traceback 展開全保留，無資訊損失）。
2. 生成前預估卡 → 預設單行摘要「共 N take・略過 M・缺 profile K」＋點擊展開完整明細。
3. 「新增角色」入口收斂為總覽單一按鈕（精靈內含 A／B 兩路；音色工作區的入口卡保留為第二入口或移除，由勾選決定）。
4. 工具抽屜重組為四分組：連線／引擎／**維護**（回收站・開啟資料夾・冒煙測試・重建靜態頁）／舊版。
5. 「冒煙測試」與「克隆試聽」定位說明寫入 UI 副標（前者＝系統診斷、後者＝角色驗貨），**不合併**。
6. Phase C 已退役項的 UI 殘留移除（僅當 C 已執行；逐項對照 C 的裁決結果）。

- 驗收：裁決表連同勾選結果存入本檔附錄區塊並登錄 `WEBUI_PROGRESS.md`。

### S1 角色卡動作整併

- 卡片正面只留：階段徽章＋來源徽章＋**唯一主 CTA（下一步）**；其餘動作（刪除角色、更換參考音檔、克隆試聽、開啟資料夾）收進 ⋯ 選單。
- 驗收：卡片可視按鈕 ≤2；⋯ 選單鍵盤可達（Enter 開、方向鍵選、Esc 關）。

### S2 對話框最少化＋undo 一致化

- 盤點全站確認框，僅保留兩處：**刪除角色**（含影響預覽）與**清空回收站**；其餘破壞性動作一律改 toast＋復原（延續 v1.1「刪列用復原取代確認框」原則，且因回收站存在，undo 化是安全的）。
- 全站 **Del 鍵語意統一**＝移入回收站（表格刪列維持現行語意與 undo；輸入框聚焦不攔截）。
- 驗收：交付「確認框盤點表」列出每一處原確認框的去向；走查全站無「無復原路徑」的破壞動作。

### S3 文案與空狀態一致化

- 全站抽查修整：按鈕動詞開頭且與完成 toast 同動詞；錯誤訊息＝原因＋下一步；空狀態附行動按鈕（例：回收站空 →「這裡會保存你刪除的內容」）。
- 術語表寫入 PROJECT_OVERVIEW：角色／音色／參考音檔／候選／成品 take／回收站，全站用詞與此對齊（含「克隆」統一用字）。
- 驗收：抽查 20 處合規；術語表落檔。

### S4 快捷鍵與說明總表

- `?` 總表補：Del（移至回收站）、⋯ 選單開啟鍵、精靈 B 路入口。
- roving focus 延伸到總覽卡片牆：方向鍵移動、Enter 進入角色、Del 觸發刪除流程。
- 驗收：**全鍵盤**完成一輪「精靈 B 路建立克隆角色 → 生成 1 take → 試聽 → 刪除該角色 → undo 復原」。

### S5 功能不減走查（收尾 gate）

- 製作 **v1.2 → v1.3 逐項對照表**：所有既有功能的新位置（含 S0 勾選後移位項）＋ D／R 新增能力，格式比照 WEBUI_UX_TASKS §2.7；併入 PROJECT_OVERVIEW。
- 依表全站走查，一項不缺才可收尾。
- 驗收：對照表完整、走查紀錄入 PROGRESS。

---

## 6. 允許修改清單（延伸既有清單）

**前端**：`webui/index.html`（唯一前端檔）。

**後端新增**：`src/webui/trash.py`（回收站：移入／還原／清空／列表）、`src/webui/ref_audio.py`（上傳與驗證、profile/from_ref）、`src/clone_preview.py`（疊加腳本）。

**後端修改（新增式為主）**：`src/webui/app.py`（掛新路由）、`csv_store.py`（依鍵刪列、列回插、`ref_source` 欄）、`scan.py`（impact 統計）、`security.py`（白名單：`data/ref_audio/`、`out/trash/`、`out/clone_preview/`）、`jobs.py`（`clone_preview` 型別、刪除守門查詢）、`settings.py`（回收站自動清理、靜音修剪開關）。

**文件**：`AGENTS.md`（增補區：第 11 條＋紅線增修）、`PROJECT_OVERVIEW.md`（功能對照表、§10 sync 點、術語表、§11 介面描述）、`WEBUI_PROGRESS.md`。

**不得修改**：`batch_voice_design.py`、`batch_generate_from_profile.py`、`comfy_client.py`、`run_pipeline.py`、v1/v2 腳本、既有 workflow JSON。（若 E2 已完成、生成已走引擎層，`clone_preview.py` 改呼叫引擎介面，仍不回頭改上述檔案。）

---

## 7. E2E 走查清單（S5 執行；[人工] 項請使用者操作回報，不得代填）

1. [人工] 上傳一段約 8 秒錄音 → 填 ref_text → 克隆試聽 → 定案 → 台詞工作區為該角色生成 3 takes → 畫廊聽取，音色與參考一致。
2. [人工] 對該角色 Del 掉 1 個 take → undo 復原 → 再 Del → 回收站可見該檔。
3. [人工] 刪除整個角色（預設全選範圍）→ 總覽卡消失、統計更新 → 紀錄頁該角色歷史仍在且顯示「已移除」→ 回收站還原 → 卡片、列、音檔全數回復。
4. [自動] 還原衝突：先在原位放同名檔再還原 → 該檔保留於 trash 並逐項回報，其餘正常回位。
5. [自動] 單檔刪除命中「profile 的 ref」→ 被阻擋且訊息指向「更換參考音檔」。
6. [人工] 清空回收站（輸入「清空」）→ 空間釋放、列表歸零。
7. [自動] CLI 全回歸：六指令 `--help`／`check` 行為不變；`--progress-json` 協議不變；音訊 unlink 稽核僅命中 `trash.py` 清空路徑。
8. [人工] 斷網重整：全站照常（無新增外網資源；上傳、試聽、回收站皆本機）。
9. [自動] impact 統計與人工計數一致（AKI／LUNA／BOSS 實料）。
10. [人工] S0 勾選項逐一確認新位置可用；未勾選項確認原位未動；S5 對照表逐項走查通過。

---

## 8. 給 Claude Code 的啟動提示詞（複製即用）

```
請先閱讀專案根目錄的 AGENTS.md、PROJECT_OVERVIEW.md、WEBUI_PROGRESS.md，再完整閱讀 CHARACTER_LIFECYCLE_TASKS.md。

任務：依本檔完成 D（角色刪除與回收站）→ R（上傳參考音檔克隆）→ S（UX 精煉）。要求：
1. 先執行 §1 現況適配：回報 main / platform-v1.2 / audition-ux 的合併狀態與基底建議，等我確認後建分支 lifecycle-v1.3，並在 AGENTS.md 增補區加入第 11 條與 §2 紅線增修。
2. 紅線：任何音訊只能「移入 out/trash/」；除 trash.py 的清空路徑外，全專案不得對音訊出現 unlink／覆寫。D2 的「復原不覆蓋」與 manifest 不動是硬規則。
3. 每個 Task 完成即依驗收自測、commit（格式 [D2] 摘要）、更新 WEBUI_PROGRESS.md；[人工] 項整理清單給我操作回報，不得代填。
4. Phase D 完成後停下等我確認再進 R；R3 會實際生成 wav，先徵得我同意再跑。
5. S0 先給我精簡裁決清單，我勾選後才執行 S1–S5；S5 的 v1.2→v1.3 對照表一項不缺才可收尾。

現在從 §1 開始。
```

---

## 9. 風險與回退

- 全程單一分支 `lifecycle-v1.3`，main 隨時可用；D／R／S 三段各自可獨立合併（D 完成即有價值，R、S 可另議）。
- 誤刪保險三層：回收站兩段式（音訊只移不刪）＋ CSV 自動備份（列可回插）＋ git。全專案唯一不可逆點＝「清空回收站」，以輸入確認字元把守。
- R 的 ffmpeg 缺失只降級格式支援（wav/flac/ogg 照常），不阻斷主流程；上傳失敗不留半成品檔。
- S 一律先裁決後動手；任何移位可由 S5 對照表反查回滾。
- 若試聽面元件尚未統一（G 未合併）導致 Del 鍵覆蓋面不全，允許先落地於候選區與現存畫廊，於 PROGRESS 標註待補面，不視為偏差。

---

## 10. S0 精簡裁決結果（2026-07-17）

使用者回覆「照建議」，裁決如下：

| 項目 | 裁決 | 現況證據與執行方式 |
|---|---|---|
| 1. 紀錄四子頁籤合併 | ✅ 執行 | 目前路徑為工具抽屜→紀錄→子頁籤；改為單頁＋類型 chips，保留伺服器端分頁、篩選、排序與 traceback。 |
| 2. 生成前預估收合 | ✅ 執行 | 目前固定顯示三格統計與完整文字；改為單行摘要，完整明細可展開。 |
| 3. 新增角色入口收斂 | ✅ 執行 3A | 移除音色左欄重複的「＋新增角色」，總覽保留唯一入口；克隆上傳面板因同時服務既有角色，保留為第二種克隆入口。 |
| 4. 工具抽屜四分組 | ✅ 執行（現況適配） | 現有六組整併為「連線與檢查／引擎／紀錄／維護」；Phase C 已退役舊版，因此不重建舊版分組，常數併入維護。 |
| 5. 冒煙／克隆定位副標 | ✅ 執行 | 冒煙＝系統診斷；克隆試聽＝角色驗貨，只補文案、不合併功能。 |
| 6. Phase C 舊版殘留 | ⛔ 不執行 | 現況僅剩舊網址相容映射與 append-only 歷史 manifest，沒有舊版操作區；兩者皆依相容／歷史規則保留。 |

---

## 11. 角色移除後畫廊同步補強（2026-07-21）

- 角色刪除成功後不只移除 DOM：後端清空 hash 快取，前端停止該角色播放並清除 A/B、聽過索引、audio catalog、連播序列、角色篩選、候選／production payload 與行內 take，再強制重掃 candidates、production 與 production plan。
- 掃描器以四張核心 CSV 的目前有效角色聯集為準；append-only manifest 只供歷史狀態，已刪角色不再補回目前畫廊。character trash batch 尚未還原時亦不產生不可播放 placeholder；單檔回收的 D5 已移除狀態仍保留。
- 候選與 production 路徑先 `resolve(strict=True)`，確認仍位於各自允許根目錄，symbolic link 不得把掃描帶到白名單外。
- 刪除範圍仍尊重 D2 scopes：只丟棄被勾選資料表中的該角色草稿，其他角色及未勾選範圍的 dirty state 保留；預設全選刪除目前角色時依「下一個、否則上一個」選取。
- 還原成功後同樣清快取並重掃；CSV 與音訊只顯示實際成功回位者，同名衝突留在 trash、不覆寫。manifest／errors 始終不改寫。
- 自動驗證與真人瀏覽器待驗清單見 `docs/VOICE_WORKSPACE_INTEGRATION_QA.md`。
