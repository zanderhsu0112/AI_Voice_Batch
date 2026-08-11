
/* ===== 成品試聽（畫廊；v1.1.1 G2–G4 統一為共用試聽元件）===== */
const productionAuditionState = {
  loaded: false, loading: false, requestId: 0,
  payload: {count: 0, duplicates: 0, groups: []},
};
// 畫廊 roving focus 與 A/B 釘選（與候選區同互動模型）；列窗門檻 60 列防大量列拖慢。
const galleryState = {rows: [], order: [], focusPath: "", pins: {A: null, B: null}, windowStart: 0};
const GALLERY_ROW_WINDOW = 60;

function buildTakeCardHtml(take, options = {}) {
  // 共用 take 卡（G1/§1.2）：畫廊／行內展開／精靈都用同一張緊湊卡。
  const pins = options.pins || {};
  const pinNames = Object.entries(pins).filter(([, path]) => path === take.path).map(([name]) => name);
  const focused = options.focusPath === take.path;
  const label = options.label || `take ${String(take.take_number).padStart(2, "0")}`;
  const selectionKind = options.audioKind || (take.line_id ? "production" : "candidate");
  const selectionScope = options.selectionScope || `audio:${selectionKind}`;
  const selectionAttributes = audioSelectionAttributes({
    path: take.path,
    kind: selectionKind,
    characterId: options.characterId || take.character_id || "",
    lineId: options.lineId || take.line_id || "",
    scopeId: selectionScope,
  });
  if (take.removed_state) {
    return `<article class="candidate-card take-card removed-audio-card" aria-label="${escapeAttr(label)} ${escapeAttr(take.removed_label)}">
      <span class="name mono">${escapeHtml(label)}</span>
      ${productionMappingBadgeHtml(take)}
      <span class="removed-audio-status">${escapeHtml(take.removed_label)}</span>
      <span class="mono dim" title="${escapeAttr(take.path)}">${escapeHtml(take.name || take.path)}</span>
    </article>`;
  }
  return `<article class="candidate-card take-card${focused ? " focused" : ""}${take.path === auditionState.playingPath ? " playing" : ""}${auditionHeard.has(take.path) ? " heard" : ""}${options.extraClass ? ` ${options.extraClass}` : ""}"
      data-take-path="${escapeAttr(take.path)}" ${selectionAttributes} tabindex="${focused ? 0 : -1}" aria-label="${escapeAttr(label)}">
    <button type="button" class="play-button" data-play-path="${escapeAttr(take.path)}" aria-label="播放 ${escapeAttr(label)}">▶</button>
    <span class="name mono">${escapeHtml(label)}</span>
    ${productionMappingBadgeHtml(take)}
    ${audioSelectionProtectionBadge(take.path)}
    ${pinNames.map(name => `<span class="pin-badge">${name}</span>`).join("")}
    ${take.duplicate ? `<span class="duplicate-badge">重複 ×${take.duplicate_count}</span>` : ""}
    <div class="waveform-shell" data-seek-path="${escapeAttr(take.path)}" title="點擊或拖曳以調整播放位置" role="slider" tabindex="-1" aria-label="播放進度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
      <canvas class="waveform" data-wave-path="${escapeAttr(take.path)}" aria-label="${escapeAttr(label)} 波形"></canvas>
      <span class="waveform-playhead"></span><span class="waveform-time">0:00 / ${formatAuditionTime(take.duration)}</span>
    </div>
    <span class="candidate-duration">${Number(take.duration || 0).toFixed(2)}s</span>
    <button type="button" class="meta-toggle" data-meta-toggle title="展開中繼資料（Enter）" aria-label="展開中繼資料">i</button>
    ${options.download ? audioDownloadButtonHtml(take) : ""}
    ${audioTrashMenuHtml(take.path)}
    ${options.trailingHtml || ""}
    <div class="card-meta-pop" hidden>
      <div class="candidate-meta">
        <span>${Number(take.duration || 0).toFixed(2)} sec</span>
        <span>${Number(take.sample_rate || 0)} Hz</span>
        <span>${Number(take.channels || 0)} ch</span>
        <span>${Number(take.frames || 0)} frames</span>
        <span class="hash" title="${escapeAttr(take.sha256)}">sha256 ${escapeHtml(take.hash12 || "尚無 hash")}</span>
        <span class="hash" title="${escapeAttr(take.path)}">${escapeHtml(take.path)}</span>
      </div>
    </div>
  </article>`;
}

