
/* ===== 台詞生成分頁 ===== */
const profileCharacters = new Set();
// 角色 → reference 音檔路徑，供總覽卡片快速播放（純前端組合，後端零改動）。
const profileRefPaths = new Map();
const profileSources = new Map();
const profileDetails = new Map();

// UX8.1：切換 active 引擎的非阻斷影響摘要。資料全部取自既有 profiles 快取，不改 schema、不新增 API。
function engineSwitchImpactMessage(activeEngine) {
  const byEngine = new Map();
  profileDetails.forEach((row, character) => {
    const engine = String(row.engine || "").trim() || "qwen3_comfy";
    if (!activeEngine || engine === activeEngine) return;
    if ([engine, activeEngine].every(name => ["qwen3_comfy", "indextts_25"].includes(name))) return;
    if (!byEngine.has(engine)) byEngine.set(engine, []);
    byEngine.get(engine).push(character);
  });
  if (!byEngine.size) return "";
  const parts = Array.from(byEngine.entries())
    .map(([engine, names]) => `${names.length} 個角色的正式音色是用 ${engine} 定音（${names.join("、")}）`);
  return `${parts.join("；")}。台詞工作區會以 ⚠ 標示，仍可照常生成——若聽起來不對，再重新定音即可。`;
}

function setProfileCharacters(rows) {
  profileCharacters.clear();
  profileRefPaths.clear();
  profileSources.clear();
  profileDetails.clear();
  (rows || []).forEach(row => {
    const character = String(row.character_id || "").trim();
    if (character) {
      profileCharacters.add(character);
      profileRefPaths.set(character, String(row.ref_audio_path || "").trim());
      profileSources.set(character, String(row.ref_source || "candidate").trim() || "candidate");
      profileDetails.set(character, {...row});
    }
  });
  renderProfileCharacterOptions();
}

function renderProfileCharacterOptions() {
  const allowed = projectTreeState.loaded
    ? new Set(workspaceProjectCharacterIds())
    : null;
  const displayNames = new Set(
    Array.from(profileCharacters)
      .filter(character => !allowed || allowed.has(character))
      .map(character => characterDisplayName(character))
  );
  // datalist 只放最新顯示名稱；同一 option 同時有 value 與文字時，Chromium 會把兩者畫成兩行。
  $("#profile-character-options").innerHTML = Array.from(displayNames)
    .map(displayName => `<option value="${escapeAttr(displayName)}"></option>`).join("");
}

async function loadProfileCharacters() {
  const response = await fetch("/api/csv/voice_profiles");
  if (!response.ok) return;
  const payload = await response.json();
  setProfileCharacters(payload.rows);
}

function scriptCharacterIdFromInput(value, currentCharacter = "") {
  const rawValue = String(value ?? "");
  const inputName = rawValue.trim();
  const currentId = String(currentCharacter || "").trim();
  if (!inputName) return rawValue;

  // 原列的最新顯示名稱優先映回原技術 ID，避免名稱編輯後把關聯鍵寫進核心 CSV。
  if (currentId && characterDisplayName(currentId) === inputName) return currentId;
  // 專家仍可直接輸入既有技術 ID；離開欄位後會統一顯示最新名稱。
  if (profileCharacters.has(inputName) || characterLabels.has(inputName)) return inputName;

  const matches = new Set();
  characterLabels.forEach((displayName, characterId) => {
    if (displayName === inputName) matches.add(characterId);
  });
  profileCharacters.forEach(characterId => {
    if (characterDisplayName(characterId) === inputName) matches.add(characterId);
  });
  return matches.size === 1 ? Array.from(matches)[0] : rawValue;
}

function scriptInputDisplayValue(value, rowIndex, column) {
  return column === "character_id" ? characterDisplayName(value) : value;
}

function scriptInputStoredValue(value, rowIndex, column, previousValue) {
  return column === "character_id"
    ? scriptCharacterIdFromInput(value, previousValue)
    : value;
}

function validateScriptRows(rows) {
  const issues = [];
  const lineIds = new Map();
  rows.forEach((row, index) => {
    for (const column of ["line_id", "character_id", "text"]) {
      if (!String(row[column] || "").trim()) {
        issues.push({row: index + 1, column, message: `${column} 不可為空`});
      }
    }
    const lineId = String(row.line_id || "").trim();
    if (lineId && lineIds.has(lineId)) {
      issues.push({row: index + 1, column: "line_id", message: `line_id 與第 ${lineIds.get(lineId)} 列重複`});
    } else if (lineId) {
      lineIds.set(lineId, index + 1);
    }
    if (!/^[1-9]\d*$/.test(String(row.take_count || "").trim())) {
      issues.push({row: index + 1, column: "take_count", message: "take_count 必須是正整數"});
    }
  });
  return issues;
}

function decorateScriptInput(input, rowIndex, column, editor) {
  if (column === "character_id") {
    input.setAttribute("list", "profile-character-options");
    const character = String(editor.rows[rowIndex].character_id || "").trim();
    // 名稱在總覽更新時，同步既有台詞儲存格；正在輸入的欄位則等 blur 再正規化。
    if (document.activeElement !== input) input.value = characterDisplayName(character);
    const missing = !!character && !profileCharacters.has(character);
    input.classList.toggle("warning", missing);
    input.title = missing ? "此角色尚未定音；仍可儲存，但生成前必須先定音。" : "";
  } else if (column === "take_count") {
    input.type = "number";
    input.min = "1";
    input.step = "1";
  }
}

function renderScriptProfileBadge(row) {
  const character = String(row.character_id || "").trim();
  if (!character) return '<span class="profile-badge warn">未填角色</span>';
  return profileCharacters.has(character)
    ? '<span class="profile-badge ok">已定音</span>'
    : '<span class="profile-badge warn">未定音</span>';
}

