# 全站音訊 Ctrl 多選與批次回收 QA

## 產品契約

- 普通點擊繼續播放、暫停、seek、展開 metadata 或進入定音；`Ctrl + 滑鼠左鍵` 只切換選取，不觸發上述行為。
- selection 只存在 JavaScript memory，不寫 CSV、`projects.json`、`webui_config.json` 或 localStorage。
- 正式 `voice_profiles.csv` 正在引用的 reference 音檔顯示鎖定、不可選、不計入數量；批次 API 會再查一次，不信任 DOM。
- selection 有邊框、背景、勾號與 `aria-selected`；受保護檔以鎖定文字與可讀 label 區隔，不只依顏色。
- 只要有可見 selection，底部浮動列顯示數量、取消與「移入回收站」；`Esc` 清除，`Delete` 只在現有鍵盤模型允許時送出當前 selection。

## 已接入的播放表面

| 表面 | selection metadata | scope 失效 |
|---|---|---|
| Voice Design 候選卡 | candidate／character／protected reference | 切專案、角色、workspace、filter 隱藏或候選集重載 |
| Production 行內 takes | production／character／line | 切專案、角色、表格／畫廊、plan 失效 |
| Production 畫廊 take 卡 | production／character／line | 切範圍、view、filter／search 隱藏或畫廊重載 |
| Clone Preview | clone-preview／character | 關閉 dialog、切角色或 preview 清單重載 |
| 新增角色精靈 | wizard candidate／clone-preview | 上一步、切路徑、關閉精靈或重新產生集合 |

同一 scope 內的 DOM rerender 會以 path 重套選取；播放、seek、滾動與 metadata 不清除。任一離開當前可見集合的行為會清除，不保留 hidden selection。

## 共用批次回收

`POST /api/audio/trash/batch`：

```json
{
  "paths": [
    "out/production/角色/S01_角色_calm_take04.wav",
    "out/voice_design_candidates/角色/1_角色_sample02_candidate01.wav"
  ]
}
```

後端 `AudioTrashService` 同時供單檔、Ctrl 多選與 replacement old snapshot 的安全規則共用：

1. 上限 500 路徑，只接受專案相對路徑。
2. canonical path 必須在允許的 active audio root，拒絕 traversal、絕對路徑、trash 內路徑與 symlink escape。
3. 必須是存在的一般音訊檔且副檔名在白名單。
4. 重讀 profile reference 集合、take selection 與 open replacement snapshot；任一命中就以原因略過。
5. 合法項目全部進同一 `TrashManager` batch；任一搬移失敗會回復本輪已搬項目。
6. 回應分為 `moved[]` 與 `skipped[]`，單一無效檔不會阻擋其他合法檔。
7. Undo 復原整個 batch，原位同名時不覆寫，衝突檔仍留在 trash。
8. 只使失效受影響的 candidate／production／clone preview 角色與畫面，不做全站 hash 重掃。

移除 take 不改 `script.csv.take_count`，不改寫 production manifest，不解除正式 profile。

## 結果 UX

- 成功項數、未處理項數與 Undo 在 Toast 同時可用。
- 「查看原因」開啟單檔 reason 清單；開啟時保留原 Toast，不讓 Undo 入口消失。
- 完成後 selection 清空，並只重載實際搬移所屬的 surface。

## 自動驗證

- selection model／DOM contract／protected reference／scope reset／試聽事件阻擋：`tests/test_audio_selection_ui.py`。
- all-valid、mixed valid/protected/missing、traversal、absolute、trash path、unsupported extension、symlink escape、profile reference、take selection、open replacement、rollback、Undo 與局部 cache invalidation：`tests/test_audio_batch_trash.py`。
- 單檔端點共用 eligibility／restore 與 daily aggregation：`tests/test_single_file_trash.py`。
- 全 `src/` 刪除紅線靜態稽核：`tests/test_audio_delete_audit.py`。
- Phase 5 完成時相關 Gate：`83 passed, 1 skipped`；生命週期整合後跨功能 Gate：`140 passed, 3 skipped`。

## 人工 E2E 清單

| 案例 | 狀態 | 驗證點 |
|---|---|---|
| Gallery Ctrl 多選 | ⏳ 人工待驗 | Ctrl 選／取消、普通播放不清除、浮動列數量；本機無瀏覽器 session |
| Protected candidate | ⏳ 人工待驗 | 鎖定、不計數、原因文字；本機無瀏覽器 session |
| Scope reset | ⏳ 人工待驗 | 切角色／專案／view／filter／dialog 清空；本機無瀏覽器 session |
| Mixed 12 檔實際回收／Undo | ⏳ 未執行 | 會搬移正式 WAV，本輪不代為操作 |
| 回收站永久刪除／清空 | ⏳ 未執行 | 不屬於多選可逆 UX，且必須使用者 UI 雙重確認 |
