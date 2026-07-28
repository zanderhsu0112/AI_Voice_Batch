# WEBUI 進度與交接紀錄

## 任務狀態
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| H1 | ✅ | Codex | 2026-07-15 | git 基線已建立：`95de081` |
| H2 | ✅ | Codex | 2026-07-15 | AGENTS.md 已增補 Web 控制台規則 |
| H3 | ✅ | Codex | 2026-07-15 | 建立本進度檔 |
| H4 | ✅ 完成 | Codex | 2026-07-15 | 修正 `run_webui.bat` 的 UTF-8／LF 造成 `cmd.exe` 指令解析錯位；啟動器改為 ASCII 並正規化 CRLF |
| T0.1 | ✅ 完成 | Claude Code / Codex | 2026-07-15 | 自動與人工驗證均通過 |
| T0.2 | ✅ 完成 | Claude Code / Codex | 2026-07-15 | API 與 CLI 回歸通過；API 狀態偏差已修 |
| T0.3 | ✅ 完成 | Claude Code / Codex | 2026-07-15 | 靜態、API 與人工驗證均通過 |
| V0.1 | ✅ 完成 | Codex | 2026-07-15 | 必要檔案、七項依賴齊全；未發現超前實作或 B 級偏差 |
| V0.2 | ✅ 有偏差已修 | Codex | 2026-07-15 | 中文 docstring、無外網資源、design tokens、綁定位址重測通過 |
| V0.3 | ✅ 有偏差已修 | Codex | 2026-07-15 | `/` 與 `/api/check` 回 200；六面向齊全；僅監聽 127.0.0.1；埠衝突訊息通過 |
| V0.4 | ✅ 完成 | Codex | 2026-07-15 | `check`、`--help`、`status` 均 exit 0；未執行任何生成命令 |
| V0.5 | ✅ 完成 | 使用者 | 2026-07-15 | 四項人工驗證全部通過 |
| V0.6 | ✅ 完成 | Codex | 2026-07-15 | 驗證全數通過；基線與驗證 commit 關卡完成 |
| V0 | ✅ 完成 | Codex | 2026-07-15 | Phase 0 自動與人工驗證全數完成 |
| T1.1 | ✅ 完成 | Codex | 2026-07-15 | 五張表 schema、驗證、UTF-8 BOM、原子寫入與每表 30 份備份；pytest 10 passed |
| T1.2 | ✅ 完成 | Codex | 2026-07-15 | CSV GET/PUT API、白名單與逐格 422；T1 回歸 pytest 15 passed |
| T1.3 | ✅ 完成 | Codex | 2026-07-15 | 通用表格、增刪複製、髒狀態、Ctrl+S、TSV/CSV 貼上與逐格錯誤；Node 語法通過、pytest 17 passed |
| T1.4 | ✅ 完成 | Codex | 2026-07-15 | 音色設計表、留空沿用、群組色帶、sample/檔名預覽與重排警告；實際三列 API、Node 行為與隔離往返通過（生成接線依 T3.3） |
| T1.5 | ✅ 完成 | Codex | 2026-07-15 | 台詞表、profile 建議/警告、歷史情緒 chips、line_id 產生器、take 步進器與預估佔位；實際三列 API、Node 驗證與 pytest 19 passed |
| T1.6 | ✅ 完成 | Codex | 2026-07-15 | 角色檔案表、逐列路徑檢查、紅/綠徽章與行內播放器位置；實際舊 profile 3/3 缺檔正確、pytest 20 passed（串流依 T2.3） |
| Phase 1 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | T1.1–T1.6 自動與人工驗收均通過 |
| T2.1 | ✅ 完成 | Codex | 2026-07-15 | 抽出 pipeline_common；固定 seed、batch alias、現行候選與全部 production manifest 檔名回歸 5 passed |
| T2.2 | ✅ 完成 | Codex | 2026-07-15 | scan.py、候選/成品 API、soundfile metadata、hash 快取與 dup；實掃 30 候選/9 成品，第二次 0.0245s < 第一次 0.1131s |

| T2.3 | ✅ 完成 | Codex | 2026-07-15 | security.py 白名單與 `/api/audio` Range 串流；穿越/非音訊回 400、無效 Range 回 416，隔離測試 9 passed，實檔 Range 206/100 bytes |

| T2.4 | ✅ 自動驗收完成 | Codex | 2026-07-15 | 角色/sample 分組、候選中繼資料、WebAudio 懶載入波形、全鍵盤選音、A/B 比對與 selection 即時寫回；相關回歸 20 passed，瀏覽器互動待 Phase 2 人工驗收 |

| T2.5 | ✅ 自動驗收完成 | Codex | 2026-07-15 | ensure/apply 可匯入函式、兩個 selection API、套用確認與逐角色結果；現有人工值 preserved=1/changed=false，缺檔整批不寫，CLI 結果一致；全套 41 passed |
| Phase 2 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | T2.1～T2.5 自動驗收 41 passed；瀏覽器播放、波形拖曳、鍵盤、A/B、即時寫回與套用選音均人工通過，獅鷲獸定案 candidate06 |

| T3.1 | ✅ 完成 | Codex | 2026-07-15 | 兩支 batch 新增預設關閉的 `--progress-json`；每個 candidate/take 恰一筆 item 事件，缺 profile 依 take 回錯；關閉旗標人類輸出一致，全套 43 passed |

| T3.2 | ✅ 完成 | Codex | 2026-07-15 | jobs.py 單一併發、python -u 逐行串流、2000 行 ring、progress 解析、REST/WS、CTRL_BREAK→terminate、Comfy interrupt、tmp 清理；取消測試 <4s 且可立即重啟，全套 49 passed |

| T3.3 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | 全域任務抽屜、LED 進度、三項統計、2000 行日誌、暫停自動捲動、WS 重連/REST 對齊、取消確認；voice-design/production/review 已接上，全套 50 passed；瀏覽器操作與小量真實生成通過 |

| T3.4 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | `/api/production/plan` 與台詞預估 UI；同 pipeline_common 檔名規則，隔離 manifest skipped 一致；現況 9 total / 9 skipped / 0 pending / 無缺 profile，全套 52 passed；人工核對正確 |
| Phase 3 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | T3.1～T3.4 自動驗收通過；任務面板三項人工檢查與實際 wav 生成皆由使用者確認正確，生成與 skipped 紀錄已納入版本基線 |
| T4.1 | ✅ 完成 | Codex | 2026-07-15 | 四份 log 白名單、伺服器端分頁/角色/狀態/關鍵字篩選與欄位排序；errors traceback 展開及複製；160KB+ 隔離測試 <1s，實際首屏 0.0218s，完整回歸 55 passed |
| T4.2 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | settings.py 首次建檔與原子保存、server 覆寫/重新偵測、out/data/logs 白名單開啟、review 任務、根路徑/Comfy input/關鍵常數唯讀展示；穿越與非資料夾回 400，完整回歸 58 passed；瀏覽器人工驗收通過 |
| T4.3 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | 冒煙、v1、v2 接上單一任務面板，characters.csv 通用編輯器與冒煙行內播放器完成；實際既存 test_one_line.wav Range 206 可播，啟動回 409 防覆蓋；六類命令契約與完整回歸 59 passed；瀏覽器人工驗收通過 |
| Phase 4 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | T4.1～T4.3 自動驗收與六項瀏覽器人工驗收全部通過；人工操作新增的兩筆 webui 子行程錯誤紀錄原樣納入版本基線 |
| T5.1 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | 九項 design tokens、系統字體/等寬資料、全控制項焦點框、reduced-motion、繁中空/錯誤狀態總校；補齊成品試聽角色/關鍵字/dup 篩選、逐 take 波形/播放/中繼資料，完整回歸 60 passed；視覺人工驗收通過 |
| T5.2 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | 頂部入口與全站 `?` 快捷鍵總表、Alt+1～8 分頁導覽、Ctrl+S、Esc，以及試聽 Space/方向鍵/Enter/A/B 完整列示；輸入控制項不攔截單鍵，完整回歸 60 passed；鍵盤人工驗收通過 |
| T5.3 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | 候選 >200 時每窗只渲染 60 張並保留全域索引/鍵盤跨窗/上一窗下一窗；波形維持 IntersectionObserver 懶載入；候選與成品分頁 loaded 快取、只由手動重新整理強制掃描；200/201 邊界 Node 行為與最終人工驗收通過，完整回歸 62 passed |
| T5.4 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | §8 十二項 E2E 全部通過；候選新增/鍵盤選音/profile 套用、3 lines×2 takes、重跑 15 skipped 且六檔 bytes/mtime/SHA256 不變、取消無 tmp 且 review 可立即重啟、錯誤篩選/複製、冒煙生成/Range、斷網與 batch CLI 通過；新增 PROJECT_OVERVIEW §11 |
| Phase 5 | ✅ 完成 | Codex / 使用者 | 2026-07-15 | T5.1～T5.4 自動與人工驗收全部完成；Phase 0～5 Web 控制台交付完成，Phase 6 選配未啟用 |

