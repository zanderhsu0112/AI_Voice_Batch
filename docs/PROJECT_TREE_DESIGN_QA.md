# 專案／角色工作樹：設計、API 與 QA 交接

> 實作日期：2026-07-28
> 適用範圍：`data/projects.json`、`src/webui/projects.py`、`src/webui/app.py`、`src/webui/settings.py`、`webui/index.html` 與相關測試
> 任務來源：`AI_Voice_Batch_專案角色工作樹整合任務書.md`

## 1. 結果摘要

全站已建立單一「專案 → 角色」工作樹，總覽、音色、台詞與台詞畫廊共用相同專案／角色上下文。專案建立、改名、封存、空專案刪除、角色選單移動、桌面拖曳、Toast 復原、角色改名交易、刪除／還原 membership、卡片／清單及窄版抽屜均已接入。

專案是邏輯分類，不是輸出資料夾。角色移動與專案改名不移動或改寫 WAV，不修改四張核心 CSV、manifest、errors、檔名、輸出路徑或 ComfyUI workflow。生成仍使用既有兩階段管線；Web 專案範圍只會展開成已驗證角色 ID。

| 能力 | 狀態 |
|---|---|
| 專案資料層、備份、驗證、原子寫入 | 完成 |
| 固定工作樹與跨頁選取 | 完成 |
| 選單移動、拖曳移動、Toast 復原 | 完成 |
| 角色全系統改名與 rollback 整合 | 完成 |
| 刪除／還原 membership 整合 | 完成 |
| 總覽、音色、台詞、畫廊範圍 | 完成 |
| 卡片／清單與專案級流程 | 完成 |
| 窄版抽屜與鍵盤語意 | 完成，自動測試通過；實機待驗 |
| A～H 人工 E2E | 未測；目前工具環境沒有可用瀏覽器 session |

## 2. 架構與資料邊界

```text
四張核心 CSV + 既有 scan／flow
              │
              ├── 有效 character_id 與真實流程摘要
              ▼
data/projects.json ── ProjectStore ── /api/projects
  只存 membership        │                │
                         │                ▼
                         └──── 全域 workspace_context
                                           │
                        ┌──────────────────┼──────────────┐
                        ▼                  ▼              ▼
                      總覽               音色       台詞／畫廊
```

資料所有權如下：

| 資料 | 正式來源 | 不得放入 |
|---|---|---|
| 專案名稱、排序、封存、membership | `data/projects.json` | localStorage、核心 CSV、manifest |
| 目前專案／角色與 UI 偏好 | `webui_config.json.workspace_context` | `projects.json` |
| 角色是否存在與角色工作資料 | 四張核心 CSV及既有 scan | `projects.json` 自動建立的角色 |
| 候選、正式音色、台詞與完成度 | 現有 CSV、scan、flow、manifest | `projects.json` |
| 音訊 | 現有 `out/` 與 `data/ref_audio/` 路徑 | 專案實體資料夾 |

## 3. `projects.json` 格式

目前 schema version 為 1：

```json
{
  "version": 1,
  "projects": [
    {
      "project_id": "proj_0123456789ab",
      "name": "冰川星球",
      "archived": false,
      "sort_order": 10,
      "character_ids": [
        "人魚姊姊",
        "守衛"
      ]
    }
  ]
}
```

規則：

- `project_id` 為建立後不變的穩定 ID，只允許 1～80 個 ASCII 英數字、底線或連字號。
- `name` 會 trim，不可空白、不可重複、不可含控制／不可見字元，也不可使用「全部角色」「未分類」「已封存」。
- `archived` 必須是布林值；封存只影響一般樹顯示。
- `sort_order` 必須是整數；新專案依目前最大值加 10。
- `character_ids` 只保存技術角色 ID；同一角色不可重複，也不可跨專案重複。
- 完成度、待辦數、候選數、take 數、顯示名稱與 UI 展開狀態都不寫入此檔。

系統虛擬節點不寫入 JSON：

- `__all__`／全部角色：所有有效角色。
- `__unassigned__`／未分類：有效角色減去所有 membership。
- 已封存：UI 群組，內容仍是 `archived: true` 的實體專案。

既有資料第一次啟用時，空結構為：

```json
{
  "version": 1,
  "projects": []
}
```

因此既有角色自然全部落在未分類，不會被自動搬移。

## 4. 寫入、併發與復原

每次專案資料變更依序執行：

