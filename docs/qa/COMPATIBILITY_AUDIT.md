# Phase 6 相容層、Stub 與歷史程式稽核

> 完成日期：2026-07-28  
> 範圍：系統清理／重構任務 Phase 6  
> 結論：保留有實際引用的相容層；沒有符合安全刪除門檻的候選

## 1. `character_labels.csv`

決策：**保留，不標記 deprecated，也不執行一次性遷移。**

證據：

- `CsvStore` 仍正式提供 `character_labels` schema、唯一鍵、備份與原子寫入。
- `/api/character-labels` 與角色名稱 API 直接讀寫。
- 總覽、音色、台詞、畫廊、紀錄、儲存空間與回收站仍使用顯示名稱。
- `CharacterRenamer` 的 legacy repair 會用「舊技術 ID → 新顯示名稱」判斷並完成部分重新命名的修復。
- delete／restore 交易會連同名稱列移出與還原，rollback 測試已覆蓋。

此檔目前不只是舊 alias，而是現行可選顯示名稱資料。把它搬入 compatibility 模組會錯誤弱化現行功能邊界。

## 2. `stub_api_engine.py`

決策：**保留於 `src/engines/` 作為正式開發範本，維持不進 runtime registry。**

證據：

- `docs/ADDING_ENGINES.md` 路徑 B 明確要求從此檔複製實作。
- `registry.py` 只接受 `builtin` 與 `comfy_workflow`，不會載入 `stub_api`。
- 音訊安全稽核直接掃描此範本，避免使用者照範本接 API 時導入直接刪除。
- 範本的 `doctor()` 明確回報未實作，不會假裝可用。

Roadmap：

1. 使用者選定實際 API 供應商後，複製而非直接啟用 stub。
2. 新引擎必須補 request mock、timeout、doctor、no-overwrite 與 temp 回收測試。
3. 完成 registry type 與設定 schema 後才可加入 runtime。

## 3. 舊 URL Hash

決策：**保留 8 個前端 hash 映射，不加新 API route。**

| 舊 hash | 現行位置 |
|---|---|
| `#dashboard` | `#overview` |
| `#voice-design` | `#voices` |
| `#audition` | `#voices` |
| `#profiles` | `#voices` |
| `#script` | `#lines` |
| `#production` | `#lines` |
| `#logs` | 工具抽屜 logs |
| `#tools` | 工具抽屜 connection |

映射只在前端 `LEGACY_TABS` 發生；後端沒有舊版 HTTP endpoint。保留成本低，且 bookmarks／舊文件連結仍可能使用。下一次主版本若要移除，需先收集實際使用證據並另列 deprecation 週期。

## 4. v1／v2 歷史

現況：

- v1 程式退役 commit：`e29ca7a`
- v2 程式退役 commit：`873514f`
- 五支舊單指令 bat／template 退役 commit：`1a3071e`
- 現行 `src/` 已無 v1／v2 生成入口，Git 歷史可完整找回。
- `logs/manifest.csv` 為 append-only 歷史紀錄，保留。
- `out/voices/` 現有 9 個歷史檔、約 964 KB，全部保留。
- scanner 的 legacy candidate filename parser 與 `legacy_manifest` impact 統計仍用來讀取歷史資料。

不得因程式退役刪除歷史音訊或 manifest。

## 5. 刪除候選

本階段沒有項目同時滿足「無 runtime／test／文件／歷史資料引用」與「可安全回退」兩項條件，因此：

- 移除檔案數：0
- 搬移檔案數：0
- 音訊／manifest 變更數：0

若日後要移除任一相容項，必須建立獨立 commit，跑完整測試、文件連結、API／前端／CLI 檢查，並在回復說明中列出可還原的 commit。
