
/* ===== 試聽選音分頁 ===== */
const auditionState = {
  groups: [], selectionRows: [], characterIndex: 0, sampleIndex: 0, candidateIndex: 0,
  pins: {A: null, B: null}, loaded: false, loading: false, saveTimer: null,
  revision: 0, saveQueue: Promise.resolve(), playingPath: "", audioPath: "",
  pendingSeek: null, pendingCharacter: "", requestId: 0,
};
const CANDIDATE_VIRTUAL_THRESHOLD = 200;
const CANDIDATE_WINDOW_SIZE = 60;
const auditionPlayer = new Audio();
auditionPlayer.preload = "metadata";
let sharedAudioLoadedPath = "";
let sharedAudioObjectUrl = "";
// 聽過標記（§2.6）：本次瀏覽聽過的候選加小圓點。
// UX6.1：候選收藏標記。存在 localStorage（非 webui_config.json）——標記是逐檔案、數量可成長到數百，
// 而 settings store 明確走「小而受驗證」的路線（連情緒清單都設上限），不宜塞入無界路徑清單；
// 且此處只是挑選過程的暫記，不影響生成、選音或 apply。
const FAVOURITE_STORAGE_KEY = "avbCandidateFavourites";
const auditionFavourites = new Set(readStoredFavourites());
let favouritesOnly = false;

function readStoredFavourites() {
  try {
    const raw = JSON.parse(localStorage.getItem(FAVOURITE_STORAGE_KEY) || "[]");
    return Array.isArray(raw) ? raw.filter(item => typeof item === "string") : [];
  } catch (error) {
    return [];
  }
}

function persistFavourites() {
  try {
    localStorage.setItem(FAVOURITE_STORAGE_KEY, JSON.stringify(Array.from(auditionFavourites)));
  } catch (error) {
    // 收藏記憶失敗不影響挑選流程，靜默略過。
  }
}

function toggleCandidateFavourite(path) {
  if (!path) return;
  if (auditionFavourites.has(path)) auditionFavourites.delete(path);
  else auditionFavourites.add(path);
  persistFavourites();
  renderAudition();
}

const auditionHeard = new Set();

function markCandidateHeard(path) {
  if (!path || auditionHeard.has(path)) return;
  auditionHeard.add(path);
  document.querySelectorAll(`[data-candidate-path="${CSS.escape(path)}"], [data-take-path="${CSS.escape(path)}"]`).forEach(card => {
    card.classList.add("heard");
  });
  updateContinuousStatus();
}

function currentAuditionCharacter() {
  return auditionState.groups[auditionState.characterIndex] || null;
}

function auditionSamples(group = currentAuditionCharacter()) {
  if (!group) return [];
  return group.voices.flatMap(voice => voice.samples.map(sample => ({...sample, voice_id: voice.voice_id})));
}

function currentAuditionSample() {
  return auditionSamples()[auditionState.sampleIndex] || null;
}

function currentAuditionCandidate() {
  return currentAuditionSample()?.candidates[auditionState.candidateIndex] || null;
}

function selectionFor(characterId) {
  return auditionState.selectionRows.find(row => row.character_id === characterId) || null;
}

// 共用試聽元件（G1）：所有場景把可播放項目登錄進 audioCatalog，
// 播放核心與播放頭更新據此取得 duration／name，與場景解耦。
const audioCatalog = new Map();

function registerAudioItems(items) {
  for (const item of items) {
    if (item?.path) audioCatalog.set(item.path, item);
  }
}

function itemForPath(path) {
  for (const group of auditionState.groups) {
    for (const sample of auditionSamples(group)) {
      const match = sample.candidates.find(candidate => candidate.path === path);
      if (match) return match;
    }
  }
  return audioCatalog.get(path) || null;
}

async function fetchSelectionRows() {
  let response = await fetch("/api/selection/ensure", {method: "POST"});
  if (!response.ok) response = await fetch("/api/csv/voice_selection");
  if (!response.ok) throw new Error(`選音表 HTTP ${response.status}`);
  const payload = await response.json();
  return Array.isArray(payload.rows) ? payload.rows : [];
}

function gotoAuditionCharacter(characterId) {
  auditionState.pendingCharacter = characterId || "";
  location.hash = "voices";
  setTimeout(() => $("#voices-audition-zone")?.scrollIntoView({block: "start"}), 80);
  if (auditionState.loaded) focusPendingAuditionCharacter();
}

function focusPendingAuditionCharacter() {
  if (!auditionState.pendingCharacter) return;
  const name = auditionState.pendingCharacter;
  auditionState.pendingCharacter = "";
  selectVoicesCharacter(name);
}

async function loadAudition(force = false) {
  if (auditionState.loading && !force) return;
  if (auditionState.loaded && !force) {
    focusPendingAuditionCharacter();
    return;
  }
  const requestId = ++auditionState.requestId;
  const firstLoad = !auditionState.loaded;
  auditionState.loading = true;
  $("#btn-apply-selection").disabled = true;
  if (firstLoad) {
    $("#audition-loading").hidden = false;
    $("#audition-layout").hidden = true;
  }
  try {
    const [scanResponse, selectionRows] = await Promise.all([
      fetch("/api/scan/candidates?with_hash=true"),
      fetchSelectionRows(),
    ]);
    if (!scanResponse.ok) throw new Error(`候選掃描 HTTP ${scanResponse.status}`);
    const scan = await scanResponse.json();
    if (requestId !== auditionState.requestId) return;
    auditionState.groups = scan.groups || [];
    auditionState.selectionRows = selectionRows;
    auditionState.loaded = true;
    if (auditionState.pendingCharacter) {
      voicesState.selected = auditionState.pendingCharacter;
      auditionState.pendingCharacter = "";
    }
    renderVoicesWorkspace({preserveDesignInput: true});
    $("#btn-apply-selection").disabled = false;
  } catch (error) {
    if (requestId !== auditionState.requestId) return;
    $("#audition-loading").innerHTML = `<span class="dim">載入失敗：${escapeHtml(error.message)}</span>`;
    toast(`載入候選音檔失敗：${error.message}`, "err", 6000);
  } finally {
    if (requestId === auditionState.requestId) auditionState.loading = false;
  }
}

function positionOnSavedSelection() {
  const group = currentAuditionCharacter();
  const selectedPath = selectionFor(group?.character_id)?.selected_candidate_path || "";
  const samples = auditionSamples(group);
  let sampleIndex = 0;
  let candidateIndex = 0;
  samples.some((sample, index) => {
    const found = sample.candidates.findIndex(candidate => candidate.path === selectedPath);
    if (found < 0) return false;
    sampleIndex = index;
    candidateIndex = found;
    return true;
  });
  auditionState.sampleIndex = sampleIndex;
  auditionState.candidateIndex = candidateIndex;
}

/* ===== 音色工作區：角色為中心的三段式（U2.3）===== */
const voicesState = {selected: ""};

function voicesCharacterList() {
  // 角色來源＝音色設計表 ∪ 掃描到的候選 ∪ 已定音 profile（保序）。
  const names = [];
  voiceDesignMetadata(voiceDesignEditor.rows || []).forEach(meta => {
    if (meta.character_id && !names.includes(meta.character_id)) names.push(meta.character_id);
  });
  auditionState.groups.forEach(group => {
    if (!names.includes(group.character_id)) names.push(group.character_id);
  });
  profileCharacters.forEach(name => {
    if (!names.includes(name)) names.push(name);
  });
  const allowed = projectTreeState.loaded
    ? new Set(workspaceActiveCharacterIds())
    : null;
  const counts = new Map(auditionState.groups.map(group => [group.character_id, group.candidate_count]));
  return names
    .filter(name => !allowed || allowed.has(name))
    .map(name => ({
    name,
    candidates: counts.get(name) || 0,
    finalized: profileCharacters.has(name),
    source: profileSources.get(name) || "",
  }));
}

function renderVoicesCharacters(list, ensureSelectedVisible = false) {
  const host = $("#audition-characters");
  const previousScrollTop = host.scrollTop;
  const focusedName = document.activeElement?.closest("[data-character-name]")?.dataset.characterName || "";
  host.innerHTML = list.length ? list.map(item => `
    <button type="button" class="character-button${item.name === voicesState.selected ? " active" : ""}" data-character-name="${escapeAttr(item.name)}"
      aria-pressed="${item.name === voicesState.selected}" tabindex="${item.name === voicesState.selected ? "0" : "-1"}"
      title="${escapeAttr(characterNameTitle(item.name))}">
      <span class="mono">${escapeHtml(characterDisplayName(item.name))}</span><span class="count">${item.candidates}</span>
      ${item.source ? `<span class="source-badge ${item.source === "upload" ? "upload" : ""}">${item.source === "upload" ? "克隆" : "設計"}</span>` : ""}
      <span class="selection-state${item.finalized ? " done" : ""}">${item.finalized ? "已定音 ✓" : (item.candidates ? "待選音" : "未設計")}</span>
    </button>`).join("") : '<div class="dim">還沒有角色。<button type="button" data-voices-overview>前往總覽</button></div>';
  host.scrollTop = previousScrollTop;
  const selected = host.querySelector(`[data-character-name="${CSS.escape(voicesState.selected)}"]`);
  if (ensureSelectedVisible) selected?.scrollIntoView({block: "nearest", inline: "nearest"});
  if (focusedName) {
    host.querySelector(`[data-character-name="${CSS.escape(focusedName)}"]`)?.focus({preventScroll: true});
  }
  host.querySelector("[data-voices-overview]")?.addEventListener("click", () => { location.hash = "overview"; });
}

