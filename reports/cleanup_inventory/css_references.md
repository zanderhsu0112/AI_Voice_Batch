# CSS selector 命中表

> 命中是 HTML／JavaScript 字面證據，不代表 runtime template 一定建立或一定不建立。

| Selector | 類型 | 靜態 token 命中 | 初步狀態 |
|---|---|---:|---|
| `.mono` | class/mixed | 68 | 有靜態命中 |
| `/* ===== 版面骨架（v1.1：頂部三工作區＋工具抽屜）===== */ #app` | class/mixed | 1 | 有靜態命中 |
| `.brand` | class/mixed | 1 | 有靜態命中 |
| `.brand b` | class/mixed | 1 | 有靜態命中 |
| `nav#workspace-tabs` | class/mixed | 1 | 有靜態命中 |
| `nav a.active` | class/mixed | 14 | 有靜態命中 |
| `header .spacer` | class/mixed | 14 | 有靜態命中 |
| `.gear-button` | class/mixed | 1 | 有靜態命中 |
| `/* ===== 工具抽屜（v1.1）===== */ #tools-backdrop` | class/mixed | 4 | 有靜態命中 |
| `#tools-backdrop.open` | id | 33 | 有靜態命中 |
| `#tools-drawer` | id | 10 | 有靜態命中 |
| `#tools-drawer.open` | id | 39 | 有靜態命中 |
| `.tools-drawer-head` | class/mixed | 1 | 有靜態命中 |
| `.tools-drawer-head h2` | class/mixed | 1 | 有靜態命中 |
| `.tools-drawer-tabs` | class/mixed | 1 | 有靜態命中 |
| `.tools-drawer-tabs button.active` | class/mixed | 15 | 有靜態命中 |
| `.tools-drawer-body` | class/mixed | 1 | 有靜態命中 |
| `.tools-section` | class/mixed | 5 | 有靜態命中 |
| `.tools-section.active` | class/mixed | 19 | 有靜態命中 |
| `.pill` | class/mixed | 5 | 有靜態命中 |
| `.pill .led` | class/mixed | 11 | 有靜態命中 |
| `.pill.on` | class/mixed | 5 | 有靜態命中 |
| `.pill.on .led` | class/mixed | 11 | 有靜態命中 |
| `.pill.busy .led` | class/mixed | 11 | 有靜態命中 |
| `/* ===== 內容區 ===== */ .page` | class/mixed | 13 | 有靜態命中 |
| `.page.active` | class/mixed | 27 | 有靜態命中 |
| `.page h2` | class/mixed | 13 | 有靜態命中 |
| `.panel` | class/mixed | 32 | 有靜態命中 |
| `.panel > h3` | class/mixed | 32 | 有靜態命中 |
| `/* ===== 檢查卡片 ===== */ .check-item` | class/mixed | 1 | 有靜態命中 |
| `.check-item + .check-item` | class/mixed | 2 | 有靜態命中 |
| `.check-item .led` | class/mixed | 7 | 有靜態命中 |
| `.check-item.pass .led` | class/mixed | 7 | 有靜態命中 |
| `.check-item.warn .led` | class/mixed | 14 | 有靜態命中 |
| `.check-item.fail .led` | class/mixed | 8 | 有靜態命中 |
| `.check-item.fail` | class/mixed | 2 | 有靜態命中 |
| `.check-item.warn` | class/mixed | 8 | 有靜態命中 |
| `.check-item .msg` | class/mixed | 2 | 有靜態命中 |
| `.check-item .fix` | class/mixed | 8 | 有靜態命中 |
| `/* ===== 流程訊號條（簽名元素）===== */ .flow-head` | class/mixed | 1 | 有靜態命中 |
| `.flow-row` | class/mixed | 2 | 有靜態命中 |
| `.flow-head` | class/mixed | 1 | 有靜態命中 |
| `.flow-row + .flow-row` | class/mixed | 4 | 有靜態命中 |
| `.flow-row .name` | class/mixed | 94 | 有靜態命中 |
| `.stage` | class/mixed | 3 | 有靜態命中 |
| `.stage:hover` | class/mixed | 3 | 有靜態命中 |
| `.stage .meter` | class/mixed | 5 | 有靜態命中 |
| `.stage .seg` | class/mixed | 4 | 有靜態命中 |
| `.stage .seg.lit` | class/mixed | 5 | 有靜態命中 |
| `.stage.warn` | class/mixed | 10 | 有靜態命中 |
| `.stage.warn .seg.lit` | class/mixed | 12 | 有靜態命中 |
| `.stage .label` | class/mixed | 24 | 有靜態命中 |
| `.stage.on .label` | class/mixed | 24 | 有靜態命中 |
| `.stage.warn .label` | class/mixed | 31 | 有靜態命中 |
| `/* ===== 最近錯誤 ===== */ .err-row` | class/mixed | 1 | 有靜態命中 |
| `.err-row:hover` | class/mixed | 1 | 有靜態命中 |
| `.err-row .when` | class/mixed | 2 | 有靜態命中 |
| `.err-row .stage-tag` | class/mixed | 2 | 有靜態命中 |
| `.err-row .what` | class/mixed | 2 | 有靜態命中 |
| `/* ===== 空狀態（未實作分頁）===== */ .empty` | class/mixed | 21 | 有靜態命中 |
| `.empty b` | class/mixed | 21 | 有靜態命中 |
| `/* ===== Toast ===== */ #toasts` | class/mixed | 2 | 有靜態命中 |
| `.toast` | class/mixed | 0 | 需 template／runtime 覆核 |
| `.toast.ok` | class/mixed | 71 | 有靜態命中 |
| `.toast.warn` | class/mixed | 7 | 有靜態命中 |
| `.toast.err` | class/mixed | 1 | 有靜態命中 |
| `.toast > span` | class/mixed | 0 | 需 template／runtime 覆核 |
| `.toast .toast-action` | class/mixed | 0 | 需 template／runtime 覆核 |
| `/* ===== 流程位置指示（U1.2）===== */ .flow-steps` | class/mixed | 3 | 有靜態命中 |
| `.flow-steps .step` | class/mixed | 26 | 有靜態命中 |
| `.flow-steps .step:hover` | class/mixed | 26 | 有靜態命中 |
| `.flow-steps .step.current` | class/mixed | 30 | 有靜態命中 |
| `.flow-steps .arrow` | class/mixed | 5 | 有靜態命中 |
| `/* ===== 音色工作區（U2.3）===== */ .voices-main-col` | class/mixed | 1 | 有靜態命中 |
| `.voices-main-col > .panel` | class/mixed | 33 | 有靜態命中 |
| `.voice-description-meta` | class/mixed | 1 | 有靜態命中 |
| `.voice-description-meta.invalid` | class/mixed | 2 | 有靜態命中 |
| `.expert-toggle` | class/mixed | 2 | 有靜態命中 |
| `.expert-toggle:hover` | class/mixed | 2 | 有靜態命中 |
| `.expert-toggle input` | class/mixed | 2 | 有靜態命中 |
| `.finalized-bar` | class/mixed | 1 | 有靜態命中 |
| `.finalized-line` | class/mixed | 1 | 有靜態命中 |
| `.finalized-line b` | class/mixed | 1 | 有靜態命中 |
| `.finalized-line .path` | class/mixed | 91 | 有靜態命中 |
| `.finalized-bar audio` | class/mixed | 1 | 有靜態命中 |
| `.design-sentence` | class/mixed | 1 | 有靜態命中 |
| `.design-sentence:last-child` | class/mixed | 1 | 有靜態命中 |
| `.design-sentence .sample-tag` | class/mixed | 2 | 有靜態命中 |
| `.design-sentence textarea` | class/mixed | 1 | 有靜態命中 |
| `.design-sentence input` | class/mixed | 1 | 有靜態命中 |
| `.design-sentence button` | class/mixed | 1 | 有靜態命中 |
| `#design-guided .final-fields textarea` | id | 15 | 有靜態命中 |
| `.design-add-row` | class/mixed | 1 | 有靜態命中 |
| `/* ===== 總覽：阻斷橫幅與角色卡片牆（U2.2）===== */ #blocking-banner` | class/mixed | 2 | 有靜態命中 |
| `#blocking-banner .banner-icon` | id | 3 | 有靜態命中 |
| `#blocking-banner .banner-body` | id | 3 | 有靜態命中 |
| `#blocking-banner .banner-title` | id | 3 | 有靜態命中 |
| `#blocking-banner .banner-item` | id | 3 | 有靜態命中 |
| `#blocking-banner .banner-fix` | id | 4 | 有靜態命中 |
| `#blocking-banner .banner-actions` | id | 3 | 有靜態命中 |
| `.char-wall` | class/mixed | 8 | 有靜態命中 |
| `.char-card` | class/mixed | 16 | 有靜態命中 |
| `.char-card.needs-action` | class/mixed | 16 | 有靜態命中 |
| `.char-card-head` | class/mixed | 3 | 有靜態命中 |
| `.char-card-head b` | class/mixed | 3 | 有靜態命中 |
| `.char-card-head .char-name-input` | class/mixed | 4 | 有靜態命中 |
| `.char-badge` | class/mixed | 3 | 有靜態命中 |
| `.char-badge.candidates` | class/mixed | 33 | 有靜態命中 |
| `.source-badge` | class/mixed | 3 | 有靜態命中 |
| `.source-badge.upload` | class/mixed | 5 | 有靜態命中 |
| `.char-badge.finalized` | class/mixed | 8 | 有靜態命中 |
| `.char-badge.produced` | class/mixed | 3 | 有靜態命中 |
| `.char-badge.broken` | class/mixed | 3 | 有靜態命中 |
| `.char-card-meta` | class/mixed | 1 | 有靜態命中 |
| `.char-ring` | class/mixed | 1 | 有靜態命中 |
| `.char-card.busy .char-ring` | class/mixed | 17 | 有靜態命中 |
| `.char-ring .ring` | class/mixed | 6 | 有靜態命中 |
| `.char-ring .ring::after` | class/mixed | 6 | 有靜態命中 |
| `.char-next` | class/mixed | 1 | 有靜態命中 |
| `.char-menu-trigger` | class/mixed | 1 | 有靜態命中 |
| `.char-menu` | class/mixed | 8 | 有靜態命中 |
| `.char-menu[hidden]` | class/mixed | 8 | 有靜態命中 |
| `.char-menu button` | class/mixed | 8 | 有靜態命中 |
| `.char-menu button:hover` | class/mixed | 8 | 有靜態命中 |
| `.char-menu button:focus-visible` | class/mixed | 8 | 有靜態命中 |
| `#character-delete-dialog` | id | 7 | 有靜態命中 |
| `.impact-grid` | class/mixed | 1 | 有靜態命中 |
| `.impact-item` | class/mixed | 7 | 有靜態命中 |
| `.impact-item b` | class/mixed | 7 | 有靜態命中 |
| `.impact-scopes` | class/mixed | 1 | 有靜態命中 |
| `.impact-scopes label` | class/mixed | 1 | 有靜態命中 |
| `.impact-protected` | class/mixed | 3 | 有靜態命中 |
| `.impact-comfy-list` | class/mixed | 1 | 有靜態命中 |
| `.char-wall-empty` | class/mixed | 2 | 有靜態命中 |
| `.char-wall-empty button` | class/mixed | 2 | 有靜態命中 |
| `.workspace-scope-bar` | class/mixed | 3 | 有靜態命中 |
| `.workspace-scope-bar b` | class/mixed | 3 | 有靜態命中 |
| `.workspace-scope-bar .scope-count` | class/mixed | 6 | 有靜態命中 |
| `.overview-list-wrap` | class/mixed | 1 | 有靜態命中 |
| `.overview-list` | class/mixed | 2 | 有靜態命中 |
| `.overview-list th` | class/mixed | 2 | 有靜態命中 |
| `.overview-list td` | class/mixed | 2 | 有靜態命中 |
| `.overview-list th` | class/mixed | 2 | 有靜態命中 |
| `.overview-list tr.selected td` | class/mixed | 38 | 有靜態命中 |
| `.overview-list tr.busy td` | class/mixed | 2 | 有靜態命中 |
| `.overview-list .role-button` | class/mixed | 3 | 有靜態命中 |
| `.overview-list .role-button:hover` | class/mixed | 3 | 有靜態命中 |
| `.overview-list .list-actions` | class/mixed | 3 | 有靜態命中 |
| `.overview-list .list-actions button` | class/mixed | 3 | 有靜態命中 |
| `.overview-view-toggle` | class/mixed | 1 | 有靜態命中 |
| `.overview-view-toggle button.active` | class/mixed | 15 | 有靜態命中 |
| `.char-card.selected` | class/mixed | 52 | 有靜態命中 |
| `/* ===== 新增角色精靈（U2.5）===== */ #wizard-dialog` | class/mixed | 11 | 有靜態命中 |
| `.wizard-steps` | class/mixed | 1 | 有靜態命中 |
| `.wizard-steps .wstep` | class/mixed | 2 | 有靜態命中 |
| `.wizard-steps .wstep.current` | class/mixed | 6 | 有靜態命中 |
| `.wizard-steps .wstep.done` | class/mixed | 2 | 有靜態命中 |
| `#wizard-body` | id | 6 | 有靜態命中 |
| `.wizard-sentence` | class/mixed | 1 | 有靜態命中 |
| `.wizard-sentence textarea` | class/mixed | 1 | 有靜態命中 |
| `.wizard-candidates` | class/mixed | 2 | 有靜態命中 |
| `.take-card .pick` | class/mixed | 4 | 有靜態命中 |
| `#btn-continuous-play.active` | id | 17 | 有靜態命中 |
| `#btn-audition-continuous-play.active` | id | 17 | 有靜態命中 |
| `.continuous-line` | class/mixed | 1 | 有靜態命中 |
| `.wizard-candidate` | class/mixed | 0 | 需 template／runtime 覆核 |
| `.wizard-candidate.chosen` | class/mixed | 9 | 有靜態命中 |
| `.wizard-candidate-head` | class/mixed | 0 | 需 template／runtime 覆核 |
| `.wizard-candidate-head .name` | class/mixed | 92 | 有靜態命中 |
| `.wizard-candidate button.pick` | class/mixed | 1 | 有靜態命中 |
| `.wizard-progress` | class/mixed | 2 | 有靜態命中 |
| `.wizard-route-choices` | class/mixed | 1 | 有靜態命中 |
| `.wizard-route-choice` | class/mixed | 2 | 有靜態命中 |
| `.wizard-route-choice.active` | class/mixed | 16 | 有靜態命中 |
| `.wizard-route-choice b` | class/mixed | 2 | 有靜態命中 |
| `.wizard-route-choice span` | class/mixed | 2 | 有靜態命中 |
| `.wizard-route-choice span` | class/mixed | 2 | 有靜態命中 |
| `/* ===== 台詞工作區（U2.4）===== */ .view-toggle` | class/mixed | 2 | 有靜態命中 |
| `.view-toggle button` | class/mixed | 2 | 有靜態命中 |
| `.view-toggle button.active` | class/mixed | 16 | 有靜態命中 |
| `.line-takes-button` | class/mixed | 1 | 有靜態命中 |
| `.line-takes-button:hover` | class/mixed | 1 | 有靜態命中 |
| `.inline-takes-row td` | class/mixed | 3 | 有靜態命中 |
| `.inline-takes-row .production-takes` | class/mixed | 6 | 有靜態命中 |
| `/* ===== 列上就地錯誤（U1.4）===== */ .line-error-button` | class/mixed | 4 | 有靜態命中 |
| `.line-error-button:hover` | class/mixed | 4 | 有靜態命中 |
| `/* UX7.1：持久復原入口——次要樣式，不與一頁一顆的琥珀主按鈕相爭。 */ .undo-step` | class/mixed | 1 | 有靜態命中 |
| `.undo-step:hover` | class/mixed | 1 | 有靜態命中 |
| `/* UX4.1：上傳前就講清楚「現在」能傳什麼——內容依 doctor 的 ffmpeg 偵測結果而變。 */ .upload-formats` | class/mixed | 2 | 有靜態命中 |
| `.upload-formats.degraded` | class/mixed | 2 | 有靜態命中 |
| `/* UX2.1：缺音色屬「還沒準備好」而非錯誤，用 VU 琥珀警示色與生成失敗的紅色區隔。 */ .line-error-button.warn` | class/mixed | 11 | 有靜態命中 |
| `.line-error-button.warn:hover` | class/mixed | 11 | 有靜態命中 |
| `#production-plan-details.has-missing > summary` | id | 2 | 有靜態命中 |
| `.inline-error-row td` | class/mixed | 2 | 有靜態命中 |
| `.inline-error-meta` | class/mixed | 1 | 有靜態命中 |
| `.inline-error-text` | class/mixed | 1 | 有靜態命中 |
| `/* ===== 全域任務面板 ===== */ #job-backdrop` | class/mixed | 4 | 有靜態命中 |
| `#job-backdrop.open` | id | 33 | 有靜態命中 |
| `#job-drawer` | id | 5 | 有靜態命中 |
| `#job-drawer.open` | id | 34 | 有靜態命中 |
| `.job-drawer-head` | class/mixed | 1 | 有靜態命中 |
| `.job-drawer-head h2` | class/mixed | 1 | 有靜態命中 |
| `.job-state-line` | class/mixed | 1 | 有靜態命中 |
| `.job-state-led` | class/mixed | 3 | 有靜態命中 |
| `.job-state-led.running` | class/mixed | 5 | 有靜態命中 |
| `.job-state-led.cancelling` | class/mixed | 3 | 有靜態命中 |
| `.job-state-led.done` | class/mixed | 3 | 有靜態命中 |
| `.job-state-led.failed` | class/mixed | 9 | 有靜態命中 |
| `.job-state-led.cancelled` | class/mixed | 3 | 有靜態命中 |
| `.job-meter` | class/mixed | 1 | 有靜態命中 |
| `.job-meter span` | class/mixed | 1 | 有靜態命中 |
| `.job-meter span.on` | class/mixed | 1 | 有靜態命中 |
| `.job-progress-label` | class/mixed | 1 | 有靜態命中 |
| `/* UX8.3：逐筆失敗清單——部分失敗時看得出哪一筆、為什麼。 */ .job-failures` | class/mixed | 1 | 有靜態命中 |
| `.job-failures > summary` | class/mixed | 1 | 有靜態命中 |
| `.job-failure-item` | class/mixed | 1 | 有靜態命中 |
| `.job-failure-item .why` | class/mixed | 2 | 有靜態命中 |
| `/* UX3.1：首載等待提示——中性說明，不承諾 ETA（模型載入時間無法預估）。 */ .job-warmup` | class/mixed | 1 | 有靜態命中 |
| `.job-stats` | class/mixed | 1 | 有靜態命中 |
| `.job-stat` | class/mixed | 3 | 有靜態命中 |
| `.job-stat b` | class/mixed | 3 | 有靜態命中 |
| `.job-stat span` | class/mixed | 3 | 有靜態命中 |
| `.job-stat.generated b` | class/mixed | 8 | 有靜態命中 |
| `.job-stat.skipped b` | class/mixed | 9 | 有靜態命中 |
| `.job-stat.failed b` | class/mixed | 9 | 有靜態命中 |
| `#job-log` | id | 2 | 有靜態命中 |
| `.job-drawer-actions` | class/mixed | 1 | 有靜態命中 |
| `.job-drawer-actions label` | class/mixed | 1 | 有靜態命中 |
| `.job-drawer-actions .spacer` | class/mixed | 15 | 有靜態命中 |
| `.toolbar` | class/mixed | 4 | 有靜態命中 |
| `.toolbar .spacer` | class/mixed | 18 | 有靜態命中 |
| `.dim` | class/mixed | 95 | 有靜態命中 |
| `/* ===== CSV 通用表格 ===== */ nav a.dirty::after` | class/mixed | 21 | 有靜態命中 |
| `button.primary` | class/mixed | 12 | 有靜態命中 |
| `button.danger:hover` | class/mixed | 14 | 有靜態命中 |
| `.editor-shell` | class/mixed | 1 | 有靜態命中 |
| `.editor-toolbar` | class/mixed | 1 | 有靜態命中 |
| `.editor-toolbar .status` | class/mixed | 80 | 有靜態命中 |
| `.editor-toolbar .status.dirty` | class/mixed | 101 | 有靜態命中 |
| `.editor-toolbar .spacer` | class/mixed | 15 | 有靜態命中 |
| `.paste-hint` | class/mixed | 1 | 有靜態命中 |
| `.csv-error-summary` | class/mixed | 3 | 有靜態命中 |
| `.csv-error-summary.show` | class/mixed | 4 | 有靜態命中 |
| `.csv-table-wrap` | class/mixed | 2 | 有靜態命中 |
| `.csv-table` | class/mixed | 4 | 有靜態命中 |
| `.csv-table th` | class/mixed | 4 | 有靜態命中 |
| `.csv-table td` | class/mixed | 4 | 有靜態命中 |
| `.csv-table tr:last-child td` | class/mixed | 4 | 有靜態命中 |
| `.csv-table tr:focus-within td` | class/mixed | 4 | 有靜態命中 |
| `.csv-table .row-number` | class/mixed | 5 | 有靜態命中 |
| `.csv-table input` | class/mixed | 4 | 有靜態命中 |
| `.csv-table textarea` | class/mixed | 4 | 有靜態命中 |
| `.csv-table textarea` | class/mixed | 4 | 有靜態命中 |
| `.csv-table input.mono` | class/mixed | 72 | 有靜態命中 |
| `.csv-table textarea.mono` | class/mixed | 72 | 有靜態命中 |
| `.csv-table input:hover` | class/mixed | 4 | 有靜態命中 |
| `.csv-table textarea:hover` | class/mixed | 4 | 有靜態命中 |
| `.csv-table input:focus` | class/mixed | 4 | 有靜態命中 |
| `.csv-table textarea:focus` | class/mixed | 4 | 有靜態命中 |
| `.csv-table input.invalid` | class/mixed | 5 | 有靜態命中 |
| `.csv-table textarea.invalid` | class/mixed | 5 | 有靜態命中 |
| `.row-actions` | class/mixed | 1 | 有靜態命中 |
| `.row-actions button` | class/mixed | 1 | 有靜態命中 |
| `.csv-empty-row` | class/mixed | 1 | 有靜態命中 |
| `/* UX1.1：常駐預估文字長度會變（含「缺音色 K」），窄視窗時整列改換行，且不讓「重試失敗／生成」被壓縮到截字。 */ .page-action-bar` | class/mixed | 7 | 有靜態命中 |
| `.page-action-bar .spacer` | class/mixed | 21 | 有靜態命中 |
| `.page-action-bar > button` | class/mixed | 7 | 有靜態命中 |
| `.csv-table .row-number[draggable="true"]` | class/mixed | 5 | 有靜態命中 |
| `.csv-table tr.dragging` | class/mixed | 7 | 有靜態命中 |
| `.csv-table tr.drag-over td` | class/mixed | 7 | 有靜態命中 |
| `.csv-table tr.voice-group-0 td:first-child` | class/mixed | 4 | 有靜態命中 |
| `.csv-table tr.voice-group-1 td:first-child` | class/mixed | 4 | 有靜態命中 |
| `.csv-table tr.voice-group-2 td:first-child` | class/mixed | 4 | 有靜態命中 |
| `.csv-table .inherited` | class/mixed | 4 | 有靜態命中 |
| `.computed-cell` | class/mixed | 1 | 有靜態命中 |
| `.sample-preview` | class/mixed | 1 | 有靜態命中 |
| `.filename-preview` | class/mixed | 1 | 有靜態命中 |
| `.warning-note` | class/mixed | 3 | 有靜態命中 |
| `.generator-bar` | class/mixed | 1 | 有靜態命中 |
| `.generator-bar label` | class/mixed | 1 | 有靜態命中 |
| `.generator-bar input` | class/mixed | 1 | 有靜態命中 |
| `.chips` | class/mixed | 2 | 有靜態命中 |
| `.chip` | class/mixed | 1 | 有靜態命中 |
| `.csv-table input.warning` | class/mixed | 7 | 有靜態命中 |
| `.csv-table input.path-missing` | class/mixed | 4 | 有靜態命中 |
| `.profile-badge` | class/mixed | 6 | 有靜態命中 |
| `.profile-badge.ok` | class/mixed | 77 | 有靜態命中 |
| `.profile-badge.warn` | class/mixed | 13 | 有靜態命中 |
| `.plan-placeholder` | class/mixed | 1 | 有靜態命中 |
| `.plan-stat` | class/mixed | 3 | 有靜態命中 |
| `.plan-stat b` | class/mixed | 3 | 有靜態命中 |
| `.plan-stat span` | class/mixed | 3 | 有靜態命中 |
| `.ref-status` | class/mixed | 2 | 有靜態命中 |
| `.ref-status-line` | class/mixed | 1 | 有靜態命中 |
| `.ref-status audio` | class/mixed | 2 | 有靜態命中 |
| `.path-badge` | class/mixed | 3 | 有靜態命中 |
| `.path-badge.ok` | class/mixed | 74 | 有靜態命中 |
| `.path-badge.fail` | class/mixed | 4 | 有靜態命中 |
| `.path-badge.pending` | class/mixed | 12 | 有靜態命中 |
| `/* ===== 紀錄查詢 ===== */ .log-tabs` | class/mixed | 1 | 有靜態命中 |
| `.log-tab.active` | class/mixed | 19 | 有靜態命中 |
| `.log-filters` | class/mixed | 1 | 有靜態命中 |
| `.log-filters label` | class/mixed | 1 | 有靜態命中 |
| `.log-filters input` | class/mixed | 1 | 有靜態命中 |
| `.log-filters select` | class/mixed | 1 | 有靜態命中 |
| `.log-table-wrap` | class/mixed | 1 | 有靜態命中 |
| `.log-table` | class/mixed | 2 | 有靜態命中 |
| `.log-table th` | class/mixed | 2 | 有靜態命中 |
| `.log-table th button` | class/mixed | 2 | 有靜態命中 |
| `.log-table td` | class/mixed | 2 | 有靜態命中 |
| `.log-table td.log-error` | class/mixed | 2 | 有靜態命中 |
| `.log-table td.log-traceback` | class/mixed | 4 | 有靜態命中 |
| `.log-traceback pre` | class/mixed | 2 | 有靜態命中 |
| `.log-pager` | class/mixed | 1 | 有靜態命中 |
| `/* ===== 設定與工具 ===== */ .tool-grid` | class/mixed | 1 | 有靜態命中 |
| `.trash-toolbar` | class/mixed | 2 | 有靜態命中 |
| `.trash-toolbar .spacer` | class/mixed | 16 | 有靜態命中 |
| `.trash-batch` | class/mixed | 2 | 有靜態命中 |
| `.trash-batch summary` | class/mixed | 2 | 有靜態命中 |
| `.trash-batch summary .summary-main` | class/mixed | 3 | 有靜態命中 |
| `.trash-batch-body` | class/mixed | 1 | 有靜態命中 |
| `.trash-file-list` | class/mixed | 1 | 有靜態命中 |
| `.trash-file-row` | class/mixed | 3 | 有靜態命中 |
| `.trash-actions` | class/mixed | 1 | 有靜態命中 |
| `#trash-clear-dialog` | id | 4 | 有靜態命中 |
| `/* 儲存空間盤點面板（v1.4 A1／A2）：兩個醒目數字＋分類表＋外部快取。 */ .storage-stats` | class/mixed | 1 | 有靜態命中 |
| `.storage-tile` | class/mixed | 2 | 有靜態命中 |
| `.storage-tile .tile-label` | class/mixed | 4 | 有靜態命中 |
| `.storage-tile .tile-value` | class/mixed | 4 | 有靜態命中 |
| `.storage-tile.release .tile-value` | class/mixed | 5 | 有靜態命中 |
| `.storage-tile .tile-note` | class/mixed | 4 | 有靜態命中 |
| `.storage-table` | class/mixed | 1 | 有靜態命中 |
| `.storage-table th` | class/mixed | 1 | 有靜態命中 |
| `.storage-table td` | class/mixed | 1 | 有靜態命中 |
| `.storage-table th` | class/mixed | 1 | 有靜態命中 |
| `.storage-table td.num` | class/mixed | 5 | 有靜態命中 |
| `.storage-table .method` | class/mixed | 2 | 有靜態命中 |
| `.storage-table .method.empty_trash` | class/mixed | 2 | 有靜態命中 |
| `.storage-table .method.cache_clear` | class/mixed | 2 | 有靜態命中 |
| `.storage-table .method.to_trash` | class/mixed | 2 | 有靜態命中 |
| `.storage-table .method.report_only` | class/mixed | 2 | 有靜態命中 |
| `.storage-table .method.external` | class/mixed | 4 | 有靜態命中 |
| `.storage-table .cat-note` | class/mixed | 2 | 有靜態命中 |
| `.storage-external` | class/mixed | 1 | 有靜態命中 |
| `.tool-grid .panel` | class/mixed | 33 | 有靜態命中 |
| `.setting-field` | class/mixed | 11 | 有靜態命中 |
| `.setting-field label` | class/mixed | 11 | 有靜態命中 |
| `.setting-field input` | class/mixed | 11 | 有靜態命中 |
| `.folder-actions` | class/mixed | 1 | 有靜態命中 |
| `.readonly-grid` | class/mixed | 1 | 有靜態命中 |
| `.readonly-grid dt` | class/mixed | 1 | 有靜態命中 |
| `.readonly-grid dd` | class/mixed | 1 | 有靜態命中 |
| `.smoke-player` | class/mixed | 1 | 有靜態命中 |
| `.smoke-player audio` | class/mixed | 1 | 有靜態命中 |
| `/* ===== 成品試聽 ===== */ .production-filters` | class/mixed | 1 | 有靜態命中 |
| `.production-filters label` | class/mixed | 1 | 有靜態命中 |
| `.production-filters input` | class/mixed | 1 | 有靜態命中 |
| `.production-filters select` | class/mixed | 1 | 有靜態命中 |
| `.production-character + .production-character` | class/mixed | 2 | 有靜態命中 |
| `.production-character-head` | class/mixed | 1 | 有靜態命中 |
| `.production-character-head h3` | class/mixed | 1 | 有靜態命中 |
| `/* v1.1.1 G2：畫廊列＝列首（line_id＋台詞單行截斷＋情緒＋角色）＋橫排緊湊 take 卡（共用 .candidate-card）。 */ .production-line` | class/mixed | 12 | 有靜態命中 |
| `.production-line + .production-line` | class/mixed | 6 | 有靜態命中 |
| `.production-line-head` | class/mixed | 1 | 有靜態命中 |
| `.production-line-id` | class/mixed | 1 | 有靜態命中 |
| `.production-emotion` | class/mixed | 1 | 有靜態命中 |
| `.production-text` | class/mixed | 1 | 有靜態命中 |
| `.production-takes` | class/mixed | 3 | 有靜態命中 |
| `.production-takes .take-card` | class/mixed | 6 | 有靜態命中 |
| `/* ===== 試聽選音 ===== */ .audition-layout` | class/mixed | 1 | 有靜態命中 |
| `.audition-sidebar` | class/mixed | 1 | 有靜態命中 |
| `.audition-final` | class/mixed | 1 | 有靜態命中 |
| `.audition-sidebar` | class/mixed | 1 | 有靜態命中 |
| `.audition-layout` | class/mixed | 1 | 有靜態命中 |
| `.character-list` | class/mixed | 1 | 有靜態命中 |
| `.character-button` | class/mixed | 1 | 有靜態命中 |
| `.character-button.active` | class/mixed | 15 | 有靜態命中 |
| `.character-button .count` | class/mixed | 17 | 有靜態命中 |
| `.character-button .selection-state` | class/mixed | 2 | 有靜態命中 |
| `.character-button .selection-state.done` | class/mixed | 2 | 有靜態命中 |
| `.sample-tabs` | class/mixed | 1 | 有靜態命中 |
| `.sample-tab` | class/mixed | 1 | 有靜態命中 |
| `.sample-tab.active` | class/mixed | 15 | 有靜態命中 |
| `.audition-text` | class/mixed | 1 | 有靜態命中 |
| `100%)，窄視窗時軌道不會反而撐得比容器寬；470px 讓整列（含「設為正式音色」）在最窄一欄仍排得下。 */ .candidate-grid` | class/mixed | 1 | 有靜態命中 |
| `.candidate-window-bar` | class/mixed | 2 | 有靜態命中 |
| `.candidate-card` | class/mixed | 9 | 有靜態命中 |
| `.candidate-card:hover` | class/mixed | 9 | 有靜態命中 |
| `.candidate-card.focused` | class/mixed | 13 | 有靜態命中 |
| `.candidate-card.selected` | class/mixed | 45 | 有靜態命中 |
| `.candidate-card.playing` | class/mixed | 9 | 有靜態命中 |
| `.candidate-card.removed-audio-card` | class/mixed | 10 | 有靜態命中 |
| `.removed-audio-status` | class/mixed | 2 | 有靜態命中 |
| `.candidate-card.heard .name::after` | class/mixed | 101 | 有靜態命中 |
| `/* UX1.1：檔名屬次要資訊，空間不足時先讓它縮排截斷，優先保住主 CTA 與波形（留下限避免「聽過」圓點被截掉）。 */ .candidate-card .name` | class/mixed | 101 | 有靜態命中 |
| `.candidate-card .waveform-shell` | class/mixed | 18 | 有靜態命中 |
| `.candidate-duration` | class/mixed | 2 | 有靜態命中 |
| `.play-button` | class/mixed | 3 | 有靜態命中 |
| `.meta-toggle` | class/mixed | 5 | 有靜態命中 |
| `/* UX6.1：收藏標記——與 A/B 釘選、聽過圓點、重複徽章並存，不搶主 CTA 的琥珀。 */ .favourite-toggle` | class/mixed | 1 | 有靜態命中 |
| `.favourite-toggle.on` | class/mixed | 1 | 有靜態命中 |
| `.favourite-bar` | class/mixed | 1 | 有靜態命中 |
| `.favourite-bar label` | class/mixed | 1 | 有靜態命中 |
| `.meta-toggle.open` | class/mixed | 34 | 有靜態命中 |
| `.audio-download-button` | class/mixed | 1 | 有靜態命中 |
| `.audio-download-button:disabled` | class/mixed | 1 | 有靜態命中 |
| `.audio-menu-trigger` | class/mixed | 1 | 有靜態命中 |
| `.audio-card-menu` | class/mixed | 7 | 有靜態命中 |
| `.audio-card-menu[hidden]` | class/mixed | 7 | 有靜態命中 |
| `.audio-card-menu button` | class/mixed | 7 | 有靜態命中 |
| `.audio-card-menu button:hover` | class/mixed | 7 | 有靜態命中 |
| `.audio-card-menu button:focus-visible` | class/mixed | 7 | 有靜態命中 |
| `/* UX1.1：主 CTA 尺寸一律由「文字＋padding」決定，絕不硬套寬高，才不會被裁切或撐出工具列。 */ .candidate-card .finalize-button` | class/mixed | 10 | 有靜態命中 |
| `.duplicate-badge` | class/mixed | 2 | 有靜態命中 |
| `.pin-badge` | class/mixed | 2 | 有靜態命中 |
| `.pin-badge` | class/mixed | 2 | 有靜態命中 |
| `.waveform-shell` | class/mixed | 9 | 有靜態命中 |
| `.waveform-shell:hover` | class/mixed | 9 | 有靜態命中 |
| `.waveform-shell.dragging` | class/mixed | 12 | 有靜態命中 |
| `.waveform` | class/mixed | 20 | 有靜態命中 |
| `.waveform-playhead` | class/mixed | 4 | 有靜態命中 |
| `.waveform-time` | class/mixed | 4 | 有靜態命中 |
| `/* 中繼資料浮層：絕對定位、不擠壓相鄰卡（§1.2）。 */ .card-meta-pop` | class/mixed | 8 | 有靜態命中 |
| `.candidate-meta` | class/mixed | 2 | 有靜態命中 |
| `.candidate-meta .hash` | class/mixed | 20 | 有靜態命中 |
| `.ab-panel` | class/mixed | 1 | 有靜態命中 |
| `.ab-slot` | class/mixed | 2 | 有靜態命中 |
| `.ab-slot.filled` | class/mixed | 2 | 有靜態命中 |
| `.final-fields` | class/mixed | 9 | 有靜態命中 |
| `.final-fields label` | class/mixed | 9 | 有靜態命中 |
| `.final-fields input` | class/mixed | 9 | 有靜態命中 |
| `.final-fields textarea` | class/mixed | 9 | 有靜態命中 |
| `.final-fields textarea` | class/mixed | 9 | 有靜態命中 |
| `.final-fields input.mono` | class/mixed | 77 | 有靜態命中 |
| `.final-fields input:focus` | class/mixed | 9 | 有靜態命中 |
| `.final-fields textarea:focus` | class/mixed | 9 | 有靜態命中 |
| `.selection-save-state` | class/mixed | 2 | 有靜態命中 |
| `.selection-save-state.ok` | class/mixed | 73 | 有靜態命中 |
| `.selection-save-state.err` | class/mixed | 3 | 有靜態命中 |
| `.selection-result-list` | class/mixed | 1 | 有靜態命中 |
| `.selection-result` | class/mixed | 2 | 有靜態命中 |
| `.selection-result .status` | class/mixed | 81 | 有靜態命中 |
| `.selection-result.applied .status` | class/mixed | 84 | 有靜態命中 |
| `.selection-result.failed .status` | class/mixed | 87 | 有靜態命中 |
| `.selection-result.blocked .status` | class/mixed | 81 | 有靜態命中 |
| `.selection-result.skipped .status` | class/mixed | 87 | 有靜態命中 |
| `.shortcut-hint` | class/mixed | 1 | 有靜態命中 |
| `.shortcut-grid` | class/mixed | 2 | 有靜態命中 |
| `.shortcut-grid kbd` | class/mixed | 2 | 有靜態命中 |
| `/* UX1.1：舊版直式候選卡遺留的 width:100%／margin-top 已移除——v1.1.1 改為 72px 橫排卡後， 這條會讓「設為正式音色」撐成整張卡寬並下移，正是溢框主因；尺寸統一由上面 .candidate-card .finalize-button 決定。 */ .finalize-button.current` | class/mixed | 15 | 有靜態命中 |
| `.dialog-actions` | class/mixed | 8 | 有靜態命中 |
| `#finalize-dialog` | id | 7 | 有靜態命中 |
| `#finalize-dialog .final-fields` | id | 16 | 有靜態命中 |
| `#finalize-dialog details` | id | 7 | 有靜態命中 |
| `#finalize-dialog details > summary` | id | 7 | 有靜態命中 |
| `#finalize-dialog details .final-fields` | id | 16 | 有靜態命中 |
| `.finalize-target` | class/mixed | 1 | 有靜態命中 |
| `.audition-layout` | class/mixed | 1 | 有靜態命中 |
| `.audition-final` | class/mixed | 1 | 有靜態命中 |
| `.audition-layout` | class/mixed | 1 | 有靜態命中 |
| `.audition-sidebar` | class/mixed | 1 | 有靜態命中 |
| `.audition-final` | class/mixed | 1 | 有靜態命中 |
| `.audition-sidebar` | class/mixed | 1 | 有靜態命中 |
| `/* ===== 全站專案／角色工作樹 ===== */ #project-sidebar` | class/mixed | 18 | 有靜態命中 |
| `.project-sidebar-head` | class/mixed | 1 | 有靜態命中 |
| `.project-sidebar-head h2` | class/mixed | 1 | 有靜態命中 |
| `#btn-project-sidebar-close` | id | 2 | 有靜態命中 |
| `.project-sidebar-tools` | class/mixed | 1 | 有靜態命中 |
| `.project-search-wrap` | class/mixed | 1 | 有靜態命中 |
| `#project-tree-search` | id | 5 | 有靜態命中 |
| `#btn-project-search-clear` | id | 4 | 有靜態命中 |
| `#project-tree-scroll` | id | 1 | 有靜態命中 |
| `#project-tree` | id | 27 | 有靜態命中 |
| `.project-tree-node` | class/mixed | 7 | 有靜態命中 |
| `.project-tree-row` | class/mixed | 6 | 有靜態命中 |
| `.project-tree-row:hover` | class/mixed | 6 | 有靜態命中 |
| `.project-tree-row.selected` | class/mixed | 42 | 有靜態命中 |
| `.project-tree-row.drop-target` | class/mixed | 8 | 有靜態命中 |
| `.project-tree-toggle` | class/mixed | 3 | 有靜態命中 |
| `.project-tree-menu-button` | class/mixed | 2 | 有靜態命中 |
| `.project-tree-toggle.placeholder` | class/mixed | 6 | 有靜態命中 |
| `.project-tree-select` | class/mixed | 6 | 有靜態命中 |
| `.project-tree-row.selected .project-tree-select` | class/mixed | 48 | 有靜態命中 |
| `.project-tree-count` | class/mixed | 4 | 有靜態命中 |
| `.project-tree-pending` | class/mixed | 1 | 有靜態命中 |
| `.project-tree-children` | class/mixed | 2 | 有靜態命中 |
| `.project-character-row` | class/mixed | 1 | 有靜態命中 |
| `.project-character-row .project-tree-select` | class/mixed | 7 | 有靜態命中 |
| `.project-character-status` | class/mixed | 1 | 有靜態命中 |
| `.project-character-status.pending` | class/mixed | 10 | 有靜態命中 |
| `.project-character-status.ready` | class/mixed | 1 | 有靜態命中 |
| `.project-character-status.error` | class/mixed | 18 | 有靜態命中 |
| `.project-tree-add-character` | class/mixed | 2 | 有靜態命中 |
| `.project-tree-menu` | class/mixed | 6 | 有靜態命中 |
| `.project-tree-menu button` | class/mixed | 6 | 有靜態命中 |
| `.project-tree-section-label` | class/mixed | 1 | 有靜態命中 |
| `.project-tree-section-label button` | class/mixed | 1 | 有靜態命中 |
| `.project-tree-empty` | class/mixed | 4 | 有靜態命中 |
| `.project-tree-error` | class/mixed | 1 | 有靜態命中 |
| `.project-tree-error` | class/mixed | 1 | 有靜態命中 |
| `.project-sidebar-footer` | class/mixed | 1 | 有靜態命中 |
| `#btn-project-create` | id | 2 | 有靜態命中 |
| `#project-sidebar-resizer` | id | 5 | 有靜態命中 |
| `#project-sidebar.collapsed` | id | 18 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-head h2` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-tools` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed #project-tree-scroll` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-footer` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed #project-sidebar-resizer` | id | 23 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-head` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed #btn-project-sidebar-toggle` | id | 21 | 有靜態命中 |
| `#project-sidebar-backdrop` | id | 8 | 有靜態命中 |
| `#btn-project-sidebar-open` | id | 6 | 有靜態命中 |
| `#workspace-breadcrumb` | id | 2 | 有靜態命中 |
| `#workspace-breadcrumb` | id | 2 | 有靜態命中 |
| `#project-name-dialog` | id | 6 | 有靜態命中 |
| `#project-delete-dialog` | id | 7 | 有靜態命中 |
| `#character-move-dialog` | id | 10 | 有靜態命中 |
| `#project-name-error` | id | 4 | 有靜態命中 |
| `#project-delete-error` | id | 3 | 有靜態命中 |
| `.project-tree-name-input` | class/mixed | 2 | 有靜態命中 |
| `.project-character-row[draggable="true"]` | class/mixed | 1 | 有靜態命中 |
| `.project-character-row.dragging` | class/mixed | 4 | 有靜態命中 |
| `.project-drag-ghost` | class/mixed | 0 | 需 template／runtime 覆核 |
| `.character-move-current` | class/mixed | 1 | 有靜態命中 |
| `#character-move-search` | id | 5 | 有靜態命中 |
| `#character-move-list` | id | 3 | 有靜態命中 |
| `#character-move-list button` | id | 3 | 有靜態命中 |
| `#character-move-list button + button` | id | 3 | 有靜態命中 |
| `#character-move-list button.current` | id | 7 | 有靜態命中 |
| `#character-move-list button .spacer` | id | 17 | 有靜態命中 |
| `#character-move-error` | id | 3 | 有靜態命中 |
| `#project-sidebar` | id | 18 | 有靜態命中 |
| `#project-sidebar.open` | id | 47 | 有靜態命中 |
| `#project-sidebar.collapsed` | id | 18 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-head h2` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-tools` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed #project-tree-scroll` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-footer` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-tools` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed #project-tree-scroll` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed .project-sidebar-footer` | id | 19 | 有靜態命中 |
| `#project-sidebar.collapsed #btn-project-sidebar-toggle` | id | 21 | 有靜態命中 |
| `#btn-project-sidebar-toggle` | id | 3 | 有靜態命中 |
| `#project-sidebar-resizer` | id | 5 | 有靜態命中 |
| `#btn-project-sidebar-close` | id | 2 | 有靜態命中 |
| `#project-sidebar-backdrop.open` | id | 37 | 有靜態命中 |
| `#btn-project-sidebar-open` | id | 6 | 有靜態命中 |
| `#workspace-breadcrumb` | id | 2 | 有靜態命中 |
| `header .brand` | class/mixed | 1 | 有靜態命中 |
| `nav#workspace-tabs` | class/mixed | 1 | 有靜態命中 |
| `nav#workspace-tabs a` | class/mixed | 1 | 有靜態命中 |
| `header .spacer` | class/mixed | 14 | 有靜態命中 |
| `header #pill-comfy` | class/mixed | 7 | 有靜態命中 |
| `header #pill-job` | class/mixed | 6 | 有靜態命中 |

- Selector group 展開後筆數：555