function renderScriptCharacterDisplay(row) {
  const character = String(row.character_id || "").trim();
  if (!character) return '<span class="dim">未填角色</span>';
  return `<span class="mono" title="${escapeAttr(characterNameTitle(character))}">${escapeHtml(characterDisplayName(character))}</span>`;
}

function renderEmotionChips(editor) {
  const current = editor.visibleRowEntries()
    .map(entry => String(entry.row.emotion || "").trim())
    .filter(Boolean);
  const emotions = Array.from(new Set([...uiDefaults.emotions, ...(editor.options?.emotion || []), ...current]));
  const host = $("#emotion-chips");
  host.innerHTML = '<span class="dim">常用情緒：</span>' + (
    emotions.length
      ? emotions.map(emotion => `<button type="button" class="chip mono" data-emotion="${escapeAttr(emotion)}">${escapeHtml(emotion)}</button>`).join("")
      : '<span class="dim">目前沒有已使用的情緒，可直接在表格輸入。</span>'
  );
}

function updateScriptDerived(editor) {
  editor.refreshDerived();
  renderEmotionChips(editor);
}

/* ===== 就地錯誤與逐列狀態（U1.4）===== */
const productionPlanState = {
  lines: new Map(), errorIds: new Set(), usedLineIds: new Set(), payload: null,
};
const productionBatchState = {
  batches: [], replacementByLine: new Map(),
};
// 待辦佇列：逐句暫存的再生成／取代意圖，按右上「生成」才一次依序執行。
const productionQueueState = {
  entries: [], pendingByLine: new Map(), pendingCount: 0, pendingTakeCount: 0, run: {},
};

function acceptProductionQueue(payload) {
  productionQueueState.entries = Array.isArray(payload?.entries) ? payload.entries : [];
  productionQueueState.pendingByLine = new Map();
  productionQueueState.entries.forEach(entry => {
    if (String(entry.status || "") === "pending") {
      productionQueueState.pendingByLine.set(String(entry.line_id || ""), entry);
    }
  });
  productionQueueState.pendingCount = Number(payload?.pending_count || 0);
  productionQueueState.pendingTakeCount = Number(payload?.pending_take_count || 0);
  productionQueueState.run = payload?.run || {};
  renderQueueSummary();
}

// 右上「生成」按鈕同時承擔兩件事，文案要讓使用者看得出這次會做什麼。
function renderQueueSummary() {
  const button = $("#btn-production-generate");
  if (!button) return;
  const {pendingCount, pendingTakeCount} = productionQueueState;
  button.textContent = pendingCount ? `生成（含 ${pendingCount} 句待辦）` : "生成";
  button.title = pendingCount
    ? `先依序執行 ${pendingCount} 句待辦（共 ${pendingTakeCount} 個 take），再補齊其餘尚缺的 take`
    : "生成尚缺的 take；可先在各句排入再生成／取代待辦";
  const clearButton = $("#btn-clear-production-queue");
  if (clearButton) clearButton.hidden = pendingCount === 0;
}

async function loadProductionQueue() {
  try {
    const response = await fetch("/api/production/queue");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    acceptProductionQueue(payload);
  } catch (error) {
    toast(`載入待辦佇列失敗：${error.message}`, "err", 6000);
  }
}

// 排入待辦＝只記意圖，不啟動任何生成；成功後重繪該句狀態。
async function stageProductionQueueEntry({lineId, characterId, mode, count, errorTarget}) {
  const response = await fetch("/api/production/queue", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      line_id: lineId,
      character_id: characterId,
      mode,
      requested_count: count,
    }),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = payload.message || payload.errors?.[0]?.message || `HTTP ${response.status}`;
    if (errorTarget) $(errorTarget).textContent = message;
    throw new Error(message);
  }
  await loadProductionQueue();
  if (scriptEditor.columns.length) scriptEditor.refreshDerived();
  return payload.entry;
}