function selectVoicesCharacter(name, options = {}) {
  voicesState.selected = name;
  if (options.syncWorkspace !== false) {
    selectWorkspaceCharacter(name, {apply: false});
  }
  auditionState.pins = {A: null, B: null};
  auditionState.characterIndex = auditionState.groups.findIndex(group => group.character_id === name);
  auditionState.sampleIndex = 0;
  auditionState.candidateIndex = 0;
  positionOnSavedSelection();
  renderVoicesWorkspace({ensureSelectedVisible: options.ensureVisible !== false});
}

function renderVoicesWorkspace(options = {}) {
  const list = voicesCharacterList();
  if (!voicesState.selected || !list.some(item => item.name === voicesState.selected)) {
    voicesState.selected = workspaceContext.selectedCharacterId
      && list.some(item => item.name === workspaceContext.selectedCharacterId)
        ? workspaceContext.selectedCharacterId
        : "";
  }
  auditionState.characterIndex = auditionState.groups.findIndex(group => group.character_id === voicesState.selected);
  renderVoicesCharacters(list, !!options.ensureSelectedVisible);
  const preserveDesignInput = options.preserveDesignInput
    && document.activeElement?.closest("#design-guided")
    && list.some(item => item.name === voicesState.selected);
  if (!preserveDesignInput) renderDesignZone();
  renderFinalizedBar();
  renderSelectionView();
  renderAudition();
}

/* ===== ① 設計區：以角色為單位編輯 voice_design（落盤仍為留空沿用格式）===== */
function designEntriesForCharacter(name) {
  const metadata = voiceDesignMetadata(voiceDesignEditor.rows || []);
  return (voiceDesignEditor.rows || [])
    .map((row, index) => ({row, index, meta: metadata[index]}))
    .filter(entry => entry.meta.character_id === name);
}

function nextVoiceId() {
  let max = 0;
  voiceDesignMetadata(voiceDesignEditor.rows || []).forEach(meta => {
    const number = Number(meta.voice_id);
    if (Number.isInteger(number)) max = Math.max(max, number);
  });
  return String(max + 1);
}

function addCharacterRows(name, prompt = "", sentences = [""]) {
  const voiceId = nextVoiceId();
  sentences.forEach((text, index) => {
    voiceDesignEditor.rows.push({
      voice_id: index === 0 ? voiceId : "",
      character_id: index === 0 ? name : "",
      voice_design_prompt: index === 0 ? prompt : "",
      audition_text: text,
      audition_count: String(uiDefaults.audition_count),
    });
  });
  voiceDesignEditor.setDirty(true);
  if (voiceDesignEditor.columns.length) voiceDesignEditor.renderRows();
}

function updateDesignDirtyHint() {
  const hint = $("#design-dirty-hint");
  if (!hint) return;
  const messages = [];
  if (voiceDesignEditor.dirty) messages.push("有未儲存的設計變更；按「生成候選」會先自動儲存。");
  const busyMessage = currentJobBusyMessage();
  if (busyMessage) messages.push(busyMessage);
  hint.textContent = messages.join(" ");
}

function syncVoiceDesignExpertCell(rowIndex, column, value) {
  const expertInput = voiceDesignEditor.host.querySelector(
    `[data-row="${rowIndex}"][data-column="${CSS.escape(column)}"]`
  );
  if (!expertInput) return;
  expertInput.value = value;
  if (column === "voice_design_prompt") renderVoiceDescriptionCounter(expertInput, value);
  voiceDesignEditor.refreshDerived();
}

function renderDesignZone() {
  const host = $("#design-guided");
  if (!host) return;
  const name = voicesState.selected;
  if (!voiceDesignEditor.columns.length) {
    host.innerHTML = '<span class="dim">載入音色設計資料中…</span>';
    return;
  }
  if (!name) {
    host.innerHTML = '<span class="dim">先在左欄選擇或新增角色。</span>';
    updateDesignDirtyHint();
    return;
  }
  const entries = designEntriesForCharacter(name);
  const explicitPrompt = entries.length ? String(entries[0].row.voice_design_prompt || "") : "";
  const promptValue = normalizeVoiceDescription(explicitPrompt)
    ? explicitPrompt
    : (entries[0]?.meta.voice_design_prompt || "");
  const busyMessage = currentJobBusyMessage();
  const rebumpDisabled = busyMessage
    ? ` disabled aria-disabled="true" title="${escapeAttr(busyMessage)}"`
    : ' aria-disabled="false"';
  host.innerHTML = `
    <div class="final-fields" style="margin-bottom:10px">
      <label>音色描述（英文較穩）
        <textarea id="design-prompt-input" placeholder="例：Deep, husky male voice with a slow pace…" aria-label="${escapeAttr(`${name}的音色描述`)}">${escapeHtml(promptValue)}</textarea>
        ${voiceDescriptionCounterHtml(promptValue, "voice-description-counter-guided")}
      </label>
    </div>
    <div class="design-sentences">
      ${entries.map((entry, order) => `<div class="design-sentence">
        <span class="sample-tag">sample${String(order + 1).padStart(2, "0")}</span>
        <textarea data-design-text="${entry.index}" placeholder="試音句（不可為空）">${escapeHtml(entry.row.audition_text)}</textarea>
        <input type="number" min="1" data-design-count="${entry.index}" value="${escapeAttr(entry.row.audition_count)}" title="這句要生成幾個候選">
        <button type="button" class="danger" data-design-delete="${entry.index}" title="刪除這句試音句">刪</button>
      </div>`).join("") || '<div class="dim">還沒有試音句。</div>'}
    </div>
    <button type="button" class="design-add-row" data-design-add>＋ 新增試音句</button>
    ${auditionState.groups.some(group => group.character_id === name && group.candidate_count > 0) ? `
    <div class="warning-note" style="margin-top:10px">
      ${busyMessage
        ? `${escapeHtml(busyMessage)} 現有任務不受影響。`
        : "這個角色已生成過候選：修改句子後，同名檔案會被「不覆蓋 wav」規則略過、不會重新生成。"}
      <button type="button" data-design-rebump${rebumpDisabled} style="margin-left:8px;font-size:11px;padding:3px 9px">換新版號重新生成</button>
    </div>` : ""}`;
  updateDesignDirtyHint();
}

$("#design-guided").addEventListener("input", event => {
  const name = voicesState.selected;
  if (!name) return;
  if (event.target.id === "design-prompt-input") {
    const entries = designEntriesForCharacter(name);
    if (!entries.length) {
      addCharacterRows(name, event.target.value, [""]);
      renderDesignZone();
      return;
    }
    // 描述一律寫回該角色第一列（顯式值），其餘列留空沿用。
    voiceDesignEditor.rows[entries[0].index].voice_design_prompt = event.target.value;
    voiceDesignEditor.setDirty(true);
    renderVoiceDescriptionCounter(event.target, event.target.value);
    syncVoiceDesignExpertCell(entries[0].index, "voice_design_prompt", event.target.value);
    updateDesignDirtyHint();
    return;
  }
  const textIndex = event.target.dataset.designText;
  if (textIndex !== undefined) {
    voiceDesignEditor.rows[Number(textIndex)].audition_text = event.target.value;
    voiceDesignEditor.setDirty(true);
    syncVoiceDesignExpertCell(Number(textIndex), "audition_text", event.target.value);
    updateDesignDirtyHint();
    return;
  }
  const countIndex = event.target.dataset.designCount;
  if (countIndex !== undefined) {
    voiceDesignEditor.rows[Number(countIndex)].audition_count = event.target.value;
    voiceDesignEditor.setDirty(true);
    syncVoiceDesignExpertCell(Number(countIndex), "audition_count", event.target.value);
    updateDesignDirtyHint();
  }
});

$("#design-guided").addEventListener("click", event => {
  const name = voicesState.selected;
  if (!name) return;
  if (event.target.closest("[data-design-rebump]")) {
    const busyMessage = currentJobBusyMessage();
    if (busyMessage) {
      toast(busyMessage, "warn", 6000);
      syncJobActionButtons();
      return;
    }
    const entries = designEntriesForCharacter(name);
    if (!entries.length) return;
    // 換新 voice_id → 輸出檔名全部改變，skip-exists 不再擋住重新生成；舊候選檔保留不動。
    const fresh = nextVoiceId();
    voiceDesignEditor.rows[entries[0].index].voice_id = fresh;
    voiceDesignEditor.setDirty(true);
    if (voiceDesignEditor.columns.length) voiceDesignEditor.renderRows();
    renderDesignZone();
    // 明確重算主按鈕，避免換版後沿用任何過期的 disabled 狀態。
    syncJobActionButtons();
    toast(`已把「${name}」換到新版號 voice_id=${fresh}；按「生成候選」會重新生成整組。`, "ok", 6000);
    return;
  }
  if (event.target.closest("[data-design-add]")) {
    const entries = designEntriesForCharacter(name);
    if (!entries.length) {
      addCharacterRows(name);
    } else {
      const insertAt = entries[entries.length - 1].index + 1;
      voiceDesignEditor.rows.splice(insertAt, 0, {
        voice_id: "", character_id: "", voice_design_prompt: "",
        audition_text: "", audition_count: String(uiDefaults.audition_count),
      });
      voiceDesignEditor.setDirty(true);
      if (voiceDesignEditor.columns.length) voiceDesignEditor.renderRows();
    }
    renderDesignZone();
    return;
  }
  const deleteButton = event.target.closest("[data-design-delete]");
  if (deleteButton) {
    const rowIndex = Number(deleteButton.dataset.designDelete);
    const originalRows = voiceDesignEditor.rows.map(row => ({...row}));
    voiceDesignEditor.rows = removeVoiceDesignRow(voiceDesignEditor.rows, rowIndex);
    voiceDesignEditor.setDirty(true);
    if (voiceDesignEditor.columns.length) voiceDesignEditor.renderRows();
    renderDesignZone();
    toast("已刪除試音句（儲存前不影響磁碟）。", "warn", 8000, {
      label: "復原",
      run: () => {
        voiceDesignEditor.rows = originalRows;
        voiceDesignEditor.setDirty(true);
        if (voiceDesignEditor.columns.length) voiceDesignEditor.renderRows();
        renderDesignZone();
      },
    });
  }
});