function productionMappingBadgeHtml(item) {
  // 對應標籤只說明掃描結果，不會改寫 script、manifest 或音檔身份。
  const status = String(item.mapping_status || "");
  if (!status || status === "current_exact") return "";
  const label = String(item.mapping_label || "對應待確認");
  const sourceIds = Array.isArray(item.source_line_ids)
    ? item.source_line_ids
    : [item.source_line_id];
  const currentLineId = String(item.current_line_id || item.line_id || "");
  const originalIds = [...new Set(sourceIds.map(value => String(value || "").trim())
    .filter(value => value && value !== currentLineId))];
  const suffix = originalIds.length ? `・原 ${originalIds.join("、")}` : "";
  const descriptions = {
    current_text_exact: "由生成紀錄中的角色與完整台詞唯一對應到目前表格。",
    current_text_inferred: "角色相同，且忽略大小寫與標點後只有一筆候選；請確認語意與情緒。",
    historical_manifest: "此音檔有生成紀錄，但目前台詞表已沒有可安全關聯的列。",
    ambiguous: "目前台詞表有多筆相同候選，系統未自動猜測。",
    unresolved: "script 與 production manifest 都沒有可信的對應資料。",
    mixed: "此列包含不同來源或信心級別的 takes。",
  };
  return `<span class="production-mapping-badge ${escapeAttr(status)}" title="${escapeAttr(descriptions[status] || label)}">${escapeHtml(label + suffix)}</span>`;
}

function audioDownloadButtonHtml(take) {
  // 畫廊與行內 take 共用掃描器的受控相對路徑；後端不接受任意完整磁碟路徑。
  const name = String(take.name || take.path || "音訊檔案").split(/[\\/]/).pop();
  return `<button type="button" class="audio-download-button" data-audio-download-path="${escapeAttr(take.path)}"
    data-audio-download-name="${escapeAttr(name)}" title="下載 ${escapeAttr(name)}" aria-label="下載 ${escapeAttr(name)}">下載</button>`;
}

function audioTrashMenuHtml(path) {
  // 候選、畫廊、行內與精靈共用同一個單檔回收入口。
  return `<button type="button" class="audio-menu-trigger" data-audio-menu-trigger aria-label="更多音檔動作" aria-expanded="false">⋯</button>
    <div class="audio-card-menu" role="menu" hidden>
      <button type="button" class="danger" role="menuitem" data-audio-trash-path="${escapeAttr(path)}">移至回收站</button>
    </div>`;
}

function filteredGalleryRows() {
  const payload = productionAuditionState.payload;
  const selectedCharacter = $("#production-character-filter").value;
  const allowedCharacters = projectTreeState.loaded
    ? new Set(workspaceActiveCharacterIds())
    : null;
  const query = $("#production-query-filter").value.trim().toLocaleLowerCase();
  const duplicatesOnly = $("#production-duplicate-filter").checked;
  const unheardOnly = $("#production-unheard-filter").checked;
  const rows = [];
  for (const group of payload.groups || []) {
    if (allowedCharacters && !allowedCharacters.has(group.character_id)) continue;
    if (selectedCharacter && group.character_id !== selectedCharacter) continue;
    for (const line of group.lines || []) {
      if (duplicatesOnly && !(line.takes || []).some(take => take.duplicate)) continue;
      if (query && ![line.line_id, line.text, line.emotion, ...(line.takes || []).map(take => take.name)]
        .some(value => String(value || "").toLocaleLowerCase().includes(query))) continue;
      // 「只看未聽過」（§1.4）：聽過的 take 隱藏，整列聽完自動消失——聽到清單見底。
      const takes = unheardOnly ? (line.takes || []).filter(take => take.removed_state || !auditionHeard.has(take.path)) : (line.takes || []);
      if (!takes.length) continue;
      rows.push({character_id: group.character_id, line, takes});
    }
  }
  return rows;
}