## v1.1 UX 改版任務（規格：docs/archive/WEBUI_UX_TASKS.md；分支 ux-v1.1）
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| U1.1 | ✅ 完成 | Claude Code | 2026-07-15 | 候選卡「設為正式音色」確認框（ref_text 預填、進階摺疊 profile_id/language）；Enter 改開確認框；`apply_selection` 支援 character_ids 子集、`/api/selection/apply` 接受可選 character_id；新增 2 項 pytest（子集只動目標角色、缺檔他角色不阻擋），全套 63 passed；CLI 全表行為回歸不變 |
| U1.2 | ✅ 完成 | Claude Code | 2026-07-15 | toast 支援動作按鈕；voice_design／production 完成 Toast 附「前往選音／前往成品試聽」、定音 Toast 附「去寫台詞」；訊號條每段可點且選音段直達該角色候選區；五個流程頁頂加 ①～④ 位置指示（可點跳轉）；JS 語法與靜態測試通過 |
| U1.3 | ✅ 完成 | Claude Code | 2026-07-15 | settings 增 expert_mode／last_defaults（驗證＋原子寫入、舊檔補預設值，新增 pytest）；候選數／take 數／情緒 chips 記憶上次值；新列自動帶入上一列角色與情緒；line_id 儲存與生成時自動補齊（前綴規則保留可手動）；引導層文案去 selection／profile／apply／manifest 與 CSV 檔名（殘留者皆為程式識別字）；64 passed |
| U1.4 | ✅ 完成 | Claude Code | 2026-07-16 | `/api/logs` 增 line_id／voice_id 篩選（voice_id 對 manifest 用原生欄、對 errors 用 line_id 欄承載）；plan 增 `lines[]` 逐列彙總；台詞表新增「狀態」欄（草稿→待生成→✓N takes→⚠，⚠ 點擊行內展開最近錯誤）；音色設計表「錯誤」欄同機制；「重試失敗」按鈕（部分成品存在且有洞時顯示，副文案說明 skip）；新增 3 項 pytest，全套 66 passed；實測 S01_001 命中 15 筆歷史錯誤 |
| U1.5 | ✅ 完成 | Claude Code | 2026-07-16 | 全站單一播放（DOM `<audio>` 與共用播放器互停）；候選聽過小圓點；刪列改復原 Toast（不彈確認框）；驗證改送出時阻擋＋定位（輸入只清除該格紅標）；主色按鈕每頁唯一（編輯器儲存鈕預設非主色、套用選音／套用篩選／冒煙改一般鈕）；保留確認框：取消任務、手動套用、重排警告（§2.7 保全）、未儲存離開防護；66 passed＋實機 API 驗證；§2.6 人工走查清單待使用者操作 |
| U2.1 | ✅ 完成 | Claude Code | 2026-07-16 | 頂部三分頁（總覽｜音色｜台詞）＋右上膠囊與齒輪；舊 8 頁合併：音色＝設計＋試聽定音＋角色檔案、台詞＝表格＋成品畫廊；紀錄／連線／檢查報告／維護／舊版／常數收進工具抽屜（六分區）；舊 hash 全部映射新家、無死路由；Alt+1~3／Alt+0、快捷總表與 Esc 鏈更新；CSV_EDITORS 改以表名為鍵支援一區多表；HTML 標籤平衡與 JS 語法檢查通過、66 passed、實機載入 200 |
| U2.2 | ✅ 完成 | Claude Code | 2026-07-16 | 角色卡片牆（階段徽章 未設計→已有候選→已定音→成品 N take＋音檔缺檔、每卡下一步按鈕、定音後 ref 快速播放、任務中就地進度環、需行動排前）；阻斷橫幅（fail＋ref 缺檔 warn，附修復與「查看完整檢查」開抽屜）；全空狀態大按鈕；check 卡片已於 U2.1 移入抽屜；以實際資料驗證：獅鷲獸＝成品 6 take、AKI/LUNA/BOSS＝音檔缺檔→重新選音 |
| U2.3 | ✅ 完成 | Claude Code | 2026-07-16 | 左欄角色清單（徽章：未設計／待選音／已定音 ✓＋候選數、＋新增角色）；設計區＝角色為單位的描述＋試音句清單（sample 編號、每句候選數記憶預設、增刪句含復原，落盤仍為留空沿用格式且刪首列會把顯式值下移防斷鏈）；候選區沿用全部鍵盤與一步定音；定音狀態列（正式音色播放＋重新選音確認）；專家模式開關（記憶於 webui_config.json）收 voice_design 全表＋voice_profiles＋selection 唯讀檢視＋手動套用；66 passed、HTML 平衡、JS 語法通過 |
| U2.4 | ✅ 完成 | Claude Code | 2026-07-16 | 引導層欄位收斂為 台詞｜角色｜情緒｜狀態（line_id／take 數／定音狀態收進專家層，CsvEditor 新增 visibleColumns 與 expertOnly 計算欄）；`✓N takes` 點擊行內展開試聽（波形＋播放＋中繼資料，接 scan 資料）；表格／畫廊檢視切換（畫廊沿用 v1.0 成品試聽全部功能與篩選、惰性載入）；主按鈕旁常駐預估（未定音角色可點直達選音）；表頭設定含全域 take 預設（記憶）；貼上以可見欄位對位、新列沿用上一列角色與情緒；66 passed |
| U2.5 | ✅ 完成 | Claude Code | 2026-07-16 | 四步 stepper（命名→描述＋試音句〔一鍵模板句、每句候選數〕→生成試聽〔內嵌候選區、行內進度、完成自動列出〕→定音完成 CTA 去寫台詞）；任一步可「切換到完整工作區」並帶入未儲存輸入；落盤全走既有路徑：voice_design 經同一編輯器 save（備份＋留空沿用格式）、定音經 ensure→PUT selection→單角色 apply，與工作區一步定音完全同 API；名稱重複阻擋；66 passed；「從零到定音」的實生成 diff 驗證列入 E2E 人工項 |
| U2.6 | 🔶 自動部分完成 | Claude Code | 2026-07-16 | 自動測試 66 項全過（62 項既有＋4 項 v1.1 新增；`test_run_webui_bat` 1 項失敗係使用者對 run_webui.bat 的未 commit 修改所致，與 U 任務無關）；CLI check exit 0；實機載入驗證 §2.7 對照表 18 個掛點全數存在；PROJECT_OVERVIEW §11 已更新為 v1.1；E2E v1.1 §5 涉及實際生成／瀏覽器操作之人工項待使用者執行回報 |

## v1.2 平台化任務（規格：PLATFORM_TASKS.md；分支 platform-v1.2）
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| C0 | ✅ 完成 | Claude Code | 2026-07-16 | 分支 platform-v1.2 建立；PLATFORM_TASKS.md 落盤；保護清單全程未動 |
| C1 | ✅ 完成 | Claude Code / 使用者 | 2026-07-16 | 裁決結果：**退役** v1、v2、五支單指令 bat、script_template.csv；**保留** review 靜態頁、omega-control-room/。註：`CODEX_HANDOFF.md` 全案不存在，乙類實際僅兩份任務書 |
| C2 | ✅ 完成 | Claude Code | 2026-07-16 | 甲類：刪 `__pycache__`×3、`logs/.hash_cache.json`（`webui_test.log` 本已不存在；.gitignore 均已涵蓋）；乙類：兩份任務書移入 `docs/archive/`，AGENTS 7/8 條改寫，四處文件引用同步改指 archive 路徑；66 項測試通過（`test_run_webui_bat` 1 失敗＝使用者未 commit 的 run_webui.bat 修改，U2.6 既知） |
| C3 | ✅ 完成 | Claude Code | 2026-07-16 | 三個 commit 逐項退役：①v1（batch_generate.py＋bat＋characters.csv×2＋jobs/schema/UI/測試連動＋AGENTS 前六條改寫）②v2（batch_generate_comfy.py＋single_line workflow＋舊版抽屜整區）③五支 bat＋script_template.csv＋PROJECT_OVERVIEW 全面同步（世代表、目錄樹、§3–§6、§11）。每項後 66 項測試全綠；review 與 omega-control-room 依裁決保留 |
| C4 | ✅ 完成 | Claude Code | 2026-07-16 | comfy_client：重複 `DEFAULT_SERVER` 移除、websocket 型別改 `TYPE_CHECKING`（執行期仍延遲匯入保留中文指引）、v2 專用 `extract_output_paths` 移除；run_pipeline 未使用 `defaultdict` 移除；前端死 CSS 兩處（`.page .sub`、`.audition-toolbar`）移除、`voice-group-*`／`.blocked` 確認為動態 class 保留、無孤兒 id 與舊殼層殘片；66 項測試全綠、CLI `check` exit 0 輸出回歸一致。[人工] workflows JSON 中文亂碼重匯出屬選配，待使用者操作 |
| P1 | ✅ 完成 | Claude Code | 2026-07-16 | `src/app_config.py`（CLI＞AVB_ env＞config/app_config.json＞內建預設，含來源層追蹤）＋`config/app_config.example.json`（中文註解、null=用預設可整份照抄）＋.gitignore；接線：run_pipeline 偵測與 check「設定」分區、comfy_client timeout、兩支 batch 的 tokens／時長／input_dir／--server 解析、webui 常數顯示改讀 config；新增 8 項 pytest（四層優先序、刪檔回歸、中文錯誤），全套 74 passed；CLI check exit 0、預設值與舊常數逐一相同（零行為變化）；PROJECT_OVERVIEW 新增 §12 |
| P2 | ✅ 完成 | Claude Code | 2026-07-16 | comfy_client 新增 `get_input_file_size`（/view?type=input，404→None）與 `upload_input_file`（multipart /upload/image＋回傳檔名驗證防重名改名）；batch 階段② 拆出 `build_ref_input_name`＋`prepare_ref_audio` 雙模式（**http 新預設**、copy 保留且 input_dir 走 config）；防呆語意兩模式一致（同名同大小沿用／不同大小報錯不覆蓋）；新增 5 項 pytest（假 ComfyUI 非預設埠 round-trip 位元比對、skip 不重傳、大小衝突、伺服器改名防護、copy 逐位元回歸），全套 79 passed；安全註記寫入 PROJECT_OVERVIEW §12 |
| P3 | ✅ 完成 | Claude Code | 2026-07-16 | 全案 grep（Documents／C:\／D:\／Path.home／USERPROFILE）「找到→處置」：①`app_config.py` 家目錄＝`comfy.input_dir` 內建預設定義處（可被三層覆寫）→保留；②`run_webui.bat` USERPROFILE/LOCALAPPDATA/ProgramData＝conda 跨機搜尋清單（本為可攜性設計）→保留；③其餘 Python 路徑全部 `Path(__file__)` 推導專案相對→無需修改；④文件中的 `D:\AI_Voice_Batch` 為描述性文字。驗收：整包複製到 `%TEMP%` 深層路徑後 check exit 0、79 項測試全過、webui `/`＋`/api/check` 200 且 project_root 正確反映新位置；小量生成屬 [人工] 項待使用者 |
| P4 | ✅ 自動部分完成 | Claude Code | 2026-07-16 | `SETUP.md`（7 步含逐步失敗排解）＋`environment.yml`（Python 3.12＋直接依賴鎖版，torch CUDA 例外說明）＋requirements.txt 移除 pandas（v1 專用已無引用）；doctor 擴充：「環境與依賴」分區（Python／conda／必要與選用依賴／config 檔）＋ComfyUI 分區內 ref 上傳 round-trip（http 探測檔上傳驗證、copy 目錄可寫檢查）；webui：抽屜「連線」→「連線與路徑」（機器設定表單直寫 config/app_config.json、測試連線與上傳按鈕）、`/api/app-config` GET/PUT/test 三端點、總覽 config 缺失引導橫幅（localStorage 記憶不再提醒）；新增 5 項 API pytest＋14 個靜態標記，全套 84 passed；http round-trip 對本機真實 ComfyUI（8000 埠）實測通過。[人工] 待辦：第二台電腦依 SETUP.md 從零走通 |
| E1 | ✅ 完成 | Claude Code | 2026-07-16 | `src/engines/base.py`：`EngineCapabilities`／`DesignVoiceRequest`／`SynthesizeRequest`／`AudioResult`／`CheckItem`／`TTSEngine`（全中文 docstring＋型別；未支援能力預設拋 `EngineCapabilityError`）；`pipeline_common.finalize_engine_wav`（時長檢查＋不覆蓋留在管線層，過長訊息與 v1.1 逐字相同）；mock 引擎 pytest 驗證職責切分（seed／檔名／skip-exists／manifest 在管線層、skip 時引擎零呼叫、時長超標清暫存寫 errors） |
| E2 | ✅ 完成 | Claude Code | 2026-07-16 | `src/engines/qwen3_comfy.py` 封裝 workflow 替換／LoadAudio 檔名／flac→wav／ref 上傳雙模式（P2 函式移入，簽名改 source_path＋profile_id）；`engines/registry.py`（缺 config 時預設 qwen3_comfy）；兩支 batch 改走 `get_active_engine`＋request 物件，workflow 缺檔訊息、欄位替換值、初始化失敗時序逐項比對 v1.1；硬關卡驗證：pipeline_common 檔名／seed 函式零改動＋既有 manifest 回歸測試（T2.1）續綠、`--progress-json` 協議測試綠、兩支 `--help`／check exit 0；全套 91 passed |
| E3 | ✅ 完成 | Claude Code | 2026-07-16 | `engines/comfy_workflow.py`：宣告式 mapping（`by_key` 遞迴替換＋`by_node` 節點精準指定＋`@保留字` 注入）、`load_audio_node`、能力宣告；`config/engines.json`（版控，含中文註解與 `_example_new_tts` 範例）；`docs/ADDING_ENGINES.md`（路徑 A 五步指南＋路徑 B API 型＋排錯表）；壞 mapping（節點／欄位不存在、未知保留字）在 doctor／ensure_ready 就報中文錯誤、未對映 text/seed 出 warn；6 項 pytest，全套 97 passed |
| E4 | ✅ 完成 | Claude Code | 2026-07-16 | engine 欄 additive 三處：voice_profiles（csv_store 新增 `optional_columns` 機制——修掉舊檔缺欄被 422 擋下的 bug、apply 定音戳記 active 引擎）、兩份 manifest（新檔含欄、舊檔沿用原表頭追加防錯位）；工具抽屜「引擎」區（清單＋能力 chips＋逐引擎 doctor＋active 切換寫回 engines.json 保留註解）；能力感知：無 voice_design 時設計區降級、「從既有音檔建立正式音色」（選檔限 out/data 白名單經 `/api/audio-files`、對所有引擎常駐）；plan 增 `active_engine`／`engine_mismatches`＋預估區 ⚠ 警告；新增 API `GET/POST /api/engines*`；6 項 pytest＋12 靜態標記，全套 102 passed、node --check OK、實機 `/api/engines` 與 plan 驗證通過 |
| E5 | ✅ 完成（選配） | Claude Code | 2026-07-16 | `engines/stub_api_engine.py` TODO 範本（錯誤處理／逾時／doctor 樣板、紅線提醒）；ADDING_ENGINES.md「路徑 B：API 型引擎」章節（E3 時一併交付） |