/* ===== ③ 定音狀態列 ===== */
function renderFinalizedBar() {
  const bar = $("#finalized-bar");
  if (!bar) return;
  const name = voicesState.selected;
  if (!name || !profileCharacters.has(name)) {
    bar.hidden = true;
    bar.innerHTML = "";
    return;
  }
  const refPath = profileRefPaths.get(name) || "";
  const source = profileSources.get(name) || "candidate";
  bar.hidden = false;
  bar.innerHTML = `
    <div class="finalized-line">
      <span class="char-badge finalized">已定音</span>
      <span class="source-badge ${source === "upload" ? "upload" : ""}">${source === "upload" ? "克隆" : "設計"}</span>
      <b>目前正式音色</b>
      <span class="path" title="${escapeAttr(refPath)}">${escapeHtml(refPath || "（沒有音檔路徑）")}</span>
      <button type="button" data-refinalize>重新選音</button>
      <button type="button" data-replace-ref>更換參考音檔</button>
    </div>
    ${refPath ? `<audio controls preload="none" src="/api/audio?path=${encodeURIComponent(refPath)}"></audio>` : ""}`;
  bar.querySelector("[data-refinalize]").addEventListener("click", () => {
    $("#voices-audition-zone")?.scrollIntoView({block: "start"});
    toast(`請為「${name}」選擇新候選；完成定音前，現有正式音色不會改變。`, "warn", 6000);
  });
  bar.querySelector("[data-replace-ref]").addEventListener("click", () => openCloneWorkspaceForCharacter(name));
}

/* ===== 專家模式：selection 檢視 ===== */
function renderSelectionView() {
  const host = $("#selection-view");
  if (!host) return;
  const rows = auditionState.selectionRows || [];
  if (!rows.length) {
    host.innerHTML = '<span class="dim">尚無選音資料。</span>';
    return;
  }
  host.innerHTML = `<div class="csv-table-wrap"><table class="csv-table">
    <thead><tr><th>character_id</th><th>selected_candidate_path</th><th>ref_text</th><th>language</th><th>profile_id</th></tr></thead>
    <tbody>${rows.map((row, rowIndex) => `<tr>
      <td><input class="mono" data-expert-selection-row="${rowIndex}" data-expert-selection-column="character_id" value="${escapeAttr(row.character_id)}" aria-label="第 ${rowIndex + 1} 列 character_id"></td>
      <td><input class="mono" data-expert-selection-row="${rowIndex}" data-expert-selection-column="selected_candidate_path" value="${escapeAttr(row.selected_candidate_path || "")}" aria-label="第 ${rowIndex + 1} 列候選路徑"></td>
      <td><textarea data-expert-selection-row="${rowIndex}" data-expert-selection-column="ref_text" aria-label="第 ${rowIndex + 1} 列參考文字">${escapeHtml(row.ref_text)}</textarea></td>
      <td><input class="mono" data-expert-selection-row="${rowIndex}" data-expert-selection-column="language" value="${escapeAttr(row.language)}" aria-label="第 ${rowIndex + 1} 列語言"></td>
      <td><input class="mono" data-expert-selection-row="${rowIndex}" data-expert-selection-column="profile_id" value="${escapeAttr(row.profile_id)}" aria-label="第 ${rowIndex + 1} 列 profile_id"></td>
    </tr>`).join("")}</tbody>
  </table></div>
  <p class="dim" style="margin:8px 0 0">修改後會沿用候選區的延遲儲存佇列；「套用選音」可把全部有效列手動套用到正式音色。</p>
  <div class="selection-save-state" id="expert-selection-save-state">已與磁碟同步</div>`;
}

$("#selection-view").addEventListener("input", event => {
  const input = event.target.closest("[data-expert-selection-column]");
  if (!input) return;
  const row = auditionState.selectionRows[Number(input.dataset.expertSelectionRow)];
  if (!row) return;
  row[input.dataset.expertSelectionColumn] = input.value;
  auditionState.revision += 1;
  renderAudition();
  clearTimeout(auditionState.saveTimer);
  setSelectionSaveState("等待寫入…", "");
  auditionState.saveTimer = setTimeout(() => queueSelectionSave(), 350);
});

/* ===== 專家模式開關（狀態記憶於 webui_config.json）===== */
function applyExpertMode() {
  const expert = $("#voices-expert");
  if (expert) expert.hidden = !expertModeEnabled;
  for (const selector of ["#expert-mode-toggle", "#expert-mode-toggle-lines"]) {
    const toggle = $(selector);
    if (toggle) toggle.checked = expertModeEnabled;
  }
  if (expertModeEnabled && voiceDesignEditor.columns.length) {
    voiceDesignEditor.renderRows();
    renderSelectionView();
  }
  // 台詞表引導層／專家層欄位不同，切換時整表重繪。
  if (scriptEditor.columns.length) scriptEditor.render();
}

function onExpertToggleChange(event) {
  expertModeEnabled = event.target.checked;
  saveUiDefaults({});
  applyExpertMode();
}

$("#expert-mode-toggle").addEventListener("change", onExpertToggleChange);
$("#expert-mode-toggle-lines").addEventListener("change", onExpertToggleChange);

// UX6.1：目前該顯示哪些候選——「只看已標記」是純呈現層的收斂手段，不動任何資料。
function visibleCandidates(sample) {
  const candidates = sample?.candidates || [];
  if (!favouritesOnly) return candidates;
  return candidates.filter(candidate => auditionFavourites.has(candidate.path));
}

function auditionCandidateWindow(candidates, focusIndex = auditionState.candidateIndex) {
  if (candidates.length <= CANDIDATE_VIRTUAL_THRESHOLD) {
    return {start: 0, end: candidates.length, virtual: false};
  }
  const start = Math.floor(Math.max(0, focusIndex) / CANDIDATE_WINDOW_SIZE) * CANDIDATE_WINDOW_SIZE;
  return {
    start,
    end: Math.min(candidates.length, start + CANDIDATE_WINDOW_SIZE),
    virtual: true,
  };
}

