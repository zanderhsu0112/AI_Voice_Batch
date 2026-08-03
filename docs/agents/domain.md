# Domain docs

本文件說明 engineering skills 探索程式碼時應如何使用本專案的領域文件。

## 探索前讀取

- 根目錄的 `CONTEXT.md`；若存在 `CONTEXT-MAP.md`，則依其索引讀取與工作相關的 context。
- `docs/adr/` 中與目前工作範圍相關的架構決策。

若這些文件尚不存在，直接繼續，不需預先建立或回報缺少。只有在領域詞彙或重要架構決策實際確立時，才建立相應文件。`AGENTS.md` 與現行任務文件仍是專案規格的權威來源。

## 文件配置

本專案採 single-context：

```
/
├── CONTEXT.md
├── docs/
│   └── adr/
│       ├── 0001-example-decision.md
│       └── 0002-example-decision.md
└── src/
```

## 使用領域詞彙

issue 標題、重構建議、診斷假設與測試名稱應使用 `CONTEXT.md` 定義的正式詞彙，避免改用該文件明確排除的同義詞。

需要的概念尚未收錄時，應先判斷是否使用了不屬於本專案的語言；若確為領域缺口，再交由 domain-modeling 流程補充。

## 標示 ADR 衝突

若提案或實作與既有 ADR 衝突，必須明確指出相關 ADR 與重新檢討它的理由，不得默默覆蓋既有決策。