## v1.1.1 畫廊試聽 UX 統一（規格：AUDITION_UX_TASKS.md；分支 audition-ux，基底 platform-v1.2）
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| G1 | ✅ 自動部分完成 | Claude Code | 2026-07-16 | 共用試聽元件三層落地：播放核心（全站唯一 Audio＝原 auditionPlayer 泛化為 `playSharedPath`、`audioCatalog` 場景登錄、波形 peaks 以路徑為 key 終身快取〔wav 不覆蓋紅線 ⇒ 內容恆定〕、`paintWaveform` 共用繪製）；候選卡改緊湊規格（72px 固定高一行排開、中繼資料收進 `card-meta-pop` 浮層 `i` 開合、原資訊一項不少含新增路徑）；候選區鍵盤與定音行為不變（Enter 仍定音、Space/方向鍵/A-B 原樣）；波形 pointer seek 改綁 document 供四場景共用；102 項測試全綠。[人工] 候選區全鍵盤走查比對 v1.1 |
| G2 | ✅ 自動部分完成 | Claude Code | 2026-07-16 | 畫廊重寫：列首兩層（line_id＋台詞單行截斷 hover 全文＋情緒＋角色）＋橫排共用緊湊卡（`buildTakeCardHtml`）；DOM `<audio>` 全數移除改共用播放核心；列視窗分頁（門檻 60 列、焦點自動落窗）；篩選新增「只看未聽過」（聽過的 take 隱藏、整列聽完消失）。[人工] 同螢幕可見 take ≥3 倍與捲動不跳動走查 |
| G3 | ✅ 自動部分完成 | Claude Code | 2026-07-16 | §1.3 鍵位表全接（畫廊 roving focus＋tabindex、←→ 跨列接續、↑↓ 換列、Enter＝中繼資料、A/B 畫廊釘選、輸入框不攔截）；連續播放（`C`／工具列開關、播畢自動接下一個、預載下一個音檔、「第 n／N 個 take」進度、篩選變更後接續順序跟新清單）；`?` 總表更新為統一鍵位（標注兩檢視的 Enter 語意差異）。[人工] 不碰滑鼠聽完一角色與間隙感走查 |
| G4 | ✅ 自動部分完成 | Claude Code | 2026-07-16 | 波形拖曳中播放頭與時間同步跟指標（放開即從該處續播，Range 由 /api/audio 既有支援）；`Shift+←/→` 快退快進 3 秒、`0–9` 跳點（未載入時走 pendingSeek）；聽過標記改「累計播放逾 2 秒或播畢」（seek 大跳不累計，防誤標）。[人工] 三項流暢度標準走查 |
| G5 | ✅ 自動部分完成 | Claude Code | 2026-07-16 | 台詞行內展開與精靈第三步改接共用卡（行內＝窄版無列首；精靈多「選這個」按鈕、`selected` 沿用綠框）；全站單一播放跨場景成立（共用核心播放時停掉所有 DOM audio）；PROJECT_OVERVIEW §11.2 畫廊描述與鍵位表已改為 v1.1.1 規格；14 個新 static 標記，102 項測試全綠、node --check OK。[人工] §3 E2E 八項走查 |

## v1.3 角色生命週期・參考音檔克隆・UX 精煉（規格：CHARACTER_LIFECYCLE_TASKS.md；分支 lifecycle-v1.3）
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| v1.3 基線 | ✅ 完成 | Codex | 2026-07-17 | §1 現況適配完成；確認以 `audition-ux@117472c`（已含 platform-v1.2）為基底建立分支；任務書落盤，AGENTS 音訊回收站紅線與第 11 條生效；既有 dirty worktree 原樣保留且不納入提交 |
| D0 | ✅ 完成 | Codex | 2026-07-17 | `trash.py` batch 基礎（UTC＋safe name、原路徑結構、SHA-256、CSV 快照、app version、同名序號、失敗搬回）、security 移入／還原路徑對與 trash 禁播、csv_store 依鍵刪列／原序回插（重複鍵略過）；D0 6 passed；完整回歸 108 passed＋1 既有 dirty `run_webui.bat` 契約失敗（未動該檔） |
| D1 | ✅ 完成 | Codex | 2026-07-17 | `GET /api/character/{name}/impact`：候選／成品與 take_selection／final 保護標記、active ref 來源、四 CSV 列數、append-only 歷史列數、Comfy input 疑似副本唯讀清單；jobs 依 active／queued 任務與角色 CSV 守門 409。D1＋scan/jobs/audio 19 passed；實料 AKI/LUNA/BOSS 皆與直接計數一致（0/3、0/3、0/3）；完整回歸 110 passed＋同一既有 dirty bat 失敗 |
| D2 | ✅ 自動部分完成 | Codex | 2026-07-17 | `POST /api/character/{name}/delete` 五範圍預設全選；候選／成品／final／upload ref 入 trash，四核心 CSV 刪列快照，失敗自動回插，manifest/errors 歷史 sha 不動；`POST /api/trash/{batch}/restore` 不覆寫還原與逐項檔案／CSV 衝突。角色卡 ⋯→影響預覽→確認→undo 已接，dirty 表格先阻擋。使用者走查發現不同角色共用上一列 `voice_id` 時，刪前一角色會讓下一角色失去繼承錨點；已改為只在必要邊界補入原有效值，並把補值納入快照，undo 後精確恢復原本空白格式。修正後相關 22 passed；完整回歸 127 passed＋同一既有 dirty bat 失敗。[人工] 卡片／各工作區即時消失與復原續走查 |
| D3 | ✅ 自動部分完成 | Codex | 2026-07-17 | `POST /api/audio/trash`：profile ref 一律 409 阻擋、take_selection 先回警告再由 toast 明確續行；同日單檔彙整同一 files batch，指定路徑 undo 不會連帶還原同 batch 其他檔。候選／畫廊／行內／精靈共用 ⋯ 選單與 Del（輸入欄位不攔截），刪除與復原後重掃並保留聽過標記。針對測試 24 passed、node check OK；完整回歸 118 passed＋同一既有 dirty bat 失敗。[人工] 全鍵盤與波形即時回復留待 Phase D 驗收 |
| D4 | ✅ 自動部分完成 | Codex | 2026-07-17 | 工具抽屜「回收站」顯示總容量、batch 時間／動作／角色／筆數／大小與檔案明細；整批還原沿用逐項衝突報告，單 batch 永久刪除採 0.7 秒防連點後再按一次並由 API 驗證「永久刪除」，清空需輸入「清空」。`webui_config.json` 新增預設關閉的 `trash_auto_cleanup`（1～3650 天），FastAPI lifespan 啟動時尊重設定。D4 針對測試 27 passed、node check OK；完整回歸 122 passed＋同一既有 dirty bat 失敗。[人工] 實際磁碟空間與面板操作留待 Phase D 驗收 |
| D5 | ✅ 自動部分完成 | Codex | 2026-07-17 | 四類紀錄的音檔欄由後端比對原位與 trash manifest，標示「已移除（回收站）」／「已移除（已清空）」且不回傳 trash 播放路徑；production 畫廊從 append-only manifest 補不可播放的歷史 placeholder，實體 count／統計不納入 placeholder，刪角色後仍可檢視生成史。D5 針對測試 27 passed、node check OK；完整回歸 125 passed＋同一既有 dirty bat 失敗。[人工] 紀錄四頁籤／畫廊 console 零錯誤留待 Phase D 驗收 |
| D Gate | ✅ 完成 | Codex＋使用者 | 2026-07-17 | 使用者選擇 D-A01 方案 A 並確認 D 功能正常。所有 `__comfy_tmp`／引擎暫存音訊在超長、轉檔、失敗與取消時皆移入獨立 `temporary_audio_<date>` 回收站 batch；Comfy 下載與轉檔、`test_one_line.py` 改用排他建立，最終 wav 使用不覆寫搬移。新增靜態紅線稽核；針對測試 27 passed，完整回歸 132 passed，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約差異。 |
| R1 | ✅ 完成 | Codex | 2026-07-17 | 新增 `POST /api/ref_audio/upload` 與獨立 `ref_audio.py`：標準 multipart 解析；wav/flac/ogg 由 soundfile 解碼，mp3/m4a 僅在 ffmpeg 可用時以 stdin/stdout 轉檔；PCM16、保留取樣率、多聲道混單聲道、預設 -40 dBFS 頭尾靜音裁切（設定可關）；嚴守 2～60 秒並提示 5～15 秒建議。原始內容 sha256 命名、同內容去重、不覆寫排他落地、失敗不留半成品；`data/ref_audio` 白名單 Range 播放。R1／相容針對測試 34 passed；完整回歸 148 passed，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約差異。 |
| R2 | ✅ 完成 | Codex | 2026-07-17 | 新增 `POST /api/profile/from_ref`：character／白名單 ref_path／必填 ref_text，建立或更新 profile 並保留舊 ref；寫入 active `engine` 與 additive `ref_source`（candidate／upload），舊 CSV 缺欄預設 candidate。`CsvStore.upsert_by_key` 沿用備份＋原子寫入，impact 列出同角色新舊 upload refs。使用者授權 `run_pipeline.py` 最小 fieldnames 例外，修正 apply-selection 保留既有 upload 並為新候選寫 candidate；loader/check 不把 additive 欄列為必填。R2／相容針對測試 58 passed；完整回歸 160 passed，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約差異。 |
| R3 | ✅ 完成 | Codex | 2026-07-17 | 新增 `clone_preview.py`：正式 profile／未落檔 ref 兩路、active 引擎、穩定 seed、UTC 檔名、不覆寫、30 秒上限、`preview_log.csv` 隔離、失敗寫 errors；jobs 增 `clone_preview` 單一併發／串流／取消與欄位驗證。音色工作區改為「上傳或選檔→填逐字稿→克隆試聽→完成建立」，完成前不寫 profile，播放卡沿用共用波形／seek。mock、Range、production 隔離、六指令 `--help` 與紅線測試通過；完整回歸 176 passed，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約差異。經使用者同意，以「美人魚夏日賽蓮」實機生成 5.04 秒／24 kHz／mono 試聽；Range 206、preview_log 1 列、production manifest 零命中、無活動 tmp、ComfyUI 佇列歸零。 |
| R4 | ✅ 自動完成 | Codex | 2026-07-17 | 新增角色精靈第 2 步分 A「文字描述設計」／B「上傳音檔克隆」；A 預設且原生成→候選→定音路徑不變，B 共用 upload／clone_preview／profile-from-ref API，只有試聽滿意按「完成建立」才落 profile，完成 CTA 直達台詞。音色工作區保留第二入口；總覽卡、左欄與定音列顯示 `設計／克隆` 來源徽章，flow 與 `ref_source` 一致；角色 ⋯ 補「更換參考音檔／克隆試聽」。R4 針對測試 20 passed、Node 語法通過；完整回歸 177 passed，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約差異。[人工] B 路到第一個 production take 納入 S5 E2E。 |
| R5 | ✅ 完成 | Codex | 2026-07-17 | 經使用者授權 `run_pipeline.py` 最小例外：原六大健康面向順序不減，環境區新增 `data/ref_audio/` 存在／可寫 probe 與 ffmpeg pass／warn（缺少只影響 mp3/m4a）；profile 缺 ref 訊息區分 candidate／upload 並給對應下一步；Outputs 新增 clone preview wav／preview_log 筆數。追蹤 `data/ref_audio/.gitkeep` 確保新 clone 目錄存在。R5 針對測試 30 passed；實際 CLI 與 Web 同步顯示目錄可寫、ffmpeg 可用、preview 1 wav／1 log；完整回歸 182 passed，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約差異。 |
| S0 | ✅ 完成 | Codex＋使用者 | 2026-07-17 | 使用者裁決「照建議」：執行紀錄 chips 單頁、預估摘要收合、移除音色左欄重複新增角色、抽屜六組整併四組、冒煙／克隆副標；Phase C 舊網址相容映射與歷史 manifest 不動。完整勾選表已寫入 `CHARACTER_LIFECYCLE_TASKS.md` §10。 |
| S1 | ✅ 完成 | Codex | 2026-07-17 | 角色卡正面僅保留階段／來源徽章、⋯ 與唯一下一步 CTA；原本卡面音訊播放器收進「播放正式音色」，更換參考音檔、克隆試聽、開啟角色相關資料夾與刪除角色全部集中於 ⋯。選單具 `menu` 語意，支援 Enter／上下方向鍵／Home／End／Esc，開啟資料夾沿用後端白名單；Web 靜態與角色刪除回歸 13 passed。 |
| S2 | ✅ 完成 | Codex | 2026-07-17 | 應用內破壞性確認框只保留「刪除角色影響預覽」與「清空回收站」；移除 6 處 `confirm()`。CSV 重新載入、試音句重排、手動套用選音新增 toast 復原，切頁保留 dirty 狀態，重新選音在真正定音前不改資料；取消任務改為即時狀態控制。單 batch 永久刪除維持限時雙按，瀏覽器 `beforeunload` 與定音／精靈表單不列為破壞性確認框。完整盤點見 PROJECT_OVERVIEW §14.1；前端語法、CSV 與選音回歸 36 passed。 |
| S3 | ✅ 完成 | Codex | 2026-07-17 | 落實 S0 裁決：紀錄改單頁類型 chips；生成預估預設收為「共 N take・略過 M・缺音色 K」；移除音色左欄重複新增入口；工具六組併為「連線與檢查／引擎／紀錄／維護」，完整 check 併入連線、常數併入維護。冒煙／克隆補「系統診斷／角色驗貨」副標；紀錄、畫廊、成品、音色空狀態補下一步。術語表與 20 處文案抽查見 PROJECT_OVERVIEW §14.2；前端語法、設定與紀錄回歸 19 passed。 |
| S4 | ✅ 完成 | Codex | 2026-07-17 | `?` 總表補 Del 的角色／音檔雙語意、⋯ 的 Enter／Space／Shift+F10 與精靈 B 路入口。總覽角色卡牆新增 roving focus：一次只有目前卡及其主操作進入 Tab 順序，方向鍵依實際網格欄數移動，Enter 執行唯一下一步，Del 開刪除角色影響預覽，輸入控制不攔截；⋯ 選單維持方向鍵／Home／End／Esc。前端語法、角色刪除與單檔回收站回歸 21 passed。人工走查先後回報 `The element has no supported sources` 與中文輸出路徑變成 `���F`：實料確認 upload／preview 均為 PCM16 WAV，且正確中文 URL 回 206 `audio/wav`；共用播放器換來源時強制 `load()` 並以同源 Blob 備援，Web 任務子程序另強制 UTF-8，避免 Windows CP950 progress JSON 破壞中文檔名；相關回歸 51 passed，使用者重啟 WebUI 後確認中文克隆試聽播放正常。[人工] 全鍵盤 B 路→1 take→試聽→刪除→undo 納入 S5。 |
| S5 | ✅ 完成 | Codex | 2026-07-17 | PROJECT_OVERVIEW §14.3 已完成 v1.2→v1.3 逐項功能保全對照，§11.2 同步現行四工作區／工具資訊架構，§14.4 記錄走查。收尾完整回歸 185 passed；唯一失敗仍為使用者既有 dirty `run_webui.bat` 字串契約差異，未納入本任務修改。實際 CLI check exit 0（Comfy 8000／queue 0／ref upload／ffmpeg／clone preview 統計正常；AKI、LUNA 另有 candidate ref 缺檔警告）；實料 impact 與直接計數一致：AKI 0/3、LUNA 0/3、BOSS 0/0。還原衝突、ref 阻擋、manifest 不動、Range、六指令 help、progress 協議與音訊刪除稽核均通過。人工已驗：上傳 ref → 克隆試聽 → 完成建立 → 台詞工作區生成 3 takes，播放正常且音色與參考一致；畫廊以鍵盤完成單 take `Del → 復原 → 再 Del`，回收站正確顯示該檔；角色預設全選刪除後卡片／統計即時更新、紀錄顯示「已移除」且無 404，還原後角色卡、CSV 與音檔完整回復；回收站輸入「清空」後列表與占用空間歸零。斷外網重整因遠端操作未執行，由使用者接受此限制並同意結案；S0 新位置沿用自動回歸與功能保全對照驗收。 |
| UX/Lifecycle 整合修正 | ✅ 自動完成／⏳ 人工待驗 | Codex | 2026-07-21 | 音色左欄 sticky＋獨立 overflow 與 responsive 單欄；一般／專家共用 `voiceDesignEditor.rows`、dirty、2,000-code-point 描述規則與 API／階段①驗證，expert selection/profile 變更同步一般層；刪角依 scope 保留其他 dirty 草稿並清播放、pins、heard、catalog、filter、gallery queue、候選／production／plan 與 hash 快取，還原強制重掃。scanner 只接受有效角色與 resolve 後仍在白名單根內的實體檔，character batch 不補歷史畫廊卡；manifest/errors 不動。目標 45 passed＋1 symlink 權限 skip，前端契約 19 passed，完整 `tests/` 221 passed＋1 進場前 dirty `run_webui.bat` 失敗＋2 skips；Node／py_compile／diff check 通過。完整功能對照與 6 項真人 E2E 待驗清單見 `docs/VOICE_WORKSPACE_INTEGRATION_QA.md`。 |