function renderAudition() {
  $("#audition-loading").hidden = true;
  $("#audition-layout").hidden = false;

  const group = currentAuditionCharacter();
  const hasCandidates = !!group && group.candidate_count > 0;
  $("#audition-none").hidden = hasCandidates;
  $("#audition-samples").hidden = !hasCandidates;
  $("#audition-text").hidden = !hasCandidates;
  $("#audition-candidates").hidden = !hasCandidates;
  if (!hasCandidates) {
    $("#audition-samples").innerHTML = "";
    $("#audition-candidates").innerHTML = "";
    renderAuditionFinal(voicesState.selected);
    renderAuditionPins();
    return;
  }
  const samples = auditionSamples(group);
  auditionState.sampleIndex = Math.min(auditionState.sampleIndex, Math.max(0, samples.length - 1));
  const sample = currentAuditionSample();
  auditionState.candidateIndex = Math.min(auditionState.candidateIndex, Math.max(0, (sample?.candidates.length || 1) - 1));
  const selectedPath = selectionFor(group.character_id)?.selected_candidate_path || "";

  $("#audition-samples").innerHTML = samples.map((item, index) => `
    <button type="button" class="sample-tab${index === auditionState.sampleIndex ? " active" : ""}" data-sample-index="${index}">
      ${escapeHtml(item.voice_id)} / sample${String(item.sample_number).padStart(2, "0")}
    </button>`).join("");
  $("#audition-text").textContent = sample?.audition_text || "此 sample 沒有可用的 audition_text。";
  // UX6.1：candidateIndex 仍是「未篩選陣列」的索引（focusAuditionPath／點擊處理都靠它），
  // 篩選只影響「顯示哪些卡」與虛擬視窗的定位，避免動到既有索引語意。
  const allCandidates = sample?.candidates || [];
  const candidates = visibleCandidates(sample);
  const focusedPath = allCandidates[auditionState.candidateIndex]?.path || "";
  const focusInList = Math.max(0, candidates.findIndex(candidate => candidate.path === focusedPath));
  renderFavouriteFilterBar(allCandidates, candidates);
  const candidateWindow = auditionCandidateWindow(candidates, focusInList);
  const windowBar = candidateWindow.virtual ? `<div class="candidate-window-bar">
    <button type="button" data-candidate-window="prev" ${candidateWindow.start === 0 ? "disabled" : ""}>上一窗</button>
    <span>虛擬清單：${candidateWindow.start + 1}–${candidateWindow.end} / ${candidates.length}</span>
    <button type="button" data-candidate-window="next" ${candidateWindow.end >= candidates.length ? "disabled" : ""}>下一窗</button>
  </div>` : "";
  if (!candidates.length) {
    $("#audition-candidates").innerHTML =
      '<div class="dim">目前沒有已標記的候選；取消「只看已標記」即可看到全部。</div>';
    audioSelectionSyncVisible(`voices:candidates:${group.character_id}:${sample?.sample_number || 0}`);
    renderAuditionFinal(group.character_id);
    renderAuditionPins();
    return;
  }
  $("#audition-candidates").innerHTML = windowBar + candidates.slice(candidateWindow.start, candidateWindow.end).map(candidate => {
    const index = allCandidates.indexOf(candidate);
    const pinNames = Object.entries(auditionState.pins).filter(([, path]) => path === candidate.path).map(([name]) => name);
    const selectionAttributes = audioSelectionAttributes({
      path: candidate.path,
      kind: "candidate",
      characterId: group.character_id,
      scopeId: `voices:candidates:${group.character_id}:${sample?.sample_number || 0}`,
    });
    return `<article class="candidate-card${index === auditionState.candidateIndex ? " focused" : ""}${candidate.path === selectedPath ? " selected" : ""}${candidate.path === auditionState.playingPath ? " playing" : ""}${auditionHeard.has(candidate.path) ? " heard" : ""}"
        data-candidate-index="${index}" data-candidate-path="${escapeAttr(candidate.path)}" ${selectionAttributes} tabindex="0" aria-label="候選 ${candidate.candidate_number}">
      <button type="button" class="play-button" data-play-path="${escapeAttr(candidate.path)}" aria-label="播放候選">▶</button>
      <span class="name mono">candidate${String(candidate.candidate_number).padStart(2, "0")}</span>
      ${audioSelectionProtectionBadge(candidate.path)}
      ${pinNames.map(name => `<span class="pin-badge">${name}</span>`).join("")}
      ${candidate.duplicate ? `<span class="duplicate-badge">重複 ×${candidate.duplicate_count}</span>` : ""}
      <div class="waveform-shell" data-seek-path="${escapeAttr(candidate.path)}" title="點擊或拖曳以調整播放位置" role="slider" tabindex="0" aria-label="播放進度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
        <canvas class="waveform" data-wave-path="${escapeAttr(candidate.path)}" aria-label="音訊波形"></canvas>
        <span class="waveform-playhead"></span><span class="waveform-time">0:00 / ${formatAuditionTime(candidate.duration)}</span>
      </div>
      <span class="candidate-duration">${Number(candidate.duration).toFixed(2)}s</span>
      <button type="button" class="favourite-toggle${auditionFavourites.has(candidate.path) ? " on" : ""}"
        data-favourite-path="${escapeAttr(candidate.path)}" title="標記／取消標記（F）"
        aria-pressed="${auditionFavourites.has(candidate.path) ? "true" : "false"}"
        aria-label="標記這個候選">${auditionFavourites.has(candidate.path) ? "★" : "☆"}</button>
      <button type="button" class="meta-toggle" data-meta-toggle title="展開中繼資料（i）" aria-label="展開中繼資料">i</button>
      ${audioTrashMenuHtml(candidate.path)}
      <button type="button" class="finalize-button${candidate.path === selectedPath ? " current" : ""}" data-finalize-path="${escapeAttr(candidate.path)}">
        ${candidate.path === selectedPath ? "✓ 目前正式音色" : "設為正式音色"}
      </button>
      <div class="card-meta-pop" hidden>
        <div class="candidate-meta">
          <span>${Number(candidate.duration).toFixed(2)} sec</span>
          <span>${candidate.sample_rate} Hz</span>
          <span>${candidate.channels} ch</span>
          <span>${candidate.frames} frames</span>
          <span class="hash" title="${escapeAttr(candidate.sha256)}">sha256 ${escapeHtml(candidate.hash12 || "尚無 hash")}</span>
          <span class="hash" title="${escapeAttr(candidate.path)}">${escapeHtml(candidate.path)}</span>
        </div>
      </div>
    </article>`;
  }).join("");
  renderAuditionFinal(group.character_id);
  renderAuditionPins();
  observeAuditionWaveforms();
  updateAuditionPlayheads();
  audioSelectionSyncVisible(`voices:candidates:${group.character_id}:${sample?.sample_number || 0}`);
}

function formatAuditionTime(seconds) {
  const value = Number.isFinite(Number(seconds)) ? Math.max(0, Number(seconds)) : 0;
  const minutes = Math.floor(value / 60);
  return `${minutes}:${String(Math.floor(value % 60)).padStart(2, "0")}`;
}

// UX6.1：只看已標記的切換列；沒有任何標記時不佔版面（守極簡）。
function renderFavouriteFilterBar(allCandidates, visible) {
  const host = $("#audition-favourite-bar");
  if (!host) return;
  const marked = allCandidates.filter(candidate => auditionFavourites.has(candidate.path)).length;
  host.hidden = marked === 0 && !favouritesOnly;
  if (host.hidden) return;
  $("#audition-favourite-count").textContent = favouritesOnly
    ? `顯示 ${visible.length} 個已標記候選`
    : `本 sample 已標記 ${marked} 個`;
  $("#audition-favourites-only").checked = favouritesOnly;
}

function renderAuditionFinal(characterId) {
  const row = selectionFor(characterId);
  const selected = !!row?.selected_candidate_path;
  $("#audition-no-selection").hidden = selected;
  $("#audition-final-fields").hidden = !selected;
  if (!selected) return;
  $("#selection-path").value = row.selected_candidate_path;
  $("#selection-ref-text").value = row.ref_text || "";
  $("#selection-language").value = row.language || "Chinese";
  $("#selection-profile-id").value = row.profile_id || `${characterId}_PROFILE_001`;
}

function renderAuditionPins() {
  for (const slot of ["A", "B"]) {
    const path = auditionState.pins[slot];
    const button = $(`#audition-pin-${slot.toLowerCase()}`);
    button.classList.toggle("filled", !!path);
    button.textContent = path ? `${slot}：${itemForPath(path)?.name || path}` : `${slot}：尚未釘選`;
    button.title = path || `按 ${slot} 釘選目前候選`;
  }
}

function updateSelectionRow(changes) {
  const group = currentAuditionCharacter();
  if (!group) return null;
  let row = selectionFor(group.character_id);
  if (!row) {
    row = {
      character_id: group.character_id,
      selected_candidate_path: "",
      ref_text: "",
      language: "Chinese",
      profile_id: `${group.character_id}_PROFILE_001`,
    };
    auditionState.selectionRows.push(row);
  }
  Object.assign(row, changes);
  auditionState.revision += 1;
  if (expertModeEnabled) renderSelectionView();
  return row;
}

function setSelectionSaveState(text, className = "") {
  for (const selector of ["#selection-save-state", "#expert-selection-save-state"]) {
    const state = $(selector);
    if (!state) continue;
    state.className = `selection-save-state${className ? ` ${className}` : ""}`;
    state.textContent = text;
  }
}