function renderProductionAudition() {
  const payload = productionAuditionState.payload;
  const allowedCharacters = projectTreeState.loaded
    ? new Set(workspaceActiveCharacterIds())
    : null;
  const scopedGroups = (payload.groups || [])
    .filter(group => !allowedCharacters || allowedCharacters.has(group.character_id));
  const scopedCount = scopedGroups.reduce((total, group) => total + Number(group.take_count || 0), 0);
  const scopedDuplicates = scopedGroups.reduce((total, group) =>
    total + (group.lines || []).flatMap(line => line.takes || []).filter(take => take.duplicate).length, 0);
  $("#production-summary").textContent = `${scopedCount} take／${scopedDuplicates} 個重複項目${payload.removed_count ? `・全域 ${payload.removed_count} 筆已移除歷史` : ""}`;
  const host = $("#production-groups");
  if (!scopedCount) {
    host.innerHTML = `<div class="empty"><b>目前範圍尚無正式成品</b>${escapeHtml(workspaceScopeLabel({activeCharacter: true}))}還沒有可試聽的 take。<br><button type="button" data-empty-lines>回到台詞表格</button></div>`;
    galleryState.rows = [];
    galleryState.order = [];
    audioSelectionSyncVisible("lines:gallery");
    return;
  }
  const rows = filteredGalleryRows();
  galleryState.rows = rows;
  galleryState.order = rows.flatMap(row => row.takes.filter(take => !take.removed_state).map(take => take.path));
  rows.forEach(row => registerAudioItems(row.takes.filter(take => !take.removed_state)));
  if (!rows.length) {
    host.innerHTML = '<div class="empty"><b>沒有符合條件的成品</b>請清除角色、關鍵字、重複或未聽過篩選。<br><button type="button" data-empty-gallery-clear>清除畫廊篩選</button></div>';
    audioSelectionSyncVisible("lines:gallery");
    return;
  }
  if (!galleryState.order.includes(galleryState.focusPath)) galleryState.focusPath = galleryState.order[0] || "";

  // 列級視窗（§1.5，門檻 60 列）：固定卡高讓計算穩定；焦點所在列自動落在視窗內。
  const virtual = rows.length > GALLERY_ROW_WINDOW;
  if (virtual) {
    const focusRow = rows.findIndex(row => row.takes.some(take => take.path === galleryState.focusPath));
    if (focusRow >= 0 && (focusRow < galleryState.windowStart || focusRow >= galleryState.windowStart + GALLERY_ROW_WINDOW)) {
      galleryState.windowStart = Math.max(0, Math.min(focusRow, rows.length - GALLERY_ROW_WINDOW));
    }
    galleryState.windowStart = Math.max(0, Math.min(galleryState.windowStart, rows.length - GALLERY_ROW_WINDOW));
  } else {
    galleryState.windowStart = 0;
  }
  const windowEnd = virtual ? Math.min(rows.length, galleryState.windowStart + GALLERY_ROW_WINDOW) : rows.length;
  const windowBar = virtual ? `<div class="candidate-window-bar">
    <button type="button" data-gallery-window="prev" ${galleryState.windowStart === 0 ? "disabled" : ""}>上一窗</button>
    <span>列視窗：${galleryState.windowStart + 1}–${windowEnd} / ${rows.length} 列</span>
    <button type="button" data-gallery-window="next" ${windowEnd >= rows.length ? "disabled" : ""}>下一窗</button>
  </div>` : "";

  let lastCharacter = "";
  host.innerHTML = windowBar + rows.slice(galleryState.windowStart, windowEnd).map(row => {
    const heading = row.character_id !== lastCharacter
      ? `<div class="production-character-head"><h3 title="${escapeAttr(characterNameTitle(row.character_id))}">${escapeHtml(characterDisplayName(row.character_id))}</h3></div>`
      : "";
    lastCharacter = row.character_id;
    return `${heading}<article class="production-line">
      <div class="production-line-head">
        <span class="production-line-id">${escapeHtml(row.line.line_id || "未辨識 line_id")}</span>
        ${productionMappingBadgeHtml(row.line)}
        <span class="production-emotion">${escapeHtml(row.line.emotion || "未填 emotion")}</span>
        <span class="production-text" title="${escapeAttr(row.line.text || "")}">${escapeHtml(row.line.text || "找不到 script 或 production manifest 的對應資料。")}</span>
        <span class="dim mono" title="${escapeAttr(characterNameTitle(row.character_id))}">${escapeHtml(characterDisplayName(row.character_id))}</span>
      </div>
      <div class="production-takes">${row.takes.map(take =>
        buildTakeCardHtml(take, {
          pins: galleryState.pins,
          focusPath: galleryState.focusPath,
          download: true,
          audioKind: "production",
          characterId: row.character_id,
          lineId: row.line.line_id,
          selectionScope: "lines:gallery",
        })
      ).join("")}</div>
    </article>`;
  }).join("") + windowBar;
  observeAuditionWaveforms();
  updateAuditionPlayheads();
  updateContinuousStatus();
  audioSelectionSyncVisible("lines:gallery");
}

function focusGalleryPath(path, scroll = true) {
  if (!path) return;
  galleryState.focusPath = path;
  const inWindow = !!document.querySelector(`#production-groups [data-take-path="${CSS.escape(path)}"]`);
  if (!inWindow) {
    renderProductionAudition();
  } else {
    document.querySelectorAll("#production-groups .take-card").forEach(card => {
      const focused = card.dataset.takePath === path;
      card.classList.toggle("focused", focused);
      card.tabIndex = focused ? 0 : -1;
    });
  }
  const card = document.querySelector(`#production-groups [data-take-path="${CSS.escape(path)}"]`);
  if (card && scroll) card.scrollIntoView({block: "nearest"});
  card?.focus({preventScroll: true});
}