1. 在程序內針對正式路徑取得共用鎖。
2. 讀取並驗證目前正式 JSON。
3. 驗證變更後完整 payload。
4. 把舊正式檔複製到 `data/backups/projects_*.json`。
5. 備份保留最新 30 份。
6. 在 `data/` 建立唯一暫存檔。
7. 以 UTF-8 寫入、flush、`fsync`。
8. 用 `os.replace` 原子替換正式檔。

若 JSON 無法解析、schema 不合法、project ID／名稱重複，或一個角色有多重 membership：

- API 回傳 `409` 與 `projects_data_invalid`。
- 回應包含可理解的 `issues` 及現有備份相對路徑。
- 正式檔不會被清空或自動修正。
- 所有後續寫入先被阻斷。

人工復原程序：

1. 停止 WebUI，保留損壞的 `data/projects.json` 作為調查證據。
2. 從 API 錯誤或 `data/backups/` 找到最近一份可解析備份。
3. 檢查其 `version`、專案名稱與單一 membership。
4. 以已驗證備份替換正式檔後重啟 WebUI。
5. 呼叫 `GET /api/check` 或 `GET /api/projects`，確認 `doctor_status` 與 issues。

orphan membership（JSON 中角色已不在核心資料）只會由 doctor 回報 warning，不會自動建立或刪除角色。

## 5. 專案 API

### 5.1 讀取工作樹

`GET /api/projects`

成功回應主要欄位：

```json
{
  "version": 1,
  "projects": [],
  "unassigned_character_ids": [],
  "characters": [],
  "issues": [],
  "doctor_status": "pass"
}
```

- `projects[]` 附加即時計算的 `character_count`、`pending_character_count`。
- `characters[]` 沿用既有 flow 摘要，另附 `project_id` 與 `pending`。
- 摘要不回寫 `projects.json`。
- `/api/check` 也以 additive `projects` 欄位回傳相同 store 的 doctor 結果。

### 5.2 建立專案

`POST /api/projects`

```json
{
  "name": "冰川星球"
}
```

成功為 `201`：

```json
{
  "project": {
    "project_id": "proj_0123456789ab",
    "name": "冰川星球",
    "archived": false,
    "sort_order": 10,
    "character_ids": []
  }
}
```

建立後不自動搬移既有角色；前端選取新專案。

### 5.3 專案改名

`PATCH /api/projects/{project_id}`

```json
{
  "name": "新名稱"
}
```

只變更顯示名稱；穩定 ID、membership、角色資料與音訊索引不變。

### 5.4 封存與取消封存

- `POST /api/projects/{project_id}/archive`
- `POST /api/projects/{project_id}/unarchive`

封存專案仍保存全部 membership；封存專案不能作為一般移動目標。若目前選取被封存，前端回到安全 fallback。

### 5.5 刪除空專案

`DELETE /api/projects/{project_id}`

只允許 `character_ids` 為空。非空專案回 `409 project_not_empty`。此操作不涉及 CSV、角色生命週期或音訊回收站。

### 5.6 移動角色

`POST /api/projects/move-character`

移到專案：

```json
{
  "character_id": "人魚姊姊",
  "target_project_id": "proj_0123456789ab"
}
```

移到未分類：

```json
{
  "character_id": "人魚姊姊",
  "target_project_id": null
}
```

成功回應：

```json
{
  "character_id": "人魚姊姊",
  "original_project_id": "proj_old",
  "target_project_id": "proj_new",
  "no_op": false
}
```

選單、拖曳、「從專案移除」與 Toast 復原都呼叫這支 API。拖到原專案時前端不送請求；API 本身也有 no-op 保護。連續操作有角色級防重入。

## 6. 全域 `workspace_context`

`webui_config.json` 中的格式：

```json
{
  "workspace_context": {
    "selected_project_id": "__all__",
    "selected_character_id": "",
    "expanded_project_ids": [],
    "sidebar_collapsed": false,
    "sidebar_width": 300,
    "overview_view_mode": "card",
    "last_character_by_project": {}
  }
}
```

驗證界線：

- ID 與名稱類值不可含控制字元，單值最多 160 字元。
- `expanded_project_ids` 與 `last_character_by_project` 最多各 500 筆。
- `sidebar_width` 為 220～480 的整數。
- `overview_view_mode` 只能是 `card` 或 `list`。

狀態規則：

