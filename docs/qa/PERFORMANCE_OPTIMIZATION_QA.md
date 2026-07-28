# Phase 7 效能優化與回歸紀錄

日期：2026-07-28  
範圍：音訊掃描、快取失效、前端請求與渲染檢視  
結論：正式音檔重複掃描改善 57.6%，WAV header 重讀由 462 次降為 0 次；保留本次優化。

## 1. 優化依據

Phase 0 基線顯示，production scan 約 2.61 秒，是已量測後端路徑中唯一明顯瓶頸。程式剖面與呼叫計數確認 `AudioScanner._audio_item()` 每次掃描都呼叫 `soundfile.info()`；舊 `.hash_cache.json` 只省略內容 hash，無法省略 WAV header。

本次在同一工作樹、同一 Python 環境與同一資料集重新量測：

- 候選：71 筆。
- production 目錄實體 WAV：462 筆；有效畫廊項目 448 筆。
- `with_hash=false`，同一 `AudioScanner` 實例連續掃描兩次。
- 計時使用 `time.perf_counter()`；另包裝 `soundfile.info()` 計算實際 header 開啟次數。
- 沒有啟動生成、沒有下載、沒有搬移或刪除音訊。

## 2. 前後比較

| 項目 | 修改前第二次 | 修改後第二次 | 改善 |
|---|---:|---:|---:|
| 候選掃描 | 0.0475 秒、71 次 header | 0.0233 秒、0 次 header | 50.9%；header -100% |
| production 掃描 | 2.3545 秒、462 次 header | 0.9994 秒、0 次 header | 57.6%；header -100% |

第一次建立新快取時仍需讀取每個 WAV header，這是必要成本。比較採用第二次掃描，對應 UI 在同一工作階段切換工作區、重新整理畫廊的常見路徑。production 剩餘約 1 秒主要是目錄安全檢查、核心 CSV／manifest 解析與已移除項目狀態判斷；本階段沒有用長存資料快取省略這些正確性檢查。

## 3. 增量掃描設計

新增 `logs/.scan_cache.json`，每筆以專案相對路徑索引，指紋為：

```text
relative_path + size + mtime_ns
```

快取內容只包含：

- duration
- sample rate
- channels
- frames
- 已經由實體內容計算出的 sha256（若曾用 `with_hash=true` 掃描）

行為保證：

- 指紋相同：不重開 WAV header；已存在的 sha256 可直接重用。
- 指紋改變：中繼資料失效；`with_hash=true` 時重新讀取真實檔案內容計算 sha256。
- 從未要求 hash：不因建立中繼資料快取而計算 hash。
- 舊 `.hash_cache.json` 仍可讀寫，既有快取與工具相容。
- 兩份快取都用同目錄暫存檔加 `os.replace()` 原子更新；暫存與快取均非音訊。
- 掃描根目錄仍只限 `out/voice_design_candidates/` 與 `out/production/`，不掃描 `out/trash/`。

## 4. 失效矩陣

| 事件 | 失效範圍 | 驗證方式 |
|---|---|---|
| WAV size 或 mtime_ns 改變 | 該檔 metadata 與 hash | 自動測試確認 header、hash 各重算一次 |
| 新生成或還原成新路徑 | 新路徑無快取，首次讀取 | 掃描列舉自然發現 |
| 改名、移入回收站、永久清空後路徑消失 | 下一次掃描只修剪候選或 production 對應領域 | `seen_paths` 領域修剪 |
| 角色改名 | 舊角色與新角色的候選／production | 角色生命週期服務定向失效 |
| 角色刪除或還原 | 該角色候選／production | 定向失效；其他角色快取保留 |
| 清理可再生快取 | `.hash_cache.json` 與 `.scan_cache.json` | storage 清理測試 |
| CSV、專案或 manifest 改變 | 不清音訊 header 快取；索引資料每次重新讀取 | 掃描結果仍以當次 CSV／manifest 組裝 |

角色定向測試同時建立 A、B 快取，失效 A 後驗證 B 的 metadata 與 hash 都仍存在，避免任何角色操作造成全庫重掃。

## 5. 前端檢視決策

本階段沒有新增全域 fetch dedupe 或 script 虛擬化，原因是沒有量測證據支持：

- 候選與 production 載入已有 `loaded`、`loading` 與 request id，過期回應不會覆蓋新狀態。
- project tree 收合時不建立角色子列，100 角色展開才渲染；既有測試通過。
- 波形使用 `IntersectionObserver` 延遲載入，不會一次讀取所有波形資料。
- Phase 0 的 100 角色摘要為 1.9ms，500 lines／1000 takes production plan 為 64.6ms，未達需要虛擬化或長存 request cache 的門檻。
- 本環境沒有可用瀏覽器 session，因此不虛構 Performance API 或 paint 數據。

若未來瀏覽器 trace 顯示同一資源有重疊請求，應以「method＋URL＋scope＋payload」建立 in-flight key；只合併完全相同的 GET，force reload 與 mutation 後請求不得錯誤共用。

## 6. 風險、回復與效益判定

風險：

- 外部工具若在修改 WAV 內容後刻意恢復完全相同的 size 與 mtime_ns，檔案系統指紋無法辨識；正常生成、搬移與寫入都會更新指紋。
- `.scan_cache.json` 損壞時會視為空快取，下一次掃描重建，不影響音訊本體。
- 快取清理失敗沿用既有 WebUI 錯誤紀錄路徑。

回復方式：

- 移除 `.scan_cache.json` 即退回完整 header 掃描，音檔、CSV、manifest 均不受影響。
- storage「清理快取」會一併清除此可再生檔。

效益判定：

- production 常見重掃改善 57.6%，超過保留門檻。
- 自動測試涵蓋相同指紋、指紋變更、真實 hash、定向角色失效、storage 清理與音訊安全稽核。
- 因改善明確且回復成本低，本優化保留。

## 7. 自動驗收

- 掃描／storage／角色刪除還原／歷史移除狀態／clone preview：41 passed、1 skipped。
- 音訊刪除紅線與 100 角色效能契約：4 passed。
- `py_compile`：通過。

完整回歸與 Phase 5–8 整合 gate 另記於 `WEBUI_PROGRESS.md`。