function queueSelectionSave(showToast = false, propagate = false) {
  auditionState.saveTimer = null;
  const operation = auditionState.saveQueue.then(async () => {
    const revision = auditionState.revision;
    const rows = auditionState.selectionRows.map(row => ({...row}));
    setSelectionSaveState("儲存選音中…");
    const response = await fetch("/api/csv/voice_selection", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({rows}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = payload.errors?.[0]?.message || `HTTP ${response.status}`;
      setSelectionSaveState(`寫入失敗：${message}`, "err");
      throw new Error(message);
    }
    if (revision === auditionState.revision && Array.isArray(payload.rows)) auditionState.selectionRows = payload.rows;
    setSelectionSaveState("已儲存選音", "ok");
    if (showToast) toast("已記錄選音。", "ok");
  });
  auditionState.saveQueue = operation.catch(error => {
    toast(`寫入選音表失敗：${error.message}`, "err", 6000);
  });
  return propagate ? operation : auditionState.saveQueue;
}

/* ===== 一步定音（U1.1）===== */
const finalizeState = {path: "", characterId: ""};

function openFinalizeDialog() {
  const group = currentAuditionCharacter();
  const sample = currentAuditionSample();
  const candidate = currentAuditionCandidate();
  if (!group || !sample || !candidate) return;
  const existing = selectionFor(group.character_id);
  finalizeState.path = candidate.path;
  finalizeState.characterId = group.character_id;
  $("#finalize-target").textContent =
    `${characterDisplayName(group.character_id)} ← candidate${String(candidate.candidate_number).padStart(2, "0")}（${sample.voice_id} / sample${String(sample.sample_number).padStart(2, "0")}）`;
  $("#finalize-ref-text").value = sample.audition_text || existing?.ref_text || "";
  $("#finalize-profile-id").value = existing?.profile_id || `${group.character_id}_PROFILE_001`;
  $("#finalize-language").value = existing?.language || "Chinese";
  $("#finalize-advanced").open = false;
  const dialog = $("#finalize-dialog");
  if (!dialog.open) dialog.showModal();
  $("#btn-finalize-confirm").focus();
}

async function confirmFinalize() {
  const button = $("#btn-finalize-confirm");
  button.disabled = true;
  button.textContent = "定音中…";
  try {
    updateSelectionRow({
      selected_candidate_path: finalizeState.path,
      ref_text: $("#finalize-ref-text").value,
      language: $("#finalize-language").value.trim() || "Chinese",
      profile_id: $("#finalize-profile-id").value.trim() || `${finalizeState.characterId}_PROFILE_001`,
    });
    clearTimeout(auditionState.saveTimer);
    await queueSelectionSave(false, true);
    const response = await fetch("/api/selection/apply", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({character_id: finalizeState.characterId}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.errors?.[0]?.message || payload.message || `HTTP ${response.status}`);
    }
    if (!payload.ok || !payload.applied) {
      const reason = (payload.results || []).find(item => item.status !== "applied")?.message || "沒有可套用的選音";
      throw new Error(reason);
    }
    $("#finalize-dialog").close();
    await loadProfileCharacters().catch(() => {});
    renderVoicesWorkspace();
    toast(`已將候選定為「${finalizeState.characterId}」的正式音色。`, "ok", 4000,
      {label: "去寫台詞", run: () => { location.hash = "lines"; }});
    if (profilesEditor.columns.length && !profilesEditor.dirty) await profilesEditor.load();
    refreshCheck();
  } catch (error) {
    toast(`定音失敗：${error.message}`, "err", 6500);
  } finally {
    button.disabled = false;
    button.textContent = "定音";
  }
}

$("#btn-finalize-confirm").addEventListener("click", confirmFinalize);
$("#btn-finalize-cancel").addEventListener("click", () => $("#finalize-dialog").close());

// UX5.1：↑↓ 換列與畫廊 moveGalleryRow 對齊——到頭尾停住，不回捲。
function moveAuditionSample(delta) {
  const samples = auditionSamples();
  if (!samples.length) return;
  auditionState.sampleIndex = Math.min(samples.length - 1, Math.max(0, auditionState.sampleIndex + delta));
  auditionState.candidateIndex = 0;
  renderAudition();
  document.querySelector(".candidate-card.focused")?.scrollIntoView({block: "nearest"});
}

// UX5.1：←→ 換 take 與畫廊 moveGalleryFocus 對齊——在目前清單範圍內依序移動，
// 列（sample）尾接下一列，到清單頭尾停住不回捲；原本只在同一 sample 內迴繞。
function moveAuditionCandidate(delta) {
  const order = scenePathOrder("candidates");
  if (!order.length) return;
  const index = Math.max(0, order.indexOf(currentAuditionCandidate()?.path || ""));
  const next = Math.min(order.length - 1, Math.max(0, index + delta));
  focusAuditionPath(order[next]);
  renderAudition();
  document.querySelector(".candidate-card.focused")?.scrollIntoView({block: "nearest"});
}

function focusAuditionPath(path) {
  const group = currentAuditionCharacter();
  const samples = auditionSamples(group);
  samples.some((sample, sampleIndex) => {
    const candidateIndex = sample.candidates.findIndex(candidate => candidate.path === path);
    if (candidateIndex < 0) return false;
    auditionState.sampleIndex = sampleIndex;
    auditionState.candidateIndex = candidateIndex;
    return true;
  });
}

function resetSharedAudioSource(path, source) {
  // 換來源時明確 load()，清掉瀏覽器可能保留的舊 MediaError。
  auditionPlayer.pause();
  auditionPlayer.removeAttribute("src");
  auditionPlayer.load();
  if (sharedAudioObjectUrl) {
    URL.revokeObjectURL(sharedAudioObjectUrl);
    sharedAudioObjectUrl = "";
  }
  auditionPlayer.src = source;
  auditionPlayer.load();
  sharedAudioLoadedPath = path;
}

async function playSharedBlobFallback(path, source) {
  // 少數瀏覽器對 Range／Unicode URL 會誤判格式；同源完整 Blob 作為一次性備援。
  const response = await fetch(source, {cache: "no-store"});
  const contentType = String(response.headers.get("content-type") || "").split(";", 1)[0];
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.message || `音訊端點回應 HTTP ${response.status}`);
  }
  if (contentType && !contentType.startsWith("audio/")) {
    throw new Error(`音訊端點回傳了不支援的格式 ${contentType}`);
  }
  const blob = await response.blob();
  if (!blob.size) throw new Error("音訊端點回傳空檔案");
  if (sharedAudioObjectUrl) URL.revokeObjectURL(sharedAudioObjectUrl);
  sharedAudioObjectUrl = URL.createObjectURL(blob);
  auditionPlayer.pause();
  auditionPlayer.removeAttribute("src");
  auditionPlayer.load();
  auditionPlayer.src = sharedAudioObjectUrl;
  auditionPlayer.load();
  sharedAudioLoadedPath = path;
  await auditionPlayer.play();
}

async function playSharedPath(path) {
  // 共用播放核心：全站唯一 Audio；同 path 再按一次＝暫停（四個試聽場景共用）。
  if (!path) return;
  const source = `/api/audio?path=${encodeURIComponent(path)}`;
  if (auditionState.playingPath === path && !auditionPlayer.paused) {
    auditionPlayer.pause();
    auditionState.playingPath = "";
    updateAuditionPlaybackClasses();
    return;
  }
  if (sharedAudioLoadedPath !== path || auditionPlayer.error) {
    resetSharedAudioSource(path, source);
  }
  auditionState.audioPath = path;
  auditionState.playingPath = path;
  updateAuditionPlaybackClasses();
  try {
    await auditionPlayer.play();
  } catch (error) {
    try {
      if (error.name !== "NotSupportedError") throw error;
      await playSharedBlobFallback(path, source);
      updateAuditionPlaybackClasses();
    } catch (fallbackError) {
      auditionState.playingPath = "";
      sharedAudioLoadedPath = "";
      updateAuditionPlaybackClasses();
      toast(`播放失敗：${fallbackError.message}；請重新整理後再試。`, "err", 6500);
    }
  }
}

async function playAuditionCandidate(candidate = currentAuditionCandidate()) {
  if (!candidate) return;
  await playSharedPath(candidate.path);
}

function updateAuditionPlaybackClasses() {
  // 通用於候選卡與畫廊／行內／精靈 take 卡（data-candidate-path 或 data-take-path）。
  document.querySelectorAll("[data-candidate-path], [data-take-path]").forEach(card => {
    const path = card.dataset.candidatePath || card.dataset.takePath;
    const playing = path === auditionState.playingPath && !auditionPlayer.paused;
    card.classList.toggle("playing", playing);
    const button = card.querySelector(".play-button");
    if (button) button.textContent = playing ? "❚❚" : "▶";
  });
  updateAuditionPlayheads();
}

/* ===== 共用播放操作（G3／G4）===== */
function nudgeSharedPlayback(deltaSeconds) {
  // Shift+←/→：目前音檔內快退／快進。
  if (!auditionState.audioPath || !Number.isFinite(auditionPlayer.duration)) return;
  auditionPlayer.currentTime = Math.min(
    Math.max(0, auditionPlayer.currentTime + deltaSeconds),
    Math.max(0, auditionPlayer.duration - 0.01),
  );
  updateAuditionPlayheads();
}

function seekSharedPlaybackRatio(ratio) {
  // 0–9：跳至目前音檔 0%–90% 處。
  if (!auditionState.audioPath) return;
  if (Number.isFinite(auditionPlayer.duration) && auditionPlayer.duration > 0) {
    auditionPlayer.currentTime = Math.min(ratio * auditionPlayer.duration, auditionPlayer.duration - 0.01);
    updateAuditionPlayheads();
  } else {
    auditionState.pendingSeek = {path: auditionState.audioPath, ratio, autoplay: !auditionPlayer.paused};
  }
}

function stopSharedPlaybackAndClear(scene) {
  // Esc：停止播放、清除釘選、收合中繼資料浮層。
  auditionPlayer.pause();
  auditionState.playingPath = "";
  closeAllCardMeta();
  if (scene === "candidates") {
    auditionState.pins = {A: null, B: null};
    renderAudition();
  } else if (scene === "gallery") {
    galleryState.pins = {A: null, B: null};
    renderProductionAudition();
  }
  updateAuditionPlaybackClasses();
}

/* ===== 連續播放（G3／§1.4）===== */
const continuousState = {enabled: false, preloader: null};

function activeAuditionScene() {
  if (currentTab === "voices") return "candidates";
  if (currentTab === "lines" && !$("#lines-gallery-zone").hidden) return "gallery";
  return "";
}

function scenePathOrder(scene = activeAuditionScene()) {
  // 回傳該場景目前顯示順序的 path 清單（跨列接續靠它）。
  // UX6.1：開著「只看已標記」時，清單範圍就是已標記的候選——
  // ←→ 與連續播放的「目前清單範圍」語意（UX5.1）因此自動跟著篩選走。
  if (scene === "candidates") {
    return auditionSamples()
      .flatMap(sample => visibleCandidates(sample).map(candidate => candidate.path));
  }
  if (scene === "gallery") return galleryState.order.slice();
  return [];
}

function toggleContinuousPlayback(force = null) {
  continuousState.enabled = force === null ? !continuousState.enabled : force;
  // UX5.1：候選區與畫廊共用同一個開關狀態，兩邊按鈕同步。
  [$("#btn-continuous-play"), $("#btn-audition-continuous-play")].filter(Boolean).forEach(button => {
    button.textContent = `連續播放：${continuousState.enabled ? "開" : "關"}`;
    button.classList.toggle("active", continuousState.enabled);
  });
  updateContinuousStatus();
  toast(
    continuousState.enabled
      ? "連續播放已開啟：播畢自動接下一個，列尾接下一列，聽到清單末尾停止。"
      : "連續播放已關閉。",
    "ok",
  );
}

