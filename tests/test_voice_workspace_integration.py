'''音色工作區一般／專家同步與角色生命週期的前端契約測試。'''

from __future__ import annotations

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
HTML = (ROOT_DIR / 'webui' / 'index.html').read_text(encoding='utf-8')


def test_character_sidebar_has_independent_responsive_scroll() -> None:
    '''桌面左欄需獨立捲動，窄畫面則退回單欄限制高度。'''
    for marker in (
        '.audition-sidebar {',
        'max-height: calc(100vh - 40px)',
        'overflow-y: auto',
        'min-height: 0',
        'scrollbar-gutter: stable',
        '@media (max-width: 760px)',
        'grid-template-columns: minmax(0, 1fr)',
        'max-height: min(38vh, 340px)',
    ):
        assert marker in HTML


def test_character_selection_preserves_scroll_and_supports_keyboard() -> None:
    '''重繪要保留 scrollTop，外部選取與方向鍵需把目標捲入可視區。'''
    for marker in (
        'const previousScrollTop = host.scrollTop',
        'host.scrollTop = previousScrollTop',
        'scrollIntoView({block: "nearest", inline: "nearest"})',
        'aria-pressed=',
        '["ArrowUp", "ArrowDown", "Home", "End"]',
        'selectVoicesCharacter(buttons[next].dataset.characterName',
    ):
        assert marker in HTML


def test_voice_description_uses_one_state_and_one_api_limit() -> None:
    '''一般與專家欄位都寫入 voiceDesignEditor.rows，且前端不複製上限數字。'''
    for marker in (
        'function normalizeVoiceDescription',
        'function getVoiceDescriptionLength',
        'function validateVoiceDescription',
        'voice_description_max_length',
        'voiceDesignEditor.rows[entries[0].index].voice_design_prompt = event.target.value',
        'this.rows[rowIndex][column] = this.inputStoredValue',
        'syncVoiceDesignExpertCell(entries[0].index, "voice_design_prompt"',
        'voice-description-counter-guided',
        'voice-description-counter-wizard',
    ):
        assert marker in HTML
    assert 'const VOICE_DESCRIPTION_MAX_LENGTH' not in HTML
    assert 'maxlength="1000"' not in HTML


def test_expert_toggle_does_not_fetch_or_replace_shared_rows() -> None:
    '''模式切換只重繪既有 state，不得重新抓 CSV 或清除 dirty。'''
    start = HTML.index('function onExpertToggleChange')
    end = HTML.index('$("#expert-mode-toggle")', start)
    body = HTML[start:end]
    assert 'fetch(' not in body
    assert '.load(' not in body
    assert 'setDirty(false)' not in body
    assert 'applyExpertMode()' in body


def test_character_mutation_clears_audio_state_and_preserves_other_drafts() -> None:
    '''刪角需清播放／畫廊索引，刷新時則重套其他角色 dirty 草稿。'''
    for marker in (
        'function captureDirtyEditorDrafts',
        'function removeCharacterFromDraftRows',
        'function mergeRestoredCharacterDraftRows',
        'function clearCharacterAudioState',
        'const scopeByEditor = {',
        'removedScopes: scopes',
        'const characterWillBeRemoved = (',
        'clearCharacterAudioState(character, characterDeleteState.impact, stateScopes)',
        'auditionPlayer.pause()',
        'auditionHeard.delete(path)',
        'audioCatalog.delete(path)',
        'galleryState.order = galleryState.order.filter',
        'continuousState.preloader = null',
        'loadAudition(true)',
        'loadProductionAudition(true)',
        'loadProductionPlan()',
        'restoredCharacter: payload.character_id',
    ):
        assert marker in HTML


def test_gallery_refresh_preserves_focused_design_input() -> None:
    '''候選重掃不得重建正在輸入的引導層描述 DOM。'''
    assert 'renderVoicesWorkspace({preserveDesignInput: true})' in HTML
    assert 'document.activeElement?.closest("#design-guided")' in HTML
    assert 'if (!preserveDesignInput) renderDesignZone()' in HTML


def test_expert_selection_and_profiles_sync_to_guided_surfaces() -> None:
    '''selection 可在專家層編輯，profiles 修改則立即更新一般定音狀態。'''
    for marker in (
        'data-expert-selection-column="selected_candidate_path"',
        'data-expert-selection-column="ref_text"',
        'setSelectionSaveState("等待寫入…"',
        'onChange: rows => {\n    setProfileCharacters(rows)',
        'afterSave: async editor => {\n    setProfileCharacters(editor.rows)',
    ):
        assert marker in HTML