function moveGalleryFocus(delta) {
  const order = galleryState.order;
  if (!order.length) return;
  const index = Math.max(0, order.indexOf(galleryState.focusPath));
  const next = Math.min(order.length - 1, Math.max(0, index + delta));
  focusGalleryPath(order[next]);
}

function moveGalleryRow(delta) {
  const rows = galleryState.rows;
  if (!rows.length) return;
  let rowIndex = rows.findIndex(row => row.takes.some(take => take.path === galleryState.focusPath));
  if (rowIndex < 0) rowIndex = 0;
  const next = Math.min(rows.length - 1, Math.max(0, rowIndex + delta));
  focusGalleryPath(rows[next].takes[0].path);
}

function galleryPin(slot, replace = false) {
  // A/B 釘選（§1.3）：比較同一句不同 take 正是 A/B 的用途；語意與候選區一致。
  const path = galleryState.focusPath;
  if (!path) return;
  const pinned = galleryState.pins[slot];
  if (!pinned || replace) {
    galleryState.pins[slot] = path;
    renderProductionAudition();
    toast(`已將目前 take 釘選為 ${slot}。`, "ok");
    return;
  }
  focusGalleryPath(pinned);
  playSharedPath(pinned);
}

$("#production-groups").addEventListener("click", event => {
  if (event.target.closest("[data-empty-lines]")) {
    $("#btn-view-table").click();
    return;
  }
  if (event.target.closest("[data-empty-gallery-clear]")) {
    $("#production-character-filter").value = "";
    $("#production-query-filter").value = "";
    $("#production-duplicate-filter").checked = false;
    $("#production-unheard-filter").checked = false;
    if (workspaceContext.selectedCharacterId) {
      selectWorkspaceProject(workspaceContext.selectedProjectId);
    }
    renderProductionAudition();
    return;
  }
  const windowButton = event.target.closest("[data-gallery-window]");
  if (windowButton) {
    const direction = windowButton.dataset.galleryWindow === "next" ? 1 : -1;
    galleryState.windowStart = Math.max(0, galleryState.windowStart + direction * GALLERY_ROW_WINDOW);
    renderProductionAudition();
    $("#production-groups").scrollIntoView({block: "start"});
    return;
  }
  const card = event.target.closest("[data-take-path]");
  if (!card) return;
  if (event.target.closest("[data-audio-download-path], [data-audio-menu-trigger], .audio-card-menu")) return;
  if (event.target.closest(".card-meta-pop")) return;
  galleryState.focusPath = card.dataset.takePath;
  if (event.target.closest("[data-meta-toggle]")) {
    toggleCardMeta(card);
    focusGalleryPath(card.dataset.takePath, false);
    return;
  }
  if (event.target.closest(".waveform-shell")) return;
  focusGalleryPath(card.dataset.takePath, false);
  if (event.target.closest("[data-play-path]")) playSharedPath(card.dataset.takePath);
});

// 畫廊鍵盤（G3／§1.3）：與候選區同鍵位；Enter＝展開中繼資料。
document.addEventListener("keydown", event => {
  if (activeAuditionScene() !== "gallery" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName) || event.target.isContentEditable) return;
  if (event.target.closest("[data-audio-download-path]")) return;
  const key = event.key.toLowerCase();
  if (event.shiftKey && (key === "arrowleft" || key === "arrowright")) {
    event.preventDefault();
    nudgeSharedPlayback(key === "arrowright" ? 3 : -3);
    return;
  }
  if (event.key === " " || ["arrowleft", "arrowright", "arrowup", "arrowdown", "enter", "a", "b", "i", "c", "escape", "delete"].includes(key) || /^[0-9]$/.test(key)) {
    event.preventDefault();
  } else {
    return;
  }
  if (event.key === " ") playSharedPath(galleryState.focusPath);
  else if (key === "arrowleft") moveGalleryFocus(-1);
  else if (key === "arrowright") moveGalleryFocus(1);
  else if (key === "arrowup") moveGalleryRow(-1);
  else if (key === "arrowdown") moveGalleryRow(1);
  else if (key === "enter" || key === "i") {
    toggleCardMeta(document.querySelector(`#production-groups [data-take-path="${CSS.escape(galleryState.focusPath)}"]`));
  }
  else if (key === "a" || key === "b") galleryPin(key.toUpperCase(), event.shiftKey);
  else if (key === "c") toggleContinuousPlayback();
  else if (key === "delete") trashAudioPath(galleryState.focusPath);
  else if (key === "escape") stopSharedPlaybackAndClear("gallery");
  else if (/^[0-9]$/.test(key)) seekSharedPlaybackRatio(Number(key) / 10);
});

$("#production-groups").addEventListener("focusin", event => {
  const card = event.target.closest("[data-take-path]");
  if (card && galleryState.focusPath !== card.dataset.takePath) focusGalleryPath(card.dataset.takePath, false);
});