// UX5.1：位置指示改用「目前場景的清單範圍」，候選區與畫廊同一套語意（原本只在畫廊顯示）。
function updateContinuousStatus() {
  const scene = activeAuditionScene();
  const hosts = [$("#continuous-status"), $("#audition-continuous-status")].filter(Boolean);
  const text = (() => {
    if (!continuousState.enabled || !scene || !auditionState.audioPath) return "";
    const order = scenePathOrder(scene);
    const index = order.indexOf(auditionState.audioPath);
    return index >= 0 ? `第 ${index + 1}／${order.length} 個 take` : "";
  })();
  hosts.forEach(host => { host.textContent = text; });
}

function preloadNextInQueue() {
  // 播放中就預載下一個音檔，消除連續播放的間隙。
  if (!continuousState.enabled) return;
  const order = scenePathOrder();
  const index = order.indexOf(auditionState.audioPath);
  const nextPath = index >= 0 ? order[index + 1] : null;
  if (!nextPath) return;
  if (!continuousState.preloader) {
    continuousState.preloader = new Audio();
    continuousState.preloader.preload = "auto";
  }
  const source = new URL(`/api/audio?path=${encodeURIComponent(nextPath)}`, location.href).href;
  if (continuousState.preloader.src !== source) continuousState.preloader.src = source;
}

function advanceContinuousPlayback() {
  const scene = activeAuditionScene();
  const order = scenePathOrder(scene);
  const index = order.indexOf(auditionState.audioPath);
  const nextPath = index >= 0 ? order[index + 1] : null;
  if (!nextPath) {
    toast("已聽完目前清單。", "ok");
    updateContinuousStatus();
    return;
  }
  if (scene === "candidates") {
    focusAuditionPath(nextPath);
    renderAudition();
  } else if (scene === "gallery") {
    focusGalleryPath(nextPath);
  }
  document.querySelector(`[data-candidate-path="${CSS.escape(nextPath)}"], [data-take-path="${CSS.escape(nextPath)}"]`)
    ?.scrollIntoView({block: "nearest"});
  playSharedPath(nextPath);
}

auditionPlayer.addEventListener("pause", updateAuditionPlaybackClasses);
auditionPlayer.addEventListener("seeked", updateAuditionPlayheads);
auditionPlayer.addEventListener("loadedmetadata", applyPendingAuditionSeek);
let auditionAnimationFrame = 0;
// 聽過判定（G4）：seek 亂跳不算——本次播放「累計」超過 2 秒或播畢才標記，避免誤標。
const heardAccumulator = {path: "", seconds: 0, lastTime: 0};
auditionPlayer.addEventListener("timeupdate", () => {
  updateAuditionPlayheads();
  if (!auditionState.audioPath) return;
  if (heardAccumulator.path !== auditionState.audioPath) {
    heardAccumulator.path = auditionState.audioPath;
    heardAccumulator.seconds = 0;
    heardAccumulator.lastTime = auditionPlayer.currentTime;
    return;
  }
  const delta = auditionPlayer.currentTime - heardAccumulator.lastTime;
  heardAccumulator.lastTime = auditionPlayer.currentTime;
  if (delta > 0 && delta < 1.5) heardAccumulator.seconds += delta;  // seek 造成的大跳不累計
  if (heardAccumulator.seconds >= 2) markCandidateHeard(heardAccumulator.path);
});
auditionPlayer.addEventListener("play", () => {
  // 全站單一播放：共用播放器啟動時停掉頁面內所有 <audio>。
  document.querySelectorAll("audio").forEach(audio => {
    if (!audio.paused) audio.pause();
  });
  preloadNextInQueue();
  updateContinuousStatus();
  cancelAnimationFrame(auditionAnimationFrame);
  const animate = () => {
    updateAuditionPlayheads();
    if (!auditionPlayer.paused) auditionAnimationFrame = requestAnimationFrame(animate);
  };
  animate();
});
auditionPlayer.addEventListener("ended", () => {
  if (auditionState.audioPath) markCandidateHeard(auditionState.audioPath);
  auditionState.playingPath = "";
  updateAuditionPlaybackClasses();
  if (continuousState.enabled && activeAuditionScene()) {
    advanceContinuousPlayback();
  }
});

function updateAuditionPlayheads() {
  document.querySelectorAll("[data-seek-path]").forEach(shell => {
    const item = itemForPath(shell.dataset.seekPath);
    const active = shell.dataset.seekPath === auditionState.audioPath;
    const duration = active && Number.isFinite(auditionPlayer.duration)
      ? auditionPlayer.duration
      : Number(item?.duration || 0);
    const current = active ? Math.min(Number(auditionPlayer.currentTime || 0), duration) : 0;
    const ratio = duration > 0 ? current / duration : 0;
    shell.querySelector(".waveform-playhead").style.left = `${ratio * 100}%`;
    shell.querySelector(".waveform-time").textContent = `${formatAuditionTime(current)} / ${formatAuditionTime(duration)}`;
    shell.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
  });
}

function applyPendingAuditionSeek() {
  const pending = auditionState.pendingSeek;
  if (!pending || pending.path !== auditionState.audioPath) return;
  const item = itemForPath(pending.path);
  const duration = Number.isFinite(auditionPlayer.duration) ? auditionPlayer.duration : Number(item?.duration || 0);
  auditionPlayer.currentTime = Math.min(Math.max(0, pending.ratio * duration), Math.max(0, duration - 0.01));
  auditionState.pendingSeek = null;
  updateAuditionPlayheads();
  if (pending.autoplay) {
    auditionState.playingPath = pending.path;
    auditionPlayer.play().catch(error => toast(`播放失敗：${error.message}`, "err"));
  }
}

function seekAuditionFromPointer(shell, event) {
  const path = shell.dataset.seekPath;
  const item = itemForPath(path);
  if (!item) return;
  const bounds = shell.getBoundingClientRect();
  const ratio = Math.min(1, Math.max(0, (event.clientX - bounds.left) / Math.max(1, bounds.width)));
  const autoplay = !auditionPlayer.paused;
  // 場景各自同步焦點：候選區走 auditionState，畫廊等其他場景走 roving focus。
  if (shell.closest("#audition-candidates")) {
    focusAuditionPath(path);
    document.querySelectorAll(".candidate-card").forEach(card => {
      card.classList.toggle("focused", card.dataset.candidatePath === path);
    });
  } else if (shell.closest("#production-groups")) {
    focusGalleryPath(path, false);
  }
  // 拖曳中即時回饋（G4）：播放頭與時間 tooltip 同步跟著指標走，放開即從該處續播。
  const duration = Number.isFinite(auditionPlayer.duration) && path === auditionState.audioPath
    ? auditionPlayer.duration
    : Number(item.duration || 0);
  shell.querySelector(".waveform-playhead").style.left = `${ratio * 100}%`;
  shell.querySelector(".waveform-time").textContent =
    `${formatAuditionTime(ratio * duration)} / ${formatAuditionTime(duration)}`;
  auditionState.pendingSeek = {path, ratio, autoplay};
  auditionState.audioPath = path;
  const source = new URL(`/api/audio?path=${encodeURIComponent(path)}`, location.href).href;
  if (auditionPlayer.src !== source) {
    auditionPlayer.src = source;
    auditionPlayer.load();
  } else if (auditionPlayer.readyState >= 1) {
    applyPendingAuditionSeek();
  }
}

function auditionPin(slot, replace = false) {
  const candidate = currentAuditionCandidate();
  if (!candidate) return;
  const pinnedPath = auditionState.pins[slot];
  if (!pinnedPath || replace) {
    auditionState.pins[slot] = candidate.path;
    renderAudition();
    toast(`已將目前候選釘選為 ${slot}。`, "ok");
    return;
  }
  focusAuditionPath(pinnedPath);
  renderAudition();
  playAuditionCandidate(itemForPath(pinnedPath));
}

const waveformObserver = new IntersectionObserver(entries => {
  entries.filter(entry => entry.isIntersecting).forEach(entry => {
    waveformObserver.unobserve(entry.target);
    drawAuditionWaveform(entry.target);
  });
}, {rootMargin: "120px"});

function observeAuditionWaveforms() {
  document.querySelectorAll("canvas.waveform:not([data-loaded])").forEach(canvas => waveformObserver.observe(canvas));
}

/* 波形 peaks 快取（G1）：wav 一律不覆蓋（紅線），同路徑內容恆定 → 以路徑為 key 終身快取；
   切檢視、重進頁重繪時不再重新下載與解碼。快取的是 promise，同檔並發只解碼一次。 */
const waveformPeaksCache = new Map();
const WAVEFORM_BUCKETS = 480;

