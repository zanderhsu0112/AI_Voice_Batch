'''檢查單檔 Web UI 的離線、通用編輯器與試聽選音契約。'''

import subprocess
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT_DIR / 'webui' / 'index.html'


def test_csv_editor_features_are_embedded() -> None:
    '''通用表格所需能力必須全部留在單檔 HTML。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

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
        'startWebJob("voice_design")',
        'startWebJob("production")',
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
    html = INDEX_HTML.read_text(encoding='utf-8')

    assert 'confirm(' not in html
    assert 'function restoreProfilesSnapshot' in html
    assert '剛才未儲存的變更可復原' in html
    assert 'data-trash-purge' in html
    assert 'id="trash-clear-dialog"' in html
    assert 'id="character-delete-dialog"' in html


def test_s0_selected_information_architecture_is_applied() -> None:
    '''S0：六組工具、重複新增入口與展開式預估依裁決完成收斂。'''
    html = INDEX_HTML.read_text(encoding='utf-8')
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
    html = INDEX_HTML.read_text(encoding='utf-8').lower()

    assert 'cdn' not in html
    assert 'googleapis' not in html
    assert 'http://' not in html
    assert 'https://' not in html


def test_visual_contract_and_finished_empty_states() -> None:
    '''T5.1 必須保留 design tokens、完整鍵盤焦點與可行動的繁中狀態文案。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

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
    html = INDEX_HTML.read_text(encoding='utf-8')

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


def test_embedded_javascript_has_valid_syntax() -> None:
    '''把單檔內嵌程式交給 Node 語法檢查，避免瀏覽器載入後整頁失效。'''
    html = INDEX_HTML.read_text(encoding='utf-8')
    script = html.split('<script>', 1)[1].split('</script>', 1)[0]

    result = subprocess.run(
        ['node', '--check', '-'],
        input=script.encode('utf-8'),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


def test_d3_single_audio_trash_actions_are_shared_and_keyboard_safe() -> None:
    '''D3 的候選、畫廊與行內卡共用回收 API，Del 不攔截輸入欄位。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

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


def test_d4_trash_panel_has_safe_restore_purge_clear_and_cleanup_controls() -> None:
    '''D4 面板需完整呈現容量、明細、還原、雙確認永久刪除與自動清理設定。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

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
    '''D5 紀錄與畫廊以不可播放狀態卡呈現回收站／已清空歷史。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

    for marker in (
        'take.removed_state',
        'class="candidate-card take-card removed-audio-card"',
        'escapeHtml(take.removed_label)',
        'row._file_state !== "available"',
        'escapeHtml(row._file_status)',
        'payload.removed_count',
        'take => !take.removed_state',
    ):
        assert marker in html