// G5：畫廊以外的 take 卡（台詞行內展開、精靈第三步）共用播放與中繼資料行為。
document.addEventListener("click", event => {
  const card = event.target.closest("[data-take-path]");
  if (!card || card.closest("#production-groups")) return;
  if (event.target.closest("[data-audio-download-path], [data-audio-menu-trigger], .audio-card-menu")) return;
  if (event.target.closest(".card-meta-pop")) return;
  if (event.target.closest("[data-meta-toggle]")) {
    toggleCardMeta(card);
    return;
  }
  if (event.target.closest(".waveform-shell")) return;
  if (event.target.closest("[data-play-path]")) playSharedPath(card.dataset.takePath);
});

async function loadProductionAudition(force = false) {
  if (productionAuditionState.loaded && !force) return;
  if (productionAuditionState.loading && !force) return;
  const requestId = ++productionAuditionState.requestId;
  productionAuditionState.loading = true;
  $("#production-summary").textContent = "掃描中…";
  try {
    const response = await fetch("/api/scan/production?with_hash=true");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    if (requestId !== productionAuditionState.requestId) return;
    productionAuditionState.payload = payload;
    productionAuditionState.loaded = true;
    refreshProductionCharacterFilter();
    renderProductionAudition();
  } catch (error) {
    if (requestId !== productionAuditionState.requestId) return;
    productionAuditionState.loaded = false;
    $("#production-summary").textContent = "掃描失敗";
    $("#production-groups").innerHTML = `<div class="empty"><b>成品掃描失敗</b>${escapeHtml(error.message)}；請確認 out/production 可讀後重新整理。</div>`;
  } finally {
    if (requestId === productionAuditionState.requestId) productionAuditionState.loading = false;
  }
}

function refreshProductionCharacterFilter() {
  const select = $("#production-character-filter");
  if (!select) return;
  const selected = select.value;
  const allowedCharacters = projectTreeState.loaded
    ? new Set(workspaceProjectCharacterIds())
    : null;
  const groups = (productionAuditionState.payload.groups || [])
    .filter(group => !allowedCharacters || allowedCharacters.has(group.character_id));
  select.innerHTML = '<option value="">專案全部角色</option>' + groups
    .map(group => `<option value="${escapeAttr(group.character_id)}">${escapeHtml(characterDisplayName(group.character_id))}（${group.take_count}）</option>`).join("");
  const characters = new Set(groups.map(group => group.character_id));
  const contextCharacter = workspaceContext.selectedCharacterId;
  select.value = characters.has(contextCharacter)
    ? contextCharacter
    : (characters.has(selected) ? selected : "");
}

function closeAudioCardMenus(except = null) {
  document.querySelectorAll(".audio-card-menu").forEach(menu => {
    if (menu === except) return;
    menu.hidden = true;
    menu.closest(".candidate-card")?.querySelector("[data-audio-menu-trigger]")?.setAttribute("aria-expanded", "false");
  });
}

const AUDIO_DOWNLOAD_TYPES = Object.freeze({
  ".wav": "audio/wav",
  ".flac": "audio/flac",
  ".mp3": "audio/mpeg",
  ".ogg": "audio/ogg",
  ".m4a": "audio/mp4",
  ".aac": "audio/aac",
});
const downloadInFlight = new Set();

function safeDownloadFilename(value, fallbackExtension = ".wav") {
  // 保留 Unicode 與合法符號，只處理跨平台不合法字元、Windows 保留名及過長名稱。
  let name = String(value || "").split(/[\\/]/).pop().trim().normalize("NFC");
  name = name.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_").replace(/[. ]+$/g, "");
  const supportedMatch = name.match(/\.(wav|flac|mp3|ogg|m4a|aac)$/i);
  const extension = supportedMatch?.[0] || (AUDIO_DOWNLOAD_TYPES[fallbackExtension.toLowerCase()] ? fallbackExtension : ".wav");
  if (!supportedMatch) name = `${name || "audio"}${extension}`;
  const stem = name.slice(0, -extension.length);
  if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i.test(stem)) name = `_${name}`;
  const characters = Array.from(name);
  if (characters.length > 180) {
    const extensionCharacters = Array.from(extension);
    name = characters.slice(0, 180 - extensionCharacters.length).join("") + extension;
  }
  return name;
}