function getWaveformPeaks(path) {
  if (waveformPeaksCache.has(path)) return waveformPeaksCache.get(path);
  const promise = (async () => {
    const response = await fetch(`/api/audio?path=${encodeURIComponent(path)}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    const context = new AudioContextClass();
    try {
      const buffer = await context.decodeAudioData(await response.arrayBuffer());
      const data = buffer.getChannelData(0);
      const lows = new Float32Array(WAVEFORM_BUCKETS);
      const highs = new Float32Array(WAVEFORM_BUCKETS);
      const step = Math.max(1, Math.floor(data.length / WAVEFORM_BUCKETS));
      for (let bucket = 0; bucket < WAVEFORM_BUCKETS; bucket += 1) {
        let low = 1;
        let high = -1;
        const start = bucket * step;
        for (let index = start; index < Math.min(start + step, data.length); index += 1) {
          low = Math.min(low, data[index]);
          high = Math.max(high, data[index]);
        }
        lows[bucket] = low > high ? 0 : low;
        highs[bucket] = low > high ? 0 : high;
      }
      return {lows, highs};
    } finally {
      await context.close();
    }
  })();
  waveformPeaksCache.set(path, promise);
  promise.catch(() => waveformPeaksCache.delete(path));
  return promise;
}

function paintWaveform(canvas, peaks) {
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(1, Math.round(canvas.clientWidth * ratio));
  const height = Math.max(1, Math.round(canvas.clientHeight * ratio));
  canvas.width = width;
  canvas.height = height;
  const drawing = canvas.getContext("2d");
  drawing.clearRect(0, 0, width, height);
  drawing.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();
  drawing.lineWidth = ratio;
  drawing.beginPath();
  for (let x = 0; x < width; x += 1) {
    const bucket = Math.min(WAVEFORM_BUCKETS - 1, Math.floor(x / width * WAVEFORM_BUCKETS));
    drawing.moveTo(x, (1 + peaks.lows[bucket]) * height / 2);
    drawing.lineTo(x, (1 + peaks.highs[bucket]) * height / 2);
  }
  drawing.stroke();
}

async function drawAuditionWaveform(canvas) {
  if (!canvas.isConnected || canvas.dataset.loaded) return;
  canvas.dataset.loaded = "loading";
  try {
    const peaks = await getWaveformPeaks(canvas.dataset.wavePath);
    if (!canvas.isConnected) {
      delete canvas.dataset.loaded;
      return;
    }
    paintWaveform(canvas, peaks);
    canvas.dataset.loaded = "done";
  } catch (error) {
    canvas.dataset.loaded = "error";
    canvas.title = `波形載入失敗：${error.message}`;
  }
}

$("#audition-characters").addEventListener("click", event => {
  const button = event.target.closest("[data-character-name]");
  if (button) selectVoicesCharacter(button.dataset.characterName);
});

$("#audition-characters").addEventListener("keydown", event => {
  const button = event.target.closest("[data-character-name]");
  if (!button || !["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
  const buttons = Array.from(event.currentTarget.querySelectorAll("[data-character-name]"));
  const current = buttons.indexOf(button);
  if (current < 0) return;
  event.preventDefault();
  let next = current;
  if (event.key === "ArrowUp") next = Math.max(0, current - 1);
  if (event.key === "ArrowDown") next = Math.min(buttons.length - 1, current + 1);
  if (event.key === "Home") next = 0;
  if (event.key === "End") next = buttons.length - 1;
  selectVoicesCharacter(buttons[next].dataset.characterName, {ensureVisible: true});
  $("#audition-characters").querySelector(
    `[data-character-name="${CSS.escape(voicesState.selected)}"]`
  )?.focus({preventScroll: true});
});

$("#audition-samples").addEventListener("click", event => {
  const button = event.target.closest("[data-sample-index]");
  if (!button) return;
  auditionState.sampleIndex = Number(button.dataset.sampleIndex);
  auditionState.candidateIndex = 0;
  renderAudition();
});

$("#audition-candidates").addEventListener("click", event => {
  const windowButton = event.target.closest("[data-candidate-window]");
  if (windowButton) {
    const candidates = currentAuditionSample()?.candidates || [];
    const direction = windowButton.dataset.candidateWindow === "next" ? 1 : -1;
    auditionState.candidateIndex = Math.max(
      0,
      Math.min(candidates.length - 1, auditionState.candidateIndex + direction * CANDIDATE_WINDOW_SIZE),
    );
    renderAudition();
    $("#audition-candidates").scrollIntoView({block: "start"});
    return;
  }
  const card = event.target.closest("[data-candidate-index]");
  if (!card) return;
  auditionState.candidateIndex = Number(card.dataset.candidateIndex);
  const favouriteButton = event.target.closest("[data-favourite-path]");
  if (favouriteButton) {
    toggleCandidateFavourite(favouriteButton.dataset.favouritePath);
    return;
  }
  if (event.target.closest("[data-audio-menu-trigger], .audio-card-menu")) return;
  if (event.target.closest(".card-meta-pop")) return;
  if (event.target.closest("[data-meta-toggle]")) {
    toggleCardMeta(card);
    return;
  }
  if (event.target.closest(".waveform-shell")) return;
  if (event.target.closest("[data-finalize-path]")) {
    renderAudition();
    openFinalizeDialog();
    return;
  }
  if (event.target.closest("[data-play-path]")) playAuditionCandidate();
  else renderAudition();
});

/* 中繼資料浮層開合（G1）：一次只開一張，避免互相疊壓。 */
function toggleCardMeta(card, force = null) {
  const pop = card?.querySelector(".card-meta-pop");
  if (!pop) return;
  const willOpen = force === null ? pop.hidden : force;
  document.querySelectorAll(".card-meta-pop:not([hidden])").forEach(openPop => {
    openPop.hidden = true;
    openPop.closest("article")?.querySelector(".meta-toggle")?.classList.remove("open");
  });
  pop.hidden = !willOpen;
  card.querySelector(".meta-toggle")?.classList.toggle("open", willOpen);
}

function closeAllCardMeta() {
  document.querySelectorAll(".card-meta-pop:not([hidden])").forEach(pop => {
    pop.hidden = true;
    pop.closest("article")?.querySelector(".meta-toggle")?.classList.remove("open");
  });
}

// G1：波形刷動改綁 document——四個試聽場景的 .waveform-shell 共用同一套 seek 行為。
document.addEventListener("pointerdown", event => {
  const shell = event.target.closest(".waveform-shell");
  if (!shell) return;
  event.preventDefault();
  shell.dataset.seeking = "true";
  shell.classList.add("dragging");
  shell.setPointerCapture(event.pointerId);
  seekAuditionFromPointer(shell, event);
});

document.addEventListener("pointermove", event => {
  const shell = event.target.closest(".waveform-shell");
  if (shell?.dataset.seeking === "true") seekAuditionFromPointer(shell, event);
});

function finishAuditionPointerSeek(event) {
  const shell = event.target.closest(".waveform-shell");
  if (!shell?.dataset.seeking) return;
  delete shell.dataset.seeking;
  shell.classList.remove("dragging");
  if (shell.hasPointerCapture(event.pointerId)) shell.releasePointerCapture(event.pointerId);
}

document.addEventListener("pointerup", finishAuditionPointerSeek);
document.addEventListener("pointercancel", finishAuditionPointerSeek);

$("#audition-candidates").addEventListener("focusin", event => {
  const card = event.target.closest("[data-candidate-index]");
  if (card) auditionState.candidateIndex = Number(card.dataset.candidateIndex);
});

for (const field of ["#selection-ref-text", "#selection-language", "#selection-profile-id"]) {
  $(field).addEventListener("input", () => {
    updateSelectionRow({
      ref_text: $("#selection-ref-text").value,
      language: $("#selection-language").value,
      profile_id: $("#selection-profile-id").value,
    });
    clearTimeout(auditionState.saveTimer);
    setSelectionSaveState("等待寫入…");
    auditionState.saveTimer = setTimeout(() => queueSelectionSave(), 350);
  });
}

$("#btn-audition-refresh").addEventListener("click", () => loadAudition(true));
$("#btn-audition-shortcuts").addEventListener("click", () => $("#audition-shortcuts-dialog").showModal());
$("#btn-close-audition-shortcuts").addEventListener("click", () => $("#audition-shortcuts-dialog").close());
$("#audition-pin-a").addEventListener("click", () => auditionPin("A"));
$("#audition-pin-b").addEventListener("click", () => auditionPin("B"));

function renderSelectionResults(payload) {
  const host = $("#selection-results");
  const results = payload.results || [];
  host.hidden = false;
  host.innerHTML = `<h3>套用結果</h3>
    <div class="selection-result-list">
      ${results.map(item => `<div class="selection-result ${escapeAttr(item.status)}">
        <span class="mono" title="${escapeAttr(characterNameTitle(item.character_id))}">${escapeHtml(characterDisplayName(item.character_id))}</span>
        <span class="status">${escapeHtml(item.status)}</span>
        <span>${escapeHtml(item.message)}</span>
      </div>`).join("") || '<div class="dim">沒有已選擇、可套用的角色。</div>'}
    </div>`;
}

async function restoreProfilesSnapshot(rows) {
  try {
    const response = await fetch("/api/csv/voice_profiles", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({rows}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.errors?.[0]?.message || payload.message || `HTTP ${response.status}`);
    await loadProfileCharacters().catch(() => {});
    renderVoicesWorkspace();
    if (profilesEditor.columns.length && !profilesEditor.dirty) await profilesEditor.load();
    refreshCheck();
    toast("已復原套用前的正式音色。", "ok");
  } catch (error) {
    toast(`復原正式音色失敗：${error.message}；請從 CSV 備份手動復原。`, "err", 6500);
  }
}

$("#btn-apply-selection").addEventListener("click", async () => {
  const button = $("#btn-apply-selection");
  button.disabled = true;
  button.textContent = "套用中…";
  try {
    const snapshotResponse = await fetch("/api/csv/voice_profiles");
    const snapshotPayload = await snapshotResponse.json().catch(() => ({}));
    if (!snapshotResponse.ok || !Array.isArray(snapshotPayload.rows)) {
      throw new Error(snapshotPayload.message || "無法建立正式音色復原快照");
    }
    const profilesSnapshot = snapshotPayload.rows.map(row => ({...row}));
    clearTimeout(auditionState.saveTimer);
    await queueSelectionSave(false, true);
    const response = await fetch("/api/selection/apply", {method: "POST"});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.errors?.[0]?.message || payload.message || `HTTP ${response.status}`);
    }
    renderSelectionResults(payload);
    if (payload.ok) {
      toast(`已套用 ${payload.applied} 個角色的正式音色。`, "ok", 8000, {
        label: "復原",
        run: () => restoreProfilesSnapshot(profilesSnapshot),
      });
      await loadProfileCharacters().catch(() => {});
      renderVoicesWorkspace();
      if (profilesEditor.columns.length && !profilesEditor.dirty) await profilesEditor.load();
      refreshCheck();
    } else {
      toast(`有 ${payload.failed} 個角色驗證失敗，本次未寫入任何正式音色。`, "err", 6500);
    }
  } catch (error) {
    toast(`套用選音失敗：${error.message}`, "err", 6500);
  } finally {
    button.disabled = false;
    button.textContent = "套用選音";
  }
});

document.addEventListener("keydown", event => {
  if (currentTab !== "voices" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName) || event.target.isContentEditable) return;
  if ($("#audition-shortcuts-dialog").open || $("#finalize-dialog").open) return;
  const key = event.key.toLowerCase();
  // G4：Shift+←/→ 在目前音檔內快退／快進 3 秒（優先於候選導航）。
  if (event.shiftKey && (key === "arrowleft" || key === "arrowright")) {
    event.preventDefault();
    nudgeSharedPlayback(key === "arrowright" ? 3 : -3);
    return;
  }
  if (event.key === " " || ["arrowleft", "arrowright", "arrowup", "arrowdown", "enter", "a", "b", "f", "i", "c", "escape", "delete"].includes(key) || /^[0-9]$/.test(key)) {
    event.preventDefault();
  }
  if (event.key === " ") playAuditionCandidate();
  else if (key === "arrowleft") moveAuditionCandidate(-1);
  else if (key === "arrowright") moveAuditionCandidate(1);
  else if (key === "arrowup") moveAuditionSample(-1);
  else if (key === "arrowdown") moveAuditionSample(1);
  else if (key === "enter") openFinalizeDialog();
  else if (key === "a" || key === "b") auditionPin(key.toUpperCase(), event.shiftKey);
  else if (key === "f") toggleCandidateFavourite(currentAuditionCandidate()?.path || "");
  else if (key === "i") toggleCardMeta(document.querySelector(".candidate-card.focused"));
  else if (key === "c") toggleContinuousPlayback();
  else if (key === "delete") trashAudioPath(currentAuditionCandidate()?.path || "");
  else if (key === "escape") stopSharedPlaybackAndClear("candidates");
  else if (/^[0-9]$/.test(key)) seekSharedPlaybackRatio(Number(key) / 10);
});

document.addEventListener("keydown", event => {
  // 畫廊與候選專用處理器已先攔截；此處補行內與精靈 take 卡。
  if (event.defaultPrevented || event.key !== "Delete") return;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName) || event.target.isContentEditable) return;
  const card = event.target.closest("[data-take-path], [data-candidate-path]");
  if (!card) return;
  event.preventDefault();
  trashAudioPath(card.dataset.takePath || card.dataset.candidatePath || "");
});

/* ===== 角色檔案分頁 ===== */
function validateProfileRows(rows) {
  const issues = [];
  const characters = new Map();
  rows.forEach((row, index) => {
    for (const column of ["character_id", "profile_id", "ref_audio_path", "ref_text", "language"]) {
      if (!String(row[column] || "").trim()) {
        issues.push({row: index + 1, column, message: `${column} 不可為空`});
      }
    }
    const character = String(row.character_id || "").trim();
    if (character && characters.has(character)) {
      issues.push({row: index + 1, column: "character_id", message: `character_id 與第 ${characters.get(character)} 列重複`});
    } else if (character) {
      characters.set(character, index + 1);
    }
  });
  return issues;
}

function profileMetaForRow(row, rowIndex, editor) {
  return editor.rowMeta?.[rowIndex] || {path: "", resolved_path: "", exists: false};
}

function decorateProfileInput(input, rowIndex, column, editor) {
  if (column !== "ref_audio_path") return;
  const currentPath = String(editor.rows[rowIndex].ref_audio_path || "").trim();
  const meta = profileMetaForRow(editor.rows[rowIndex], rowIndex, editor);
  const pending = currentPath !== String(meta.path || "").trim();
  input.classList.toggle("warning", pending);
  input.classList.toggle("path-missing", !pending && !!currentPath && !meta.exists);
  input.title = pending
    ? "路徑尚未儲存；儲存後可重新檢查。"
    : (meta.exists ? `檔案存在：${meta.resolved_path}` : `找不到檔案：${meta.resolved_path || currentPath}`);
}

function renderProfileReference(row, rowIndex, editor) {
  const currentPath = String(row.ref_audio_path || "").trim();
  const meta = profileMetaForRow(row, rowIndex, editor);
  const pending = currentPath !== String(meta.path || "").trim();
  const badge = pending
    ? '<span class="path-badge pending">待儲存檢查</span>'
    : (meta.exists
      ? '<span class="path-badge ok">檔案存在</span>'
      : '<span class="path-badge fail">找不到檔案</span>');
  const player = !pending && meta.exists
    ? `<audio controls preload="none" src="/api/audio?path=${encodeURIComponent(currentPath)}"></audio>`
    : "";
  return `<div class="ref-status">
    <div class="ref-status-line">${badge}<button type="button" data-profile-check="${rowIndex}">檢查</button></div>
    ${player}
  </div>`;
}

async function refreshProfileMetadata(editor) {
  const response = await fetch("/api/csv/voice_profiles");
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const payload = await response.json();
  editor.rowMeta = editor.rows.map(row => {
    const matchIndex = payload.rows.findIndex(saved =>
      saved.character_id === row.character_id && saved.ref_audio_path === row.ref_audio_path
    );
    return matchIndex >= 0 ? payload.row_meta[matchIndex] : {path: "", resolved_path: "", exists: false};
  });
  editor.refreshDerived();
}

const profilesEditor = new CsvEditor({
  name: "voice_profiles",
  tab: "voices",
  host: "#profiles-editor",
  displayName: "角色檔案表",
  savePrimary: true,
  newRow: editor => ({
    ...editor.emptyRow(),
    character_id: workspaceContext.selectedCharacterId
      || workspaceProjectCharacterIds()[0]
      || "",
  }),
  canAdd: () => !projectTreeState.loaded || workspaceActiveCharacterIds().length > 0,
  addBlockedMessage: "目前專案沒有角色；請先從總覽新增角色。",
  rowFilter: row => {
    if (!projectTreeState.loaded) return true;
    return new Set(workspaceActiveCharacterIds()).has(String(row.character_id || "").trim());
  },
  emptyFilterMessage: "目前專案／角色尚無正式音色資料。",
  labels: {
    character_id: "character_id",
    profile_id: "profile_id",
    ref_audio_path: "reference wav 路徑",
    ref_text: "reference 文字",
    language: "語言",
  },
  multiline: ["ref_text"],
  mono: ["character_id", "profile_id", "ref_audio_path", "language"],
  validate: validateProfileRows,
  decorateInput: decorateProfileInput,
  onChange: rows => {
    setProfileCharacters(rows);
    renderVoicesWorkspace({preserveDesignInput: true});
    if (scriptEditor.columns.length) scriptEditor.refreshDerived();
  },
  afterLoad: editor => {
    setProfileCharacters(editor.rows);
    renderVoicesWorkspace({preserveDesignInput: true});
  },
  afterSave: async editor => {
    setProfileCharacters(editor.rows);
    renderVoicesWorkspace({preserveDesignInput: true});
    if (scriptEditor.columns.length) scriptEditor.refreshDerived();
    await loadProductionPlan();
  },
  computedColumns: [
    {key: "reference", label: "檔案狀態／試聽", render: renderProfileReference},
  ],
});

$("#profiles-editor").addEventListener("click", async event => {
  const button = event.target.closest("[data-profile-check]");
  if (!button) return;
  try {
    await refreshProfileMetadata(profilesEditor);
    const rowIndex = Number(button.dataset.profileCheck);
    const row = profilesEditor.rows[rowIndex];
    const meta = profileMetaForRow(row, rowIndex, profilesEditor);
    const pending = String(row.ref_audio_path || "").trim() !== String(meta.path || "").trim();
    toast(pending ? "路徑已修改，請先儲存再檢查。" : (meta.exists ? "reference wav 檔案存在。" : "找不到 reference wav，請修正路徑。"), pending || !meta.exists ? "warn" : "ok");
  } catch (error) {
    toast(`重新檢查 reference wav 失敗：${error.message}`, "err");
  }
});

$("#btn-refresh").addEventListener("click", () => refreshCheck(true));
$("#pill-comfy").addEventListener("click", () => refreshCheck(true));
