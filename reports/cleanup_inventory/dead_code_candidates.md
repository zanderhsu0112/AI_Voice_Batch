# 死程式與分離候選

> 調查日期：2026-07-28
> 原則：本文件只列候選與證據，不執行刪除。

## 1. 結論

目前符合任務書 §4.4 十項高信心條件、可直接進入刪除 commit 的項目：**0**。

主要原因：

- Browser runtime 沒有可用 session，無法完成「移除後人工 E2E 無回歸」。
- 靜態無呼叫不代表沒有動態入口、第三方 import、DOM delegation 或手動 CLI 用途。
- 本輪只執行 Phase 0～1，未實際移除候選，因此也還沒有「移除後全套測試」證據。

## 2. 需人工審核的程式候選

### DC-01 `src/comfy_client.py::wait_for_prompt`

| 欄位 | 結果 |
|---|---|
| 信心 | 中 |
| 靜態 import／呼叫 | 全 repository 可讀內容中只出現定義本身 |
| route／前端 | 無 |
| CLI 入口 | 無 |
| 測試直接依賴 | 無 |
| 文件引用 | 無 |
| 動態字串引用 | 未發現 |
| Git 歷史 | 自 baseline `95de081` 已存在 |
| 替代功能 | `run_workflow()` 使用 `wait_for_prompt_on_websocket()` |
| 風險 | 可能有 repository 外部腳本直接 import；它也是合理的 polling fallback |
| 建議 | 下一輪先標記 internal／deprecated 或補公開 API 決策；人工確認無外部使用後才做獨立移除 commit |
| 驗證 | comfy client 單元測試、ComfyUI queue／error／timeout 模擬、CLI check、voice-design／production 協議、人工小量流程 |

未滿足條件：6（無文件引用只能證明 repo 內）、9、10。

### DC-02 `webui/index.html::refreshCharacterLabelViews`

| 欄位 | 結果 |
|---|---|
| 信心 | 中 |
| 靜態呼叫 | 只出現函式定義，沒有 call、callback 或 HTML handler 引用 |
| route／CLI | 不適用 |
| 測試直接依賴 | 無函式名契約 |
| Git 歷史／替代 | 完整角色重新命名後，`saveCharacterDisplayName()` 已直接執行 scope／draft／tree／scan 更新 |
| 風險 | 可能是舊 alias repair 或開發者 console 的人工入口；移除可能漏掉某個重繪面 |
| 建議 | 先為 rename 成功後各 surface 更新建立行為測試，再於前端共用函式清理 commit 處理 |
| 驗證 | 角色 rename 成功／衝突／rollback、總覽／音色／台詞／畫廊／logs、dirty state、人工 F2 與選單 E2E |

未滿足條件：5、9、10。

### DC-03 `.wizard-candidate`／`.wizard-candidate-head` CSS

| 欄位 | 結果 |
|---|---|
| 信心 | 中 |
| selector 定義 | `webui/index.html` CSS 仍有規則 |
| HTML／JS 靜態命中 | singular class 沒有 class attribute、`className` 或 template 字面命中 |
| 替代功能 | 精靈候選已使用全站共用 take／audition card；plural `.wizard-candidates` 容器仍在使用 |
| 風險 | runtime 組裝或未涵蓋的 wizard 分支可能仍建立 class |
| 建議 | 前端 CSS 拆分後，以實際 A／B 精靈全流程與 DOM snapshot 驗證，再做獨立 CSS cleanup |
| 驗證 | 精靈 A 候選、精靈 B clone preview、選取／播放器、窄版、離線、人工截圖 diff |

未滿足條件：5、7、9、10。

## 3. 保留或明確 deprecate 的相容項

### `src/engines/stub_api_engine.py`

- runtime registry 沒有建立 `StubApiEngine`，但不是無用途檔案。
- `docs/ADDING_ENGINES.md` 明確指示把它當 API 型引擎範本。
- `PROJECT_OVERVIEW.md` 與 `WEBUI_PROGRESS.md` 將它記為 E5 正式交付。
- 音訊安全稽核測試直接掃描此檔。
- 決策：**保留**。Phase 6 可選擇搬到 `docs/examples/`，但必須同步指南與安全測試，不能直接刪除。

### `data/character_labels.csv` 與 alias 相容碼

- API `GET /api/character-labels` 仍讀取。
- CsvStore、完整 rename 修復模式、delete／restore 及多組測試仍依賴。
- 現場檔案未追蹤且可能含使用者修復資料。
- 決策：**保留並標記 compatibility**。只有確認所有 alias 已完成一次性遷移、空檔狀態可證明且 rollback 測試完成後，才可提移除。

### `LEGACY_TABS`

- 將舊 8 分頁 hash 映射到 overview／voices／lines／tools drawer。
- `PROJECT_OVERVIEW.md` 明確承諾保留舊網址相容映射。
- 決策：**保留**。Phase 6 若要 deprecate，應先加使用量觀察或版本公告，下一版才移除。

### `review` CLI 與兩份 `out/*/index.html`

- `review` 是六個 CLI 指令之一，AGENTS／Overview／工具抽屜均有入口。
- 兩份 index HTML 已被 gitignore，且可由 review 重建。
- 決策：CLI **保留**；HTML 分類為「可重新產生」，只調整 ignore／文件策略，不在本輪刪除。

### `src/test_one_line.py`

- 需要目前環境缺少的 `qwen_tts`，但 AGENTS、SETUP、Web 維護工具與 jobs type 均把它視為本機診斷入口。
- 決策：**保留**。Phase 6 可評估移至 diagnostics 或明確標成 legacy local smoke，不能依缺套件直接判死碼。

## 4. Repository 邊界候選

### `omega-control-room/`

證據：

- 主專案 `src/` 沒有 import 它。
- 主專案 FastAPI、CLI、workflow 與 tests 沒有依賴它。
- 它有自己的 `package.json`、TypeScript／Vitest 設定及資料規則。
- `PROJECT_OVERVIEW.md` 明確稱它是獨立子專案。
- 目前仍有 27 個 tracked 檔案，不能稱為死碼。

建議決策順序：

1. 本輪保持原位。
2. Phase 2 先在 `docs/INDEX.md` 標示「獨立、非主程式測試範圍」。
3. 使用者選擇獨立 repository、submodule 或 `_incubator/` 後，再做單獨 staging commit。
4. 搬移前執行它自己的 `npm test`／build；目前沒有安裝 `node_modules`，不得假裝驗證通過。

## 5. 回復方式

任何未來刪除候選都必須：

1. 一候選一 commit，不與拆檔或效能修改混合。
2. commit 前記錄符號最後所在 hash。
3. 以 `git revert <commit>` 回復，不使用 destructive reset。
4. 跑完整 `tests/`、CLI 六指令、文件連結、API／前端契約。
5. Browser 可用時完成對應人工 E2E；不可用則不得升為高信心刪除。
