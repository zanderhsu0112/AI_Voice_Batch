# Issue tracker：版本庫任務文件

本專案不使用外部 issue tracker，也不使用 `.scratch/`。工作項目、規格、進度與交接紀錄皆保存在版本庫既有文件中。

## 權威來源

- 現行總體規格：`PROJECT_OVERVIEW.md` §11 起。
- 平台化任務：`PLATFORM_TASKS.md`。
- 角色刪除、參考音檔克隆與 UX 精煉：`CHARACTER_LIFECYCLE_TASKS.md`。
- 儲存空間與安全回收：`STORAGE_TASKS.md`。
- UX 全流程走查：`UX_AUDIT_TASKS.md`；與角色生命週期 Phase S 重疊時，以 Phase S 為準。
- 全域 WebUI 規則：`docs/archive/WEBUI_TASKS.md` §6。
- 進度、偏差與交接：`WEBUI_PROGRESS.md`。
- `docs/archive/` 內其他歷史任務書僅供背景參考。

## 當 skill 要求讀取相關 ticket

以 Task ID 或 Phase 找出對應的現行 `*_TASKS.md`，讀取其範圍、驗收條件與允許修改清單；同時查閱 `PROJECT_OVERVIEW.md` 與 `WEBUI_PROGRESS.md` 中的相關紀錄。

## 當 skill 要求發布 ticket

不要建立 GitHub／GitLab issue，也不要建立 `.scratch/`。先提出要加入適當現行 `*_TASKS.md` 的任務草稿，經使用者確認後再寫入，並沿用該文件現有的 Task ID 格式。

## 完成工作

更新 `WEBUI_PROGRESS.md` 中的進度、偏差與交接紀錄。每個正式 Task 完成後，以 `[Task ID] 摘要` 格式提交 commit。
