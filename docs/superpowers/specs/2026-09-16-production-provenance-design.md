# Production Provenance / Line Revision 設計

日期：2026-09-16
狀態：DESIGN APPROVED / IMPLEMENTATION NOT STARTED
範圍：AI_Voice_Batch production take 身分與 current/stale 判定

## 1. 問題

目前 `line_id` 同時承擔「台詞永久身分」與 production active take 掃描的主要歸屬鍵。正式 WAV 檔名由 `line_id + character_id + emotion + take` 組成，但文字內容、profile、reference voice、language、engine 不在檔名中。

因此存在可重現的語意風險：同一 `line_id` 若只修改 `text`，舊 WAV 檔名仍可完全符合新的 script row；`ProductionTakeIndex` 可能把上一版台詞當成目前版本的 active take，使 `take_count` 看起來已滿足而不重新生成。

本設計要解決的不是「如何保存更多歷史」，而是：

> 一個已存在 WAV 是否能被證明為目前 script/profile/engine 狀態的有效成品？

## 2. 不變原則

1. `line_id` 保持永久身分，不因改字、改情緒或換音色而重建。
2. 既有 WAV 不覆寫、不就地刪除；舊版本仍是合法歷史資產。
3. take number 永久遞增，不因 revision 改變而回填舊號。
4. production manifest 維持 append-only，不回寫歷史列。
5. 不把 hash 放進 WAV 檔名，不做全庫 rename/migration。
6. 不要求使用者手動維護 revision number。
7. 不把 seed / take number 放進 revision fingerprint；它們代表同一 production revision 內的表演變體。

## 3. 選定方案：Manifest-backed Production Fingerprint

新增單一 canonical helper 計算 `production_fingerprint`。它代表「若現在重新生成這句，會使用的 production identity」。

### 3.1 Fingerprint payload

第一版 payload：

```text
schema = production-fingerprint/v1
line_id
character_id
text
emotion
profile_id
ref_audio_identity
ref_text
language
engine
```

canonical serialization 使用固定 key 順序的 UTF-8 JSON，字串採現行生成路徑實際使用的 trim/normalization 規則；hash 使用 SHA-256，manifest 保存完整 hex digest。

`line_id` 雖然是永久鍵，仍放入 payload，避免跨 line 誤綁 provenance。

### 3.2 ref_audio_identity

不能只 hash `ref_audio_path`：同一路徑的檔案內容可能被外部替換。也不能要求每次掃 active tree 都重新 hash 大量 WAV。

第一版採「生成時內容 identity + current 計算的快取 identity」：

- reference audio 存在時，以檔案內容 SHA-256 為 authoritative identity。
- 建立 request / batch reservation 時算一次並保存。
- current fingerprint resolver 可使用以 `(resolved path, size, mtime_ns)` 為 key 的 process cache；metadata 改變才重算內容 hash。
- reference audio 不存在時，current fingerprint 為 `UNRESOLVABLE`，不得把舊 take 提升為 CURRENT。

這讓「同一路徑換了一個聲音檔」會形成新 revision。

## 4. Manifest 契約

`production_manifest.csv` additive 新欄：

- `production_fingerprint`
- `fingerprint_schema`

新生成成功與 `skipped_exists` 的處理不同：

- `generated_*`：寫入本次真正送入 engine 的 fingerprint。
- `skipped_exists`：不得用「現在的 fingerprint」替既有 WAV 補 provenance，因為沒有證據證明舊 WAV 是用現在輸入生成。只有能從既有 manifest 找到同一路徑/同 take 的已證實 fingerprint 時才沿用；否則保持空值/legacy。

這一條是 self-review 的重要修正：不能因為檔案存在就替歷史聲音偽造 provenance。

## 5. Active take 狀態

將「檔名可辨識」與「目前有效」分開。

每個可辨識 production WAV 先取得 path/take，再解析 provenance，分類：

- `CURRENT`：有可信 manifest provenance，fingerprint == current fingerprint。
- `STALE_REVISION`：有可信 provenance，但 fingerprint != current fingerprint。
- `LEGACY_UNVERIFIED`：檔案存在，但舊 manifest 無 fingerprint、找不到可唯一對應的成功紀錄，或 provenance 不足。
- `AMBIGUOUS`：canonical filename collision / 多筆互相矛盾 provenance，拒絕猜測。
- `UNRESOLVABLE_CURRENT`：目前 profile/ref 缺失，無法計算 current fingerprint。

只有 `CURRENT` 可以滿足 `take_count`。

### 5.1 Legacy rollout

不能在升級瞬間把所有舊 WAV 當不存在並一次重生整庫。

因此 rollout 分兩層：

**觀察模式（第一個 release）**
- API/UI 顯示 CURRENT / STALE / LEGACY 數量。
- 既有 legacy take 不自動觸發全庫補生成。
- 明確新生成的 take 開始累積 fingerprint provenance。
- interactive replacement / 使用者明確要求新 take 時，採新契約。

**嚴格模式（後續獨立 gate）**
- 只有在 migration/實際使用證據足夠後，才讓一般 production plan 把 LEGACY_UNVERIFIED 排除於 target fulfillment。
- 本設計不授權自動切 strict。

這避免一次架構修正造成大量 GPU 工作。

## 6. Reservation / restart

現有 interactive batch 已保存 `line_snapshot` / `profile_snapshot` 並在生成前拒絕輸入漂移。新契約在 reservation 再保存：