- 點專案會設定 project 並清除 character。
- 點角色會同時同步其 project。
- 切換頁簽不重設選取。
- 移動目前角色會保留角色並把 project 改成目標。
- 「查看專案全部台詞」只清除 character。
- 重整後只恢復仍有效且可見的選取。
- 封存、刪除或資料修復造成失效時，回到專案或全部角色的安全 fallback。
- settings PUT 一律合併完整設定，避免回收站等其他偏好覆蓋工作上下文。

## 7. UI 與工作區行為

### 7.1 工作樹

- 桌面側欄寬度可調、可收合、獨立捲動。
- 窄版改為抽屜，提供 breadcrumb、Esc 關閉、焦點圈限與焦點回復。
- 搜尋同時比對專案與角色，160ms debounce；清除後恢復原展開集合。
- 收合專案不 render 角色子列。
- 專案／角色使用 tree／treeitem、`aria-expanded`、`aria-selected`。
- 方向鍵移動焦點，左右鍵展開／收合，Enter 選取，F2 改名，Shift+F10 開選單。
- 專案列提供建立角色、改名、封存、取消封存與空專案刪除。
- 角色列提供完整改名、移動、移至未分類與既有刪除流程。

### 7.2 總覽

- 全部角色沿用原逐角色流程。
- 專案／未分類顯示一條範圍彙總流程。
- 角色卡與七欄清單共用同一份資料、排序、選取與操作。
- 清單欄位：角色、階段、候選、台詞、已完成、下一步、操作。
- 卡片／清單偏好保存於 `workspace_context`。

### 7.3 音色

- 全域樹取代舊的重複角色導航，舊區塊保留為隱藏相容結構。
- 選專案但未選角色時，只提供該專案的緊湊提示／索引。
- 選角色後一般與專家內容都只顯示該角色。
- 角色移動不重讀 CSV，不覆蓋未儲存音色草稿。

### 7.4 台詞

- `CsvEditor.rowFilter` 只改顯示，不重排原始 row index。
- 專案範圍顯示該專案全部角色列；角色範圍只顯示該角色列。
- 新增、刪列、複製、跨列貼上與儲存仍操作正確原列。
- dirty state 在切換專案、角色與頁簽後保留。
- 角色 datalist 只列目前專案角色。
- 「查看專案全部台詞」會回到同專案範圍。

### 7.5 台詞畫廊

- 全部、專案、角色、未分類四種範圍共用同一 production scan。
- 角色 filter、連續播放佇列、波形、seek、下載、未聽過與重複 hash 都服從目前範圍。
- 行內 takes 與畫廊仍使用相同 production 索引。

### 7.6 生成範圍

Web 任務 payload 只接受後端驗證過的 `character_ids`，JobManager 轉成可重複的 `--character-id`。兩支批次腳本只從原設計／台詞資料中篩出指定角色；未指定時維持全量 CLI 行為。專案 ID、專案名稱與 `projects.json` 物件都不進 ComfyUI workflow、輸出檔名或 manifest。

## 8. 角色生命週期交易

### 8.1 移動

- 只更新 membership。
- 不修改四張核心 CSV、WAV、manifest 或 errors。
- 成功後前端局部更新來源與目標分支。
- Toast 以原 project ID 再次呼叫同一 API 復原。
- 一般目標不可封存；生命週期還原可明確允許回封存原專案。

### 8.2 重新命名

左側 F2 與 `⋯ → 重新命名` 都呼叫既有 `PUT /api/character/{name}/display-name` 全系統交易。`CharacterRenamer` 在變更前取得 projects snapshot，成功時以 `replace_character_id()` 更新原 membership；後續任一步驟失敗時，membership 也與 CSV／音訊改名一起 rollback。

成功後會：

- 保持相同 `project_id`。
- 把 selected character 更新成新名稱。
- 清除相關角色、scan、畫廊與 plan 快取。
- 樹、台詞與畫廊只保留新名稱。

音訊仍採不覆寫 rename；目標衝突會在預檢整批拒絕。

### 8.3 刪除與還原

- 完整刪除：只有角色已退出四張核心表時才移除 membership，原 `project_id` 寫入 trash batch metadata。
- 部分刪除：角色仍存在，因此 membership 保留。
- 還原：只對實際成功恢復的角色恢復 membership。
- 原專案存在：回原專案；即使已封存仍可回復。
- 原專案不存在：進未分類。
- 同名或路徑衝突：沿用既有回收站規則，絕不覆寫。
- manifest／errors 保持歷史 append-only 性質。

永久刪除與清空仍只存在於 `src/webui/trash.py` 的 UI 雙重確認流程。

## 9. 效能與安全驗證

已建立的防線：

