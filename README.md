# AI Voice Batch

AI Voice Batch 是以 Qwen3-TTS 與 ComfyUI API 為核心的角色語音批次生成器。現行流程固定為兩階段：

1. Voice Design 產生角色候選音色。
2. 選定 reference voice 後生成正式台詞。

主要操作介面是本機 FastAPI Web 控制台；CLI 保留完整的檢查、生成、套用選音與 review 能力。現行基線為 2026-07-28 的「專案 → 角色」固定工作樹與 v1.4 儲存安全功能。

## 快速開始

安裝環境與 ComfyUI 節點請先讀 [SETUP.md](SETUP.md)。

```powershell
pip install -r requirements.txt
run_webui.bat
```

Web 控制台只綁定 `127.0.0.1`，預設開啟 `http://127.0.0.1:8765/`。

## 常用指令

```powershell
run_pipeline.bat check
run_pipeline.bat status
run_pipeline.bat voice-design
run_pipeline.bat apply-selection
run_pipeline.bat production
run_pipeline.bat review
```

單句本機診斷：

```powershell
python src\test_one_line.py
```

## 安全規則摘要

- 不覆蓋既有音訊。
- 音訊只能先移入 `out/trash/`；永久刪除只能由回收站 UI 雙重確認觸發。
- 四張核心 CSV、manifest 與 errors 不因清理任務改寫歷史。
- 成功寫入對應 manifest，失敗寫入 `logs/errors.csv`。
- 生成一律經 ComfyUI API 的 voice-design → production 管線。
- `config/app_config.json`、`webui_config.json` 與本機 cache 不進版控。

完整規則見 [AGENTS.md](AGENTS.md)。

## 文件入口

- [專案總覽](PROJECT_OVERVIEW.md)
- [完整文件索引](docs/INDEX.md)
- [安裝與新機指南](SETUP.md)
- [引擎擴充指南](docs/ADDING_ENGINES.md)
- [專案工作樹設計與 QA](docs/PROJECT_TREE_DESIGN_QA.md)
- [目前進度與交接](WEBUI_PROGRESS.md)

## 可重建輸出

`run_pipeline.bat review` 會重建：

- `out/voice_design_candidates/index.html`
- `out/production/index.html`

這兩份 HTML 與 `out/` 內其他內容不納入版控。忽略或重建 HTML 不會刪除、搬移或改寫任何音訊，也不影響 WebUI 畫廊。

## Repository 邊界

`omega-control-room/` 是獨立的 Next.js／TypeScript 早期子專案，與主 Python pipeline、FastAPI、CLI 及 pytest 沒有程式相依。本版本暫時保留在同一 repository，但主專案測試固定使用：

```powershell
python -m pytest tests
```

若要驗證 Omega，須進入該目錄依它自己的 `package.json` 安裝與執行測試。