## v1.4 儲存空間縮減・盤點與安全回收（規格：STORAGE_TASKS.md；分支 storage-v1.4）
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| v1.4 基線 | ✅ 完成 | Claude Code | 2026-07-18 | §1 現況適配完成；確認以 `lifecycle-v1.3`（61 ahead／0 behind master，已含 Phase D 回收站＋Phase R 克隆/參考音）為基底建立 `storage-v1.4`。依賴全備：`trash.py`／`security.py` 回收站白名單、`ref_audio.py`／`clone_preview.py`／`data/ref_audio`／`out/clone_preview` 均在，A + B0–B4 皆不需待接，僅 B5 選配須另行同意。任務書落盤 `STORAGE_TASKS.md`，AGENTS.md 增補第 12 條。既有 dirty worktree（data/logs CSV、run_webui.bat、未追蹤 scripts/）原樣保留不納入提交。 |
| A0 | ✅ 完成 | Claude Code | 2026-07-18 | `src/webui/storage.py` 全程唯讀（只 stat／os.walk），紅線稽核：新增碼零 unlink／remove／rmtree／move／rename／寫檔（唯一匹配為描述「不做什麼」的 docstring）。保護清單同 §2，保護類只計大小不列入可回收。 |
| A1 | ✅ 完成 | Claude Code | 2026-07-18 | `GET /api/storage/report`（StorageReporter，重用 AudioScanner 的 CSV 讀取與路徑正規化）＋維護分組「儲存空間」面板：兩個醒目數字（可立即釋放／掃描後可回收）、9 類分類表（大小・可回收・回收方式 chip）、前端快取只由「重新掃描」刷新。實料驗證與 du 一致：trash 6.16MB/36、candidates 16.92MB/104、clone_preview 2.08MB、production 22.55MB。使用中 vs 未選用交叉比對正確：使用中 1（受保護）、已定音角色未選用 40（可回收）、未定音角色 63（pending 不列入）。即時釋放 7.71MB／移入回收站可回收 6.28MB。node --check OK、實伺服器端到端 200＋UTF-8 正確。[人工] 面板視覺與 du 目測納入 E2E。 |
| A2 | ✅ 完成 | Claude Code | 2026-07-18 | 外部模型快取偵測（HF_HOME/HF_HUB_CACHE→~/.cache/huggingface/hub、MODELSCOPE_CACHE→~/.cache/modelscope、comfy.input_dir 父層/models 及常見位置）唯讀報告，面板底部「外部資產（不由本工具管理）」區塊，全程無刪除入口。註記：家用機可攜版 ComfyUI 在 D:，因 app_config.json 未設定 comfy.input_dir 故未自動偵測到 models 目錄；使用者可設定該路徑或於 ComfyUI 端自行管理。 |
| B0 | ✅ 完成 | Claude Code | 2026-07-18 | `POST /api/storage/reclaim/caches`＋面板「清理快取」按鈕（一次確認）：刪 __pycache__／*.pyc／.hash_cache.json／webui_test.log，副檔名防呆絕不碰音訊、rmtree 前再 walk 確認無音訊。實測釋放 1.56MB／85 檔、零錯誤，下次掃描自動重建。node_modules 目前不存在故不出現。 |
| B1 | ✅ 完成（整合） | Claude Code | 2026-07-18 | 儲存面板↔回收站互通：trash 列以 empty_trash 呈現「清空即釋放」＋「前往回收站」按鈕捲動至回收站面板；單 batch 選擇性永久刪與每 batch 大小顯示 D4 已具備，清空沿用「輸入清空」守門（唯一不可逆點、使用者親自觸發）。 |
| B2 | ✅ 完成 | Claude Code | 2026-07-18 | `POST /api/storage/reclaim/candidates`（storage.py 計算、呼叫 trash.py 移動）＋面板「回收未選用」逐角色預覽對話框＋undo toast。守門：使用中候選＋profile ref 保護、未定音角色略過（not_finalized）、忙碌角色 involves_character 跳過（busy）。實料 E2E：美人魚夏日賽蓮 40 未選用移入 trash、選用 1 保留（41→1）、回收站可見、整批復原 conflicts 0／missing 0、候選回復 41、trash 淨零。 |
| B3 | ✅ 完成（自動清理設定待接） | Claude Code | 2026-07-18 | `POST /api/storage/reclaim/clone-previews`＋面板「回收」按鈕＋undo toast：out/clone_preview 的 9 個 wav 移入 trash、preview_log.csv 保留、復原後回復 10。實料 E2E round-trip conflicts 0／missing 0。[待接] 「超過 N 天自動移入回收站」設定：暫緩，避免在無 pytest 的家用機動 settings.py 驗證；手動「回收」按鈕已達成回收目的，自動排程可日後補。 |
| B4 | ⏳ 未選（目前無孤兒） | — | 2026-07-18 | 使用者本輪未選 B4；且 data/ref_audio 目前無任何孤兒上傳（報告不出現此列）。日後有「更換參考音檔」殘留時再實作 `POST /api/storage/reclaim/orphan-refs`。 |
| B5 | ⏸ 選配 | — | — | 紀錄歷史歸檔輪替；預設不啟用，須使用者明確同意，且以 D5 走查為硬關卡 |

