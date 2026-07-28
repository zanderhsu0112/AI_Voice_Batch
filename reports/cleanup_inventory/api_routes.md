# FastAPI route 與前端呼叫圖

| Method | Route | 定義行 | 前端靜態證據 | 測試檔數 |
|---|---|---:|---:|---:|
| `GET` | `/` | 763 | 44 | 39 |
| `GET` | `/api/check` | 768 | 1 | 1 |
| `GET` | `/api/projects` | 780 | 5 | 2 |
| `POST` | `/api/projects` | 797 | 5 | 2 |
| `PATCH` | `/api/projects/{project_id}` | 808 | 4 | 2 |
| `POST` | `/api/projects/{project_id}/archive` | 823 | 4 | 2 |
| `POST` | `/api/projects/{project_id}/unarchive` | 833 | 4 | 2 |
| `DELETE` | `/api/projects/{project_id}` | 843 | 4 | 2 |
| `POST` | `/api/projects/move-character` | 853 | 1 | 2 |
| `GET` | `/api/csv/{name}` | 873 | 3 | 4 |
| `PUT` | `/api/csv/{name}` | 900 | 3 | 4 |
| `GET` | `/api/character-labels` | 932 | 1 | 1 |
| `PUT` | `/api/character/{name}/display-name` | 953 | 3 | 4 |
| `POST` | `/api/selection/ensure` | 1021 | 1 | 2 |
| `POST` | `/api/selection/apply` | 1046 | 1 | 2 |
| `GET` | `/api/production/plan` | 1088 | 1 | 3 |
| `GET` | `/api/character/{name}/impact` | 1104 | 3 | 4 |
| `POST` | `/api/character/{name}/delete` | 1128 | 3 | 4 |
| `POST` | `/api/trash/{batch_id}/restore` | 1276 | 3 | 5 |
| `GET` | `/api/trash` | 1339 | 4 | 5 |
| `POST` | `/api/trash/{batch_id}/purge` | 1347 | 3 | 5 |
| `POST` | `/api/trash/clear` | 1359 | 1 | 2 |
| `POST` | `/api/audio/trash` | 1371 | 1 | 2 |
| `GET` | `/api/logs/{name}` | 1433 | 3 | 3 |
| `GET` | `/api/settings` | 1463 | 1 | 2 |
| `GET` | `/api/engines` | 1487 | 2 | 2 |
| `POST` | `/api/engines/active` | 1498 | 1 | 2 |
| `GET` | `/api/audio-files` | 1513 | 1 | 2 |
| `POST` | `/api/ref_audio/upload` | 1537 | 1 | 2 |
| `POST` | `/api/profile/from_ref` | 1566 | 1 | 2 |
| `GET` | `/api/app-config` | 1666 | 2 | 2 |
| `PUT` | `/api/app-config` | 1684 | 2 | 2 |
| `POST` | `/api/app-config/test` | 1695 | 1 | 2 |
| `PUT` | `/api/settings` | 1710 | 1 | 2 |
| `POST` | `/api/os/open-folder` | 1720 | 1 | 2 |
| `POST` | `/api/jobs` | 1739 | 3 | 2 |
| `GET` | `/api/jobs/current` | 1797 | 2 | 2 |
| `POST` | `/api/jobs/current/cancel` | 1803 | 1 | 1 |
| `WEBSOCKET` | `/ws/jobs` | 1809 | 0 | 1 |
| `GET` | `/api/scan/candidates` | 1837 | 1 | 2 |
| `GET` | `/api/scan/production` | 1843 | 1 | 3 |
| `GET` | `/api/storage/report` | 1849 | 1 | 0 |
| `POST` | `/api/storage/reclaim/caches` | 1867 | 1 | 0 |
| `POST` | `/api/storage/reclaim/candidates` | 1876 | 1 | 0 |
| `POST` | `/api/storage/reclaim/clone-previews` | 1898 | 1 | 0 |
| `GET` | `/api/audio` | 1907 | 4 | 8 |
| `GET` | `/api/audio/download` | 1945 | 1 | 2 |

## 前端 API 字面值

- `/api/app-config`
- `/api/app-config/test`
- `/api/audio`
- `/api/audio-files`
- `/api/audio/download`
- `/api/audio/trash`
- `/api/character-labels`
- `/api/character/${encodeURIComponent(character)}/delete`
- `/api/character/${encodeURIComponent(character)}/impact`
- `/api/character/${encodeURIComponent(characterId)}/display-name`
- `/api/check`
- `/api/csv/${this.name}`
- `/api/csv/voice_profiles`
- `/api/csv/voice_selection`
- `/api/engines`
- `/api/engines/active`
- `/api/jobs`
- `/api/jobs/current`
- `/api/jobs/current/cancel`
- `/api/logs/${encodeURIComponent(logState.name)}`
- `/api/logs/errors`
- `/api/logs/production_manifest`
- `/api/os/open-folder`
- `/api/production/plan`
- `/api/profile/from_ref`
- `/api/projects`
- `/api/projects/${encodeURIComponent(projectId)}/${action}`
- `/api/projects/${encodeURIComponent(projectTreeState.deleteProjectId)}`
- `/api/projects/${encodeURIComponent(projectTreeState.nameDialogProjectId)}`
- `/api/projects/move-character`
- `/api/ref_audio/upload`
- `/api/scan/candidates`
- `/api/scan/production`
- `/api/selection/apply`
- `/api/selection/ensure`
- `/api/settings`
- `/api/storage/reclaim/caches`
- `/api/storage/reclaim/candidates`
- `/api/storage/reclaim/clone-previews`
- `/api/storage/report`
- `/api/trash`
- `/api/trash/${encodeURIComponent(batchId)}/purge`
- `/api/trash/${encodeURIComponent(batchId)}/restore`
- `/api/trash/clear`

> 動態 template literal 及 event delegation 只能視為靜態證據；route path 是否可移除仍須 endpoint 測試與人工 E2E。