async function removeProductionQueueEntry(entryId) {
  try {
    const response = await fetch(`/api/production/queue/${encodeURIComponent(entryId)}`, {
      method: "DELETE",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    await loadProductionQueue();
    if (scriptEditor.columns.length) scriptEditor.refreshDerived();
    toast("已移除這句的待辦。", "ok", 4000);
  } catch (error) {
    toast(`移除待辦失敗：${error.message}`, "err", 6000);
  }
}

function acceptProductionBatches(payload) {
  productionBatchState.batches = Array.isArray(payload?.batches) ? payload.batches : [];
  productionBatchState.replacementByLine = new Map();
  const visibleStatuses = new Set(["queued", "running", "replacing", "replacement_incomplete"]);
  productionBatchState.batches.forEach(batch => {
    const lineId = String(batch.line_id || "");
    if (
      batch.mode === "replace"
      && visibleStatuses.has(batch.status)
      && !productionBatchState.replacementByLine.has(lineId)
    ) {
      productionBatchState.replacementByLine.set(lineId, batch);
    }
  });
}

async function loadUsedLineIds() {
  // 從 production 紀錄收集歷史上生成過的 line_id：自動編號會避開這些號碼，
  // 否則「刪光重寫」會編回舊號、與既有成品撞名而被 skip-exists 略過。
  try {
    const collected = new Set();
    let offset = 0;
    for (let page = 0; page < 10; page += 1) {
      const response = await fetch(`/api/logs/production_manifest?limit=500&offset=${offset}`);
      if (!response.ok) return;
      const payload = await response.json();
      (payload.rows || []).forEach(row => {
        const lineId = String(row.line_id || "").trim();
        if (lineId) collected.add(lineId);
      });
      offset += 500;
      if (offset >= Number(payload.total || 0)) break;
    }
    productionPlanState.usedLineIds = collected;
  } catch (error) {
    // 歷史編號屬輔助防撞資訊，查詢失敗時安靜略過。
  }
}

async function loadRecentErrorIds() {
  // 取最近錯誤的編號集合（errors.csv 的 line_id 欄同時承載 voice_design 的 voice_id）。
  try {
    const response = await fetch("/api/logs/errors?limit=300&sort_by=created_at&sort_dir=desc");
    if (!response.ok) return;
    const payload = await response.json();
    productionPlanState.errorIds = new Set(
      (payload.rows || []).map(row => String(row.line_id || "").trim()).filter(Boolean)
    );
  } catch (error) {
    // 錯誤標記屬輔助資訊，查詢失敗時安靜略過。
  }
}

async function toggleInlineError(button, params) {
  const anchorRow = button.closest("tr");
  if (!anchorRow) return;
  const next = anchorRow.nextElementSibling;
  if (next?.classList.contains("inline-error-row")) {
    next.remove();
    return;
  }
  anchorRow.closest("tbody")?.querySelectorAll(".inline-error-row").forEach(el => el.remove());
  const detailRow = document.createElement("tr");
  detailRow.className = "inline-error-row";
  const cell = document.createElement("td");
  cell.colSpan = anchorRow.children.length;
  cell.textContent = "查詢最近錯誤中…";
  detailRow.appendChild(cell);
  anchorRow.after(detailRow);
  try {
    const query = new URLSearchParams({...params, limit: "1", sort_by: "created_at", sort_dir: "desc"});
    const response = await fetch(`/api/logs/errors?${query}`);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    const row = (payload.rows || [])[0];
    if (!row) {
      cell.textContent = "找不到這一列的錯誤紀錄；可能尚未生成或錯誤已超出查詢範圍。";
      return;
    }
    cell.innerHTML = `
      <div class="inline-error-meta">${escapeHtml(row.created_at || "")}　${escapeHtml(row.stage || "")}${row.take ? `　take ${escapeHtml(row.take)}` : ""}</div>
      <div class="inline-error-text">${escapeHtml(row.error || "（無錯誤訊息）")}</div>
      <div class="dim" style="margin-top:4px">完整 traceback 可到「紀錄」頁展開複製。</div>`;
  } catch (error) {
    cell.textContent = `查詢錯誤失敗：${error.message}`;
  }
}

function renderScriptStatus(row) {
  const lineId = String(row.line_id || "").trim();
  const character = String(row.character_id || "").trim();
  if (!character || !String(row.text || "").trim()) {
    return '<span class="profile-badge">草稿（缺必填）</span>';
  }
  const plan = lineId ? productionPlanState.lines.get(lineId) : null;
  if (!plan) return '<span class="dim mono">尚未預估</span>';
  const target = Number(plan.target_count ?? plan.take_count ?? 0);
  const active = Number(plan.active_count ?? plan.exists ?? 0);
  const missing = Number(plan.missing_count ?? plan.pending ?? 0);
  const replacement = productionBatchState.replacementByLine.get(lineId);
  if (replacement?.status === "replacement_incomplete") {
    const requested = Number(replacement.requested_count || 0);
    const successful = Number(replacement.successful_new_count || 0);
    const remaining = Math.max(0, requested - successful);
    return `<span class="replacement-incomplete"><b>⚠ 取代未完成</b>
      <span>新版本 ${successful} / ${requested}・舊版本仍保留</span>
      <button type="button" data-replacement-complete="${escapeAttr(replacement.batch_id)}">${remaining ? `補完 ${remaining} 個` : "重試安全回收"}</button>
      <button type="button" data-replacement-cancel="${escapeAttr(replacement.batch_id)}">取消取代</button>
      ${replacement.last_error ? `<span class="why">${escapeHtml(replacement.last_error)}</span>` : ""}</span>`;
  }
  if (replacement) {
    return `<span class="profile-badge warn">取代批次進行中・舊版本仍保留</span>`;
  }
  const regenerateButton = active > 0
    ? `<button type="button" class="line-regenerate-button" data-line-regenerate="${escapeAttr(lineId)}"
        title="保持正式音色與既有 takes，新增一批表演版本">再生成</button>`
    : "";
  // 已排入待辦的句子顯示可撤銷的標記；再按「再生成」會覆寫同一句的待辦。
  const staged = productionQueueState.pendingByLine.get(lineId);
  const stagedBadge = staged
    ? `<span class="queue-staged-chip" title="按右上「生成」才會執行；再按「再生成」可改這一句的決定">
        ${staged.mode === "replace" ? "取代" : "再生成"} ×${Number(staged.requested_count || 0)}
        <button type="button" data-queue-remove="${escapeAttr(staged.entry_id)}" aria-label="移除這句的待辦">✕</button>
      </span>`
    : "";
  const actions = `${stagedBadge}${regenerateButton}`;
  if (plan.missing_profile && missing > 0) return '<span class="profile-badge warn">角色未定音</span>';
  if (target > 0 && active >= target) {
    const extra = Math.max(0, active - target);
    return `<span class="line-status-actions"><button type="button" class="line-takes-button" data-line-takes="${escapeAttr(lineId)}"
      title="目前 ${active} 個有效 take、目標 ${target}${extra ? `，多 ${extra} 個表演版本` : ""}；點擊行內試聽">✓ ${active}${extra ? ` / ${target}` : " takes"}</button>${actions}</span>`;
  }
  if (productionPlanState.errorIds.has(lineId)) {
    return `<span class="line-status-actions"><button type="button" class="line-error-button" data-line-error="${escapeAttr(lineId)}"
      title="目前 ${active}/${target}，曾有失敗紀錄；點擊查看最近一筆錯誤">⚠ ${active}/${target}</button>${actions}</span>`;
  }
  return `<span class="line-status-actions"><span class="profile-badge">${active} / ${target}・尚缺 ${missing}</span>${actions}</span>`;
}

/* ===== 行內 takes 展開（U2.4）===== */
function takesForLine(lineId) {
  for (const group of productionAuditionState.payload.groups || []) {
    for (const line of group.lines || []) {
      if (line.line_id === lineId) return line.takes || [];
    }
  }
  return [];
}

async function toggleInlineTakes(button, lineId) {
  const anchorRow = button.closest("tr");
  if (!anchorRow) return;
  const next = anchorRow.nextElementSibling;
  if (next?.classList.contains("inline-takes-row")) {
    clearAudioSelection();
    next.remove();
    return;
  }
  if (document.querySelector("#script-editor .inline-takes-row")) clearAudioSelection();
  anchorRow.closest("tbody")?.querySelectorAll(".inline-takes-row, .inline-error-row").forEach(el => el.remove());
  const detailRow = document.createElement("tr");
  detailRow.className = "inline-takes-row";
  const cell = document.createElement("td");
  cell.colSpan = anchorRow.children.length;
  cell.textContent = "載入成品中…";
  detailRow.appendChild(cell);
  anchorRow.after(detailRow);
  if (!productionAuditionState.loaded) await loadProductionAudition(true);
  const takes = takesForLine(lineId);
  if (!takes.length) {
    cell.textContent = "掃描不到這一句的成品；可到畫廊檢視重新整理。";
    return;
  }
  // G5：行內展開＝共用 take 卡的窄版變體；播放、下載、seek 與中繼資料行為均與畫廊一致。
  registerAudioItems(takes);
  cell.innerHTML = `<div class="inline-takes-toolbar"><span class="mono dim">${escapeHtml(lineId)}・${takes.length} takes</span>
      <span class="line-status-actions"><button type="button" class="line-regenerate-button" data-line-regenerate="${escapeAttr(lineId)}">再生成一批</button>
      <details class="line-more-actions"><summary>更多 ▾</summary>
        <button type="button" data-line-replace="${escapeAttr(lineId)}">取代現有 takes</button>
      </details></span></div>
    <div class="production-takes">${takes.map(take => buildTakeCardHtml(take, {
      download: true,
      audioKind: "production",
      characterId: take.character_id || "",
      lineId,
      selectionScope: `lines:inline:${lineId}`,
    })).join("")}</div>`;
  observeAuditionWaveforms();
  audioSelectionSyncVisible(`lines:inline:${lineId}`);
}

function updateProductionRegeneratePreview() {
  const dialog = $("#production-regenerate-dialog");
  const start = Number(dialog.dataset.nextTake || 0);
  const count = Number.parseInt($("#production-regenerate-count").value, 10);
  $("#production-regenerate-preview").textContent = Number.isInteger(count) && count > 0 && start > 0
    ? `將新增：Take ${start}${count > 1 ? ` ～ Take ${start + count - 1}` : ""}`
    : "請輸入 1 以上的生成數量。";
}

function openProductionRegenerateDialog(lineId) {
  if (scriptEditor.dirty) {
    toast("請先儲存台詞，再建立再生成批次。", "warn");
    return;
  }
  const row = scriptEditor.rows.find(item => String(item.line_id || "").trim() === lineId);
  const plan = productionPlanState.lines.get(lineId);
  const active = Number(plan?.active_count ?? plan?.exists ?? 0);
  if (!row || !plan || active < 1) {
    toast("此句目前沒有可保留的有效 take，請先使用普通生成補足。", "warn");
    return;
  }
  const dialog = $("#production-regenerate-dialog");
  dialog.dataset.lineId = lineId;
  dialog.dataset.characterId = String(row.character_id || "").trim();
  dialog.dataset.nextTake = String(Number(plan.next_take_number || 1));
  $("#production-regenerate-current").textContent = `此句目前有 ${active} 個有效 take`;
  $("#production-regenerate-count").value = String(Math.max(1, Number(plan.target_count || row.take_count || 1)));
  $("#production-regenerate-error").textContent = "";
  $("#btn-production-regenerate-submit").disabled = false;
  updateProductionRegeneratePreview();
  dialog.showModal();
  $("#production-regenerate-count").focus();
  $("#production-regenerate-count").select();
}

function openProductionReplaceDialog(lineId) {
  if (scriptEditor.dirty) {
    toast("請先儲存台詞，再建立取代批次。", "warn");
    return;
  }
  const row = scriptEditor.rows.find(item => String(item.line_id || "").trim() === lineId);
  const plan = productionPlanState.lines.get(lineId);
  const active = Number(plan?.active_count ?? plan?.exists ?? 0);
  if (!row || !plan || active < 1) {
    toast("此句目前沒有可取代的有效 take。", "warn");
    return;
  }
  if (productionBatchState.replacementByLine.has(lineId)) {
    toast("此句已有尚未關閉的取代批次。", "warn");
    return;
  }
  const dialog = $("#production-replace-dialog");
  dialog.dataset.lineId = lineId;
  dialog.dataset.characterId = String(row.character_id || "").trim();
  $("#production-replace-current").textContent = `目前有效：${active} 個 take`;
  $("#production-replace-count").value = String(Math.max(1, Number(plan.target_count || row.take_count || 1)));
  $("#production-replace-error").textContent = "";
  $("#btn-production-replace-submit").disabled = false;
  dialog.showModal();
  $("#production-replace-count").focus();
  $("#production-replace-count").select();
}

// 常駐預估（U2.4）：顯示在「生成」主按鈕旁，未定音角色可點擊直達選音。
function renderPlanInline(payload) {
  const host = $("#plan-inline");
  if (!host) return;
  const missing = payload.missing_profiles || [];
  // E4：profile 引擎與 active 引擎不符的警告（可續跑，由使用者判斷 ref 是否通用）。
  const mismatches = payload.engine_mismatches || [];
  const mismatchNote = mismatches.length
    ? `、<span class="mono" title="這些角色的正式音色由其他引擎定音：${escapeAttr(
        mismatches.map(item => `${item.character_id}（${item.profile_engine}）`).join("、")
      )}；目前 active 引擎為 ${escapeAttr(payload.active_engine || "")}。可續跑，但建議確認 ref 音檔通用性。">⚠ ${mismatches.length} 角色音色來自其他引擎</span>`
    : "";
  // UX2.1：缺音色不必展開預估卡就看得到，並直接寫出「會有幾個 take 生不出來」的代價。
  const missingTakes = Number(payload.missing_profile_takes) || 0;
  host.innerHTML = `${payload.pending} 個 take 待生成、目前 ${payload.active_count ?? payload.skipped_exists} 個有效 take` + (
    missing.length
      ? `、<button type="button" class="line-error-button warn" data-plan-missing="${escapeAttr(missing[0])}"
          title="尚未定音：${escapeAttr(missing.join("、"))}；點擊直達該角色的選音">⚠ ${missing.length} 角色未定音${
            missingTakes ? `（${missingTakes} 個 take 生不出來）` : ""
          }</button>`
      : ""
  ) + mismatchNote;
  host.querySelector("[data-plan-missing]")?.addEventListener("click", event => {
    gotoAuditionCharacter(event.currentTarget.dataset.planMissing);
  });
}

let productionPlanLoading = false;

function scopedProductionPlanPayload(payload) {
  if (!projectTreeState.loaded) return payload;
  const allowed = new Set(workspaceActiveCharacterIds());
  const items = (payload.items || []).filter(item => allowed.has(item.character_id));
  const lines = (payload.lines || []).filter(line => allowed.has(line.character_id));
  const missingProfiles = Array.from(new Set(
    lines
      .filter(line => line.missing_profile && Number(line.missing_count ?? line.pending ?? 0) > 0)
      .map(line => line.character_id)
  ));
  const targetCount = lines.reduce((total, line) => total + Number(line.target_count ?? line.take_count ?? 0), 0);
  const activeCount = lines.reduce((total, line) => total + Number(line.active_count ?? line.exists ?? 0), 0);
  const missingCount = lines.reduce((total, line) => total + Number(line.missing_count ?? line.pending ?? 0), 0);
  const skippedExists = lines.reduce((total, line) => total + Math.min(
    Number(line.active_count ?? line.exists ?? 0),
    Number(line.target_count ?? line.take_count ?? 0),
  ), 0);
  return {
    ...payload,
    total: targetCount,
    target_count: targetCount,
    active_count: activeCount,
    missing_count: missingCount,
    skipped_exists: skippedExists,
    pending: missingCount,
    missing_profile_count: missingProfiles.length,
    missing_profile_takes: lines
      .filter(line => line.missing_profile)
      .reduce((total, line) => total + Number(line.missing_count ?? line.pending ?? 0), 0),
    missing_profiles: missingProfiles,
    items,
    lines,
    engine_mismatches: (payload.engine_mismatches || [])
      .filter(item => allowed.has(item.character_id)),
  };
}

function renderProductionPlanScope(rawPayload) {
  const payload = scopedProductionPlanPayload(rawPayload);
  $("#plan-total").textContent = payload.total;
  $("#plan-skipped").textContent = payload.skipped_exists;
  $("#plan-missing").textContent = payload.missing_profile_count;
  $("#production-plan-summary").textContent = `${workspaceScopeLabel({activeCharacter: true})}：目標 ${payload.total} take・目前 ${payload.active_count}・待生成 ${payload.pending}・缺音色 ${payload.missing_profile_count}`;
  const missing = payload.missing_profiles || [];
  const planDetails = $("#production-plan-details");
  planDetails.classList.toggle("has-missing", missing.length > 0);
  if (missing.length > 0) planDetails.open = true;
  if (!missing.length) $("#btn-production-generate-anyway").hidden = true;
  $("#production-plan-detail").textContent = missing.length
    ? `待處理 ${payload.pending} take；尚未定音：${missing.join("、")}`
    : `待處理 ${payload.pending} take；目前範圍所有角色都已定音。`;
  productionPlanState.lines = new Map(
    (payload.lines || []).map(line => [String(line.line_id || ""), line])
  );
  const retryable = payload.pending > 0 && payload.active_count > 0;
  $("#btn-retry-failed").hidden = !retryable;
  renderPlanInline(payload);
  if (scriptEditor.columns.length) scriptEditor.refreshDerived();
  return payload;
}

async function loadProductionPlan() {
  if (productionPlanLoading) return null;
  productionPlanLoading = true;
  $("#production-plan-summary").textContent = "正在重新預估…";
  $("#production-plan-detail").textContent = "載入預估中…";
  try {
    const [response, batchesResponse] = await Promise.all([
      fetch("/api/production/plan"),
      fetch("/api/production/batches"),
      loadRecentErrorIds(),
      loadUsedLineIds(),
      loadProductionQueue(),
    ]);
    const payload = await response.json().catch(() => ({}));
    const batchesPayload = await batchesResponse.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || payload.errors?.[0]?.message || `HTTP ${response.status}`);
    if (!batchesResponse.ok) throw new Error(batchesPayload.message || `HTTP ${batchesResponse.status}`);
    acceptProductionBatches(batchesPayload);
    productionPlanState.payload = payload;
    return renderProductionPlanScope(payload);
  } catch (error) {
    $("#production-plan-summary").textContent = "預估失敗；展開查看原因";
    $("#production-plan-detail").textContent = `預估失敗：${error.message}`;
    toast(`載入生成預估失敗：${error.message}`, "err");
    return null;
  } finally {
    productionPlanLoading = false;
  }
}

function autoFillLineIds(editor) {
  // line_id 全自動（U1.3）：儲存與生成前補齊空白編號，接續同前綴的最大既有號碼；
  // 同時避開歷史上生成過的編號（表裡刪掉的舊句），免得與既有成品撞名。
  const prefix = $("#line-prefix").value;
  const escaped = prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(`^${escaped}(\\d+)$`);
  let max = 0;
  const bump = value => {
    const match = String(value || "").trim().match(pattern);
    if (match) max = Math.max(max, Number(match[1]));
  };
  editor.rows.forEach(row => bump(row.line_id));
  productionPlanState.usedLineIds.forEach(bump);
  const start = Number.parseInt($("#line-start").value, 10);
  let next = Math.max(max + 1, Number.isInteger(start) && start > 0 ? start : 1);
  let filled = 0;
  editor.rows.forEach(row => {
    if (!String(row.line_id || "").trim()) {
      row.line_id = `${prefix}${String(next).padStart(3, "0")}`;
      next += 1;
      filled += 1;
    }
  });
  if (filled) editor.renderRows();
  return filled;
}

const scriptEditor = new CsvEditor({
  name: "script",
  tab: "lines",
  host: "#script-editor",
  displayName: "台詞表",
  newRow: editor => {
    // 新列自動帶入上一列的角色與情緒（可改），take 數用記憶的預設值。
    const previous = editor.rows[editor.rows.length - 1] || {};
    return {
      ...editor.emptyRow(),
      character_id: String(
        workspaceContext.selectedCharacterId
        || editor.visibleRowEntries().at(-1)?.row?.character_id
        || previous.character_id
        || workspaceProjectCharacterIds()[0]
        || ""
      ),
      emotion: String(previous.emotion || ""),
      take_count: String(previous.take_count || uiDefaults.take_count),
    };
  },
  canAdd: () => !projectTreeState.loaded || workspaceActiveCharacterIds().length > 0,
  addBlockedMessage: "目前專案沒有角色；請先從總覽新增角色。",
  rowFilter: row => {
    if (!projectTreeState.loaded) return true;
    return new Set(workspaceActiveCharacterIds()).has(String(row.character_id || "").trim());
  },
  emptyFilterMessage: "目前專案／角色還沒有台詞；按「新增一列」會自動帶入目前角色。",
  beforeSave: editor => autoFillLineIds(editor),
  // 儲存後自動重新預估，狀態欄與常駐預估立即反映最新內容。
  afterSave: () => loadProductionPlan(),
  labels: {
    line_id: "line_id",
    character_id: "character_id",
    text: "台詞",
    emotion: "情緒",
    take_count: "take 數",
  },
  multiline: ["text"],
  mono: ["line_id", "character_id", "emotion", "take_count"],
  // 引導層只露出 台詞｜角色｜情緒；line_id 與 take 數收進專家層（自動產生／全域預設）。
  visibleColumns: () => expertModeEnabled
    ? ["line_id", "character_id", "text", "emotion", "take_count"]
    : ["text", "character_id", "emotion"],
  inputDisplayValue: scriptInputDisplayValue,
  inputStoredValue: scriptInputStoredValue,
  validate: validateScriptRows,
  decorateInput: decorateScriptInput,
  onChange: (rows, rowIndex, column, editor) => {
    renderEmotionChips(editor);
    // 台詞文字不在輸出檔名裡：已生成過成品的句子改字後，同名檔會被 skip-exists 略過。
    // 因此清空編號，儲存時自動換新號重新生成；舊成品保留不動。
    if (column === "text") {
      const row = rows[rowIndex];
      const lineId = String(row.line_id || "").trim();
      const plan = lineId ? productionPlanState.lines.get(lineId) : null;
      if (plan && plan.exists > 0) {
        row.line_id = "";
        editor.refreshDerived();
        const input = editor.host.querySelector(`[data-row="${rowIndex}"][data-column="line_id"]`);
        if (input) input.value = "";
        toast(`「${lineId}」已生成過成品：修改台詞後會換新編號重新生成，舊成品保留。`, "warn", 6500);
      }
    }
  },
  afterLoad: async editor => {
    await loadProfileCharacters();
    updateScriptDerived(editor);
    await loadProductionPlan();
  },
  computedColumns: [
    {key: "display_name", label: "角色名稱", render: renderScriptCharacterDisplay},
    {key: "profile", label: "定音狀態", render: renderScriptProfileBadge, expertOnly: true},
    {key: "status", label: "狀態", render: renderScriptStatus},
  ],
});

$("#script-editor").addEventListener("click", event => {
  const completeButton = event.target.closest("[data-replacement-complete]");
  if (completeButton) {
    completeProductionReplacement(completeButton.dataset.replacementComplete);
    return;
  }
  const cancelButton = event.target.closest("[data-replacement-cancel]");
  if (cancelButton) {
    cancelProductionReplacement(cancelButton.dataset.replacementCancel);
    return;
  }
  const replaceButton = event.target.closest("[data-line-replace]");
  if (replaceButton) {
    openProductionReplaceDialog(replaceButton.dataset.lineReplace);
    return;
  }
  const queueRemoveButton = event.target.closest("[data-queue-remove]");
  if (queueRemoveButton) {
    removeProductionQueueEntry(queueRemoveButton.dataset.queueRemove);
    return;
  }
  const regenerateButton = event.target.closest("[data-line-regenerate]");
  if (regenerateButton) {
    openProductionRegenerateDialog(regenerateButton.dataset.lineRegenerate);
    return;
  }
  const errorButton = event.target.closest("[data-line-error]");
  if (errorButton) {
    toggleInlineError(errorButton, {line_id: errorButton.dataset.lineError});
    return;
  }
  const takesButton = event.target.closest("[data-line-takes]");
  if (takesButton) toggleInlineTakes(takesButton, takesButton.dataset.lineTakes);
});

function showReplacementCompletedToast(batch) {
  const oldCount = Array.isArray(batch.old_active_files) ? batch.old_active_files.length : 0;
  const newCount = Number(batch.successful_new_count || batch.requested_count || 0);
  toast(
    `已用 ${newCount} 個新版本取代 ${oldCount} 個舊 takes。`,
    "ok",
    8000,
    {label: "復原舊 takes", run: () => undoProductionReplacement(batch.batch_id)},
  );
}

async function completeProductionReplacement(batchId) {
  try {
    const response = await fetch(`/api/production/batches/${encodeURIComponent(batchId)}/complete`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({server: configuredComfyServer || detectedComfyServer}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    if (payload.job) {
      acceptJobState(payload.job);
      openJobDrawer();
      toast("已開始補完取代批次；舊版本仍會保留到全部成功。", "ok");
    } else if (payload.batch?.status === "replaced") {
      showReplacementCompletedToast(payload.batch);
    }
    await loadProductionPlan();
  } catch (error) {
    toast(`無法補完取代：${error.message}`, "err", 6500);
  }
}

async function cancelProductionReplacement(batchId) {
  try {
    const response = await fetch(`/api/production/batches/${encodeURIComponent(batchId)}/cancel`, {
      method: "POST",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    toast("已取消取代；舊版本與已成功的新版本全部保留。", "ok", 6000);
    await loadProductionPlan();
    productionAuditionState.loaded = false;
  } catch (error) {
    toast(`無法取消取代：${error.message}`, "err", 6500);
  }
}

async function undoProductionReplacement(batchId) {
  try {
    const response = await fetch(`/api/production/batches/${encodeURIComponent(batchId)}/undo`, {
      method: "POST",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    if (!payload.complete) {
      const conflicts = payload.restore?.file_conflicts?.length || 0;
      throw new Error(`部分舊 take 無法復原${conflicts ? `（${conflicts} 個路徑衝突）` : ""}`);
    }
    toast("舊 takes 已安全復原；新版本也完整保留。", "ok", 6000);
    productionAuditionState.loaded = false;
    await loadProductionPlan();
    if (currentTab === "lines") await loadProductionAudition(true);
  } catch (error) {
    toast(`復原舊 takes 失敗：${error.message}`, "err", 7000);
  }
}

async function handleProductionBatchJobSettled(job) {
  if (!job?.batch_id || !["replace_batch", "complete_replacement"].includes(job.generation_mode)) return;
  try {
    const response = await fetch(`/api/production/batches?line_id=${encodeURIComponent(job.line_id || "")}`);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    acceptProductionBatches(payload);
    const batch = (payload.batches || []).find(item => item.batch_id === job.batch_id);
    if (batch?.status === "replaced") showReplacementCompletedToast(batch);
    else if (batch?.status === "replacement_incomplete") {
      const remaining = Math.max(0, Number(batch.requested_count || 0) - Number(batch.successful_new_count || 0));
      toast(
        remaining
          ? `取代未完成：還有 ${remaining} 個新版本待補；舊版本完全保留。`
          : "新版本已完成，但舊版本尚未安全移入回收站；可按重試安全回收。",
        "warn",
        8000,
      );
    }
    if (scriptEditor.columns.length) scriptEditor.refreshDerived();
  } catch (error) {
    toast(`讀取取代結果失敗：${error.message}`, "err", 6500);
  }
}

$("#production-regenerate-count").addEventListener("input", updateProductionRegeneratePreview);
$("#btn-production-regenerate-cancel").addEventListener("click", () => {
  $("#production-regenerate-dialog").close();
});
$("#production-regenerate-form").addEventListener("submit", async event => {
  event.preventDefault();
  const dialog = $("#production-regenerate-dialog");
  const count = Number.parseInt($("#production-regenerate-count").value, 10);
  if (!Number.isInteger(count) || count < 1 || count > 1000) {
    $("#production-regenerate-error").textContent = "再生成數量必須介於 1 與 1000。";
    return;
  }
  const submit = $("#btn-production-regenerate-submit");
  submit.disabled = true;
  $("#production-regenerate-error").textContent = "";
  try {
    // 只排入待辦；實際生成統一由右上「生成」依序觸發。
    await stageProductionQueueEntry({
      lineId: dialog.dataset.lineId,
      characterId: dialog.dataset.characterId,
      mode: "append",
      count,
      errorTarget: "#production-regenerate-error",
    });
    dialog.close();
    toast(`已排入待辦：這一句再生成 ${count} 個。按右上「生成」開始執行。`, "ok", 6000);
  } catch {
    // 錯誤訊息已寫入 dialog 內的錯誤區塊。
    submit.disabled = false;
  }
});

$("#btn-production-replace-cancel").addEventListener("click", () => {
  $("#production-replace-dialog").close();
});
$("#production-replace-form").addEventListener("submit", async event => {
  event.preventDefault();
  const dialog = $("#production-replace-dialog");
  const count = Number.parseInt($("#production-replace-count").value, 10);
  if (!Number.isInteger(count) || count < 1 || count > 1000) {
    $("#production-replace-error").textContent = "取代批次數量必須介於 1 與 1000。";
    return;
  }
  const submit = $("#btn-production-replace-submit");
  submit.disabled = true;
  $("#production-replace-error").textContent = "";
  try {
    // 同樣只排入待辦；舊 takes 的安全回收仍由執行時建立的取代 batch 負責。
    await stageProductionQueueEntry({
      lineId: dialog.dataset.lineId,
      characterId: dialog.dataset.characterId,
      mode: "replace",
      count,
      errorTarget: "#production-replace-error",
    });
    dialog.close();
    toast(
      `已排入待辦：這一句以 ${count} 個新版本取代。按右上「生成」開始執行；`
      + "舊 takes 會保留到新版本完整成功。",
      "ok",
      7000,
    );
  } catch {
    // 錯誤訊息已寫入 dialog 內的錯誤區塊。
    submit.disabled = false;
  }
});

$("#emotion-chips").addEventListener("click", event => {
  const button = event.target.closest("[data-emotion]");
  const visibleRows = scriptEditor.visibleRowEntries();
  if (!button || !visibleRows.length) return;
  const active = scriptEditor.activeCell;
  const rowIndex = active && active.column === "emotion"
    && visibleRows.some(entry => entry.rowIndex === active.row)
      ? active.row
      : visibleRows[0].rowIndex;
  scriptEditor.rows[rowIndex].emotion = button.dataset.emotion;
  const input = scriptEditor.host.querySelector(`[data-row="${rowIndex}"][data-column="emotion"]`);
  if (input) {
    input.value = button.dataset.emotion;
    input.focus();
  }
  scriptEditor.setDirty(true);
});

$("#btn-fill-line-ids").addEventListener("click", async () => {
  if (!scriptEditor.columns.length) await scriptEditor.load();
  const prefix = $("#line-prefix").value;
  const start = Number.parseInt($("#line-start").value, 10);
  if (!Number.isInteger(start) || start < 0) {
    toast("起始號必須是 0 以上的整數。", "err");
    $("#line-start").focus();
    return;
  }
  let next = start;
  let filled = 0;
  scriptEditor.rows.forEach(row => {
    if (!String(row.line_id || "").trim()) {
      row.line_id = `${prefix}${String(next).padStart(3, "0")}`;
      next += 1;
      filled += 1;
    }
  });
  if (!filled) {
    toast("目前沒有空白 line_id。", "warn");
    return;
  }
  scriptEditor.renderRows();
  scriptEditor.setDirty(true);
  toast(`已補齊 ${filled} 個台詞編號，請確認後儲存。`, "ok");
});

// UX2.1：缺音色的台詞送出去只會逐句失敗，先擋下並定位到第一列，
// 再由「仍要生成其餘台詞」讓使用者明確選擇略過它們——不新增確認對話框。
function blockOnMissingProfiles(plan) {
  const missing = plan.missing_profiles || [];
  if (!missing.length) return false;
  const missingSet = new Set(missing);
  const rowIndex = scriptEditor.rows.findIndex(
    row => missingSet.has(String(row.character_id || "").trim())
  );
  if (rowIndex >= 0) {
    setLinesView("table");
    scriptEditor.focusIssue({row: rowIndex + 1, column: "character_id"});
  }
  const takes = Number(plan.missing_profile_takes) || 0;
  toast(
    `「${missing.join("、")}」還沒有正式音色${takes ? `，${takes} 個 take 生不出來` : ""}。`
    + "請先完成定音，或按「仍要生成其餘台詞」略過這些句子。",
    "warn",
    9000,
  );
  $("#btn-production-generate-anyway").hidden = false;
  return true;
}

// 送出前共用準備：補存、欄位驗證、重新預估；回傳 plan 或 null（已擋下）。
async function prepareProductionRun() {
  if (!scriptEditor.columns.length) await scriptEditor.load();
  if (scriptEditor.dirty && !(await scriptEditor.save())) return null;
  const issues = scriptEditor.validateRows();
  if (issues.length) {
    scriptEditor.focusIssue(issues[0]);
    return null;
  }
  return await loadProductionPlan();
}

async function runProductionJob() {
  const visibleRows = scriptEditor.visibleRowEntries().map(entry => entry.row);
  const lastTake = Number.parseInt(visibleRows.at(-1)?.take_count, 10);
  const usedEmotions = visibleRows.map(row => String(row.emotion || "").trim()).filter(Boolean);
  saveUiDefaults({
    ...(Number.isInteger(lastTake) && lastTake > 0 ? {take_count: lastTake} : {}),
    emotions: Array.from(new Set([...usedEmotions, ...uiDefaults.emotions])),
  });
  $("#btn-production-generate-anyway").hidden = true;
  // 有待辦時走佇列：先依序跑完每一句的再生成／取代，再由後端接一個補缺 job。
  // 沒有待辦時維持原本單一 production job 的語意，行為不變。
  if (productionQueueState.pendingCount > 0) {
    await runProductionQueue();
    return;
  }
  await startWebJob("production", {character_ids: workspaceActiveCharacterIds()});
}

async function runProductionQueue() {
  const pending = productionQueueState.pendingCount;
  try {
    const response = await fetch("/api/production/queue/run", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        server: configuredComfyServer || detectedComfyServer,
        character_ids: workspaceActiveCharacterIds(),
        include_backfill: true,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    if (payload.job) acceptJobState(payload.job);
    openJobDrawer();
    toast(`已開始執行 ${pending} 句待辦，完成後會自動補齊其餘尚缺的 take。`, "ok", 7000);
    await loadProductionQueue();
  } catch (error) {
    toast(`執行待辦失敗：${error.message}`, "err", 7000);
  }
}

async function clearProductionQueue() {
  try {
    const response = await fetch("/api/production/queue", {method: "DELETE"});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    await loadProductionQueue();
    if (scriptEditor.columns.length) scriptEditor.refreshDerived();
    toast(`已清空 ${Number(payload.removed || 0)} 句待辦。`, "ok", 5000);
  } catch (error) {
    toast(`清空待辦失敗：${error.message}`, "err", 6000);
  }
}

$("#btn-production-generate").addEventListener("click", async () => {
  const plan = await prepareProductionRun();
  if (!plan) return;
  if (blockOnMissingProfiles(plan)) return;
  await runProductionJob();
});

$("#btn-clear-production-queue").addEventListener("click", clearProductionQueue);

// UX2.1：使用者已看過缺音色警告後的明確讓步——缺音色的句子照舊由 skip／失敗處理，其餘正常生成。
$("#btn-production-generate-anyway").addEventListener("click", async () => {
  const plan = await prepareProductionRun();
  if (!plan) return;
  await runProductionJob();
});

$("#btn-retry-failed").addEventListener("click", async () => {
  const plan = await prepareProductionRun();
  if (!plan) return;
  if (!plan.pending) {
    toast("沒有待補的 take，全部成品都已存在。", "warn");
    return;
  }
  // UX2.1：補洞同樣走缺音色前置檢查，否則缺音色的洞每次重試都會再失敗一輪。
  if (blockOnMissingProfiles(plan)) return;
  // 重試＝重跑整批；既有成品由 skip-exists 規則自動略過，效果等於只補洞。
  await runProductionJob();
});

$("#btn-refresh-production-plan").addEventListener("click", async () => {
  if (scriptEditor.dirty) {
    toast("目前有未儲存台詞；預估以磁碟上已儲存內容為準。", "warn");
  }
  await loadProductionPlan();
});
