
/* ===== 音色設計分頁 ===== */
function normalizeVoiceDescription(value) {
  return String(value ?? "").replace(/\r\n?/g, "\n").trim();
}

function getVoiceDescriptionLength(value) {
  // Array.from 與 Python len 同樣以 Unicode code point 計數，避免 Emoji 在兩端差一倍。
  return Array.from(normalizeVoiceDescription(value)).length;
}

function getVoiceDescriptionMaxLength(editor = voiceDesignEditor) {
  const value = Number(editor?.options?.voice_description_max_length);
  return Number.isInteger(value) && value > 0 ? value : null;
}

function validateVoiceDescription(value, editor = voiceDesignEditor) {
  const length = getVoiceDescriptionLength(value);
  const maximum = getVoiceDescriptionMaxLength(editor);
  if (!normalizeVoiceDescription(value)) return {length, maximum, message: "音色描述不可為空"};
  if (maximum !== null && length > maximum) {
    return {length, maximum, message: `音色描述不可超過 ${maximum} 字（目前 ${length} 字）`};
  }
  return {length, maximum, message: ""};
}

function voiceDescriptionCounterHtml(value, id = "") {
  const result = validateVoiceDescription(value);
  const overLimit = result.maximum !== null && result.length > result.maximum;
  const label = result.maximum === null ? `${result.length} 字` : `${result.length} / ${result.maximum} 字`;
  return `<div class="voice-description-meta${overLimit ? " invalid" : ""}"${id ? ` id="${escapeAttr(id)}"` : ""}>${escapeHtml(overLimit ? result.message : label)}</div>`;
}

function renderVoiceDescriptionCounter(input, effectiveValue = input?.value || "") {
  if (!input) return;
  let counter = input.nextElementSibling;
  if (!counter?.classList.contains("voice-description-meta")) {
    counter = document.createElement("div");
    counter.className = "voice-description-meta";
    input.insertAdjacentElement("afterend", counter);
  }
  const result = validateVoiceDescription(effectiveValue);
  const overLimit = result.maximum !== null && result.length > result.maximum;
  counter.classList.toggle("invalid", overLimit);
  counter.textContent = overLimit
    ? result.message
    : (result.maximum === null ? `${result.length} 字` : `${result.length} / ${result.maximum} 字`);
  if (!counter.id) counter.id = `voice-description-counter-${input.dataset.row ?? "guided"}`;
  input.setAttribute("aria-describedby", counter.id);
  input.setAttribute("aria-invalid", String(overLimit));
}

function voiceDesignMetadata(rows) {
  const current = {voice_id: "", character_id: "", voice_design_prompt: ""};
  const counters = new Map();
  const groups = new Map();
  return rows.map(row => {
    for (const column of Object.keys(current)) {
      const value = column === "voice_design_prompt"
        ? normalizeVoiceDescription(row[column])
        : String(row[column] || "").trim();
      if (value) current[column] = value;
    }
    const key = `${current.voice_id}\u0000${current.character_id}`;
    const sample = (counters.get(key) || 0) + 1;
    counters.set(key, sample);
    if (!groups.has(key)) groups.set(key, groups.size);
    return {...current, sample, groupIndex: groups.get(key)};
  });
}