- `tree_summary()` 以 casefold 索引處理角色、摘要與 membership，避免角色 × 專案線性查找。
- 收合專案的前端子列數為 0，展開時才建立角色列。
- 搜尋、收合、展開、卡片／清單切換都只用既有前端 payload。
- 一般移動成功只 patch 來源與目標 branch；搜尋狀態下才以同一 payload 本地重畫。
- 不因移動、搜尋或展開讀取 WAV bytes、計算 hash、呼叫 ComfyUI 或請求 production plan。
- 100 角色後端摘要測試門檻為 2 秒；前端展開測試門檻為 1000ms。

音訊安全：

- 角色移動測試比對四張核心 CSV、WAV 與 manifest SHA-256 均不變。
- 靜態稽核禁止一般路徑對音訊使用 `unlink`／`remove`／覆寫開檔。
- 音訊移除仍只進 `out/trash/`；永久刪除只有回收站雙確認。
- 本任務沒有執行生成命令。

## 10. 自動測試結果

| 時點 | 結果 | 說明 |
|---|---|---|
| 修改前基線 | 241 passed／1 failed／2 skipped | 唯一失敗為使用者既有 dirty `run_webui.bat` 與舊測試精確字串契約 |
| Phase 1 | 259 passed／同 1 failed／2 skipped | projects store、API、原子寫入、安全 hash |
| Phase 2 | 261 passed／同 1 failed／2 skipped | workspace context 與跨頁 state |
| Phase 3 | 266 passed／同 1 failed／2 skipped | 固定樹、窄版、鍵盤、專案 CRUD |
| Phase 4 | 273 passed／同 1 failed／2 skipped | 移動、復原、rename rollback、delete／restore |
| Phase 5 | 277 passed／同 1 failed／2 skipped | 四工作區範圍、CsvEditor、生成 scope |
| Phase 6 | 280 passed／同 1 failed／2 skipped | 100 角色、局部 render、CLI、音訊紅線 |

正式測試入口使用：

```powershell
python -m pytest tests
```

> **2026-08-12 更新**：原先要求每次指定 `--basetemp=.tmp\<唯一目錄>`。明確指定 basetemp 會**停用** pytest 內建的 tmp_path 三份輪替，導致 `.tmp/` 累積到 112 份快照、34,630 個檔案（佔全專案 97.1%），全樹掃描一度需 22.4 秒。現改由根目錄 `pytest.ini` 設定 `tmp_path_retention_count = 3` 自動輪替，日常回歸**不要**再加 `--basetemp`。僅在需要保留 QA 證據時才指定，且事後於 WebUI「儲存空間 → 測試工作區」輪替回收。
>
> 同次更新已在 `pytest.ini` 加入 `testpaths = tests`，故上述「不能直接由 repo root 做全域 collection」的限制已解除：`pytest-cache-files-*` 空目錄已移除，且收集範圍限定 `tests/`，不再觸及需要 `qwen_tts` 的 `src/test_one_line.py`。

Phase 6 另確認：

- 六個 CLI 指令 `check/status/voice-design/apply-selection/production/review` 的 `--help` 回歸通過。
- 實際 `python src/run_pipeline.py check` exit 0。
- ComfyUI `127.0.0.1:8000` queue 0，workflow、CSV、輸出與 ffmpeg 檢查正常。
- `qwen_tts` 缺依賴只影響既有單句本機冒煙診斷，不影響現行 ComfyUI 兩階段生成。

新增／擴充測試主要位於：

- `tests/test_projects.py`
- `tests/test_project_tree_ui.py`
- `tests/test_project_scope_ui.py`
- `tests/test_project_tree_performance.py`
- 既有角色 rename、delete／restore、settings、jobs 與安全測試

## 11. 人工 E2E A～H

執行環境：2026-07-28 Codex in-app Browser 技能已嘗試連線，但 runtime 回報 0 個可用 browser session，因此下列項目均為「未測」。自動測試結果不能代替實際滑鼠、鍵盤、焦點、播放、視窗寬度與體感驗收。

建議測試資料：至少 4 個專案、20 個角色、5 個未分類角色，並包含有候選、正式音色、成品、缺音色及失敗台詞的情境。

### A. 全站選取

- [ ] 選專案 A 後，總覽只顯示 A。
- [ ] 選 A1，切到音色仍為 A1，切到台詞只顯示 A1。
- [ ] 點「查看專案全部台詞」，仍為 A 且清除角色選取。
- [ ] 切回總覽與重整後仍恢復有效範圍。
- [ ] 左欄捲動位置合理。

