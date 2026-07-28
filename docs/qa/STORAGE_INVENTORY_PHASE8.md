# Phase 8 儲存空間盤點與安全回收建議

日期：2026-07-28  
根目錄：`D:\AI_Voice_Batch`  
模式：只讀盤點；沒有搬移、刪除、覆寫或清空任何音訊。

## 1. 摘要

`out/` 目前共 95,391,898 bytes（90.973 MiB）。下表的「建議」只是分類，不代表已授權執行。

| 路徑 | 檔案 | 音訊 | 容量 | 結論 |
|---|---:|---:|---:|---|
| `out/production/` | 463 | 462 | 71.483 MiB | 正式成品，只報告、不批次處理 |
| `out/trash/` | 116 | 115 | 9.595 MiB | 已在回收站；可由 UI 審閱後雙重確認清空 |
| `out/voice_design_candidates/` | 82 | 81 | 8.815 MiB | 依引用與定音狀態分級，僅提出候選 |
| `out/voices/` | 9 | 9 | 0.920 MiB | v1 歷史輸出，保留 |
| `out/test_one_line*.wav` | 2 | 2 | 0.143 MiB | 現行／E2E 證據，保留 |
| `out/clone_preview/` | 1 | 0 | 0.017 MiB | 只有 `preview_log.csv`，保留生成史 |
| `out/ref_audio_upload/` | 0 | 0 | 0 | 無內容 |

其他主要資料：

| 路徑 | 檔案 | 容量 | 結論 |
|---|---:|---:|---|
| `logs/` | 6 | 8.806 MiB | manifest／errors append-only，保留；兩份掃描快取可重建 |
| `data/backups/` | 153 | 5.389 MiB | 30 份輪替策略有效，不手動刪最近備份 |
| `data/ref_audio/` | 15（14 WAV） | 3.459 MiB | 12 WAV 被 profile 引用，2 WAV 待人工確認 |
| `reports/` | 16 | 15.082 MiB | 程式盤點報表；非音訊，可依文件治理另行處理 |
| `output/` | 0 | 0 | 空目錄 |

## 2. 候選音檔

候選音訊共 81 個、9,135,084 bytes（8.712 MiB）：

| 狀態 | 數量 | 容量 | 判定 |
|---|---:|---:|---|
| selection／profile 使用中 | 13 | 1.165 MiB | 保護，不列入回收 |
| 已定音角色但未選用 | 58 | 6.400 MiB | 僅列為「可審閱候選」 |
| 尚未定音、仍在挑選中 | 10 | 1.147 MiB | 保護，不列入回收 |

58 個待審閱候選全部集中在：

| 角色 | 數量 | 容量 |
|---|---:|---:|
| 幽靈馬 | 39 | 4.850 MiB |
| 幽靈馬吼叫 | 19 | 1.550 MiB |

重要限制：

- 58 個檔案都不到 1 天，沒有超過 7 天或 30 天的項目，因此本次不建議立即回收。
- 10 個挑選中候選雖全部超過 7 天，但角色尚未定音，不能因檔齡判定多餘。
- 81 個候選沒有相同 SHA-256；「同 hash 候選」為 0。
- 真正執行前應在 UI 顯示角色、路徑、引用狀態、容量與影響預覽，並只透過既有回收站移入 `out/trash/`。

## 3. Production

- 實體 WAV：462 個，74,846,594 bytes；加上可重建 `index.html` 後目錄共 74,954,860 bytes（71.483 MiB）。
- 目前 gallery 有效項目：448；removed history placeholder：0。
- 另有 14 個實體 WAV 因目前 CSV／角色索引不相符而未顯示：BOSS 3 個、女精靈 9 個、男人 2 個。

這 14 個檔案只列為「索引不一致待人工調查」，不能視為垃圾。可能原因包含工作 CSV 尚未提交的角色調整或歷史資料；應先恢復／確認角色與台詞關聯，再決定是否逐檔走既有單檔回收。production 不提供批次自動回收。

## 4. Clone Preview

- `out/clone_preview/` 現在沒有音訊，只有 18,279-byte `preview_log.csv`。
- log 有 50 筆，全部標記 `generated`；50 個歷史 output path 目前都不存在。
- 現行 profile 沒有引用 `out/clone_preview/`。

空間上已沒有 preview WAV 可回收。`preview_log.csv` 是目前唯一的 seed、profile、ref、text 與驗貨歷史證據，應保留；不能因輸出不存在就刪除紀錄。

未來若再次累積 preview，建議清單必須同時顯示：

- 是否仍被 profile 或工作資料引用。
- 是否是該 profile 唯一成功的驗貨證據。
- seed、建立時間、ref 與 text。
- 只允許 UI 移入回收站，不直接刪除。

## 5. 回收站

目前只有 1 個 active batch：

- batch：`20260728T043954187541Z_temporary_audio_2026-07-28__files`
- action：`files`
- 內容：115 個生成暫存 FLAC。
- 容量：10,061,198 bytes（9.595 MiB）。
- 狀態：全部仍為 `trashed`，manifest 完整，可在清空前審閱／還原。

這是最大即時釋放空間，但本階段沒有清空。永久釋放只能在 WebUI 回收站由使用者雙重確認；CLI、盤點程式與背景清理都不得直接處理。

## 6. Ref Audio

