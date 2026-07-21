# 音色工作區一般／專家模式整合 QA

日期：2026-07-21

## 共用規格

- 一般模式與專家模式共用 `voiceDesignEditor.rows`、同一 dirty flag、同一 `POST /api/csv/voice_design` 儲存端點；切換模式只重繪，不 fetch、不自動儲存。
- 音色描述由 `src/voice_design_rules.py` 定義單一硬上限：2,000 個 Unicode code point。前端從 voice-design API 的 `options.voice_description_max_length` 取得上限，不另寫數字。
- 正規化統一為 CRLF／CR 換成 LF，再移除整段前後空白；不截斷內容。中文、日文、英文、Emoji 與換行的前後端計數規則一致。
- 2,000 是為了容納現有資料中已存在的 1,321 字描述；若訂成較小上限會讓既有合法角色無法再儲存或生成。
- CSV 仍只在使用者儲存時寫入，沿用 `utf-8-sig`、備份與同目錄原子替換。

## 一般模式／專家模式功能對照

| 功能 | 一般模式 | 專家模式 | 共用邏輯 | 自動測試結果 | 備註 |
|---|---|---|---|---|---|
| A. 音色描述 | 角色表單編輯、即時計數、超長提示、儲存／生成阻擋 | `voice_design_prompt` 儲存格可編輯、同一計數與提示 | `voiceDesignEditor.rows`、共用 normalize／length／validate 與後端規則 | ✅ 通過 | 任一側輸入立即更新同一 row；不加 `maxlength`，避免靜默截斷 |
| B. 試音句 | 新增、刪除、復原、文字、候選數、重排 | 同一 rows 的全表編輯、貼上與重排 | materialize／compact 留空沿用、stable row index、同一 CsvEditor dirty／undo | ✅ 回歸通過；⏳ 瀏覽器人工待驗 | 刪首列／重排會重新建立角色邊界，避免跨角色沿用 |
| C. 角色與 voice_id | 左欄選角、來源／定音徽章、檔名預覽 | 全欄 `character_id`／`voice_id` 編輯 | 同一 metadata 解析與 rows；角色清單由有效 state 重建 | ✅ 通過 | 新增／移除／還原都重新 render，模式切換不重載 |
| D. 候選畫廊 | 篩選、波形、seek、A/B、聽過、hash、定音、回收站 | 專家模式仍使用同一候選畫廊與播放核心 | `auditionState`、`audioCatalog`、共用播放器與 scan API | ✅ 回歸通過；⏳ 瀏覽器人工待驗 | 刪角清 path、pins、heard、播放目標、候選快取；還原強制重掃 |
| E. voice_profiles | 定音列、來源徽章、缺檔狀態與生成預估 | 全欄可編輯 `engine/ref_source/ref_text/language/profile_id` | `profilesEditor.rows`、`setProfileCharacters()`、同一儲存 API | ✅ 通過 | 專家輸入及儲存後立即更新一般定音列與 production plan |
| F. voice_selection | 候選選取、一步定音與 ref_text | `selected_candidate_path`／`ref_text` 可編輯，保留手動套用 | `auditionState.selectionRows`、同一延遲儲存 queue 與 apply API | ✅ 通過 | 不再是另一份唯讀快照；單角色／全表套用既有流程未改 |
| G. 儲存與未儲存 | 儲存按鈕、Ctrl+S、切角色／工作區守門 | 同一儲存按鈕、Ctrl+S、錯誤定位 | CsvEditor dirty、save、beforeunload、CSV 後端驗證 | ✅ 通過；⏳ 完整人工情境待驗 | 刪角只捨棄被勾選範圍內該角色草稿，其他角色 dirty 草稿重套 |
| H. 任務與生成 | 候選生成、進度、取消、skip-exists、完成重掃 | 專家模式顯示相同任務與畫廊，不另建任務按鈕或 queue | 全域 job state、單一 jobs API、同一生成前 voice-description 驗證 | ✅ 既有回歸通過；⏳ 實際 ComfyUI 人工待驗 | 切換模式不 fetch、不取消、不重送任務 |

