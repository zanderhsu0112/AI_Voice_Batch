# Qwen3-TTS 角色語音批次生成器工作規則

- 不要覆蓋已存在的 wav。
- 不要刪除 `out/voices` 裡的檔案。
- 所有 Python 程式都要有中文註解。
- 失敗時要寫入 `logs/errors.csv`。
- 成功時要寫入 `logs/manifest.csv`。
- 第一版不要接 ComfyUI API。

## 使用方式

安裝依賴：

```powershell
pip install -r requirements.txt
```

測試單句：

```powershell
python src/test_one_line.py
```

批次生成：

```powershell
python src/batch_generate.py
```

## Web 控制台增補規則（2026-07 起）

7. Web UI 的規格與任務以 `WEBUI_TASKS.md` 為唯一權威；其 §6 全域規則與本檔前六條同等效力。
8. 對既有檔案的修改僅限 `WEBUI_TASKS.md` §5 的允許清單。
9. 進度、偏差與交接紀錄一律更新 `WEBUI_PROGRESS.md`；每個 Task 完成即 commit（訊息格式 `[T1.4] 摘要`）。
10. 平台化（清理／可攜性／多引擎）任務以 `PLATFORM_TASKS.md` 為準。