`data/ref_audio/` 有 14 個 WAV：

- profile 引用中：12 個，3,083,190 bytes，保護。
- 沒有現行 profile 引用：2 個，544,134 bytes（0.519 MiB）。

待人工確認：

- `data/ref_audio/冥界巨蛇_3ebf36da.wav`：235,416 bytes。
- `data/ref_audio/雙魚座人魚女神_7cb42135.wav`：308,718 bytes。

「沒有 profile 引用」不是可刪除證據。這兩個檔案可能是重新綁定、角色 alias、驗貨或未完成工作的一部分；若未來要處理，必須先顯示角色 impact，並經既有回收站保留可復原性。

## 7. Exact Hash 重複

唯讀計算以下範圍共 683 個音訊的 SHA-256：

- `out/` 全部候選、production、歷史 voices、test one line 與回收站音訊。
- `data/ref_audio/`。

結果：

- 重複 hash 群組：0。
- 重複檔案：0。
- 理論可省空間：0。

因此沒有任何「依 exact duplicate 回收」建議。

## 8. Backups

現行 30 份策略運作正常：

| 類型 | 數量 | 容量 | 狀態 |
|---|---:|---:|---|
| projects JSON | 30 | 27,567 bytes | 已達輪替上限 |
| script CSV | 30 | 52,619 bytes | 已達輪替上限 |
| voice_design CSV | 30 | 324,514 bytes | 已達輪替上限 |
| voice_profiles CSV | 30 | 86,205 bytes | 已達輪替上限 |
| voice_selection CSV | 30 | 60,907 bytes | 已達輪替上限；含 5 個同秒 `_NN` 名稱 |
| character_labels CSV | 1 | 85 bytes | 生命週期備份 |
| aux manifest safeguards | 2 | 5,098,464 bytes | 重構前歷史保護副本 |

另外有 5 組相同內容備份，共 10 個檔案，集中在 `voice_profiles` 與 `voice_selection`。不建議手動刪除：

- 容量影響很小。
- 相同內容仍可能代表不同交易時間點。
- 既有 `_rotate_backups()` 會按每表上限自然輪替。

命名有兩套但都可辨識：

- CSV：`table.YYYYMMDD_HHMMSS[_NN].csv`；`_NN` 是同秒碰撞保護。
- projects：`projects_YYYYMMDDTHHMMSSffffff_random.json`。

目前不需要批次改名；改名只會增加還原風險，沒有空間效益。

## 9. Logs 與可重建快取

`logs/` 共 9,233,943 bytes：

| 檔案 | bytes | 政策 |
|---|---:|---|
| `voice_design_manifest.csv` | 6,278,886 | append-only，保留 |
| `production_manifest.csv` | 2,395,248 | append-only，保留 |
| `errors.csv` | 246,678 | append-only，保留 |
| `manifest.csv` | 2,818 | v1 歷史，保留 |
| `.scan_cache.json` | 202,933 | 可再生 |
| `.hash_cache.json` | 107,380 | 可再生／相容 |

兩份 cache 合計 310,313 bytes（0.296 MiB），可由既有 storage「清理快取」安全移除並自動重建；本階段沒有執行。active logs 不因容量進行截斷、重寫或刪除。

## 10. 可重建 HTML

以下兩份由 `run_pipeline.bat review` 可重建：

- `out/voice_design_candidates/index.html`：108,393 bytes。
- `out/production/index.html`：108,266 bytes。

合計 216,659 bytes（0.207 MiB）。可重建但空間效益極低，本次保留。`webui/index.html` 是 Web 控制台來源，不屬於可回收報表。

## 11. 歷史 v1／v2

- `out/voices/`：9 個 v1 WAV，964,236 bytes（0.920 MiB），AKI／BOSS／LUNA 各 3 take。
- `logs/manifest.csv`：2,818 bytes，對應歷史輸出。
- `output/` 為空；未發現 v2 專屬輸出目錄。
- v1／v2 程式已退役但可由 Git 歷史復原；歷史音訊與 manifest 不隨程式清理刪除。

## 12. 建議優先序

| 優先 | 項目 | 潛在空間 | 本次決策 |
|---|---|---:|---|
| 1 | 回收站 115 個暫存 FLAC | 9.595 MiB | 可在 WebUI 審閱後雙重確認；未執行 |
| 2 | 58 個已定音角色未選候選 | 6.400 MiB | 全部過新，先保留並人工驗證；未執行 |
| 3 | 2 個無 profile 引用 ref | 0.519 MiB | 僅列清單，需角色 impact；未執行 |
| 4 | 兩份掃描 cache | 0.296 MiB | 安全可重建但效益低；未執行 |
| 5 | 兩份 review HTML | 0.207 MiB | 安全可重建但效益低；未執行 |

不列入回收：production、active logs、最近備份、歷史 v1 outputs、未定音候選、profile 引用中的 ref audio。

## 13. 安全結論

- 沒有呼叫任何 storage reclaim、trash move、restore、purge 或 empty 動作。
- 沒有對音訊使用 `unlink`、`remove`、覆寫開檔或自動搬移。
- 所有容量、引用、檔齡與 SHA-256 檢查均為唯讀。
- 任何未來的音訊清理仍必須走 `out/trash/`、影響預覽、可復原與 UI 確認。