function safeFilenamePart(value) {
  const cleaned = String(value || "").trim().replace(/[<>:"/\\|?*\s]+/g, "_");
  return cleaned.replace(/^[._]+|[._]+$/g, "") || "unknown";
}

function validateVoiceDesign(rows) {
  const metadata = voiceDesignMetadata(rows);
  const issues = [];
  rows.forEach((row, index) => {
    const meta = metadata[index];
    for (const column of ["voice_id", "character_id", "voice_design_prompt"]) {
      if (!meta[column]) {
        issues.push({row: index + 1, column, message: `${column} 不可為空，且沒有前一列可沿用`});
      }
    }
    const explicitPrompt = normalizeVoiceDescription(row.voice_design_prompt);
    if (explicitPrompt) {
      const promptResult = validateVoiceDescription(explicitPrompt);
      if (promptResult.message) {
        issues.push({row: index + 1, column: "voice_design_prompt", message: promptResult.message});
      }
    }
    if (!String(row.audition_text || "").trim()) {
      issues.push({row: index + 1, column: "audition_text", message: "audition_text 不可為空"});
    }
    if (!/^[1-9]\d*$/.test(String(row.audition_count || "").trim())) {
      issues.push({row: index + 1, column: "audition_count", message: "audition_count 必須是正整數"});
    }
  });
  return issues;
}

function decorateVoiceDesignInput(input, rowIndex, column, editor) {
  const inheritedColumns = ["voice_id", "character_id", "voice_design_prompt"];
  if (!inheritedColumns.includes(column)) return;
  const value = String(editor.rows[rowIndex][column] || "").trim();
  const inherited = voiceDesignMetadata(editor.rows)[rowIndex][column];
  input.classList.toggle("inherited", !value && !!inherited);
  input.placeholder = value ? "" : (inherited ? `↳ ${inherited}` : "尚無可沿用值");
  if (column === "voice_design_prompt") {
    renderVoiceDescriptionCounter(input, value || inherited);
  }
}

function voiceDesignSamplePreview(row, rowIndex, editor) {
  const meta = voiceDesignMetadata(editor.rows)[rowIndex];
  return `<span class="sample-preview">sample${String(meta.sample).padStart(2, "0")}</span>`;
}

function voiceDesignFilenamePreview(row, rowIndex, editor) {
  const meta = voiceDesignMetadata(editor.rows)[rowIndex];
  if (!meta.voice_id || !meta.character_id) return '<span class="dim">欄位未完整</span>';
  const prefix = `${safeFilenamePart(meta.voice_id)}_${safeFilenamePart(meta.character_id)}_sample${String(meta.sample).padStart(2, "0")}_candidate`;
  const count = Number.parseInt(row.audition_count, 10);
  const first = `${prefix}01.wav`;
  const last = Number.isInteger(count) && count > 1 ? ` ～ ${prefix}${String(count).padStart(2, "0")}.wav` : "";
  return `<div class="filename-preview">${escapeHtml(first + last)}</div>`;
}

function voiceDesignRowClass(row, rowIndex, editor) {
  return `voice-group-${voiceDesignMetadata(editor.rows)[rowIndex].groupIndex % 3}`;
}

function materializeVoiceDesignRows(rows) {
  const metadata = voiceDesignMetadata(rows);
  return rows.map((row, index) => ({
    ...row,
    voice_id: metadata[index].voice_id,
    character_id: metadata[index].character_id,
    voice_design_prompt: metadata[index].voice_design_prompt,
  }));
}

function compactVoiceDesignRows(rows) {
  let previous = null;
  return rows.map(row => {
    const compacted = {...row};
    for (const column of ["voice_id", "character_id", "voice_design_prompt"]) {
      const value = column === "voice_design_prompt"
        ? normalizeVoiceDescription(row[column])
        : String(row[column] || "").trim();
      compacted[column] = previous && previous[column] === value ? "" : value;
    }
    previous = {
      voice_id: String(row.voice_id || "").trim(),
      character_id: String(row.character_id || "").trim(),
      voice_design_prompt: normalizeVoiceDescription(row.voice_design_prompt),
    };
    return compacted;
  });
}

function removeVoiceDesignRow(rows, rowIndex) {
  const materialized = materializeVoiceDesignRows(rows);
  materialized.splice(rowIndex, 1);
  return compactVoiceDesignRows(materialized);
}

function reorderVoiceDesignRows(rows, from, to) {
  const materialized = materializeVoiceDesignRows(rows);
  const [moved] = materialized.splice(from, 1);
  materialized.splice(to, 0, moved);
  return compactVoiceDesignRows(materialized);
}

function voiceDesignErrorBadge(row, rowIndex, editor) {
  // errors.csv 的 line_id 欄在 voice_design 階段承載 voice_id（既有寫入格式）。
  const voiceId = voiceDesignMetadata(editor.rows)[rowIndex].voice_id;
  if (!voiceId || !productionPlanState.errorIds.has(voiceId)) return '<span class="dim mono">—</span>';
  return `<button type="button" class="line-error-button" data-voice-error="${escapeAttr(voiceId)}"
    title="這個音色曾有生成失敗紀錄；點擊查看最近一筆錯誤">⚠ 曾失敗</button>`;
}

const voiceDesignEditor = new CsvEditor({
  name: "voice_design",
  tab: "voices",
  host: "#voice-design-editor",
  displayName: "音色設計表",
  newRow: editor => ({
    ...editor.emptyRow(),
    voice_id: nextVoiceId(),
    character_id: workspaceContext.selectedCharacterId
      || voicesState.selected
      || workspaceProjectCharacterIds()[0]
      || "",
    audition_count: String(uiDefaults.audition_count),
  }),
  canAdd: () => !projectTreeState.loaded || workspaceActiveCharacterIds().length > 0,
  addBlockedMessage: "目前專案沒有角色；請先從總覽新增角色。",
  rowFilter: (_row, rowIndex, editor) => {
    if (!projectTreeState.loaded) return true;
    const characterId = voiceDesignMetadata(editor.rows)[rowIndex]?.character_id || "";
    return new Set(workspaceActiveCharacterIds()).has(characterId);
  },
  emptyFilterMessage: "目前專案／角色尚無音色設計列。",
  labels: {
    voice_id: "voice_id",
    character_id: "character_id",
    voice_design_prompt: "音色描述",
    audition_text: "試音文本",
    audition_count: "候選數",
  },
  multiline: ["voice_design_prompt", "audition_text"],
  mono: ["voice_id", "character_id", "audition_count"],
  validate: validateVoiceDesign,
  decorateInput: decorateVoiceDesignInput,
  rowClass: voiceDesignRowClass,
  reorder: true,
  computedColumns: [
    {key: "sample", label: "sample", render: voiceDesignSamplePreview},
    {key: "filename", label: "輸出檔名預覽", render: voiceDesignFilenamePreview},
    {key: "error", label: "錯誤", render: voiceDesignErrorBadge},
  ],
  onChange: (_rows, _rowIndex, column) => {
    // 專家表格與引導層共用 rows；角色鍵或結構改變時也同步左欄。
    if (["character_id", "__rows__"].includes(column)) renderVoicesWorkspace();
    else renderDesignZone();
  },
  afterLoad: async editor => {
    await loadRecentErrorIds();
    editor.refreshDerived();
    renderVoicesWorkspace();
  },
  afterSave: async editor => {
    if (expertModeEnabled) editor.renderRows();
    renderDesignZone();
  },
});

$("#voice-design-editor").addEventListener("click", event => {
  const button = event.target.closest("[data-voice-error]");
  if (button) toggleInlineError(button, {voice_id: button.dataset.voiceError});
});

$("#btn-voice-design-generate").addEventListener("click", async () => {
  if (!voiceDesignEditor.columns.length) await voiceDesignEditor.load();
  if (voiceDesignEditor.dirty && !(await voiceDesignEditor.save())) {
    const issues = voiceDesignEditor.validateRows();
    if (issues.length) toast(`無法生成：${issues[0].message}`, "err", 6000);
    return;
  }
  renderVoicesWorkspace();
  const issues = voiceDesignEditor.validateRows();
  if (issues.length) {
    voiceDesignEditor.focusIssue(issues[0]);
    toast(`無法生成：${issues[0].message}`, "err", 6000);
    return;
  }
  const lastCount = Number.parseInt(
    voiceDesignEditor.rows[voiceDesignEditor.rows.length - 1]?.audition_count, 10);
  if (Number.isInteger(lastCount) && lastCount > 0) saveUiDefaults({audition_count: lastCount});
  await startWebJob("voice_design", {character_ids: workspaceActiveCharacterIds()});
});
