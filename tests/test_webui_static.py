'''檢查 Web UI 本機資產的離線、通用編輯器與試聽選音契約。'''

import subprocess

from webui_source import read_webui_js, read_webui_source


def test_csv_editor_features_are_embedded() -> None:
    '''通用表格所需能力必須全部留在本機前端資產。'''
    html = read_webui_source()

    expected_markers = (
        'class CsvEditor',
        'function parseClipboard',
        'data-action="add"',
        'data-action="duplicate"',
        'data-action="delete"',
        'data-action="save"',
        'beforeunload',
        'event.clipboardData',
        'method: "PUT"',
        'showErrors(payload.errors)',
        'const voiceDesignEditor = new CsvEditor',
        'function voiceDesignMetadata',
        'function voiceDesignFilenamePreview',
        'sample 編號；已生成的 wav 不會重新命名',
        'const scriptEditor = new CsvEditor',
        'btn-fill-line-ids',
        'profile-character-options',
        '生成前預估',
        'const profilesEditor = new CsvEditor',
        'data-profile-check',
        '找不到 reference wav',
        '/api/audio?path=',
        '刪除列只會修改 CSV，不會刪除任何 reference wav',
        'class="audition-layout"',
        'data-candidate-index',
        'canvas class="waveform"',
        'function drawAuditionWaveform',
        'new IntersectionObserver',
        # U1.1 一步定音：Enter 由直接寫回改為開啟定音確認框。
        'function openFinalizeDialog',
        'function confirmFinalize',
        'id="finalize-dialog"',
        'data-finalize-path',
        '"/api/selection/apply"',
        'method: "PUT"',
        '"/api/csv/voice_selection"',
        '"/api/selection/ensure"',
        'selected_candidate_path',
        'audition-shortcuts-dialog',
        'function auditionPin',
        'key === "arrowleft"',
        'key === "arrowright"',
        'key === "arrowup"',
        'key === "arrowdown"',
        'key === "enter"',
        'playAuditionCandidate',
        'function seekAuditionFromPointer',
        'data-seek-path',
        'setPointerCapture',
        'auditionPlayer.currentTime',
        'waveform-playhead',
        '點擊或拖曳以調整播放位置',
        '重複 ×',
        'candidate.hash12',
        '"/api/selection/apply"',
        'function renderSelectionResults',
        # S2：手動套用保留專家能力，並在寫入前建立可復原快照。
        'function restoreProfilesSnapshot',
        'payload.failed',
        'id="job-drawer"',
        'id="job-meter"',
        'id="job-log"',
        'id="job-pause-scroll"',
        'id="btn-cancel-job"',
        'new WebSocket',
        'function connectJobWebSocket',
        'function mergeLiveJobProgress',
        '"/api/jobs/current"',
        '"/api/jobs/current/cancel"',
        'startWebJob("voice_design", {character_ids:',
        'startWebJob("production", {character_ids:',
        'startWebJob("review")',
        '會先中斷 ComfyUI，再停止子行程',
        'id="plan-total"',
        'id="plan-skipped"',
        'id="plan-missing"',
        'id="production-plan-detail"',
        'id="production-plan-summary"',
        'function loadProductionPlan',
        '"/api/production/plan"',
        '預估以磁碟上已儲存內容為準',
        'id="log-tabs"',
        'data-log-name="voice_design_manifest"',
        'data-log-name="production_manifest"',
        'data-log-name="manifest"',
        'data-log-name="errors"',
        'id="log-character-filter"',
        'id="log-status-filter"',
        'id="log-query-filter"',
        'function loadLogs',
        'data-log-sort',
        'data-log-trace',
        '複製 traceback',
        'navigator.clipboard.writeText',
        '`/api/logs/',
        'id="settings-server"',
        'id="btn-save-settings"',
        'id="btn-settings-redetect"',
        '連線與檢查',
        'data-tools-section="engines"',
        'id="engines-list"',
        '"/api/engines"',
        '"/api/engines/active"',
        'function loadEngines',
        'function applyEngineCapabilities',
        'id="design-capability-note"',
        'id="from-audio-panel"',
        'id="from-audio-upload"',
        'id="from-audio-preview-text"',
        'id="btn-from-audio-preview"',
        'id="btn-from-audio-create"',
        'id="from-audio-preview-result"',
        '請確認你擁有此音檔的使用授權',
        'startWebJob("clone_preview"',
        '"/api/ref_audio/upload"',
        '"/api/profile/from_ref"',
        'function renderCompletedClonePreview',
        'A　文字描述設計',
        'B　上傳音檔克隆',
        'data-wizard-route="clone"',
        'id="wizard-clone-file"',
        'function wizardStartClonePreview',
        'function wizardFinalizeClone',
        'function wizardRenderClonePreview',
        'class="source-badge',
        'data-char-play-ref=',
        'data-char-replace-ref=',
        'data-char-clone-preview=',
        'data-char-open-folder=',
        'aria-haspopup="menu"',
        'event.key === "Escape"',
        'event.key === "Home"',
        'event.key === "End"',
        'function openCloneWorkspaceForCharacter',
        '`/api/audio-files?root=',
        'engine_mismatches',
        'id="appcfg-server"',
        'id="appcfg-probe-hosts"',
        'id="appcfg-upload-mode"',
        'id="appcfg-input-dir"',
        'id="btn-appcfg-save"',
        'id="btn-appcfg-test"',
        '"/api/app-config"',
        '"/api/app-config/test"',
        'id="config-hint"',
        'function loadAppConfig',
        'data-open-folder="out"',
        'data-open-folder="data"',
        'data-open-folder="logs"',
        'id="info-project-root"',
        'id="info-comfy-input"',
        'id="info-max-tokens"',
        'function loadSettings',
        '"/api/settings"',
        '"/api/os/open-folder"',
        'configuredComfyServer || detectedComfyServer',
        'run_pipeline.py review',
        'id="btn-smoke-job"',
        'data-job-type="test_one_line"',
        'id="smoke-audio"',
        'function refreshSmokePlayer',
        'out/test_one_line.wav',
        'startWebJob("test_one_line")',
        '既存檔案受不覆蓋規則保護',
        'id="production-character-filter"',
        'id="production-query-filter"',
        'id="production-duplicate-filter"',
        'id="btn-production-refresh"',
        'function loadProductionAudition',
        'function renderProductionAudition',
        '"/api/scan/production?with_hash=true"',
        'class="production-takes"',
        'id="production-unheard-filter"',
        'id="btn-continuous-play"',
        'id="continuous-status"',
        'function buildTakeCardHtml',
        'function getWaveformPeaks',
        'function playSharedPath',
        'function resetSharedAudioSource',
        'function playSharedBlobFallback',
        'URL.createObjectURL(blob)',
        'error.name !== "NotSupportedError"',
        'function toggleContinuousPlayback',
        'function focusGalleryPath',
        'class="card-meta-pop"',
        'data-meta-toggle',
        'data-gallery-window="prev"',
        'nudgeSharedPlayback',
        'seekSharedPlaybackRatio',
        'take.duplicate_count',
        'take.hash12',
        'take.path',
        'id="btn-global-shortcuts"',
        'id="global-shortcuts-dialog"',
        '鍵盤快捷鍵總表',
        # U2.1 導覽遷移：Alt 快捷改為 1~3 工作區＋0 工具抽屜。
        'Alt + 1～3',
        'Alt + 0',
        'id="tools-drawer"',
        'id="btn-tools-drawer"',
        'data-tools-section="connection"',
        'data-tools-section="logs"',
        'const LEGACY_TABS',
        'const TAB_SHORTCUTS',
        'function keyboardInputActive',
        'function openGlobalShortcuts',
        'event.key === "Escape"',
        'location.hash = TAB_SHORTCUTS',
        'function setCharacterWallFocus',
        'function moveCharacterWallFocus',
        'event.key === "Delete"',
        'event.key === "ContextMenu"',
        'Shift + F10',
        '精靈 B 路',
    )
    for marker in expected_markers:
        assert marker in html