- `production_fingerprint`
- `fingerprint_schema`
- `ref_audio_identity`

restart 時重新計算 current fingerprint；不相等即使用既有 `ProductionBatchStateError` 類型拒絕續跑。已成功生成的 WAV 保留，不覆寫。

## 7. High-water 與 stale 歷史

`historical_max_take` 繼續合併 active、manifest、trash、open reservation。

STALЕ / LEGACY WAV 即使不算 current active，**仍然參與歷史 high-water**。例如 Take 1–3 是舊文字，新文字需要 3 takes，下一輪應建立 4–6，而不是重建 1–3。

這保持 no-overwrite 與永久編號契約。

## 8. Filename collision

`safe_filename_part()` 可能使不同原始 ID 收斂成同一 Windows-safe 名稱。現有 scanner 已 fail-safe：prefix 碰撞時不猜。

本工作只增加 preflight evidence：計畫/CSV validation 可回報 canonical collision；是否在 CSV save 時直接拒絕，列為獨立 bounded follow-up，不與 provenance 核心混寫。

## 9. UI / API 最小面

第一版不重做 WebUI。只需要讓 production plan / gallery 可取得：

- current_count
- stale_count
- legacy_unverified_count
- provenance_status per take
- current_fingerprint_resolvable boolean

使用者語意：

- CURRENT：目前版本
- STALE_REVISION：舊版，保留但不代表現在內容
- LEGACY_UNVERIFIED：舊成品，系統無法證明來源版本

不在 UI 顯示 SHA-256 細節，除非 debug/doctor。

## 10. 錯誤與安全

- fingerprint 計算失敗不得刪檔、搬檔或覆寫。
- ref audio 缺失時 fail closed：不能把舊 WAV 宣告 CURRENT。
- manifest 損壞時 active file 仍保留；provenance 降級為 LEGACY/AMBIGUOUS。
- 同一 `(line_id,take,path)` 若出現互相衝突的成功 fingerprint，不選最新一筆猜答案，標 AMBIGUOUS 並交 doctor 回報。
- append-only manifest 的舊表頭相容策略需保留；若舊檔表頭無新欄，不能假裝已寫入 fingerprint。實作需先處理 schema evolution，否則 `append_csv_row()` 會沿用舊表頭而靜默丟掉 additive 欄。

最後一點是 self-review 找到的 blocker：現有 `append_csv_row()` 對既有 CSV 會沿用舊表頭，新增欄位會被 `extrasaction="ignore"` 丟掉。因此 implementation 第一階段必須先建立安全的 append-only manifest schema evolution，不能只改 `write_manifest()`。

## 11. 測試矩陣

至少包含：

1. 同 line_id 只改 text → 舊 take STALE。
2. 只改 emotion → 舊 take STALE；舊路徑仍保留。
3. 只改 profile_id → STALE。
4. ref path 不變但 bytes 改變 → STALE。
5. 只改 take_count → fingerprint 不變。
6. 只改 seed / batch salt → fingerprint 不變。
7. engine 改變 → STALE。
8. 舊 manifest 無欄 → LEGACY_UNVERIFIED，不偽造 CURRENT。
9. skipped_exists 無可信 provenance → 不補 fingerprint。
10. stale take 仍提高 historical high-water。
11. open reservation 使用舊 fingerprint → restart 拒絕。
12. manifest 同 take 衝突 fingerprint → AMBIGUOUS。
13. ref 缺失 → UNRESOLVABLE_CURRENT。
14. Windows canonical collision → 不錯綁。
15. 5000 lines × 多 takes synthetic benchmark；不需 ComfyUI。

## 12. 實作邊界

預期新增/修改：

- 新增 `src/production_provenance.py`：canonical payload、ref identity、fingerprint。
- `src/manifest_writer.py`：append-only schema evolution helper（需保持 BOM/原子安全；不能重寫歷史語意）。
- `src/batch_generate_from_profile.py`：生成與 manifest provenance。
- `src/production_batches.py` / reservation 建立路徑：保存 fingerprint。
- `src/production_takes.py`：current/stale/legacy classification，high-water 不變。
- production plan / scan API：只增加 additive provenance fields。
- tests：專用 provenance + production take regression + scale benchmark。

不修改：

- WAV bytes。
- 既有 WAV 名稱。
- `script.csv` schema。
- take seed 算法。
- trash 歷史。
- ComfyUI workflow。
- Phase M 多人對話。

## 13. Rollback

所有資料變更都是 additive manifest/batch metadata。若功能需要 rollback：

- 舊程式可忽略新欄。
- WAV 與路徑未改。
- script/profile schema 未改。
- 不需 migration rollback。

嚴格模式不在第一版，因此 rollback 不會造成「已自動重生大量 take」的不可逆成本。

## 14. Acceptance

設計實作完成後，必須能證明：

1. 修改台詞文字後，上一版 WAV 不會被宣告為目前版本。
2. 舊 WAV 永遠保留，take number 不重用。
3. 同路徑 reference audio 換 bytes 可被偵測。
4. legacy 資產不被偽造 provenance，也不因升級自動大量重生。
5. restart reservation 不能跨 revision 偷跑。
6. 5000-line synthetic corpus 不出現結構性效能退化；具體 threshold 由 baseline benchmark 後再定，不在設計階段猜數字。
7. 不需要 ComfyUI 才能驗證 provenance 核心。