## 角色刪除／還原資料一致性

| 資料面 | 刪除成功後 | 還原後 |
|---|---|---|
| 四張核心 CSV | 只依勾選 scope 移除該角色有效列；voice_design 先 materialize 再 compact，保護空白沿用 | 依 batch 快照與原序回插；同鍵衝突略過，不覆寫 |
| 候選音檔 | 選取範圍內檔案移到同一 character trash batch；scan 只回有效角色與白名單根內實體檔 | 實際成功移回者重新掃描出現；衝突者留在 trash |
| production 音檔 | 同上；角色刪除 batch 尚未還原時不補歷史 placeholder | 實體成功移回者重新出現並恢復 take 統計 |
| 前端畫廊／行內卡 | 立即移除對應 paths，停止該角色播放，清 pins、heard、catalog、佇列、filter 與行內卡，再強制重掃 | 清快取後重掃 candidates、production、plan，依實際成功項目重建 |
| hash／掃描快取 | API 成功後原子清空 `logs/.hash_cache.json`；前端 request id 忽略過期回應 | 同樣清空後重掃，避免舊 response 蓋回畫面 |
| manifest／errors | 完全不改寫，保留歷史 | 完全不改寫 |
| trash batch | 音訊與 CSV snapshot 放同一 batch，記錄 character、scope、原路徑與 hash | 成功項回位；同名原位存在時不覆寫並回報 conflict |

## 自動驗證

- 目標回歸：`45 passed, 1 skipped`。跳過的是 Windows 無 symbolic-link 建立權限的 symlink 逃逸案例；一般 traversal／有效角色／刪除與還原案例均執行。
- 前端靜態與函式契約：`19 passed`，涵蓋左欄 overflow／responsive、`scrollIntoView`、模式切換不 fetch、共用 state／計數、dirty 保留、刪除快取清理與專家 selection/profile 同步。
- 全套 `python -m pytest -q tests`：`221 passed, 1 failed, 2 skipped`。唯一失敗是進場前既有 dirty `run_webui.bat` 缺少舊測試要求的精確 `python -c "import fastapi, uvicorn"` 字串；本任務未修改該檔。另一 skipped 為專案既有環境條件。
- `node` 編譯單檔 `<script>`、`python -m py_compile` 與 `git diff --check` 通過。
- 直接從專案根目錄不限制路徑執行 pytest 會誤收集 `src/test_one_line.py`（需要 `qwen_tts`）及無權限的既有 pytest cache／trash 目錄；正式全套因此明確指定 `tests/`。

## 人工 E2E 清單

目前環境沒有既有瀏覽器 E2E 框架；本次未新增重型框架，也未用真實角色執行破壞性操作。因此下列真人瀏覽器驗收狀態均為 **待執行**，不可由靜態測試代填：

1. 準備 15～20 個角色，確認桌面左欄獨立捲動、右欄不移動、方向鍵自動捲入；窄視窗改單欄，切模式保留 scrollTop。
2. 一般模式輸入接近 2,000 字描述，切專家續改，再切回儲存與重整；確認兩次修改都存在。
3. 專家模式貼入超過 2,000 字，確認和一般模式相同提示，儲存與生成都阻擋；修正後可執行。
4. 對含四張 CSV、候選、production、manifest 的測試角色執行預設全選刪除；確認左欄、總覽、兩畫廊、行內卡、filter、連播與統計立即排除，音訊只進 trash，歷史仍在。
5. 從 Toast／回收站還原；確認角色、候選、take 與計數依實際成功項目重現，manifest 不變、音訊 hash 相同、同名衝突不覆寫。
6. 一般模式新增試音句→專家模式重排／改候選數→一般模式改描述→切角色／工作區→儲存／重整；確認無重複列、跨角色污染或 dirty 遺失。