## 台詞畫廊單檔下載增補
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| DL1 | ✅ 自動完成 | Codex | 2026-07-21 | 畫廊正式 take 卡新增「下載」；Chrome／Edge 優先 `showSaveFilePicker`，取消不請求且不報錯，其他瀏覽器走 Blob URL＋`a[download]` fallback。`GET /api/audio/download` 只允許 `out/production` 受控相對路徑，防完整路徑／穿越／symlink 逸出／非音訊，區分 400／403／404／409／500，Unicode attachment 檔名與 Content-Length 正確且原檔 bytes／mtime 不變；失敗寫 errors.csv。新增 API＋Node 行為測試：22 passed、1 symlink 權限 skip；播放／Range／回收站針對回歸 13 passed；完整回歸 205 passed、1 skip，另有 2 個任務前既存失敗（dirty `run_webui.bat` 契約、HEAD 內 D4 靜態 marker 已過期）。[人工] Chrome／Edge 儲存對話框、Firefox fallback 與大型實檔 UI 流暢度待實機走查。 |
| DL2 | ✅ 自動完成／⏳ 人工待驗 | Codex | 2026-07-21 | 台詞狀態欄 `✓ N takes` 的行內展開改以 `buildTakeCardHtml(take, {download: true})` 啟用 DL1 同一下載按鈕、事件委派、production path、picker／fallback、loading 與錯誤訊息；未新增 API。下載 click 與鍵盤守門排除播放／中繼資料，已移除 take 不 render 下載。1／3 takes、穩定 path、重繪、audio item 不變、回收狀態與後端／Range／回收站針對回歸 48 passed、1 symlink 權限 skip；完整 `tests/` 223 passed、2 skips，唯一失敗是任務前既有 dirty `run_webui.bat` 契約。[人工] 7 項真實瀏覽器情境待驗。 |