def test_destructive_actions_do_not_use_browser_confirm() -> None:
    '''S2：破壞性動作不得再使用零復原路徑的瀏覽器 confirm。'''
    html = read_webui_source()

    assert 'confirm(' not in html
    assert 'function restoreProfilesSnapshot' in html
    assert '剛才未儲存的變更可復原' in html
    assert 'data-trash-purge' in html
    assert 'id="trash-clear-dialog"' in html
    assert 'id="character-delete-dialog"' in html


def test_s0_selected_information_architecture_is_applied() -> None:
    '''S0：六組工具、重複新增入口與展開式預估依裁決完成收斂。'''
    html = read_webui_source()
    tabs = html.split('id="tools-drawer-tabs"', 1)[1].split('</div>', 1)[0]

    assert tabs.count('data-tools-section=') == 4
    assert 'data-tools-section="check"' not in html
    assert 'data-tools-section="constants"' not in html
    assert 'btn-add-character-side' not in html
    assert 'role="tablist" aria-label="紀錄類型"' in html
    assert 'id="production-plan-details"' in html
    assert '角色驗貨：先克隆試聽' in html
    assert '系統診斷：確認生成管線可用' in html


def test_webui_keeps_offline_resource_rule() -> None:
    '''前端不得因新增元件而引用外網資源。'''
    html = read_webui_source().lower()

    assert 'cdn' not in html
    assert 'googleapis' not in html
    assert 'http://' not in html
    assert 'https://' not in html