def test_voice_design_rebump_and_generate_share_job_availability() -> None:
    '''換新版號與生成候選必須共用單一任務鎖，閒置後則立即恢復主按鈕。'''
    for marker in (
        'function currentJobBusyMessage()',
        'function syncJobActionButtons()',
        'button.disabled = !!busyMessage',
        'button.setAttribute("aria-disabled", busyMessage ? "true" : "false")',
        'const rebumpDisabled = busyMessage',
        'data-design-rebump${rebumpDisabled}',
        'if (wasActive !== isActive && typeof renderDesignZone === "function") renderDesignZone()',
        '// 明確重算主按鈕，避免換版後沿用任何過期的 disabled 狀態。',
        'syncJobActionButtons();\n    toast(`已把「${name}」換到新版號',
    ):
        assert marker in HTML


def test_character_rename_syncs_all_surfaces_and_preserves_dirty_drafts() -> None:
    '''總覽重新命名後要重載各頁，未儲存草稿、路徑收藏與選取角色同步換名。'''
    for marker in (
        'const characterLabels = new Map()',
        'function characterDisplayName(characterId)',
        'fetch("/api/character-labels")',
        '`/api/character/${encodeURIComponent(characterId)}/display-name`',
        'data-char-edit-name=',
        'function beginCharacterNameEdit(card)',
        '重新命名角色',
        'function renameCharacterDraftRows(name, rows, oldName, newName, pathMap = {})',
        'function remapCharacterPathState(pathMap = {})',
        'renamedFrom: characterId',
        'renamedTo: renamedCharacter',
        'renamedPaths: payload.path_map || {}',
        'if (voicesState.selected === characterId) voicesState.selected = renamedCharacter',
        '同步 ${changedRows} 列資料、搬移 ${Number(result.moved_audio || 0)} 個音檔',
        'renderFlow(characterFlowSnapshot)',
        'renderVoicesWorkspace({preserveDesignInput: true})',
        'refreshProductionCharacterFilter()',
        'if (logState?.loaded) renderLogTable()',
        'characterDisplayName(row.character_id)',
        '{key: "display_name", label: "角色名稱", render: renderScriptCharacterDisplay}',
        'data-character="${escapeAttr(item.character_id)}"',
        'data-character-name="${escapeAttr(item.name)}"',
        'item.name === wizardState.name || characterDisplayName(item.name) === wizardState.name',
    ):
        assert marker in HTML


def test_script_character_editor_shows_only_latest_name_and_keeps_technical_id() -> None:
    '''台詞角色欄與候選清單只顯示最新名稱，輸入與貼上仍映回既有技術 ID。'''
    for marker in (
        'this.inputDisplayValue = options.inputDisplayValue',
        'this.inputStoredValue = options.inputStoredValue',
        'function scriptCharacterIdFromInput(value, currentCharacter = "")',
        'if (currentId && characterDisplayName(currentId) === inputName) return currentId',
        'inputDisplayValue: scriptInputDisplayValue',
        'inputStoredValue: scriptInputStoredValue',
        'input.value = this.inputDisplayValue(row[column], rowIndex, column, row, this)',
    ):
        assert marker in HTML

    start = HTML.index('function renderProfileCharacterOptions()')
    end = HTML.index('async function loadProfileCharacters()', start)
    options_body = HTML[start:end]
    assert '.map(displayName => `<option value="${escapeAttr(displayName)}"></option>`)' in options_body
    assert '${escapeHtml(characterDisplayName(character))}</option>' not in options_body


def test_clone_preview_retry_keeps_previous_success_until_replacement() -> None:
    '''工作區與精靈重生新版時保留上一版，失敗不得清空可建立草稿。'''
    for marker in (
        'completedProfile: null',
        'inFlightProfile: null',
        '正在生成新版；上一版仍可試聽與完成建立。',
        'clonePreviewState.completedProfile = matchesCurrentInputs ? completedDraft : null',
        '$("#btn-from-audio-preview").textContent = "再生成一版"',
        '上一版仍可試聽與建立',
        'cloneDraft: null, cloneInFlight: null',
        'data-wizard-clone-retry data-job-type="clone_preview"',
        'async function wizardRetryClonePreview()',
        'wizardState.clonePending = completedDraft',
        '重生期間保留上一版播放器與已完成草稿',
    ):
        assert marker in HTML

    start = HTML.index('if (job.type === "clone_preview" && job.state !== "done")')
    end = HTML.index('    refreshCheck();', start)
    failure_body = HTML[start:end]
    assert 'clonePreviewState.outputPath = ""' not in failure_body
    assert 'wizardState.cloneOutput = ""' not in failure_body
