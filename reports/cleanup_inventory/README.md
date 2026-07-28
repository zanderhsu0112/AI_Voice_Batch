# Cleanup inventory 報表索引

> 產生日期：2026-07-28
> 產生器：`tools/cleanup_inventory.py`
> 原則：報表只提供證據，不授權刪除或搬移。
> 快照基線：`ad4a7b5` 前的 Phase 1 工作樹；Phase 2 文件歸檔後不回寫歷史清冊路徑。

| 檔案 | 內容 |
|---|---|
| `summary.json` | 數量、分類、例外與排除範圍 |
| `files.csv` | 所有可讀檔案的逐檔清冊與 SHA-256 |
| `large_files.csv` | ≥ 1 MiB 檔案 |
| `untracked.csv` | Git 未追蹤檔案 |
| `ignored.csv` | Git ignored 檔案 |
| `duplicate_hashes.csv` | exact SHA-256 重複群組 |
| `generated_candidates.csv` | 可重新產生候選；受保護音訊不列入 |
| `machine_specific.csv` | 本機／IDE／環境候選 |
| `python_imports.md` | Python AST import 與入口 |
| `api_routes.md` | FastAPI route、前端與測試證據 |
| `js_references.md` | JavaScript 函式定義／引用 |
| `css_references.md` | CSS selector 靜態引用 |
| `docs_links.md` | 文件引用的靜態檢查 |
| `test_coverage_map.md` | source 與 tests 的直接證據 |
| `dead_code_candidates.md` | 人工覆核後的候選與保留決策 |

完整解讀、風險與 Phase 2～8 計畫見 `docs/qa/CLEANUP_INVENTORY.md`。