### B. 選單移動

- [ ] 用選單把 A1 移到 B，A／B 計數正確。
- [ ] 右側仍聚焦 A1，selected project 自動改為 B。
- [ ] Toast 復原後全部回原位。
- [ ] 前後 WAV、CSV、manifest hash 不變。
- [ ] 音色、台詞不變且不觸發 ComfyUI。

### C. 拖曳

- [ ] 合法目標高亮，放開後成功並展開目標。
- [ ] 角色捲入可視範圍。
- [ ] 拖回原專案、拖到空白取消。
- [ ] 不誤觸選取或播放。
- [ ] 封存目標被拒絕；模擬 API 失敗時 UI 回復。

### D. 角色改名

- [ ] F2 與選單都進入既有完整 rename。
- [ ] 樹、音色、台詞、畫廊與 selected character 同步新名稱。
- [ ] `projects.json` membership 更新，舊名稱不殘留。
- [ ] 失敗與目標衝突時整批 rollback。
- [ ] WAV 沒有覆寫。

### E. 專案改名

- [ ] 改名後角色與台詞範圍不變。
- [ ] WAV、CSV、manifest 與 production plan 內容不變。
- [ ] 重整後顯示新名稱且 selected project ID 不變。
- [ ] 同步到另一台電腦後名稱一致。
- [ ] 不觸發音訊重掃。

### F. 刪除與還原

- [ ] 刪除已歸類角色後，樹與四工作區同步移除。
- [ ] 音訊只進回收站，trash metadata 有原 project ID。
- [ ] 還原後回原專案，音色與畫廊恢復。
- [ ] manifest 歷史不變。
- [ ] 原專案不存在時回未分類；還原衝突不覆寫。

### G. 大量角色

- [ ] 20 角色專案可獨立捲動、搜尋、切換卡片／清單與頁簽。
- [ ] 選取與捲動位置穩定。
- [ ] 展開／收合不重算 hash，搜尋不重掃 production。
- [ ] 100 角色下沒有明顯卡頓或整頁重掃。

### H. 窄視窗與鍵盤

- [ ] 窄視窗改為抽屜，可由鍵盤開啟。
- [ ] 方向鍵可選專案與角色。
- [ ] Shift+F10 可開選單，F2 可改名。
- [ ] 不用拖曳也能移動角色。
- [ ] Esc 關閉抽屜／對話框，焦點回到合理位置。

人工完成後，請在本節逐項勾選並把實際瀏覽器、視窗尺寸、測試資料量、失敗截圖與修正 commit 更新至 `WEBUI_PROGRESS.md`。

## 12. 已知偏差與限制

1. 人工 A～H 尚未執行，原因是目前 browser runtime 沒有可用 session；桌面拖曳體感、窄版焦點與真實播放連續性仍需實機確認。
2. 完整 `tests/` 仍有一個修改前就存在的失敗：使用者未提交的 `run_webui.bat` 已變更依賴探測字串，舊契約測試仍要求原精確文字。本任務未修改或覆蓋該檔。
3. 專案 store 的鎖是單一 WebUI 程序內共用鎖；跨機器同步仍依檔案同步工具的完整檔案衝突處理。每次寫入備份與原子替換可降低本機損壞風險，但不是多人即時協作資料庫。
4. v1 只支援一個角色屬於一個專案；沒有巢狀專案、多專案 membership、專案實體資料夾或 project ID 寫入核心 CSV／manifest。
5. 全域 pytest collection 的工具暫存目錄權限與 `qwen_tts` 冒煙依賴屬環境限制；正式專案測試須鎖定 `tests/`。

## 13. Phase commits

| Phase | Commit | 內容 |
|---|---|---|
| P0 | `79073bf` | 基線與角色 rename 現況 |
| P1 | `32cdfd9` | 專案資料層與 API |
| P2 | `f54c274` | 全域專案與角色上下文 |
| P3 | `e592865` | 全站固定專案工作樹 |
| P4 | `0c5356f` | 角色移動與生命週期 |
| P5 | `adb1256` | 全站專案角色範圍 |
| P6 | `4cc8c6f` | 回歸與大量角色效能 |
| P7 | `[ProjectTree-P7]` 本文件所在提交 | 文件、QA 與最終交接 |

本任務不執行 `git push`。使用者原有未提交的核心 CSV、logs、參考音檔、`run_webui.bat`、`scripts/` 與 `.tmp/` 內容均不屬於本任務提交。