function downloadFilenameFromResponse(response, fallback) {
  // FileResponse 對非 ASCII 名稱使用 RFC 5987 filename*=UTF-8''；一般名稱則使用 filename="..."。
  const disposition = response.headers.get("content-disposition") || "";
  const encoded = disposition.match(/filename\*\s*=\s*UTF-8''([^;]+)/i)?.[1];
  if (encoded) {
    try {
      return safeDownloadFilename(decodeURIComponent(encoded), fallback.slice(fallback.lastIndexOf(".")));
    } catch (_error) {
      // 壞掉的回應標頭不應中止下載，退回畫廊提供的原始檔名。
    }
  }
  const quoted = disposition.match(/filename\s*=\s*"((?:\\.|[^"])*)"/i)?.[1];
  return safeDownloadFilename(quoted?.replace(/\\([\\"])/g, "$1") || fallback, fallback.slice(fallback.lastIndexOf(".")));
}

function downloadPickerOptions(filename) {
  const extension = filename.match(/\.(wav|flac|mp3|ogg|m4a|aac)$/i)?.[0].toLowerCase() || ".wav";
  return {
    suggestedName: filename,
    types: [{description: "音訊檔案", accept: {[AUDIO_DOWNLOAD_TYPES[extension]]: [extension]}}],
    excludeAcceptAllOption: false,
  };
}

async function fetchAudioDownload(path) {
  let response;
  try {
    response = await fetch(`/api/audio/download?path=${encodeURIComponent(path)}`);
  } catch (_error) {
    throw new Error("無法連線至下載服務，請確認 Web 控制台仍在執行");
  }
  if (!response.ok) {
    const message = {
      400: "下載資訊無效，請重新整理成品後再試。",
      403: "此檔案不在允許的成品目錄內，無法下載。",
      404: "這個 take 已不存在，請重新整理成品。",
      409: "這個 take 已移至回收站，無法下載。",
      500: "伺服器無法準備下載，請查看錯誤紀錄後再試。",
    }[response.status] || "下載失敗，請稍後再試。";
    throw new Error(message);
  }
  return response;
}

async function responseBlob(response) {
  try {
    return await response.blob();
  } catch (_error) {
    throw new Error("無法讀取下載內容，請重新整理畫廊後再試");
  }
}

async function saveWithBrowserDownload(path, suggestedName) {
  if (typeof window.URL?.createObjectURL !== "function") {
    throw new Error("目前瀏覽器不支援檔案下載");
  }
  const response = await fetchAudioDownload(path);
  const blob = await responseBlob(response);
  const filename = downloadFilenameFromResponse(response, suggestedName);
  const anchor = document.createElement("a");
  if (!("download" in anchor)) throw new Error("目前瀏覽器不支援檔案下載");
  const objectUrl = URL.createObjectURL(blob);
  try {
    anchor.href = objectUrl;
    anchor.download = filename;
    anchor.hidden = true;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
  }
  return filename;
}

async function downloadAudioPath(path, displayName, button) {
  if (!path || downloadInFlight.has(path)) return;
  downloadInFlight.add(path);
  const originalLabel = button?.textContent || "下載";
  if (button) {
    button.disabled = true;
    button.textContent = "準備下載…";
    button.setAttribute("aria-busy", "true");
  }
  const pathName = String(path).split(/[\\/]/).pop();
  const suggestedName = safeDownloadFilename(pathName || displayName);
  try {
    if (typeof window.showSaveFilePicker === "function") {
      let handle;
      try {
        // 必須在點擊事件的使用者啟用仍有效時先開啟選擇器，再向後端取檔。
        handle = await window.showSaveFilePicker(downloadPickerOptions(suggestedName));
      } catch (error) {
        if (error?.name === "AbortError") return;
        const filename = await saveWithBrowserDownload(path, suggestedName);
        toast(`已下載：${filename}`, "ok");
        return;
      }
      const response = await fetchAudioDownload(path);
      const blob = await responseBlob(response);
      let writable = null;
      try {
        writable = await handle.createWritable();
        await writable.write(blob);
        await writable.close();
        writable = null;
      } catch (_error) {
        if (writable) await writable.abort().catch(() => {});
        throw new Error("寫入選定位置失敗，請確認資料夾權限與可用空間");
      }
      toast(`檔案已儲存完成：${handle.name || suggestedName}`, "ok");
    } else {
      const filename = await saveWithBrowserDownload(path, suggestedName);
      toast(`已下載：${filename}`, "ok");
    }
  } catch (error) {
    toast(error.message || "下載失敗，請稍後再試", "err", 7000);
  } finally {
    downloadInFlight.delete(path);
    if (button) {
      button.disabled = false;
      button.textContent = originalLabel;
      button.removeAttribute("aria-busy");
    }
  }
}

async function refreshAudioSurfaces() {
  // 行內卡由展開動作重建；候選與畫廊則立即重新掃描。
  document.querySelectorAll(".inline-takes-row").forEach(row => row.remove());
  productionAuditionState.loaded = false;
  await Promise.allSettled([
    loadProductionAudition(true),
    loadAudition(true),
    loadProductionPlan(),
  ]);
}

function invalidateClearedAudioHistory() {
  // 永久清空後不能沿用畫廊、台詞展開列或紀錄頁的舊快取。
  const inlineRows = Array.from(document.querySelectorAll(".inline-takes-row"));
  inlineRows.forEach(row => row.remove());
  if (inlineRows.length && audioSelection.scopeId.startsWith("lines:inline:")) {
    clearAudioSelection();
  }
  productionAuditionState.loaded = false;
  logState.loaded = false;
}

async function refreshProductionAudioHistory() {
  invalidateClearedAudioHistory();
  await loadProductionAudition(true);
}

function audioMutationPaths(payload) {
  // 回收回應是字串陣列，還原回應則是 {path, recovered_manifest} 陣列。
  const values = payload?.moved || payload?.restored_files || [];
  return values.map(item => String(typeof item === "string" ? item : item?.path || "")).filter(Boolean);
}

function renderRestoredOverviewClonePreview(paths) {
  if (!paths.includes(clonePreviewState.outputPath) || !clonePreviewState.outputPath) return;
  const progress = clonePreviewState.metadata || {};
  const take = {
    path: clonePreviewState.outputPath,
    name: progress.name || clonePreviewState.outputPath.split("/").pop(),
    duration: Number(progress.duration || 0),
    sample_rate: Number(progress.sample_rate || 0),
    channels: Number(progress.channels || 0),
    frames: Number(progress.frames || 0),
    sha256: progress.sha256 || "",
    hash12: progress.hash12 || "",
    take_number: 1,
  };
  registerAudioItems([take]);
  $("#from-audio-preview-result").innerHTML = buildTakeCardHtml(take, {
    label: "克隆試聽",
    focusPath: take.path,
    extraClass: "clone-preview-card",
    audioKind: "clone_preview",
    characterId: clonePreviewState.completedProfile?.character_id || "",
    selectionScope: "overview:clone-preview",
  });
  $("#btn-from-audio-create").disabled = !clonePreviewState.completedProfile;
  observeAuditionWaveforms();
}

async function refreshAfterAudioBatchTrash(payload) {
  const paths = audioMutationPaths(payload);
  const restored = Array.isArray(payload?.restored_files);
  if (!paths.length) return;
  const candidateChanged = paths.some(path =>
    path.replaceAll("\\", "/").startsWith("out/voice_design_candidates/")
  );
  const productionChanged = paths.some(path =>
    path.replaceAll("\\", "/").startsWith("out/production/")
  );
  const cloneChanged = paths.some(path =>
    path === clonePreviewState.outputPath || path === wizardState.cloneOutput
  );
  if (!restored) paths.forEach(detachDeletedAudio);

  const tasks = [refreshCheck()];
  if (candidateChanged) {
    auditionState.loaded = false;
    if (currentTab === "voices") tasks.push(loadAudition(true));
    if ($("#wizard-dialog").open && wizardState.step === 2 && wizardState.route === "design") {
      tasks.push(wizardShowCandidates());
    }
  }
  if (productionChanged) {
    document.querySelectorAll(".inline-takes-row").forEach(row => row.remove());
    productionAuditionState.loaded = false;
    if (currentTab === "lines") tasks.push(loadProductionPlan());
    if (currentTab === "lines" && !$("#lines-gallery-zone").hidden) {
      tasks.push(loadProductionAudition(true));
    }
  }
  if (cloneChanged) {
    if (restored) {
      renderRestoredOverviewClonePreview(paths);
      if ($("#wizard-dialog").open) renderWizard();
    } else if (paths.includes(clonePreviewState.outputPath)) {
      $("#from-audio-preview-result").innerHTML =
        '<div class="dim">此克隆試聽已移入回收站；可從完成提示復原。</div>';
      $("#btn-from-audio-create").disabled = true;
    }
  }
  await Promise.allSettled(tasks);
}

function showAudioBatchSkipReasons(skipped) {
  const dialog = $("#audio-batch-result-dialog");
  const host = $("#audio-batch-skip-list");
  host.innerHTML = (skipped || []).map(item => `<div class="audio-batch-skip-item">
    <b>${escapeHtml(item.message || item.reason || "未處理")}</b>
    <span class="mono dim">${escapeHtml(item.path || "（空路徑）")}</span>
  </div>`).join("") || '<div class="dim">沒有略過項目。</div>';
  if (!dialog.open) dialog.showModal();
}

function detachDeletedAudio(path) {
  if (auditionState.audioPath === path) {
    auditionPlayer.pause();
    auditionPlayer.removeAttribute("src");
    auditionPlayer.load();
    auditionState.audioPath = "";
    auditionState.playingPath = "";
  }
  document.querySelectorAll(`[data-candidate-path="${CSS.escape(path)}"], [data-take-path="${CSS.escape(path)}"]`).forEach(card => card.remove());
}

async function restoreSingleAudio(batchId, path) {
  try {
    const response = await fetch(`/api/trash/${encodeURIComponent(batchId)}/restore`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({paths: [path]}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    if ((payload.file_conflicts || []).length || (payload.missing_files || []).length) {
      toast("原位已有同名檔或回收檔缺失，未覆寫；請到回收站查看明細", "warn", 7000);
    } else {
      toast("已復原音檔", "ok");
    }
    await refreshAudioSurfaces();
  } catch (error) {
    toast(`復原音檔失敗：${error.message}`, "err", 6500);
  }
}

async function trashAudioPath(path, confirmSelected = false) {
  if (!path) return;
  closeAudioCardMenus();
  try {
    const response = await fetch("/api/audio/trash", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path, confirm_selected: confirmSelected}),
    });
    const payload = await response.json().catch(() => ({}));
    if (response.status === 409 && payload.requires_confirmation && !confirmSelected) {
      toast(payload.message || "此成品已被選用", "warn", 8000, {
        label: "仍要移除",
        run: () => trashAudioPath(path, true),
      });
      return;
    }
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    detachDeletedAudio(path);
    await refreshAudioSurfaces();
    toast("已移入回收站", "ok", 8000, {
      label: "復原",
      run: () => restoreSingleAudio(payload.batch_id, payload.path || path),
    });
  } catch (error) {
    toast(error.message || "移至回收站失敗", "err", 7000);
  }
}

document.addEventListener("click", event => {
  const downloadButton = event.target.closest("[data-audio-download-path]");
  if (downloadButton) {
    event.preventDefault();
    event.stopPropagation();
    downloadAudioPath(
      downloadButton.dataset.audioDownloadPath,
      downloadButton.dataset.audioDownloadName,
      downloadButton,
    );
    return;
  }
  const trigger = event.target.closest("[data-audio-menu-trigger]");
  if (trigger) {
    const menu = trigger.closest(".candidate-card")?.querySelector(".audio-card-menu");
    if (!menu) return;
    const willOpen = menu.hidden;
    closeAudioCardMenus(menu);
    menu.hidden = !willOpen;
    trigger.setAttribute("aria-expanded", String(willOpen));
    if (willOpen) menu.querySelector("button")?.focus();
    return;
  }
  const trashButton = event.target.closest("[data-audio-trash-path]");
  if (trashButton) {
    trashAudioPath(trashButton.dataset.audioTrashPath);
    return;
  }
  if (!event.target.closest(".audio-card-menu")) closeAudioCardMenus();
});

/* ===== 台詞工作區：表格／畫廊檢視切換（U2.4）===== */
function setLinesView(view) {
  const gallery = view === "gallery";
  if (gallery !== $("#lines-table-zone").hidden && typeof clearAudioSelection === "function") {
    clearAudioSelection();
  }
  $("#lines-table-zone").hidden = gallery;
  $("#lines-gallery-zone").hidden = !gallery;
  $("#btn-view-table").classList.toggle("active", !gallery);
  $("#btn-view-gallery").classList.toggle("active", gallery);
  if (gallery) loadProductionAudition();
}

$("#btn-view-table").addEventListener("click", () => setLinesView("table"));
$("#btn-view-gallery").addEventListener("click", () => setLinesView("gallery"));

/* 表頭全域 take 數預設（記憶上次值） */
$("#take-default").addEventListener("change", event => {
  const value = Number.parseInt(event.target.value, 10);
  if (Number.isInteger(value) && value > 0) saveUiDefaults({take_count: value});
  else event.target.value = String(uiDefaults.take_count);
});

$("#production-character-filter").addEventListener("change", event => {
  const characterId = event.target.value;
  if (characterId) {
    selectWorkspaceCharacter(characterId, {apply: false});
  } else if (workspaceContext.selectedCharacterId) {
    selectWorkspaceProject(workspaceContext.selectedProjectId);
  }
  renderProductionAudition();
});
$("#production-query-filter").addEventListener("input", renderProductionAudition);
$("#production-duplicate-filter").addEventListener("change", renderProductionAudition);
$("#production-unheard-filter").addEventListener("change", renderProductionAudition);
$("#btn-continuous-play").addEventListener("click", () => toggleContinuousPlayback());
$("#btn-audition-continuous-play").addEventListener("click", () => toggleContinuousPlayback());
// UX6.1：切換篩選後，焦點候選可能已不在清單內——交給 renderAudition 依目前清單重新定位。
$("#audition-favourites-only").addEventListener("change", event => {
  favouritesOnly = event.target.checked;
  renderAudition();
});
$("#btn-production-refresh").addEventListener("click", refreshProductionAudioHistory);