def test_visual_contract_and_finished_empty_states() -> None:
    '''T5.1 必須保留 design tokens、完整鍵盤焦點與可行動的繁中狀態文案。'''
    html = read_webui_source()

    for token in (
        '--bg: #14181D', '--panel: #1C2229', '--line: #2A323B',
        '--ink: #E8ECF0', '--ink-dim: #97A3AD', '--accent: #F0A63C',
        '--ok: #46B37E', '--warn: #D9A036', '--err: #E5484D',
    ):
        assert token in html
    for focus_target in (
        'input:focus-visible', 'textarea:focus-visible', 'select:focus-visible',
        'summary:focus-visible', 'audio:focus-visible',
    ):
        assert focus_target in html
    assert '@media (prefers-reduced-motion: reduce)' in html
    assert '此分頁將於 Phase' not in html
    assert '尚無正式成品' in html
    assert '沒有符合條件的成品' in html
    assert '成品掃描失敗' in html


def test_performance_contract_uses_virtual_window_lazy_waveforms_and_page_cache() -> None:
    '''T5.3 必須限制大型候選 DOM，並以懶載入、loaded 快取及手動刷新控成本。'''
    html = read_webui_source()

    assert 'const CANDIDATE_VIRTUAL_THRESHOLD = 200' in html
    assert 'const CANDIDATE_WINDOW_SIZE = 60' in html
    assert 'function auditionCandidateWindow' in html
    assert 'candidates.slice(candidateWindow.start, candidateWindow.end)' in html
    assert 'data-candidate-window="prev"' in html
    assert 'data-candidate-window="next"' in html
    assert 'new IntersectionObserver' in html
    assert 'auditionState.loaded && !force' in html
    assert 'productionAuditionState.loaded && !force' in html
    assert 'loadAudition(true)' in html
    assert 'loadProductionAudition(true)' in html

    function_source = 'function auditionCandidateWindow' + html.split(
        'function auditionCandidateWindow', 1
    )[1].split('\n\nfunction renderAudition', 1)[0]
    node_source = f'''
const CANDIDATE_VIRTUAL_THRESHOLD = 200;
const CANDIDATE_WINDOW_SIZE = 60;
const auditionState = {{candidateIndex: 0}};
{function_source}
let result = auditionCandidateWindow(Array(200));
if (result.virtual || result.start !== 0 || result.end !== 200) process.exit(1);
result = auditionCandidateWindow(Array(201));
if (!result.virtual || result.start !== 0 || result.end !== 60) process.exit(2);
auditionState.candidateIndex = 200;
result = auditionCandidateWindow(Array(201));
if (!result.virtual || result.start !== 180 || result.end !== 201) process.exit(3);
'''
    result = subprocess.run(
        ['node', '-'], input=node_source.encode('utf-8'), capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


def test_javascript_assets_have_valid_combined_syntax() -> None:
    '''依載入順序把腳本交給 Node 語法檢查，避免瀏覽器載入後整頁失效。'''
    script = read_webui_js()

    result = subprocess.run(
        ['node', '--check', '-'],
        input=script.encode('utf-8'),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


def test_workspace_context_is_single_persisted_cross_tab_selection() -> None:
    '''專案與角色選取集中於同一上下文，切換頁簽不建立各自的選取來源。'''
    html = read_webui_source()

    for marker in (
        'const workspaceContext = {',
        'function workspaceContextPayload()',
        'function reconcileWorkspaceContext()',
        'function selectWorkspaceProject(',
        'function selectWorkspaceCharacter(',
        'function applyWorkspaceContextToSurfaces()',
        'workspace_context: workspaceContextPayload()',
        'selectWorkspaceCharacter(name, {apply: false})',
        'selectWorkspaceCharacter(characterId, {apply: false})',
        '.then(() => loadProjects())',
    ):
        assert marker in html

    # 所有設定寫入都必須經同一組 payload，避免其他設定頁面洗掉工作上下文。
    assert html.count('fetch("/api/settings"') == 5
    assert html.count('body: JSON.stringify(currentSettingsPayload(') == 4


def test_d3_single_audio_trash_actions_are_shared_and_keyboard_safe() -> None:
    '''D3 的候選、畫廊與行內卡共用回收 API，Del 不攔截輸入欄位。'''
    html = read_webui_source()

    for marker in (
        'function audioTrashMenuHtml',
        'data-audio-trash-path=',
        'async function trashAudioPath',
        'fetch("/api/audio/trash"',
        'async function restoreSingleAudio',
        'JSON.stringify({paths: [path]})',
        'event.key !== "Delete"',
        '["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)',
        'trashAudioPath(galleryState.focusPath)',
        'trashAudioPath(currentAuditionCandidate()?.path || "")',
    ):
        assert marker in html


def test_production_gallery_has_single_file_download_with_safe_fallback() -> None:
    '''台詞畫廊下載需具備儲存選擇器、一般下載、取消與防連點標記。'''
    html = read_webui_source()

    for marker in (
        'function audioDownloadButtonHtml',
        'data-audio-download-path=',
        'title="下載 ${escapeAttr(name)}"',
        'aria-label="下載 ${escapeAttr(name)}"',
        'download: true',
        'async function downloadAudioPath',
        'window.showSaveFilePicker',
        'error?.name === "AbortError"',
        'fetch(`/api/audio/download?path=${encodeURIComponent(path)}`)',
        'URL.createObjectURL(blob)',
        'URL.revokeObjectURL(objectUrl)',
        'if (!path || downloadInFlight.has(path)) return',
        'button.textContent = "準備下載…"',
        'event.stopPropagation()',
        'event.target.closest("[data-audio-download-path]")',
    ):
        assert marker in html


def test_production_gallery_download_browser_behaviors() -> None:
    '''以 Node 模擬取消、fallback、儲存寫入與同檔防連點，不需真的開瀏覽器。'''
    html = read_webui_source()
    download_source = 'const AUDIO_DOWNLOAD_TYPES' + html.split(
        'const AUDIO_DOWNLOAD_TYPES',
        1,
    )[1].split('async function refreshAudioSurfaces', 1)[0]
    checks = r'''
let pickerCalls = 0;
let fetchCalls = 0;
let anchorClicks = 0;
let revoked = 0;
let writtenBlob = null;
const toastEvents = [];
global.toast = (...args) => toastEvents.push(args);
const response = {
  ok: true,
  status: 200,
  headers: {get: name => name === "content-disposition" ? "attachment; filename*=utf-8''%E4%B8%AD%E6%96%87.wav" : ""},
  blob: async () => ({kind: "blob"}),
  json: async () => ({}),
};
global.fetch = async () => { fetchCalls += 1; return response; };
global.document = {
  createElement: () => ({download: "", hidden: false, click: () => { anchorClicks += 1; }, remove: () => {}}),
  body: {append: () => {}},
};
global.window = {
  URL: {
    createObjectURL: () => "blob:test",
    revokeObjectURL: () => { revoked += 1; },
  },
  setTimeout: callback => callback(),
};
global.URL = window.URL;
const button = () => ({
  textContent: "下載",
  disabled: false,
  setAttribute: () => {},
  removeAttribute: () => {},
});

(async () => {
  if (safeDownloadFilename("資料夾/日本語 (A)_01.flac") !== "日本語 (A)_01.flac") throw new Error("Unicode 檔名未保留");
  if (safeDownloadFilename("CON.wav") !== "_CON.wav") throw new Error("Windows 保留名未處理");
  if (safeDownloadFilename("bad:name") !== "bad_name.wav") throw new Error("不合法字元或缺副檔名未處理");
  if (Array.from(safeDownloadFilename("長".repeat(220) + ".wav")).length > 180) throw new Error("過長檔名未截短");

  window.showSaveFilePicker = async () => {
    pickerCalls += 1;
    const error = new Error("cancel");
    error.name = "AbortError";
    throw error;
  };
  const cancelButton = button();
  await downloadAudioPath("out/production/A/cancel.wav", "cancel.wav", cancelButton);
  if (fetchCalls !== 0 || toastEvents.length !== 0 || cancelButton.disabled) throw new Error("取消不應請求、報錯或留下停用狀態");

  delete window.showSaveFilePicker;
  const fallbackButton = button();
  await downloadAudioPath("out/production/A/fallback.wav", "fallback.wav", fallbackButton);
  if (fetchCalls !== 1 || anchorClicks !== 1 || revoked !== 1) throw new Error("一般下載 fallback 未完成或未釋放 URL");
  if (!toastEvents.at(-1)?.[0].includes("中文.wav")) throw new Error("fallback 未採用後端原始檔名");

  window.showSaveFilePicker = async () => ({
    name: "picked.wav",
    createWritable: async () => ({
      write: async blob => { writtenBlob = blob; },
      close: async () => {},
      abort: async () => {},
    }),
  });
  await downloadAudioPath("out/production/A/picked.wav", "picked.wav", button());
  if (fetchCalls !== 2 || writtenBlob?.kind !== "blob") throw new Error("選定位置後未寫入 Blob");

  let rejectPicker;
  pickerCalls = 0;
  window.showSaveFilePicker = () => {
    pickerCalls += 1;
    return new Promise((_resolve, reject) => { rejectPicker = reject; });
  };
  const first = downloadAudioPath("out/production/A/rapid.wav", "rapid.wav", button());
  const second = downloadAudioPath("out/production/A/rapid.wav", "rapid.wav", button());
  await Promise.resolve();
  if (pickerCalls !== 1) throw new Error("快速連點產生重複請求");
  const abort = new Error("cancel");
  abort.name = "AbortError";
  rejectPicker(abort);
  await Promise.all([first, second]);

  delete window.showSaveFilePicker;
  global.fetch = async () => { throw new Error("offline"); };
  await downloadAudioPath("out/production/A/offline.wav", "offline.wav", button());
  if (!toastEvents.at(-1)?.[0].includes("無法連線至下載服務")) throw new Error("後端離線未轉成可理解訊息");

  global.fetch = async () => ({...response, blob: async () => { throw new Error("blob failed"); }});
  await downloadAudioPath("out/production/A/blob.wav", "blob.wav", button());
  if (!toastEvents.at(-1)?.[0].includes("無法讀取下載內容")) throw new Error("Blob 失敗未轉成可理解訊息");

  for (const [status, expected] of [
    [403, "此檔案不在允許的成品目錄內"],
    [404, "這個 take 已不存在，請重新整理成品"],
    [409, "這個 take 已移至回收站，無法下載"],
  ]) {
    global.fetch = async () => ({ok: false, status, json: async () => ({message: "D:\\\\secret\\\\server.wav"})});
    await downloadAudioPath(`out/production/A/error-${status}.wav`, `error-${status}.wav`, button());
    if (!toastEvents.at(-1)?.[0].includes(expected)) throw new Error(`${status} 未轉成一致的安全訊息`);
    if (toastEvents.at(-1)?.[0].includes("secret")) throw new Error(`${status} 洩漏後端路徑`);
  }
})().catch(error => {
  console.error(error.stack || error.message);
  process.exitCode = 1;
});
'''
    result = subprocess.run(
        ['node', '-'],
        input=f'{download_source}\n{checks}'.encode('utf-8'),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


def test_inline_takes_reuse_gallery_download_render_and_delegation() -> None:
    '''行內 take 必須啟用同一張下載卡，且全頁只能有一個下載事件委派。'''
    html = read_webui_source()
    inline_source = 'async function toggleInlineTakes' + html.split(
        'async function toggleInlineTakes',
        1,
    )[1].split('// 常駐預估', 1)[0]

    assert 'takes.map(take => buildTakeCardHtml(take, {' in inline_source
    assert 'download: true,' in inline_source
    assert 'selectionScope: `lines:inline:${lineId}`' in inline_source
    assert html.count(
        'const downloadButton = event.target.closest("[data-audio-download-path]");'
    ) == 1
    assert 'event.preventDefault();\n    event.stopPropagation();' in html
    assert html.count(
        'event.target.closest("[data-audio-download-path], [data-audio-menu-trigger], .audio-card-menu")'
    ) >= 2
    assert 'if (event.target.closest("[data-audio-download-path]")) return;' in html
    download_source = 'async function downloadAudioPath' + html.split(
        'async function downloadAudioPath',
        1,
    )[1].split('async function refreshAudioSurfaces', 1)[0]
    for forbidden in ('playSharedPath(', 'auditionHeard.add(', 'galleryState.', 'continuousState.'):
        assert forbidden not in download_source


def test_inline_take_download_buttons_keep_stable_paths_across_renders() -> None:
    '''一筆／多筆行內卡都應依 take.path 產生按鈕，重繪不累積狀態且已移除卡不下載。'''
    html = read_webui_source()
    card_source = 'function buildTakeCardHtml' + html.split(
        'function buildTakeCardHtml',
        1,
    )[1].split('function filteredGalleryRows', 1)[0]
    checks = r'''
global.escapeAttr = value => String(value);
global.escapeHtml = value => String(value);
global.formatAuditionTime = value => String(value);
global.auditionState = {playingPath: ""};
global.auditionHeard = new Set();
global.audioSelectionAttributes = item => `data-audio-selectable="true" data-audio-selection-path="${item.path}"`;
global.audioSelectionProtectionBadge = () => "";

const takes = [1, 2, 3].map(number => ({
  line_id: "L001",
  character_id: "角色甲",
  take_number: number,
  path: `out/production/角色甲/L001_take${number}.wav`,
  name: `L001_take${number}.wav`,
  duration: number,
  sample_rate: 24000,
  channels: 1,
  frames: 24000 * number,
  sha256: `hash-${number}`,
  hash12: `hash-${number}`,
}));
const snapshot = JSON.stringify(takes);
const render = items => items.map(item => buildTakeCardHtml(item, {download: true})).join("");
const one = render(takes.slice(0, 1));
if ((one.match(/data-audio-download-path=/g) || []).length !== 1) throw new Error("單一 take 下載按鈕數錯誤");
const three = render(takes);
if ((three.match(/data-audio-download-path=/g) || []).length !== 3) throw new Error("三個 takes 未各自產生下載按鈕");
for (const take of takes) {
  if (!three.includes(`data-audio-download-path="${take.path}"`)) throw new Error(`path 對應錯誤：${take.path}`);
}
if (render(takes) !== three) throw new Error("重新 render 結果不穩定");
if (JSON.stringify(takes) !== snapshot) throw new Error("render 修改了 audio item");
const removed = buildTakeCardHtml({...takes[0], removed_state: "trash", removed_label: "已移除（回收站）"}, {download: true});
if (removed.includes("data-audio-download-path")) throw new Error("已移除 take 仍顯示下載按鈕");
const mapped = buildTakeCardHtml({
  ...takes[0], mapping_status: "current_text_exact", mapping_label: "自動對應",
  source_line_id: "OLD", current_line_id: "L001",
}, {download: true});
if (!mapped.includes("自動對應・原 OLD")) throw new Error("自動對應 take 未顯示原始 line_id");
const historical = buildTakeCardHtml({
  ...takes[0], line_id: "OLD", mapping_status: "historical_manifest",
  mapping_label: "歷史台詞", source_line_id: "OLD", current_line_id: "",
}, {download: true});
if (!historical.includes("歷史台詞")) throw new Error("歷史 take 未顯示安全狀態");
'''
    result = subprocess.run(
        ['node', '-'],
        input=f'{card_source}\n{checks}'.encode('utf-8'),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


def test_gallery_explains_manifest_mapping_instead_of_generic_missing_text() -> None:
    '''畫廊需呈現自動、推定、歷史與歧義狀態，只有真缺資料才說無紀錄。'''
    html = read_webui_source()

    for marker in (
        'function productionMappingBadgeHtml',
        'current_text_exact: "由生成紀錄中的角色與完整台詞唯一對應到目前表格。"',
        'current_text_inferred: "角色相同，且忽略大小寫與標點後只有一筆候選；請確認語意與情緒。"',
        'historical_manifest: "此音檔有生成紀錄，但目前台詞表已沒有可安全關聯的列。"',
        'ambiguous: "目前台詞表有多筆相同候選，系統未自動猜測。"',
        '找不到 script 或 production manifest 的對應資料。',
    ):
        assert marker in html
    assert '找不到對應台詞；請檢查 script.csv。' not in html


def test_d4_trash_panel_has_safe_restore_purge_clear_and_cleanup_controls() -> None:
    '''D4 面板需完整呈現容量、明細、還原、雙確認永久刪除與自動清理設定。'''
    html = read_webui_source()

    for marker in (
        'id="trash-panel"',
        'id="trash-total-size"',
        'id="trash-list"',
        'data-trash-restore=',
        'data-trash-purge=',
        '請再按一次永久刪除',
        'id="trash-clear-dialog"',
        'id="trash-clear-confirmation"',
        'event.target.value !== "清空"',
        'fetch("/api/trash/clear"',
        'id="trash-auto-cleanup-enabled"',
        'id="trash-auto-cleanup-days"',
        'trash_auto_cleanup: {...trashCleanupSettings}',
        'if (section === "maintenance") loadTrash()',
    ):
        assert marker in html


def test_d5_removed_audio_uses_status_labels_without_trash_playback() -> None:
    '''D5 僅呈現可還原的回收站狀態，重新整理須讓已清空歷史失效。'''
    html = read_webui_source()

    for marker in (
        'take.removed_state',
        'class="candidate-card take-card removed-audio-card"',
        'escapeHtml(take.removed_label)',
        'row._file_state !== "available"',
        'escapeHtml(row._file_status)',
        'payload.removed_count',
        'take => !take.removed_state',
        'function invalidateClearedAudioHistory()',
        'async function refreshProductionAudioHistory()',
        '$("#btn-production-refresh").addEventListener("click", refreshProductionAudioHistory)',
        'logState.loaded = false',
    ):
        assert marker in html
    assert html.count('invalidateClearedAudioHistory();') == 3


def test_cleared_audio_refresh_invalidates_gallery_inline_and_logs() -> None:
    '''畫廊重新整理須清除行內舊列，並同時失效 production 與紀錄快取。'''
    javascript = read_webui_js()
    start = javascript.index('function invalidateClearedAudioHistory()')
    end = javascript.index('\nfunction audioMutationPaths', start)
    function_source = javascript[start:end]
    checks = f'''
const removed = [];
const inlineRows = [1, 2].map(value => ({{remove: () => removed.push(value)}}));
const document = {{querySelectorAll: selector => selector === ".inline-takes-row" ? inlineRows : []}};
const audioSelection = {{scopeId: "lines:inline:S01"}};
let selectionClears = 0;
function clearAudioSelection() {{ selectionClears += 1; }}
const productionAuditionState = {{loaded: true}};
const logState = {{loaded: true}};
const forcedLoads = [];
async function loadProductionAudition(force) {{ forcedLoads.push(force); }}
{function_source}
(async () => {{
  await refreshProductionAudioHistory();
  if (removed.length !== 2) throw new Error("行內 take 舊列未清除");
  if (selectionClears !== 1) throw new Error("行內多選狀態未清除");
  if (productionAuditionState.loaded || logState.loaded) throw new Error("快取未失效");
  if (forcedLoads.length !== 1 || forcedLoads[0] !== true) throw new Error("未強制重載畫廊");
}})().catch(error => {{ console.error(error); process.exit(1); }});
'''
    result = subprocess.run(
        ['node', '-'], input=checks.encode('utf-8'), capture_output=True, check=False,
    )

    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


def test_flow_signal_bar_renders_actual_fraction_and_clone_route() -> None:
    '''流程訊號條需以六格呈現實際分數，並區分缺檔與免選音的克隆路徑。'''
    html = read_webui_source()

    for marker in (
        'function flowLitSegments(completed, total)',
        'Math.ceil(safeCompleted * FLOW_METER_SEGMENTS / safeTotal)',
        'class="seg${index < lit ? " lit" : ""}"',
        'role="progressbar"',
        'c.candidate_completed',
        'c.production_completed',
        '${candidateCompleted} / ${candidateTarget} 候選',
        '${productionCompleted} / ${productionTarget} take',
        '"選音檔缺檔"',
        '"克隆免選音"',
        'openCloneWorkspaceForCharacter(characterId)',
    ):
        assert marker in html


def test_flow_signal_segment_math_matches_six_led_meter() -> None:
    '''六格 LED 的 0%、部分與完成狀態需精確映射，超額成品不得溢出。'''
    html = read_webui_source()
    start = html.index('const FLOW_METER_SEGMENTS = 6;')
    end = html.index('function stageCell(', start)
    source = html[start:end]
    checks = '''
if (flowLitSegments(0, 6) !== 0) process.exit(1);
if (flowLitSegments(1, 6) !== 1) process.exit(2);
if (flowLitSegments(3, 6) !== 3) process.exit(3);
if (flowLitSegments(6, 6) !== 6) process.exit(4);
if (flowLitSegments(99, 6) !== 6) process.exit(5);
'''
    result = subprocess.run(
        ['node', '-'],
        input=f'{source}\n{checks}'.encode('utf-8'),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