## UX 全流程走查與優化（規格：UX_AUDIT_TASKS.md）
| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| Phase 0 閘門 | ✅ 通過 | Claude Code | 2026-07-21 | 基線 commit `d41d756`（master）。全套 `pytest tests`＝223 passed／1 failed／2 skipped；唯一失敗為進場前既有的 dirty `run_webui.bat` 依賴探測字串契約（`test_run_webui_bat.py`），不在本輪範圍、未修改該檔。註：`pytest` 不加路徑會在 `src/test_one_line.py`（v1 遺留腳本、import `qwen_tts`）收集失敗，本輪一律以 `pytest tests` 為準。既有 dirty worktree（data／logs CSV、`run_webui.bat`、未追蹤 `scripts/`）原樣保留不納入提交。修改檔僅 `webui/index.html`（前端樣式），在 `PLATFORM_TASKS.md` §4 允許清單內，未涉任何共用模組。 |
| UX1.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | 「設為正式音色」溢框：**根因為 CSS 層疊洩漏**——`.finalize-button { width:100%; margin-top:8px }` 是 v1.1.1 前直式候選卡的遺留規則，改為 72px 橫排卡後，作用域規則 `.candidate-card .finalize-button`（0,2,0）只覆寫 padding／font-size／white-space，**未覆寫 width／margin-top**，故該鈕仍以 100% 卡寬渲染（`flex:none` 又不可收縮）並下移 8px，把同列控制整個擠出卡外。修正：①刪除遺留的 `width:100%; margin-top:8px`（`.finalize-button.current` 顏色規則保留）；②作用域規則明寫 `width:auto; max-width:100%; margin-top:0`，尺寸一律由文字＋padding 決定，不截字不縮字；③`.candidate-card` 改 `min-height:72px` ＋ `flex-wrap:wrap` ＋ `padding:8px 10px`（單列時仍為 72px；極窄時整列優雅換行而非溢出，即任務書指定的退路）；④`.candidate-card .name` 改可收縮（`flex:0 1 auto; min-width:64px`）讓次要檔名先截斷、優先保住主 CTA，下限避免「聽過」圓點被截掉；⑤`.candidate-grid` 軌道下限改 `minmax(min(470px,100%),1fr)`，兼修「容器窄於 430px 時軌道反而撐得比容器寬」。連帶走查：`.page-action-bar` 補 `flex-wrap:wrap` 且 `> button { flex:none }`（常駐預估文字變長時「重試失敗／生成」不被壓縮截字）；③定音狀態列 `.finalized-line` 原已 `flex-wrap:wrap`＋path 可收縮、卡片 ⋯ 選單與精靈 `.wizard-candidate button.pick` 的 `width:100%` 屬直式容器內的正確用法，均不需改；畫廊 take 卡（`.candidate-card.take-card`，`min-width:320px`）因共用同一基底，一併由本次收縮／換行修正涵蓋。回歸與基線一致：223 passed／1 pre-existing failed／2 skipped。無後端、生成、CSV、音訊或路徑邏輯變更。[待人工] 桌面預設寬度與最窄支援寬度各截圖一張確認文字完整不溢框、相鄰控制不被遮擋、鍵盤焦點框完整、深炭藍＋琥珀視覺不變；並確認一步定音仍能正確寫入正式音色。 |
| UX2.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | 現況先驗：`#plan-inline` 常駐摘要**原本就會**顯示「N 角色未定音」直達鈕（非只藏在收合的預估卡裡），但用與生成失敗相同的紅色、未寫出代價，且 `#btn-production-generate` 送出前**完全沒有檢查** `missing_profile_count`（`webui/index.html` 舊 4787 行），K>0 一按就整批送出逐句失敗——F3 成立。修正（純前端，沿用既有 plan 欄位、不改 schema／CLI）：①常駐摘要改琥珀警示色 `.line-error-button.warn` 與紅色錯誤區隔，文案加上代價「⚠ N 角色未定音（M 個 take 生不出來）」，M 取既有 `missing_profile_takes`，title 列出所有缺音色角色；②K>0 時預估卡 `<details>` 自動展開並加 `.has-missing` 讓 summary 轉琥珀；③新增 `blockOnMissingProfiles(plan)`：送出時擋下、必要時切回表格檢視、`focusIssue` 定位到第一列缺音色台詞的 `character_id`（引導層／專家層皆可見此欄）、9 秒警示 toast 指名角色；④新增非主色讓步鈕「仍要生成其餘台詞」（預設隱藏，僅在被擋下後出現，缺音色歸零或任務啟動即收回），**不新增任何確認對話框**（守 §14.1 P1）；⑤抽出 `prepareProductionRun()`／`runProductionJob()`，「生成」與「重試失敗」共用同一前置檢查，避免補洞時每次重試又失敗一輪。回歸與基線一致：223 passed／1 pre-existing failed／2 skipped；node --check 前端 JS 語法通過。[待人工] 讓某角色未定音並於台詞引用：確認未展開即見琥珀警示與 take 代價、按「生成」被擋下且游標落在該列角色欄、按讓步鈕其餘台詞正常生成、補完定音後警示與讓步鈕自動消失。 |
| UX3.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | 現況先驗：`renderJobPanel()` 只有 index/total、百分比、LED 與 generated／skipped／failed，**全無經過時間**；第一筆 `run_start` 到達前 total＝0，抽屜顯示「0 / 0・執行中」、膠囊顯示「執行中」、精靈顯示「生成中…」，模型首載那幾分鐘沒有任何「還活著」的訊號——F2 成立。修正（純前端 additive，未新增任何 API 欄位）：經過時間直接用後端**既有的** `job.started_at`（`jobs.py` 已回傳，ISO 無時區＝本機時間，`Date.parse` 依 ES 規範以 local time 解讀）換算，因此重整頁面後計時仍正確；新增 `jobElapsedSeconds()`／`formatElapsed()`／`updateJobElapsed()`／`syncJobElapsedTimer()`，以 1 秒 interval **只更新會變動的節點**（不整面板重繪），任務結束即清除 interval。首載提示條 `#job-warmup`：僅在「任務進行中＋屬 `MODEL_WARMUP_JOBS`（voice_design／production／clone_preview／test_one_line，review 不列入）＋尚未收到任何進度事件」時顯示「首次載入模型較久，請稍候」，收到第一筆進度即自動收起；精靈 A 路同步顯示該提示與計時；膠囊在這段沉默期改秀經過時間。文案只設定預期、**不承諾 ETA**（模型載入時間不可預估）——真正的相位判別屬 UX3.2（涉共用模組，待點頭）。`syncJobElapsedTimer()` 置於 `renderJobPanel()` 末尾，確保覆蓋預設文案。回歸與基線一致：223 passed／1 pre-existing failed／2 skipped；node --check 通過。[待人工] 冷啟後第一次生成：第一筆進度前可見首載提示與逐秒累加的經過時間、膠囊同步，收到第一筆後提示消失轉逐項進度；生成中重整頁面計時延續不歸零；任務結束計時停止。 |
| UX4.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | **現況先驗推翻了 F4 的兩項前提，據實調整範圍**：①後端 `ref_audio.py` 每個拒絕理由**本來就是**單一訊息且各自明確（「不支援此格式；可用格式：…」「系統未找到 ffmpeg，現在可上傳的格式為 wav、flac、ogg…」「參考音檔不可超過 60 秒；目前為 X 秒」等），並未混在同一則；②**立體聲與非 PCM16 根本不是拒絕理由**——`_normalize` 以 `np.mean` 自動混單聲道、`_encode_pcm16` 自動重編碼，只回 warnings。因此任務書原訂的「非單聲道／非 PCM16 →『轉單聲道／PCM16』」指引**刻意不實作**，那會叫使用者做系統已代勞的事（已在程式註解寫明理由）。真正的落差有三項，均已修正（純前端，未改任何後端驗證規則與訊息）：①上傳前格式提示原為**寫死**的「wav／flac／ogg；mp3／m4a 需 ffmpeg」，改為依既有 `/api/check` 報告中的 ffmpeg 項動態產生——有 ffmpeg 顯示「可用格式：wav／flac／ogg／mp3／m4a」，無則以琥珀色顯示「目前可用：wav／flac／ogg（未偵測到 ffmpeg，mp3／m4a 暫時不能上傳）」，工作區與精靈 B 路共用 `[data-upload-formats]` 與 `renderUploadFormatHints()`，精靈每次重繪都重新填入；②新增 `refAudioNextStep()` 依後端訊息對應單一下一步（ffmpeg→安裝或改格式／>60 秒→裁切至 2–60 秒／<2 秒→換長一點的錄音／格式不支援→改用 wav 系／過大→裁切壓縮／損毀→換檔）；③`refAudioUploadError()` 讓訊息自陳「上傳參考音檔失敗：…」並標記 `uploadRejected`，工作區與精靈的 catch 不再套「無法試聽／無法克隆試聽」前綴，使用者一眼看出是**上傳這一步**被擋下而非後面的克隆失敗；精靈另把訊息寫進 `cloneError` 常駐顯示，不只一閃即逝的 toast。回歸與基線一致：223 passed／1 pre-existing failed／2 skipped（既有上傳格式／長度／hash 去重／Range 測試全綠）；node --check 通過。[待人工] 分別上傳 90 秒、立體聲、無 ffmpeg 的 mp3：確認 90 秒得「裁切至 2–60 秒」、立體聲**成功並提示已自動混為單聲道**（非拒絕）、mp3 在無 ffmpeg 時得「安裝 ffmpeg 或改用 wav／flac／ogg」；上傳前即見依實機 ffmpeg 狀態而定的格式清單。 |
| UX5.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | **現況先驗修正了 F5 的描述**：任務書寫「候選區 ←→ 於列尾接下一列」，實際上 `moveAuditionCandidate()` 是 `(index+delta+len) % len`——**只在目前 sample 內迴繞，根本不跨列**；畫廊 `moveGalleryFocus()` 則用扁平 `galleryState.order` 跨列且到頭尾夾住不回捲。兩者同時在「跨不跨列」與「迴繞 vs 停住」兩個維度不一致。連續播放（`C`）本身**原本就已統一**（`scenePathOrder()` 兩場景都跨列、末尾停止並提示「已聽完目前清單」），真正的破口在周邊指示。修正（純前端共用核心）：①`moveAuditionCandidate()` 改用 `scenePathOrder("candidates")` 扁平順序＋`focusAuditionPath()`，與畫廊同語意：列尾接下一列、到清單頭尾停住不回捲；②`moveAuditionSample()`（↑↓）由迴繞改為夾住，與 `moveGalleryRow()` 對齊；③`updateContinuousStatus()` 原本 `!== "gallery"` 就清空，害候選區沒有「第 n／N」，改為依目前場景的清單範圍計算並同時餵兩個場景；④候選區原本只有 `C` 鍵可切連續播放、**畫面上沒有任何開關或狀態**，補上與畫廊同一組「連續播放：開／關」按鈕與位置指示，兩顆按鈕共用同一 `continuousState` 並同步外觀；⑤`?` 總表與兩顆按鈕 title 同步寫明統一規則。**另記一項本任務未處理的落差**：鍵盤導航其實只存在於候選區（`currentTab==="voices"`）與畫廊兩個 keydown 監聽，精靈與行內展開**從來沒有鍵盤導航層**，只共用播放核心／波形 seek／單一播放；「四場景鍵位一致」在鍵盤層面本就不成立，補齊屬獨立的鍵盤任務，不併入本次跨列語意統一（避免為兩個暫態情境新增焦點模型）。回歸與基線一致：223 passed／1 pre-existing failed／2 skipped；node --check 通過。[待人工] 候選區與畫廊各按 `C` 走到列尾，確認跨列行為與「第 n／N」一致、末尾停止；候選區 ←→ 由某 sample 末尾按右鍵應進入下一 sample 第一個候選（不再跳回本 sample 開頭）、在整份清單頭尾按方向鍵應停住；`?` 總表描述與實際相符。 |
| UX8.x 打磨包 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | **UX8.1**：切 active 引擎後除既有成功 toast 外，另以非阻斷警示 toast 列出「N 個角色的正式音色是用 Y 引擎定音（角色名…）；台詞工作區會以 ⚠ 標示，仍可照常生成」。資料取自既有 `profileDetails` 快取（切換後先 `loadProfileCharacters()` 再算），**不改 schema、不新增 API**；涵蓋範圍比 plan 的 `engine_mismatches` 更廣——後者只算 script.csv 用到的角色，這裡列出所有已定音角色。**UX8.2**：現況先驗發現**已經實作**——頁首常駐 `?` 膠囊（`index.html:894` `#btn-global-shortcuts` → `openGlobalShortcuts`），符合「小而持久的可點入口」，本項為 no-op，未做任何多餘改動。**UX8.3**：現況先驗確認 `item_error` 事件**本來就帶** `index`／`character_id`／`output_path`／`error`，但前端 `mergeLiveJobProgress()` 只把它加進 `failed` 計數後丟棄，任務面板僅剩一個總數；修正為累積 `jobFailedItems`（上限 200 筆，`run_start` 時清空）並在任務抽屜新增 `<details id="job-failures">` 逐筆列出「#序號 角色／輸出路徑 ＋ 失敗原因」，有失敗才出現且首次自動展開。**協議語意完全未動**（沿用既有 `@@PROGRESS` 欄位）。限制：此清單為純前端累積，生成途中重整頁面會清空——屆時仍可由紀錄分頁與台詞列的 ⚠ 行內錯誤回查（已在程式註解寫明）。回歸與基線一致：223 passed／1 pre-existing failed／2 skipped；node --check 通過。[待人工] 切換引擎後確認影響摘要出現且與台詞區 ⚠ 一致；讓數筆生成失敗，確認抽屜逐筆可見角色、路徑與原因（非只有總數）。 |
| UX3.2 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | 使用者於 2026-07-21 明確同意（§6.2 硬檢查點）。§4 查核：`src/comfy_client.py` 與 `src/webui/*` 均在允許清單內。**實作中發現並修正 UX3.1 的既有缺陷**：`run_start` 是在讀完 CSV、進入生成迴圈**之前**就送出（`batch_generate_from_profile.py:365`），幾秒內就抵達，所以 UX3.1 用「`!progress.event && !total`」判斷首載沉默期是錯的——提示會在真正的多分鐘等待**開始時就消失**。已改為正確條件「已開跑但 generated＋skipped＋failed 仍為 0」。**相位標籤據實調整**：任務書寫「模型載入中 vs 生成中」，但 ComfyUI 的 `executing` 只代表「已接手並開始跑這張圖」，模型載入其實發生在 TTS 節點**內部**，收到 `executing` 不等於模型已載完；若照原文標示會過度宣稱。故改為兩個可驗證的相位：`queued`（已送出、ComfyUI 尚未接手）與 `executing`（ComfyUI 已開始執行；首次載入模型較久）——這仍解決核心問題，讓「ComfyUI 沒接手／佇列塞住」與「ComfyUI 正在忙」得以區分。實作以**模組級掛鉤**而非改 `run_workflow` 簽章：`comfy_client.set_execution_start_hook()`＋`_notify_execution_start()`（回呼例外一律吞掉，絕不中斷生成），因此 **`src/engines/*` 完全未動**；三支腳本（`batch_voice_design`／`batch_generate_from_profile`／`clone_preview`）在 `run_start` 後補發 `phase:queued` 並註冊掛鉤。**`src/webui/jobs.py` 零改動**——`_consume_line` 接受任意 dict、`_merge_progress` 以 `current.update(payload)` 疊加，未知事件本來就安全通過，實際觸及面小於任務書預估。既有欄位語意與 generated／skipped／failed 完全未變。協議相容性：`test_progress_json.py` 既有兩案以 `events[0]`／`events[-1]`／`item_*` 過濾斷言，不受影響；`test_clone_preview.py` 原本斷言**完整事件序列**故被 phase 打斷，依任務書「協議測試涵蓋新增相位事件」的驗收要求改為過濾 phase 後比對骨幹序列＋新增 phase 斷言。新增 2 項協議測試（掛鉤同一 prompt 只回報一次、取消註冊後不再回報；掛鉤丟例外必須被吞掉）。回歸：**225 passed**／1 pre-existing failed／2 skipped；`py_compile` 四支腳本通過；六指令 `--help` 全數 exit 0；node --check 通過；後端新增碼零 unlink／remove／rmtree。[待人工] 冷啟生成：送出後先見「已送出，等待 ComfyUI 接手」，ComfyUI 開始跑後轉「ComfyUI 已開始執行；首次載入模型較久」，第一筆產出後轉逐項進度；關掉 ComfyUI 送出則應停在 queued 相位。 |
| UX6.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | 使用者於 2026-07-21 明確同意。**儲存位置選 localStorage 而非 `webui_config.json`**（任務書允許「暫存於前端**或**記憶於 webui_config.json」兩者擇一）：標記是逐檔案的、數量會長到數百筆，而 settings store 明確走「小而受驗證」路線（連情緒清單都設 `MAX_EMOTIONS=30` 上限）並會**丟棄未驗證的未知鍵**，塞入無界路徑清單既不合其設計也需改後端 schema；改用 localStorage 則後端**零改動**、重整後標記仍在，且沿用本檔既有的 `avbConfigHintDismissed` 模式。實作：①每張候選卡新增 ☆／★ 切換（`.favourite-toggle`，琥珀但不搶主 CTA），鍵位選 **F**（候選區既有鍵位為 Space／方向鍵／0–9／Enter／i／A／B／C／Del／Esc，F 未被佔用）；②「只看已標記」切換列，**沒有任何標記且未開篩選時整列隱藏**（守極簡），並顯示已標記數；③篩選為純呈現層——`visibleCandidates()` 只決定「顯示哪些卡」，`candidateIndex` 仍是**未篩選陣列**的索引，`focusAuditionPath()`／點擊處理／`data-candidate-index` 語意皆不變，避免動到既有索引契約；④`scenePathOrder("candidates")` 一併走篩選，因此 UX5.1 的「←→ 與連續播放以目前清單範圍計」自動跟著篩選走，不會跳到被隱藏的卡；⑤虛擬視窗改以「焦點在**篩選後清單**中的位置」定位（`auditionCandidateWindow` 新增 focusIndex 參數，預設值維持原行為）；⑥篩選後無結果時給明確空狀態與解法。**不影響生成、selection、apply**：標記純屬前端呈現，未進任何 CSV 或 API。`?` 總表已補 F 鍵說明。回歸與基線一致：225 passed／1 pre-existing failed／2 skipped；node --check 通過。[待人工] 對多個候選按 F 或點 ☆ 標記→開「只看已標記」收斂→對其中之一定音，確認定音結果正確且標記不影響生成／選音；確認 ←→ 與 `C` 在篩選狀態下只走已標記的候選；重整頁面後標記仍在；取消標記至 0 時切換列自動隱藏。 |
| UX7.1 | ✅ 自動完成／⏳ 人工待驗 | Claude Code | 2026-07-21 | 使用者於 2026-07-21 明確同意。現況先驗：刪列與拖曳重排各自建立 `originalRows` 快照並把還原邏輯寫成 Toast 的 `run` 閉包（`webui/index.html` 舊 3111／3182 行），Toast 一過（8 秒）該閉包即無從呼叫。實作：`CsvEditor` 新增 `undoStep` 狀態與 `rememberUndoStep()`／`clearUndoStep()`／`renderUndoStep()`／`runUndoStep()`，工具列在有可復原步驟時才顯示「復原上一步：〈做了什麼〉」按鈕（次要樣式 `.undo-step`，**不與一頁一顆的琥珀主按鈕相爭**）。**Toast 與持久入口共用同一個還原閉包**（`undoDelete`／`undoReorder`），行為完全一致、不會各走各的；由 Toast 復原時先 `clearUndoStep()`，避免同一步被復原兩次。失效時機嚴格對齊「下一次變更或儲存」：儲存成功、`load()`／重新載入、新增列、複製列、**編輯任一儲存格**皆歸零——其中儲存格編輯這條特別重要，因為 voice_design 的還原是整批 `originalRows` 回填，若不失效會把剛打的字一併蓋掉。`runUndoStep()` 先清狀態再執行，避免還原本身觸發的 `setDirty`／`onChange` 又把自己記成新的可復原步驟。**嚴守 §14.1 P1：本輪零新增確認對話框**（已稽核 `git diff` 新增碼中 `confirm(`／`<dialog`／`showModal` 命中 0 筆；全站 `showModal()` 呼叫點維持 7 處不變），後端規則與 API 完全未動，復原一律走既有前端列還原路徑。回歸與基線一致：225 passed／1 pre-existing failed／2 skipped；node --check 通過。[待人工] 刪列後**不理會 Toast 等它消失**，確認工具列「復原上一步」仍在且能救回；重排同樣可救；按下復原後入口消失；儲存後入口歸零；刪列後改一格文字，確認入口消失（不會反而蓋掉剛打的字）。 |
| UX-A04 | ✅ 自動完成／⏳ 人工待驗 | Codex | 2026-07-22 | 使用者要求查修流程訊號條。先驗確認三項實際落差：①全域規格要求「六格 LED 亮起段數＝階段完成度」，現況卻只要有 1 個候選／take 就六格全亮；②選音只判斷 CSV 路徑非空，音檔遺失仍顯示「已選音」；③克隆角色不經候選／選音，卻顯示「未生成／待選音」。修正：`character_flow_status()` 依兩支 batch 的**同一檔名規則**逐項核對目前 CSV 要求與實際檔案，新增 candidate／production 的 target＋completed 與 selected ref existence；角色輸出目錄改以 `safe_filename_part` 對齊生成端，排除 `__comfy_tmp`，profile 路徑須為實際檔案而非僅 exists。前端六格用 `ceil(completed×6/total)` 呈現部分完成，標籤顯示 `完成 / 要求`；非目前 CSV 要求的舊候選／take 只在標籤／title 說明，不冒充完成；選音／定音缺檔用琥珀警示；克隆角色顯示「參考音檔建立／克隆免選音」且點擊回參考音檔面板；補上 progressbar ARIA。實料驗證：美人魚夏日賽蓮＝候選 40/40（另有 71 舊候選）、production 100/100；黑蒂斯／雷神索爾／賽特＝克隆免選音、production 各 20/20。新增規劃檔精確計數、缺檔／目錄誤判、六格數學與靜態標記測試；針對性 30 passed；完整回歸 229 passed／1 pre-existing failed／2 skipped，唯一失敗仍為使用者既有 dirty `run_webui.bat` 依賴探測字串契約，未修改該檔。既有 data／logs／音檔／`run_webui.bat`／`scripts/` dirty 內容均保留，未執行生成，manifest／errors 無新增。[待人工] 重啟 WebUI 後確認 40/40、100/100、三個克隆角色文案與六格亮燈；另建立部分完成情境確認亮格數隨比例變化，逐段點擊均到正確角色／路徑。 |

