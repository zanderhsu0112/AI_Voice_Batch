# ADR-0001：Production take 高水位與安全取代交易

- 狀態：Accepted
- 日期：2026-08-11
- 範圍：Production plan、CLI／Web generation batch、trash、角色生命週期

## 背景

舊流程把 `take_count` 視為 `Take 1..N` 槽位，刪除低號 take 後可能再建同號。這與「音訊不覆寫、刪除只進回收站」的審計轨跡衝突，也無法安全表達「保留舊表演再生成」與「整批取代」。

## 決策

1. `take_count` 定義為當前希望保有的 active take 數目標。普通生成只補 `max(0, target - active)`。
2. `takeNN` 是這句台詞曾成功落地的第 N 個成品版本；成功號碼永不重用，也不補洞。
3. 高水位合併 active filename、append-only `production_manifest.csv`、trash manifest 原始 production path 與 open batch reservation，取最大值加一。
4. 不新增永久 counter。production manifest 在 trash 永久清空後仍保留成功歷史，已能提供最小完整帳本。
5. Web 互動 append／replacement 使用獨立、版本化、原子且有備份的 `data/production_batches.json`，保存 batch identity、seed trace、reservation 與 recovery state；它不代替 manifest。
6. replacement 開始時對 old active files 保存精確 path／size／SHA-256 snapshot。新批未達目標時舊檔不動；只在完整成功且 snapshot 重驗通過後，才將全部舊檔移入同一 trash batch。
7. partial replacement 保留新舊所有成功 WAV，可重試尚未成功的同一 reservation；取消只關閉交易，不回收成功新檔。
8. 角色 rename 必須同步 batch state 與 trash restore 來源並可 rollback。角色刪除阻擋 open batch；完整刪除時將 closed batch 快照放入同一角色 trash metadata，還原時不覆寫地接回。

## 後果

正向：

- 刪除後普通補缺不會重建歷史號碼。
- append 與 replace 的 profile、reference、text、emotion 邊界可驗證。
- 取代失敗、重啟、角色改名、刪除與還原都有可恢復狀態。
- CLI 與 Web 共用同一 active-count／high-water helper，避免語意分叉。

代價：

- plan 需讀取多種歷史證據；manifest 索引以 size／mtime 指紋做 process cache，避免每 take 重掃。
- `production_batches.json` 成為必須加入 doctor、rename、delete／restore 與備份策略的新交易資料。
- 實際生成仍受現有 JobManager 單一任務限制；本決策不引入排程器。

## 未採用方案

- 重新編號或回填最低缺口：會破壞歷史身份與審計軌跡。
- 直接覆寫 Take 1～N：違反音訊安全紅線，也不可可靠 Undo。
- 只用 active WAV 決定下一號：trash／永久清空後會重用號碼。
- 新增獨立永久 counter：現有 append-only manifest 已足夠，額外 counter 反而增加雙帳衝突風險。
