# 系統效能報告

日期：2026-07-28  
結論：只保留一項有明確量測效益的優化；沒有加入缺乏證據的全域 request cache 或前端虛擬化。

## 1. 基線

Phase 0 在現行工作資料量測：

| 路徑 | 資料量 | 基線 |
|---|---:|---:|
| FastAPI cold app 建立 | 現行 routes／dependencies | 885ms |
| projects API／summary | 現行專案 | 98ms |
| production plan | 現行 script／profiles | 43ms |
| candidate scan | 現行候選 | 約 100ms |
| production scan | 462 WAV | 約 2.61s |
| project summary 合成測試 | 100 角色 | 1.9ms |
| production plan 合成測試 | 500 lines／1000 takes | 64.6ms |

只有 production scan 達到需要優先分析的程度。

## 2. 瓶頸證據

修改前用同一 `AudioScanner` 連續掃描、`with_hash=false`：

| 項目 | 第一次 | 第二次 | 第二次 WAV header |
|---|---:|---:|---:|
| 71 個候選 | 0.4986s | 0.0475s | 71 |
| 462 個 production 實體 WAV／448 個有效項目 | 6.2447s | 2.3545s | 462 |

舊 `.hash_cache.json` 只避免重新讀取完整內容計算 sha256；`soundfile.info()` 仍在每次掃描開啟所有 WAV header。

## 3. 實作

新增 `.scan_cache.json`：

- key：專案相對路徑。
- fingerprint：size＋mtime_ns。
- value：duration、sample rate、channels、frames，以及曾經由真實內容計算的 sha256。

指紋相同時重用 metadata；指紋改變時重新開 header，`with_hash=true` 時重新讀取真實內容。角色操作採定向失效，路徑消失採 candidate／production 分域修剪。

## 4. 修改後

相同資料與方法：

| 項目 | 建立新 metadata cache | warm scan | warm header | warm 改善 |
|---|---:|---:|---:|---:|
| 71 個候選 | 0.0521s | 0.0233s | 0 | 50.9% |
| 462 個 production WAV／448 個有效項目 | 1.1983s | 0.9994s | 0 | 57.6% |

第一次數字受 Windows 檔案系統 cache 影響，不與另一輪 cold 數字直接比較；保留判定採同輪常見的第二次掃描。WAV header 重讀減少 100%。

## 5. 剩餘成本

production warm scan 約 1 秒仍包含：

- 安全 resolve 與檔案存在檢查。
- script／profiles／selection／design CSV 重新解析。
- production manifest 重新解析。
- 已移除項目的回收站狀態判斷。
- 分組與排序。

這些檢查維持資料正確性與即時性。本輪沒有用長存資料快取省略，也沒有為追求絕對秒數而改變結果語意。

## 6. 前端決策

未修改：

- 已有 loaded／loading／request id 的 workspace fetch。
- 收合 project 不渲染角色子列。
- 候選分窗。
- IntersectionObserver 波形延遲載入。

理由：

- 100 角色與 500 lines／1000 takes 合成測試都遠低於後端音訊掃描成本。
- 靜態檢視未發現同一 workspace 的無限制重複 fetch。
- 沒有可用瀏覽器 session，不能取得可信的 Performance API、paint 或 long-task trace。
- 任務規格要求沒有改善就回復；因此不建立推測性全域 dedupe、virtual list 或 stale cache。

## 7. 回歸與風險

已驗證：

- 相同指紋不重開 header。
- size／mtime 改變會重新讀取 metadata 與 hash。
- hash 仍由真實內容計算。
- 角色 A 失效不清掉角色 B。
- storage 清理涵蓋兩份可再生掃描 cache。
- 音訊刪除紅線與 100 角色效能契約通過。

風險：

- 外部工具若修改內容後刻意恢復完全相同的 size 與 mtime_ns，檔案系統指紋無法辨識。
- 快取損壞時退回完整掃描，功能不失效。

回復：

- 刪除非音訊 `.scan_cache.json` 即可完整重建。
- 程式碼回復不需要變更任何音訊、CSV 或 manifest。

更完整的失效矩陣與針對測試見 [`PERFORMANCE_OPTIMIZATION_QA.md`](PERFORMANCE_OPTIMIZATION_QA.md)。