## v1.1 修正紀錄
| 編號 | 位置 | 描述 | 處置 |
|---|---|---|---|
| U2.5-F02 | `webui/index.html` 設計區／全域任務鎖 | 使用者點「換新版號重新生成」後看見「生成候選」為灰色；現場 API 證據顯示當時已有 `voice_design` 任務執行中（89/94、generated 5、skipped 84），灰色來自正確的全站單一任務鎖，但換版按鈕仍可操作且畫面沒說明鎖定原因，形成「已換版卻不能生成」的矛盾訊號 | 保留單一任務安全模型：①抽出 `currentJobBusyMessage()`／`syncJobActionButtons()`，所有生成按鈕在 active 時同步 disabled＋ARIA＋原因 title，閒置時恢復；②換版按鈕共用同一鎖與原因文案，避免執行中改版；③active 邊界才重繪設計區，完成後立即解鎖且不以進度事件打斷輸入；④閒置換版後顯式重算主按鈕，確保「生成候選」可點。真實瀏覽器驗證：閒置換版 voice_id 7→15（僅頁面記憶體、未落盤）後 generate disabled=false；running 時兩鈕 disabled=true 且原因一致；done 後兩鈕 disabled=false。針對性 24 passed、JavaScript syntax OK；完整回歸 230 passed／1 pre-existing failed／2 skipped，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約。Codex 未觸發音訊生成、未改 data／logs／音訊；現場既有 voice_id=14 candidate01～06 為使用者回報前已啟動的任務產物，原樣保留 |
| U2.5-F01 | `webui/index.html` 精靈／設計區 | 精靈回上一步修改後再按「生成候選」，因沿用同一 voice_id、輸出檔名與第一輪相同，被 skip-exists（不覆蓋 wav）全數略過，看起來「無法更新生成」 | 精靈：內容有變且已生成過候選 → 自動換新 voice_id（新號在移除舊列前計算避免撞號）；內容沒變則沿用原號快速略過；內嵌候選區只列本輪版號。設計區：已生成過候選的角色顯示說明與「換新版號重新生成」按鈕。舊候選檔一律保留不動 |
| U2.4-F01 | `webui/index.html` 台詞工作區 | 台詞文字不在輸出檔名內：生成後改字（line_id 不變）或刪光重寫（自動編號編回舊號）都與既有成品撞名、被 skip-exists 略過；且儲存後預估不會自動刷新 | ①已生成過成品（plan.exists>0）的句子改字時自動清空 line_id，儲存時換新號重新生成（Toast 說明、舊成品保留）；②自動編號同時避開 production 紀錄裡歷史用過的號碼（分頁撈 manifest line_id）；③CsvEditor 新增 afterSave 掛勾，台詞表儲存成功即自動重新預估 |

## 已知偏差
| 編號 | 位置 | 描述 | 分級 | 處置 |
|---|---|---|---|---|
| V0-A01 | `src/webui/__init__.py` | 新增 Python 檔只有中文註解，缺中文 docstring | A | 已補模組 docstring；V0.2 靜態重測通過 |
| V0-A02 | `src/run_pipeline.py` | 輸出與 manifest 統計使用規格外的 `info` 狀態，前端亦無對應樣式 | A | 已改為 `pass`；V0.3 API 與 V0.4 CLI 重測通過 |
| P2-A01 | `webui/index.html` 試聽選音 | 候選波形原先只有顯示與播放鍵，沒有可拖曳的 seek 操作面，T2.3 人工驗收不過 | A | 已加入波形 pointer 拖曳、`currentTime` 定位、播放游標與時間顯示；前端/Range 7 passed、全套 41 passed，2026-07-15 人工重測通過 |
| P5-A01 | `webui/index.html` 成品試聽 | §3.6 成品試聽仍為 Phase 2 佔位頁，無法執行 §8 E2E 第 6 項逐 take 比對 | A | T5.1 補齊 `/api/scan/production` UI、角色/關鍵字/dup 篩選、波形、行內播放、路徑/時長/取樣率/聲道/hash/重複標記；相關測試 13 passed、完整回歸 60 passed |
| P5-A02 | `run_webui.bat` | 桌面雙擊環境找不到 PATH 內的 conda 時仍繼續使用系統 Python，造成 v1 缺 pandas，且錯誤顯示為埠衝突 | A | 依序尋找 PATH 與 LOCALAPPDATA/USERPROFILE/ProgramData 的 Anaconda/Miniconda activate.bat；啟用或依賴失敗立即停止並顯示中文指引；本機 fallback 實測進入 qwen3-tts，契約測試通過 |
| D-A01 | Phase E 基線的暫存音訊清理 | 基線原以 `unlink` 清理 `__comfy_tmp`／引擎暫存音訊，與 v1.3 字面紅線衝突。 | A | ✅ 使用者授權擴充修改範圍；已統一改走回收站的 `temporary_audio` 每日 batch，並納入靜態稽核。JSON／CSV／CLI 探測暫存檔維持非音訊原子清理。 |

## V0 自動驗證摘要

- 必要檔案與依賴完整；受保護腳本未發現 Web 相關或 Phase 2/3 超前修改。
- `index.html` 無 HTTP/CDN/Google Fonts 外網引用，九個 design tokens 齊全。
- API 六面向完整；目前 ComfyUI 離線為正常 `fail` 回報，三個既有 reference wav 缺失為 `warn` 回報。
- 真伺服器僅監聽 `127.0.0.1:8765`；所有測試伺服器與佔埠行程均已終止。
- CLI 回歸結構完整；Codex 工具的 `conda run` 擷取層會把中文顯示為亂碼，改以同一環境 Python 直接執行後確認中文輸出正確。
- 未發現 B 級偏差，未執行任何會生成 wav 的命令。

## V0.5 人工驗證結果

1. 雙擊 `run_webui.bat`：能啟動、自動開瀏覽器、儀表板正常呈現。
2. ComfyUI 開／關兩種狀態下，儀表板連線膠囊與 check 卡片顯示正確；「重新偵測」可用。
3. 中斷網路後重新整理頁面，介面仍完整載入。
4. 流程訊號條顯示各階段計數，點擊可跳到對應分頁；其他分頁目前可為空殼佔位。

## Phase 5 E2E 驗收結果

1. ComfyUI 關／開與重新偵測狀態正確。
2. 音色設計新增 sample05、Ctrl+S 與備份增量通過。
3. voice-design 生成 1 候選，面板／toast／manifest 一致。
4. 全鍵盤播放與 Enter 選音，selection 寫入正確。
5. 套用選音後 profile 指向新候選，reference 實體存在且徽章為綠。
6. Excel 貼上 3 lines×2 takes；預估 15 total／9 skipped／6 pending／0 missing，實際生成一致；成品頁可逐 take 比較。
7. production 重跑 0 generated／15 skipped／0 failed；六個 E2E wav 的 bytes、mtime ticks、SHA256 全部不變。
8. 生成中取消成功，無 batch 子行程與 `__comfy_tmp`；review 可立即啟動並完成。
9. errors 以 production 關鍵字篩選，traceback 展開與複製通過。
10. 舊 `test_one_line.wav` 改名封存且 SHA256 preserved；新冒煙任務 returncode 0，行內播放與 Range 206 通過。
11. 中斷外網後重新整理，八分頁、樣式與快捷鍵浮層完整。
12. `run_pipeline.bat check` exit 0；CLI 與 batch `voice-design` 均通過，既有候選全數 skipped、不覆蓋。

## 2026-07-27 使用者增補功能

| Task | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| CN1 | ✅ 自動完成 | Codex | 2026-07-27 | 新增 `character_labels.csv` 白名單資料層與單角色名稱 API；總覽 ⋯ 可就地編輯，總覽流程、音色、台詞角色名稱欄、成品畫廊、紀錄／錯誤、儲存空間與回收站共用展示對照。技術 `character_id`、四張核心 CSV、音訊路徑與 manifest 不改；完整刪角／還原會連同名稱列往返，部分刪除保留。針對性 42 passed、JavaScript syntax OK；另 18 項後端／刪角回歸通過。無介面 Chrome 注入「黑蒂斯→冥界王」驗證：總覽與音色頁均顯示別名、data attribute 仍為技術 ID，就地輸入可開啟且 Esc 不寫入。未執行任何音訊生成，使用者既有 data／logs／音訊／`run_webui.bat`／`scripts/` dirty 內容原樣保留。 |
| CP1 | ✅ 自動完成 | Codex | 2026-07-27 | `clone_preview.py` 新增可選 `--seed`，CLI 省略時維持穩定 seed；`JobManager` 每次 Web clone 任務由後端注入新的 60-bit seed。工作區成功後顯示「再生成一版」，重生期間與失敗／取消後保留上一版播放器及可建立草稿；精靈 B 路提供相同行為。相同輸入不同 seed 的兩版輸出與 preview log 兩列以 mock 音訊驗證，production manifest／統計不受影響；針對性 53 passed、JavaScript syntax OK。無介面 Chrome 驗證工作區與精靈：舊卡各 1 張，重試失敗後 output path、播放器、「完成建立」能力與「再生成一版」入口均保留。完整 `tests/` 回歸 238 passed／1 pre-existing failed／2 skipped；唯一失敗仍是使用者既有 dirty `run_webui.bat` 缺少舊測試指定字串，本輪未修改該檔。未連線 ComfyUI、未實際生成專案音訊。 |
| CN1-F01 | ✅ 自動完成 | Codex | 2026-07-27 | 修正總覽改名後，台詞角色 datalist 同時顯示技術 ID（舊名）與最新顯示名稱的 Chromium 雙行問題。角色儲存格及候選清單現在只呈現最新名稱；輸入、候選選取與多格貼上均映回原技術 `character_id`，不改核心 CSV、音色與成品關聯。針對性 31 passed；完整回歸 239 passed／1 pre-existing failed／2 skipped，唯一失敗仍是使用者既有 dirty `run_webui.bat` 契約。隔離 Chrome 以目前資料驗證：欄位只顯示「獅鷲獸」、內部仍為「鷹人」、下拉不含舊名且無 JavaScript 錯誤。 |
| CN1-F02 | ✅ 自動完成 | Codex | 2026-07-27 | 根因確認：CN1 僅改顯示別名，使用者其後手動把音色設計／選音／profile 改為新名，但台詞、profile ID、音訊路徑與歷史索引仍留舊名，造成兩個有效角色並存且舊名無法新增。已改為完整角色重新命名：核心／輔助 CSV、未儲存草稿、profile ID、候選／成品檔名與路徑同步；音訊逐檔不覆寫搬移，衝突即拒絕並支援失敗回復；舊版部分手動同步可自動修復。目前資料已完成「鷹人→獅鷲獸」修復（核心 5 列、manifest／errors 310 列、40 個音檔），搬移前後 SHA-256／大小／mtime 40/40 一致，舊 ID 核心與索引殘留均為 0。隔離 Chrome 驗證總覽／音色／台詞只顯示新名，S01_035／S01_036 欄位與 datalist 無舊名，且「鷹人」可通過新增角色命名步驟。針對性 33 passed、相關生命週期 52 passed／1 skipped；完整回歸 241 passed／1 pre-existing failed／2 skipped，唯一失敗仍為使用者既有 dirty `run_webui.bat` 契約。 |

## 專案／角色工作樹整合（2026-07-28）

| Phase | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| ProjectTree-P0 | ✅ 調查完成 | Codex | 2026-07-28 | 基線 commit `79073bf`；工作樹已有使用者的核心 CSV、manifest／errors、參考音檔、`run_webui.bat` 與 `scripts/` 修改，本任務一律排除。全域 pytest 受兩個不可讀暫存目錄與 `src/test_one_line.py` 缺 `qwen_tts` 阻擋；改用全新 workspace basetemp 後正式 `tests/` 基線為 241 passed／1 個既有 `run_webui.bat` 契約失敗／2 skipped。資料流確認：角色來自四張核心 CSV 與 scan；總覽焦點、音色 selected、畫廊 filter 為三套獨立狀態；完整 rename 路由為 `PUT /api/character/{name}/display-name`，交易由 `CharacterRenamer` 處理核心／輔助 CSV、音訊與 rollback；delete trash metadata 尚無 project_id；行內 takes 與畫廊共用 production scan。 |
| ProjectTree-P1 | ✅ 自動完成 | Codex | 2026-07-28 | 新增 `data/projects.json` v1 與 `ProjectStore`：名稱／ID／單一 membership schema 驗證、程序內共用鎖、寫入前備份、fsync＋原子替換、損壞檔阻斷與備份位置、orphan doctor、CRUD、封存、空專案刪除、角色移動／未分類、生命週期 snapshot helpers。新增 `/api/projects` CRUD／move-character；摘要直接沿用既有 flow 計算，完成度不寫入 JSON；Web `/api/check` additive 回傳 projects doctor。移動安全測試確認四張核心 CSV、WAV 與 manifest SHA-256 不變。針對性 20 passed；完整回歸 259 passed／1 個基線既有 `run_webui.bat` 失敗／2 skipped；未修改生成核心、輸出路徑或 CLI。 |
| ProjectTree-P2 | ✅ 自動完成 | Codex | 2026-07-28 | 新增單一 `workspace_context` 至 `webui_config.json`，集中保存目前專案／角色、展開節點、側欄偏好、總覽模式與各專案最後角色；後端驗證型別、數量、長度與邊界，舊設定檔自動補預設值。前端以 `workspaceContext` 統一音色 selected、成品角色 filter 與 flow 跳轉，載入專案後清除已刪除／封存的失效選取，切換頁簽不重設角色。所有 settings PUT（含回收站自動清理）改用完整共用 payload，避免互相洗掉設定。針對性 42 passed；完整回歸 261 passed／1 個基線既有 `run_webui.bat` 失敗／2 skipped；JavaScript syntax test 通過。 |
| ProjectTree-P3 | ✅ 自動完成／人工待驗 | Codex | 2026-07-28 | 全站加入單一固定專案／角色工作樹：桌面 220～480px 可調寬與收合、獨立垂直捲動；窄版抽屜含漢堡按鈕、breadcrumb、Esc、Tab 焦點圈限與焦點回復。樹支援全部角色、未分類、封存群組、展開狀態、專案／角色同時搜尋（160ms debounce）、簡短狀態、tree/treeitem 語意與方向鍵。專案建立／改名／封存／取消封存／空專案刪除均以對話框接既有 API；專案列「新增角色」重用既有 A／B 精靈並在核心資料建立後自動加入來源專案。搜尋、展開、收合均不 fetch／不掃描音訊。針對性 47 passed；完整回歸 266 passed／1 個基線既有 `run_webui.bat` 失敗／2 skipped。Browser 技能連線成功但環境回報 0 個可用瀏覽器，因此桌面／窄版人工點擊 E2E 保留待驗；未改用其他瀏覽器控制方式。 |
| ProjectTree-P4 | ✅ 自動完成／人工待驗 | Codex | 2026-07-28 | 角色 `⋯` 新增「重新命名／移動到專案／從專案移除／刪除」；移動 dialog 可搜尋未封存專案、標示目前位置，桌面角色列可拖到專案或未分類。選單、拖放、移除與 Toast 復原全部委派 `moveCharacterToProject()`，再呼叫同一 `/api/projects/move-character`；成功後更新全域 context、展開目標並捲入角色，失敗不先改正式 state。側欄 F2／Enter／Esc 沿用既有 `saveCharacterDisplayName()` 完整改名交易；`CharacterRenamer` 將 projects snapshot／membership 納入 rollback。完整刪除只在角色已退出四張核心表時移除 membership，trash metadata 保存原 `project_id`；還原可回封存原專案，原專案不存在則未分類，部分刪除不移除 membership。新增專案寫入失敗、刪除回收站失敗、封存／遺失專案還原測試。針對性 58 passed；完整回歸 273 passed／1 個基線既有 `run_webui.bat` 失敗／2 skipped；JavaScript syntax 通過，瀏覽器人工 E2E 仍因環境無可用 session 待驗。 |
| ProjectTree-P5 | ✅ 自動完成／人工待驗 | Codex | 2026-07-28 | 總覽依「全部／專案／未分類」顯示角色集合；專案與未分類改為單一彙總流程列，角色卡／七欄清單共用待辦排序、選取焦點、下一步與生命週期操作，卡片／清單偏好持久化。音色頁隱藏舊重複角色側欄，只接受全域樹的角色；一般與專家層均排除其他專案。`CsvEditor` 新增保留原始索引的非破壞 rowFilter，台詞 dirty、增刪複製、跨列貼上、行內狀態與 plan 不因切換範圍遺失；角色 datalist、成品畫廊、連續播放佇列與預估都服從目前專案／角色，角色模式可一鍵回到專案全部台詞。兩階段 Web 任務把範圍展開成已驗證的 `character_ids`，CLI 以可重複 `--character-id` 篩原設計／台詞列，不傳 project 物件、不改生成核心、檔名或輸出路徑。安全回歸 12 passed、Phase 5／相關 43 passed；完整回歸 277 passed／1 個基線既有 dirty `run_webui.bat` 契約失敗／2 skipped；py_compile、Node syntax、diff check 通過。瀏覽器環境仍為 0 個可用 session，桌面／窄版人工 E2E 待驗。 |
| ProjectTree-P6 | ✅ 自動完成／人工待驗 | Codex | 2026-07-28 | 效能收尾：角色移動成功後直接以 API 回傳結果更新本地 membership，只重畫來源與目標分支；搜尋中因節點可能出現／消失才以既有 payload 本地重畫，完全不重新 fetch、掃 WAV 或計 hash。補同角色移動防重入、drop 原專案零請求、成功後焦點移至目標角色；`tree_summary` 改用 casefold 索引，移除角色×專案的重複線性查找。新增 100 角色測試：收合專案 render 0 個角色子列、展開才 render 100，後端摘要 100 筆且不讀音訊。六個總控 CLI `--help`、回收站／音訊刪除紅線、窄版／鍵盤、離線單檔前端與 Phase 6 針對回歸 54 passed；實際 `run_pipeline.py check` exit 0、Comfy queue 0（既有單句冒煙 `qwen_tts` 缺依賴仍只列診斷）。完整回歸 280 passed／1 個基線既有 dirty `run_webui.bat` 契約失敗／2 skipped。瀏覽器仍無可用 session，人工 A～H E2E 留待實機。 |
| ProjectTree-P7 | ✅ 文件完成／人工待驗 | Codex | 2026-07-28 | 更新 `PROJECT_OVERVIEW.md` §15 與目錄地圖；新增 `docs/PROJECT_TREE_DESIGN_QA.md`，集中記錄 v1 JSON schema、原子寫入／備份與損壞檔復原、全部 project API payload、單一 workspace context、四工作區範圍、角色生命週期交易、安全／效能限制、自動測試矩陣及 A～H 人工 E2E 勾選表。最終完整回歸仍為 280 passed／1 個基線既有 dirty `run_webui.bat` 契約失敗／2 skipped，未新增失敗；diff check 通過。Browser runtime 仍回報 0 個可用 session，故人工項目如實標示未測。未執行生成、未改核心生成語意、未 push；使用者既有核心 CSV、logs、參考音檔、`run_webui.bat`、`scripts/` 與 `.tmp/` 均排除提交。 |

## 系統清理、重構與效能優化（2026-07-28）

| Phase | 狀態 | 執行者 | 日期 | 備註 |
|---|---|---|---|---|
| Cleanup-P0 | ✅ 基線完成／人工待驗 | Codex | 2026-07-28 | 依新任務書 §19 僅建立不可退化基線，不執行清理或重構。新增 `docs/qa/CLEANUP_BASELINE.md`：現行架構／資料流／前端 state、47 條 API route、import、快取失效、音訊／角色／專案生命週期及 30 項不可退化清單。完整 pytest 280 passed／1 個既有 dirty `run_webui.bat` 契約失敗／2 skipped，52.492 秒；CLI 六指令 `--help`、`run_pipeline.bat check`、API startup 與安全測試通過。現場效能基線：cold app 885ms、projects 98ms、plan 43ms、candidate scan 100ms、production scan 2.61s；合成 100 角色 summary 1.9ms、500 lines／1000 takes plan 64.6ms。Browser runtime 仍為 0 個 session，22 項人工 E2E 誠實標記未測。使用者既有 data／logs／音訊／`run_webui.bat`／scripts／`.tmp` 全部排除。 |

## 交接事件
| 日期 | 從 → 到 | 基線 commit |
|---|---|---|
| 2026-07-15 | Claude Code → Codex | `95de081` |
