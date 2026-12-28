
/* ===== 設定與工具 ===== */
// 預設值記憶（U1.3）：候選數、take 數與常用情緒存在 webui_config.json。
const uiDefaults = {audition_count: 10, take_count: 3, emotions: []};
let expertModeEnabled = false;
const trashCleanupSettings = {enabled: false, days: 30};
let settingsSnapshot = {};

function acceptUiDefaults(payload) {
  settingsSnapshot = {...settingsSnapshot, ...payload};
  expertModeEnabled = !!payload.expert_mode;
  const defaults = payload.last_defaults || {};
  if (Number.isInteger(defaults.audition_count)) uiDefaults.audition_count = defaults.audition_count;
  if (Number.isInteger(defaults.take_count)) uiDefaults.take_count = defaults.take_count;
  if (Array.isArray(defaults.emotions)) uiDefaults.emotions = defaults.emotions;
  const cleanup = payload.trash_auto_cleanup || {};
  trashCleanupSettings.enabled = !!cleanup.enabled;
  if (Number.isInteger(cleanup.days)) trashCleanupSettings.days = cleanup.days;
  const takeInput = $("#take-default");
  if (takeInput) takeInput.value = String(uiDefaults.take_count);
  const cleanupEnabled = $("#trash-auto-cleanup-enabled");
  const cleanupDays = $("#trash-auto-cleanup-days");
  if (cleanupEnabled) cleanupEnabled.checked = trashCleanupSettings.enabled;
  if (cleanupDays) cleanupDays.value = String(trashCleanupSettings.days);
  acceptWorkspaceContext(payload.workspace_context || workspaceContextPayload());
}

function currentSettingsPayload(overrides = {}) {
  return {
    server: configuredComfyServer,
    expert_mode: expertModeEnabled,
    last_defaults: {...uiDefaults},
    trash_auto_cleanup: {...trashCleanupSettings},
    ref_audio_trim_silence: settingsSnapshot.ref_audio_trim_silence !== false,
    workspace_context: workspaceContextPayload(),
    ...overrides,
  };
}

async function saveUiDefaults(partial) {
  Object.assign(uiDefaults, partial);
  try {
    const response = await fetch("/api/settings", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(currentSettingsPayload()),
    });
    if (response.ok) acceptUiDefaults(await response.json());
  } catch (error) {
    // 預設值記憶失敗不影響主流程，靜默略過。
  }
}

async function loadSettings() {
  try {
    const response = await fetch("/api/settings");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    configuredComfyServer = String(payload.server || "");
    acceptUiDefaults(payload);
    applyExpertMode();
    $("#settings-server").value = configuredComfyServer;
    $("#settings-save-state").textContent = configuredComfyServer
      ? `目前固定使用 ${configuredComfyServer}`
      : "目前使用 8000 / 8188 / 8189 / 8190 自動偵測。";
    const info = payload.info || {};
    $("#info-project-root").textContent = info.project_root || "—";
    $("#info-comfy-input").textContent = info.comfy_input_dir || "—";
    // v1.5 L2：這三個上限可能是 "auto"（依台詞長度逐句推算），此時不加 s 後綴。
    const describeLimit = (value, fallback, unit) =>
      value === "auto" ? "自動（依台詞長度）" : `${value ?? fallback}${unit}`;
    $("#info-max-tokens").textContent = describeLimit(info.max_new_tokens, 64, "");
    $("#info-design-duration").textContent = describeLimit(info.voice_design_max_seconds, 20, "s");
    $("#info-production-duration").textContent = describeLimit(info.production_max_seconds, 30, "s");
  } catch (error) {
    $("#settings-save-state").textContent = `設定載入失敗：${error.message}`;
    toast(`設定載入失敗：${error.message}`, "err", 6000);
  }
}

$("#btn-save-settings").addEventListener("click", async () => {
  const button = $("#btn-save-settings");
  button.disabled = true;
  try {
    const response = await fetch("/api/settings", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(currentSettingsPayload({
        server: $("#settings-server").value.trim(),
      })),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    configuredComfyServer = String(payload.server || "");
    acceptUiDefaults(payload);
    $("#settings-save-state").textContent = configuredComfyServer
      ? `已固定使用 ${configuredComfyServer}`
      : "已改回自動偵測。";
    toast("已儲存連線設定。", "ok");
    await refreshCheck(true);
  } catch (error) {
    $("#settings-save-state").textContent = `儲存失敗：${error.message}`;
    toast(`儲存設定失敗：${error.message}`, "err", 6000);
  } finally {
    button.disabled = false;
  }
});

$("#btn-settings-redetect").addEventListener("click", () => refreshCheck(true));

/* ===== 儲存空間盤點與安全回收（v1.4 A1／A2＋B0／B2／B3／B4）===== */
let storageReportLoaded = false;
let storageReport = null;  // 最近一次盤點結果，供回收動作按鈕取用。
const STORAGE_ACTIONS = {
  caches: {label: "清理快取", run: reclaimCaches},
  test_workspace: {label: "輪替快照", run: reclaimTestWorkspace},
  candidates: {label: "回收未選用", run: reclaimCandidates},
  clone_preview: {label: "回收", run: reclaimClonePreviews},
  orphan_refs: {label: "回收", run: reclaimOrphanRefs},
  trash: {
    label: "前往回收站",
    requiresReclaimable: false,
    run: () => $("#trash-panel").scrollIntoView({behavior: "smooth", block: "start"}),
  },
};

function storageMethodLabel(method) {
  return ({
    empty_trash: "清空即釋放",
    cache_clear: "可直接清",
    to_trash: "移入回收站",
    report_only: "僅報告",
    external: "外部・唯讀",
  })[method] || method;
}

// 各可回收類別對應的動作按鈕（回收站列改為導向下方回收站面板）。
function storageActionButton(cat) {
  const config = STORAGE_ACTIONS[cat.key];
  if (!config) return "—";
  if (config.requiresReclaimable !== false && cat.reclaimable_bytes <= 0) return "—";
  return `<button type="button" data-storage-action="${cat.key}">${config.label}</button>`;
}

function renderStorageReport(report) {
  storageReport = report;
  $("#storage-total-size").textContent = `盤點共 ${formatTrashBytes(report.total_bytes)}`;
  $("#storage-stats").innerHTML = `
    <div class="storage-tile release">
      <div class="tile-label">可立即釋放</div>
      <div class="tile-value">${formatTrashBytes(report.immediate_release_bytes)}</div>
      <div class="tile-note">清快取＋清空回收站</div>
    </div>
    <div class="storage-tile">
      <div class="tile-label">掃描後可回收</div>
      <div class="tile-value">${formatTrashBytes(report.reclaimable_to_trash_bytes)}</div>
      <div class="tile-note">移入回收站，尚未釋放</div>
    </div>`;
  const rows = (report.categories || []).map(cat => {
    const reclaim = cat.reclaimable_bytes > 0 ? formatTrashBytes(cat.reclaimable_bytes) : "—";
    return `<tr>
      <td><b>${escapeHtml(cat.label)}</b><div class="cat-note">${escapeHtml(cat.note || "")}</div></td>
      <td class="num">${formatTrashBytes(cat.size_bytes)}<br><span class="dim">${cat.file_count} 檔</span></td>
      <td class="num">${reclaim}</td>
      <td><span class="method ${escapeAttr(cat.reclaim_method)}">${escapeHtml(storageMethodLabel(cat.reclaim_method))}</span></td>
      <td>${storageActionButton(cat)}</td>
    </tr>`;
  }).join("");
  $("#storage-categories").innerHTML = `
    <table class="storage-table">
      <thead><tr><th>類別</th><th class="num">占用</th><th class="num">可回收</th><th>方式</th><th>動作</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p class="dim">移入回收站是可復原的；真正釋放磁碟要到下方「回收站」面板<b>清空</b>（唯一不可逆點，須你親自觸發）。</p>`;
  const ext = (report.external || []).map(item => {
    const size = item.exists ? formatTrashBytes(item.size_bytes) : "未偵測到";
    return `<div class="trash-file-row"><span title="${escapeAttr(item.path)}">${escapeHtml(item.label)}<br><span class="dim mono">${escapeHtml(item.path)}</span></span><span>${size}</span></div>`;
  }).join("");
  $("#storage-external").innerHTML = `
    <div class="storage-external">
      <b>外部資產（不由本工具管理）</b>
      <p class="dim">這些是 ComfyUI／模型下載的快取，通常占用最大。刪除會使生成需重新下載模型，請於 ComfyUI 端自行斟酌。</p>
      ${ext || '<div class="dim">未偵測到外部模型快取。</div>'}
    </div>`;
}

async function loadStorageReport(force = false) {
  if (storageReportLoaded && !force) return;
  $("#storage-total-size").textContent = "掃描中…";
  try {
    const response = await fetch("/api/storage/report");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    renderStorageReport(await response.json());
    storageReportLoaded = true;
  } catch (error) {
    $("#storage-total-size").textContent = "掃描失敗";
    $("#storage-categories").innerHTML = `<div class="empty"><b>儲存盤點載入失敗</b>${escapeHtml(error.message)}</div>`;
  }
}

$("#btn-storage-refresh").addEventListener("click", () => loadStorageReport(true));

/* ---- 回收動作（B0／B2／B3／B4；音訊一律移入回收站、可復原）---- */
let storageConfirmHandler = null;

function openStorageConfirm({title, bodyHtml, confirmLabel = "確認", onConfirm}) {
  $("#storage-confirm-title").textContent = title;
  $("#storage-confirm-body").innerHTML = bodyHtml;
  $("#btn-storage-confirm-ok").textContent = confirmLabel;
  storageConfirmHandler = onConfirm;
  $("#storage-confirm-dialog").showModal();
}

$("#btn-storage-confirm-cancel").addEventListener("click", () => $("#storage-confirm-dialog").close());
$("#btn-storage-confirm-ok").addEventListener("click", async () => {
  $("#storage-confirm-dialog").close();
  const handler = storageConfirmHandler;
  storageConfirmHandler = null;
  if (handler) await handler();
});

async function restoreStorageBatch(batchId) {
  if (!batchId) return;
  try {
    const response = await fetch(`/api/trash/${encodeURIComponent(batchId)}/restore`, {method: "POST"});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    const conflicts = (payload.file_conflicts || []).length + (payload.missing_files || []).length;
    toast(conflicts ? `已還原可復原項目；${conflicts} 項因衝突或缺檔仍留在回收站` : "已從回收站復原", conflicts ? "warn" : "ok", 6500);
    await Promise.allSettled([loadStorageReport(true), loadTrash(), refreshAudioSurfaces()]);
  } catch (error) {
    toast(`復原失敗：${error.message}`, "err", 6500);
  }
}

async function runStorageTrashReclaim({url, payload, itemLabel, errorLabel}) {
  try {
    const options = {method: "POST"};
    if (payload !== undefined) {
      options.headers = {"Content-Type": "application/json"};
      options.body = JSON.stringify(payload);
    }
    const response = await fetch(url, options);
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.message || `HTTP ${response.status}`);
    await Promise.allSettled([loadStorageReport(true), loadTrash(), refreshAudioSurfaces()]);
    const undo = result.batch_id ? {label: "復原", run: () => restoreStorageBatch(result.batch_id)} : undefined;
    let message = `已將 ${result.moved} 個${itemLabel}移入回收站`;
    if (result.skipped) message += `；${result.skipped} 個因已被引用或不存在而略過`;
    toast(message, result.moved ? "ok" : "warn", 9000, undo);
  } catch (error) {
    toast(`${errorLabel}：${error.message}`, "err", 6500);
  }
}

// B0：清可再生快取（一次確認，非音訊、可再生）。
function reclaimCaches() {
  openStorageConfirm({
    title: "清理快取",
    bodyHtml: `<p>刪除 <span class="mono">__pycache__</span>、<span class="mono">*.pyc</span>、<span class="mono">.hash_cache.json</span>、<span class="mono">webui_test.log</span>。非音訊、可再生，下次掃描會自動重建。</p>`,
    confirmLabel: "清理",
    onConfirm: async () => {
      try {
        const response = await fetch("/api/storage/reclaim/caches", {method: "POST"});
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
        toast(`已清理快取，釋放 ${formatTrashBytes(payload.freed_bytes)}（${payload.removed_files} 檔）`, "ok");
        await loadStorageReport(true);
      } catch (error) {
        toast(`清理快取失敗：${error.message}`, "err", 6500);
      }
    },
  });
}

// 測試工作區輪替：保留最近 N 份 pytest 快照，其餘直接刪（不經回收站）。
function reclaimTestWorkspace() {
  const cat = (storageReport?.categories || []).find(c => c.key === "test_workspace");
  const detail = cat?.detail || {};
  if (!cat || cat.reclaimable_bytes <= 0) { toast("目前沒有可輪替的測試快照。", "warn", 6000); return; }
  const keep = detail.keep ?? 3;
  const rows = (detail.snapshots || []).filter(s => !s.retained).slice(0, 30).map(s => `
    <div class="trash-file-row">
      <span class="mono" title="${escapeAttr(s.name)}">${escapeHtml(s.name)}<br><span class="dim">${escapeHtml((s.mtime || "").slice(0, 19).replace("T", " "))} UTC</span></span>
      <span>${s.file_count} 檔・${formatTrashBytes(s.size_bytes)}</span>
    </div>`).join("");
  const more = detail.reclaimable_count > 30 ? `<p class="dim">…另有 ${detail.reclaimable_count - 30} 份未列出。</p>` : "";
  openStorageConfirm({
    title: "輪替測試工作區",
    bodyHtml: `<p>保留最近 <b>${keep}</b> 份 pytest 快照，刪除其餘 <b>${detail.reclaimable_count}</b> 份（${detail.reclaimable_file_count} 檔・${formatTrashBytes(cat.reclaimable_bytes)}）。</p>
      <div style="margin:8px 0;max-height:220px;overflow:auto">${rows}</div>${more}
      <p class="dim"><b>直接刪除、不經回收站。</b><span class="mono">.tmp</span> 內音訊為測試執行期產生的合成素材，不進 manifest、不屬生成史；重跑測試即可再生。</p>`,
    confirmLabel: "刪除舊快照",
    onConfirm: async () => {
      try {
        const response = await fetch("/api/storage/reclaim/test-workspace", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({keep}),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
        toast(`已刪除 ${payload.removed_dirs} 份快照，釋放 ${formatTrashBytes(payload.freed_bytes)}（${payload.removed_files} 檔）`, "ok");
        await loadStorageReport(true);
      } catch (error) {
        toast(`輪替測試工作區失敗：${error.message}`, "err", 6500);
      }
    },
  });
}

// B2：未選用候選逐角色預覽後移入回收站。
function reclaimCandidates() {
  const detail = ((storageReport?.categories || []).find(c => c.key === "candidates") || {}).detail || {};
  const chars = (detail.characters || []).filter(c => c.reclaimable_count > 0);
  if (!chars.length) { toast("目前沒有可回收的未選用候選（未定音角色不列入）。", "warn", 6000); return; }
  const rows = chars.map(c => `<div class="trash-file-row"><span title="${escapeAttr(characterNameTitle(c.character_id))}">${escapeHtml(characterDisplayName(c.character_id))}</span><span>${c.reclaimable_count} 個・${formatTrashBytes(c.reclaimable_bytes)}</span></div>`).join("");
  openStorageConfirm({
    title: "回收未選用候選",
    bodyHtml: `<p>下列已定音角色的<b>未選用</b>候選會移入回收站；選用者與 profile 參考音一律保護。</p><div style="margin:8px 0;max-height:220px;overflow:auto">${rows}</div><p class="dim">移入回收站後仍占空間，清空回收站才會釋放。</p>`,
    confirmLabel: "移入回收站",
    onConfirm: () => runReclaimCandidates(chars.map(c => c.character_id)),
  });
}

async function runReclaimCandidates(characterIds) {
  try {
    const response = await fetch("/api/storage/reclaim/candidates", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({character_ids: characterIds}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    const results = payload.results || [];
    const moved = payload.moved_total || 0;
    const batches = results.filter(r => r.batch_id).map(r => r.batch_id);
    const busy = results.filter(r => r.skipped === "busy").length;
    let message = `已將 ${moved} 個未選用候選移入回收站`;
    if (busy) message += `；${busy} 個角色因生成中跳過`;
    await Promise.allSettled([loadStorageReport(true), loadTrash(), refreshAudioSurfaces()]);
    const undo = batches.length === 1 ? {label: "復原", run: () => restoreStorageBatch(batches[0])} : undefined;
    toast(message, moved ? "ok" : "warn", 9000, undo);
  } catch (error) {
    toast(`回收候選失敗：${error.message}`, "err", 6500);
  }
}

// B3：克隆試聽暫存移入回收站。
function reclaimClonePreviews() {
  const cat = (storageReport?.categories || []).find(c => c.key === "clone_preview");
  if (!cat || cat.reclaimable_bytes <= 0) { toast("目前沒有可回收的克隆試聽。", "warn", 6000); return; }
  openStorageConfirm({
    title: "回收克隆試聽暫存",
    bodyHtml: `<p>把 <span class="mono">out/clone_preview</span> 的一次性驗貨 wav 移入回收站（<span class="mono">preview_log.csv</span> 保留、不影響生成史）。</p><p class="dim">移入回收站後仍占空間，清空回收站才會釋放。</p>`,
    confirmLabel: "移入回收站",
    onConfirm: () => runStorageTrashReclaim({
      url: "/api/storage/reclaim/clone-previews",
      itemLabel: "克隆試聽",
      errorLabel: "回收克隆試聽失敗",
    }),
  });
}

// B4：孤兒參考音檔預覽後移入回收站。
function reclaimOrphanRefs() {
  const cat = (storageReport?.categories || []).find(c => c.key === "orphan_refs");
  const orphans = cat?.detail?.orphans || [];
  if (!orphans.length) { toast("目前沒有可回收的孤兒參考音檔。", "warn", 6000); return; }
  const rows = orphans.map(item => {
    const hint = item.character_hint
      ? `<br><span class="dim">原關聯角色（推定）：${escapeHtml(item.character_hint)}</span>`
      : "";
    return `<div class="trash-file-row">
      <span class="mono" title="${escapeAttr(item.path || "")}">${escapeHtml(item.name || item.path || "")}${hint}</span>
      <span>${formatTrashBytes(item.size_bytes)}</span>
    </div>`;
  }).join("");
  openStorageConfirm({
    title: "回收孤兒參考音檔",
    bodyHtml: `<p>下列檔案目前沒有任何正式音色 profile 引用。確認時會依最新 profile 再次判定，引用中的檔案一律保護。</p><div style="margin:8px 0;max-height:220px;overflow:auto">${rows}</div><p class="dim">檔案只會移入回收站；清空回收站才會永久刪除。</p>`,
    confirmLabel: "移入回收站",
    onConfirm: () => runStorageTrashReclaim({
      url: "/api/storage/reclaim/orphan-refs",
      payload: {paths: orphans.map(item => item.path)},
      itemLabel: "孤兒參考音檔",
      errorLabel: "回收孤兒參考音檔失敗",
    }),
  });
}

$("#storage-categories").addEventListener("click", event => {
  const button = event.target.closest("[data-storage-action]");
  if (!button) return;
  STORAGE_ACTIONS[button.dataset.storageAction]?.run();
});

/* ===== 回收站（D4：列表、還原、永久刪除、清空與保留設定）===== */
const trashPurgeArmed = new Set();

function formatTrashBytes(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  return `${(value / 1024 ** 3).toFixed(2)} GB`;
}

function renderTrashList(payload) {
  $("#trash-total-size").textContent = `${payload.batch_count || 0} batch・${formatTrashBytes(payload.total_size)}`;
  const host = $("#trash-list");
  const batches = payload.batches || [];
  if (!batches.length) {
    host.innerHTML = `<div class="empty"><b>回收站是空的</b>這裡會保存你刪除的內容。</div>`;
    return;
  }
  host.innerHTML = batches.map(batch => {
    const created = batch.created_at ? new Date(batch.created_at).toLocaleString() : "時間未知";
    const label = batch.action_type === "character" ? "角色" : batch.action_type === "files" ? "單檔" : "未知";
    const rawName = batch.character_id || batch.safe_name || batch.batch_id;
    const name = batch.action_type === "character" ? characterDisplayName(rawName) : rawName;
    const files = (batch.files || []).map(file => `<div class="trash-file-row">
      <span title="${escapeAttr(file.source_path)}">${escapeHtml(file.source_path)}</span>
      <span>${formatTrashBytes(file.size)}・${escapeHtml(file.status)}</span>
    </div>`).join("");
    return `<details class="trash-batch" data-trash-batch="${escapeAttr(batch.batch_id)}">
      <summary>
        <span class="summary-main"><b>${escapeHtml(label)}・${escapeHtml(name)}</b><br><span class="dim">${escapeHtml(created)}・${batch.item_count} 筆・${formatTrashBytes(batch.size)}</span></span>
        <span class="mono dim">${escapeHtml(batch.state)}</span>
      </summary>
      <div class="trash-batch-body">
        ${batch.corrupt ? `<p class="impact-protected">${escapeHtml(batch.message || "manifest 無法讀取")}</p>` : ""}
        <div class="trash-file-list">${files || `<div>沒有音檔；CSV 快照 ${batch.csv_row_count || 0} 列</div>`}</div>
        <div class="trash-actions">
          <button type="button" data-trash-restore="${escapeAttr(batch.batch_id)}" ${batch.corrupt ? "disabled" : ""}>還原</button>
          <button type="button" class="danger" data-trash-purge="${escapeAttr(batch.batch_id)}">永久刪除</button>
        </div>
      </div>
    </details>`;
  }).join("");
}

async function loadTrash() {
  $("#trash-total-size").textContent = "載入中…";
  try {
    const response = await fetch("/api/trash");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    renderTrashList(payload);
  } catch (error) {
    $("#trash-list").innerHTML = `<div class="empty"><b>回收站載入失敗</b>${escapeHtml(error.message)}</div>`;
    $("#trash-total-size").textContent = "載入失敗";
  }
}

async function restoreTrashBatch(batchId) {
  const drafts = captureDirtyEditorDrafts();
  try {
    const response = await fetch(`/api/trash/${encodeURIComponent(batchId)}/restore`, {method: "POST"});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    const conflicts = (payload.file_conflicts?.length || 0) + (payload.csv_skipped?.length || 0) + (payload.missing_files?.length || 0);
    toast(conflicts ? `已還原可復原項目；${conflicts} 項因衝突仍留在回收站` : "已還原回收站項目", conflicts ? "warn" : "ok", 6500);
    await Promise.allSettled([
      refreshAfterCharacterMutation({drafts, restoredCharacter: payload.character_id || ""}),
      loadTrash(),
    ]);
  } catch (error) {
    toast(`還原失敗：${error.message}`, "err", 6500);
  }
}

async function purgeTrashBatch(button, batchId) {
  if (!trashPurgeArmed.has(batchId)) {
    trashPurgeArmed.add(batchId);
    button.textContent = "請再按一次永久刪除";
    button.disabled = true;
    setTimeout(() => { button.disabled = false; }, 700);
    setTimeout(() => {
      if (!trashPurgeArmed.delete(batchId)) return;
      if (button.isConnected) button.textContent = "永久刪除";
    }, 8000);
    return;
  }
  button.disabled = true;
  try {
    const response = await fetch(`/api/trash/${encodeURIComponent(batchId)}/purge`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({confirmation: "永久刪除"}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    trashPurgeArmed.delete(batchId);
    toast(`已永久刪除，釋放 ${formatTrashBytes(payload.released_size)}`, "ok");
    invalidateClearedAudioHistory();
    await loadTrash();
  } catch (error) {
    button.disabled = false;
    toast(`永久刪除失敗：${error.message}`, "err", 6500);
  }
}

async function saveTrashCleanupSettings() {
  const days = Number.parseInt($("#trash-auto-cleanup-days").value, 10);
  if (!Number.isInteger(days) || days < 1 || days > 3650) {
    throw new Error("保留天數必須是 1～3650 的整數");
  }
  trashCleanupSettings.enabled = $("#trash-auto-cleanup-enabled").checked;
  trashCleanupSettings.days = days;
  const response = await fetch("/api/settings", {
    method: "PUT",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(currentSettingsPayload()),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
  acceptUiDefaults(payload);
}

$("#btn-trash-refresh").addEventListener("click", loadTrash);
$("#btn-trash-settings-save").addEventListener("click", async () => {
  try {
    await saveTrashCleanupSettings();
    toast("已儲存回收站清理設定", "ok");
  } catch (error) {
    toast(`儲存清理設定失敗：${error.message}`, "err", 6500);
  }
});
$("#trash-list").addEventListener("click", event => {
  const restore = event.target.closest("[data-trash-restore]");
  if (restore) { restoreTrashBatch(restore.dataset.trashRestore); return; }
  const purge = event.target.closest("[data-trash-purge]");
  if (purge) purgeTrashBatch(purge, purge.dataset.trashPurge);
});
$("#btn-trash-clear").addEventListener("click", () => {
  $("#trash-clear-confirmation").value = "";
  $("#btn-trash-clear-confirm").disabled = true;
  $("#trash-clear-dialog").showModal();
  $("#trash-clear-confirmation").focus();
});
$("#btn-trash-clear-cancel").addEventListener("click", () => $("#trash-clear-dialog").close());
$("#trash-clear-confirmation").addEventListener("input", event => {
  $("#btn-trash-clear-confirm").disabled = event.target.value !== "清空";
});
$("#btn-trash-clear-confirm").addEventListener("click", async event => {
  event.target.disabled = true;
  try {
    const response = await fetch("/api/trash/clear", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({confirmation: $("#trash-clear-confirmation").value}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    $("#trash-clear-dialog").close();
    toast(`已清空回收站，釋放 ${formatTrashBytes(payload.released_size)}`, "ok");
    invalidateClearedAudioHistory();
    await loadTrash();
  } catch (error) {
    event.target.disabled = false;
    toast(`清空回收站失敗：${error.message}`, "err", 6500);
  }
});

/* ===== 機器設定（config/app_config.json，v1.2 P4）===== */
let appConfigFile = {};

function appConfigEntryMap(entries) {
  const map = {};
  for (const entry of entries || []) map[entry.key] = entry;
  return map;
}

async function loadAppConfig() {
  try {
    const response = await fetch("/api/app-config");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    appConfigFile = payload.file || {};
    const comfy = appConfigFile.comfy || {};
    $("#appcfg-server").value = comfy.server || "";
    $("#appcfg-probe-hosts").value = Array.isArray(comfy.probe_hosts) ? comfy.probe_hosts.join(", ") : "";
    $("#appcfg-upload-mode").value = comfy.ref_upload_mode || "";
    $("#appcfg-input-dir").value = comfy.input_dir || "";
    const entries = appConfigEntryMap(payload.entries);
    const serverEntry = entries["comfy.server"] || {};
    const modeEntry = entries["comfy.ref_upload_mode"] || {};
    const sourceLabels = {cli: "CLI", env: "環境變數", config: "設定檔", default: "內建預設"};
    $("#appcfg-state").textContent = payload.config_exists
      ? `設定檔已建立；生效 server：${serverEntry.value}（${sourceLabels[serverEntry.source] || serverEntry.source}）、上傳模式：${modeEntry.value}`
      : "尚未建立設定檔（全部使用內建預設）。";
    renderConfigHint(!payload.config_exists);
  } catch (error) {
    $("#appcfg-state").textContent = `機器設定載入失敗：${error.message}`;
  }
}

$("#btn-appcfg-save").addEventListener("click", async () => {
  const button = $("#btn-appcfg-save");
  button.disabled = true;
  try {
    const probeText = $("#appcfg-probe-hosts").value.trim();
    const body = {
      ...appConfigFile,
      comfy: {
        server: $("#appcfg-server").value.trim() || null,
        probe_hosts: probeText ? probeText.split(",").map(item => item.trim()).filter(Boolean) : null,
        ref_upload_mode: $("#appcfg-upload-mode").value || null,
        input_dir: $("#appcfg-input-dir").value.trim() || null,
      },
    };
    const response = await fetch("/api/app-config", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    toast("已儲存機器設定。", "ok");
    await loadAppConfig();
    await refreshCheck(true);
  } catch (error) {
    toast(`儲存機器設定失敗：${error.message}`, "err", 6000);
  } finally {
    button.disabled = false;
  }
});

$("#btn-appcfg-test").addEventListener("click", async () => {
  const button = $("#btn-appcfg-test");
  const host = $("#appcfg-test-result");
  button.disabled = true;
  host.innerHTML = `<p class="dim">測試連線與上傳中…</p>`;
  try {
    const response = await fetch("/api/app-config/test", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({server: $("#settings-server").value.trim()}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    host.innerHTML = (payload.items || []).map(item =>
      `<p class="mono" style="margin:4px 0">${item.status === "fail" ? "✗" : "✓"} ${escapeHtml(item.message)}</p>`
    ).join("");
    toast(payload.ok ? "連線與上傳測試通過。" : "測試發現問題，請查看結果。", payload.ok ? "ok" : "err");
  } catch (error) {
    host.innerHTML = `<p class="mono" style="margin:4px 0">✗ ${escapeHtml(error.message)}</p>`;
    toast(`測試失敗：${error.message}`, "err", 6000);
  } finally {
    button.disabled = false;
  }
});

/* ===== TTS 引擎（v1.2 E4：active 切換、能力感知、從既有音檔建 profile）===== */
const engineState = {active: "qwen3_comfy", capabilities: null, engines: [], audioFiles: null};

function capabilityChips(caps) {
  if (!caps) return `<span class="dim">設定有誤，無法解析能力</span>`;
  const items = [
    ["音色設計", caps.voice_design], ["參考克隆", caps.ref_clone], ["情緒指令", caps.emotion_instruct],
  ];
  return items.map(([label, ok]) => `<span class="mono" style="margin-right:8px">${ok ? "✓" : "✗"} ${label}</span>`).join("");
}

function renderEnginesList() {
  const host = $("#engines-list");
  if (!host) return;
  host.innerHTML = engineState.engines.map(entry => `
    <div class="panel" style="margin-top:10px">
      <div class="page-action-bar">
        <b class="mono">${escapeHtml(entry.name === "indextts_25" ? "IndexTTS-2.5（Qwen3 音色設計）" : entry.name)}</b>
        <span class="dim">${escapeHtml(entry.type)}</span>
        ${entry.active ? `<span class="mono">（active）</span>` : `<button type="button" data-engine-activate="${escapeAttr(entry.name)}">設為 active</button>`}
      </div>
      <div style="margin:6px 0">${capabilityChips(entry.capabilities)}</div>
      <div>${(entry.doctor || []).map(item =>
        `<p class="mono" style="margin:3px 0">${item.status === "fail" ? "✗" : item.status === "warn" ? "⚠" : "✓"} ${escapeHtml(item.message)}</p>`
      ).join("")}</div>
    </div>
  `).join("") || `<div class="dim">沒有已註冊的引擎。</div>`;
  host.querySelectorAll("[data-engine-activate]").forEach(button => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const response = await fetch("/api/engines/active", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({name: button.dataset.engineActivate}),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
        acceptEnginesPayload(payload);
        toast(`已切換 active 引擎為 ${engineState.active}。`, "ok");
        // UX8.1：切換當下就講清楚既有正式音色受不受影響，別等到台詞區才看到 ⚠。
        await loadProfileCharacters().catch(() => {});
        const impact = engineSwitchImpactMessage(engineState.active);
        if (impact) toast(impact, "warn", 9000);
        loadProductionPlan();
      } catch (error) {
        toast(`切換引擎失敗：${error.message}`, "err", 6000);
      } finally {
        button.disabled = false;
      }
    });
  });
}

function acceptEnginesPayload(payload) {
  engineState.active = payload.active_engine || "qwen3_comfy";
  engineState.engines = payload.engines || [];
  engineState.capabilities = engineState.engines.find(entry => entry.active)?.capabilities || null;
  renderEnginesList();
  applyEngineCapabilities();
}

async function loadEngines() {
  try {
    const response = await fetch("/api/engines");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    acceptEnginesPayload(payload);
  } catch (error) {
    const host = $("#engines-list");
    if (host) host.innerHTML = `<div class="dim">引擎清單載入失敗：${escapeHtml(error.message)}</div>`;
  }
}

function applyEngineCapabilities() {
  // 能力感知：引擎無 voice_design 時，設計區降級、替代路徑成為主要入口。
  const caps = engineState.capabilities;
  const noDesign = !!caps && !caps.voice_design;
  const note = $("#design-capability-note");
  if (note) {
    note.hidden = !noDesign;
    if (noDesign) note.textContent = `目前引擎（${engineState.active}）不支援「文字描述設計音色」；請改用下方「從既有音檔建立正式音色」。`;
  }
  const guided = $("#design-guided");
  if (guided) guided.hidden = noDesign;
  const generateButton = $("#btn-voice-design-generate");
  if (generateButton) generateButton.hidden = noDesign;
  const panel = $("#from-audio-panel");
  if (panel && noDesign) panel.open = true;
}

async function loadAudioFileOptions() {
  // 選檔範圍限白名單目錄（out／data），沿用 security.py 的解析。
  if (engineState.audioFiles) return engineState.audioFiles;
  const files = [];
  for (const root of ["out", "data"]) {
    try {
      const response = await fetch(`/api/audio-files?root=${root}`);
      const payload = await response.json().catch(() => ({}));
      if (response.ok) files.push(...(payload.files || []));
    } catch (error) { /* 目錄不存在時忽略 */ }
  }
  engineState.audioFiles = files;
  const datalist = $("#from-audio-files");
  if (datalist) datalist.innerHTML = files.slice(0, 500).map(file => `<option value="${escapeAttr(file)}">`).join("");
  return files;
}

$("#from-audio-path").addEventListener("focus", () => { loadAudioFileOptions(); });

const clonePreviewState = {
  completedProfile: null,
  inFlightProfile: null,
  outputPath: "",
  metadata: null,
  generating: false,
  revision: 0,
};
let clonePreviewContext = "workspace";

function openCloneWorkspaceForCharacter(character) {
  // 總覽卡「更換 ref／克隆試聽」共用音色工作區同一面板，不另開新流程。
  location.hash = "voices";
  voicesState.selected = character;
  if (typeof renderVoicesWorkspace === "function") renderVoicesWorkspace();
  const detail = profileDetails.get(character) || {};
  invalidateClonePreview();
  $("#from-audio-upload").value = "";
  $("#from-audio-path").value = String(detail.ref_audio_path || "");
  $("#from-audio-ref-text").value = String(detail.ref_text || "");
  $("#from-audio-profile-id").value = String(detail.profile_id || `${character}_PROFILE_001`);
  $("#from-audio-language").value = String(detail.language || "Chinese");
  $("#from-audio-state").textContent = "可上傳新檔，或直接用目前參考音檔克隆試聽。";
  const panel = $("#from-audio-panel");
  panel.open = true;
  setTimeout(() => panel.scrollIntoView({block: "start"}), 80);
}

function invalidateClonePreview(message = "") {
  // ref、逐字稿或試聽句變更後，舊預覽不能再作為本次 profile 的定案依據。
  clonePreviewState.revision += 1;
  clonePreviewState.completedProfile = null;
  clonePreviewState.outputPath = "";
  clonePreviewState.metadata = null;
  $("#btn-from-audio-create").disabled = true;
  $("#from-audio-preview-result").innerHTML = "";
  $("#btn-from-audio-preview").textContent = "克隆試聽";
  if (message) $("#from-audio-state").textContent = message;
}

for (const id of [
  "from-audio-upload", "from-audio-path", "from-audio-ref-text",
  "from-audio-preview-text", "from-audio-profile-id", "from-audio-language",
]) {
  $("#" + id).addEventListener(id === "from-audio-upload" ? "change" : "input", () => {
    invalidateClonePreview("內容已變更，請重新克隆試聽。");
  });
}

async function uploadCloneReference(character) {
  // 有選新檔才上傳；否則沿用白名單內既有路徑。
  const file = $("#from-audio-upload").files?.[0];
  if (!file) return $("#from-audio-path").value.trim();
  const form = new FormData();
  form.append("character", character);
  form.append("file", file, file.name);
  $("#from-audio-state").textContent = "上傳並正規化參考音檔中…";
  const response = await fetch("/api/ref_audio/upload", {method: "POST", body: form});
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw refAudioUploadError(payload, response);
  $("#from-audio-path").value = payload.path;
  engineState.audioFiles = null;
  if ((payload.warnings || []).length) {
    $("#from-audio-state").textContent = payload.warnings.join("；");
  }
  return payload.path;
}

async function collectClonePreviewDraft() {
  const state = $("#from-audio-state");
  const character = currentAuditionCharacter()?.character_id || voicesState?.selected || "";
  const refText = $("#from-audio-ref-text").value.trim();
  const text = $("#from-audio-preview-text").value.trim();
  if (!character) throw new Error("請先在左欄選擇角色");
  if (!refText) throw new Error("請填入與參考音檔一致的逐字內容");
  if (!text) throw new Error("克隆試聽句不可為空");
  const path = await uploadCloneReference(character);
  if (!path || !(path.startsWith("out/") || path.startsWith("data/"))) {
    throw new Error("請上傳音檔，或選擇專案 out／data 內的既有音檔");
  }
  state.textContent = "";
  return {
    character_id: character,
    ref_path: path,
    ref_text: refText,
    text,
    profile_id: $("#from-audio-profile-id").value.trim() || `${character}_PROFILE_001`,
    language: $("#from-audio-language").value.trim() || "Chinese",
    _revision: clonePreviewState.revision,
  };
}

$("#btn-from-audio-preview").addEventListener("click", async () => {
  const state = $("#from-audio-state");
  try {
    const draft = await collectClonePreviewDraft();
    clonePreviewContext = "workspace";
    clonePreviewState.inFlightProfile = draft;
    clonePreviewState.generating = true;
    state.textContent = clonePreviewState.outputPath
      ? "正在生成新版；上一版仍可試聽與完成建立。"
      : "克隆試聽生成中…可由頂部任務狀態查看進度。";
    const started = await startWebJob("clone_preview", draft, false);
    if (!started) {
      clonePreviewState.inFlightProfile = null;
      clonePreviewState.generating = false;
      state.textContent = clonePreviewState.outputPath
        ? "新版未啟動；上一版仍可試聽與完成建立。"
        : "克隆試聽未啟動，請查看錯誤訊息。";
    }
  } catch (error) {
    clonePreviewState.inFlightProfile = null;
    clonePreviewState.generating = false;
    // UX4.1：上傳這一步就被擋下時，訊息已自帶原因與下一步，不再套「無法試聽」前綴混淆階段。
    const retained = clonePreviewState.outputPath ? "；上一版仍可使用" : "";
    state.textContent = `${error.uploadRejected ? error.message : `無法試聽：${error.message}`}${retained}`;
    toast(error.uploadRejected ? error.message : `無法克隆試聽：${error.message}`, "err", 8000);
  }
});

function renderCompletedClonePreview(job) {
  // 直接沿用全站共用 take 卡、播放器、seek 與波形元件。
  const progress = job.progress || {};
  const path = progress.output_path || "";
  if (clonePreviewContext === "wizard") {
    wizardState.generating = false;
    const completedDraft = wizardState.cloneInFlight;
    wizardState.cloneInFlight = null;
    if (path && completedDraft) {
      wizardState.clonePending = completedDraft;
      wizardState.cloneDraft = completedDraft;
      wizardState.cloneOutput = path;
      wizardState.cloneMetadata = {...progress};
      wizardState.cloneError = "";
    } else if (!path) {
      wizardState.cloneError = wizardState.cloneOutput
        ? "新版已完成但沒有輸出路徑；上一版仍可使用。"
        : "試聽已完成，但未收到輸出路徑。";
    }
    if ($("#wizard-dialog").open) renderWizard();
    return;
  }
  const completedDraft = clonePreviewState.inFlightProfile;
  clonePreviewState.generating = false;
  clonePreviewState.inFlightProfile = null;
  if (!path) {
    $("#from-audio-state").textContent = clonePreviewState.outputPath
      ? "新版已完成但沒有輸出路徑；上一版仍可使用。"
      : "試聽已完成，但未收到輸出路徑；請查看任務日誌。";
    return;
  }
  const take = {
    path,
    name: progress.name || path.split("/").pop(),
    duration: Number(progress.duration || 0),
    sample_rate: Number(progress.sample_rate || 0),
    channels: Number(progress.channels || 0),
    frames: Number(progress.frames || 0),
    sha256: progress.sha256 || "",
    hash12: progress.hash12 || "",
    take_number: 1,
  };
  registerAudioItems([take]);
  clonePreviewState.outputPath = path;
  clonePreviewState.metadata = {...progress};
  const matchesCurrentInputs = completedDraft
    && Number(completedDraft._revision) === clonePreviewState.revision;
  clonePreviewState.completedProfile = matchesCurrentInputs ? completedDraft : null;
  $("#from-audio-preview-result").innerHTML = buildTakeCardHtml(take, {
    label: "克隆試聽",
    focusPath: path,
    extraClass: "clone-preview-card",
    audioKind: "clone_preview",
    characterId: completedDraft?.character_id || "",
    selectionScope: "overview:clone-preview",
  });
  observeAuditionWaveforms();
  audioSelectionSyncVisible("overview:clone-preview");
  $("#btn-from-audio-create").disabled = !clonePreviewState.completedProfile;
  $("#btn-from-audio-preview").textContent = "再生成一版";
  $("#from-audio-state").textContent = matchesCurrentInputs
    ? "試聽完成；不滿意可再生成一版，滿意後按「完成建立」。"
    : "試聽完成，但內容在生成期間已變更；請用目前內容再生成一版。";
}

$("#btn-from-audio-create").addEventListener("click", async () => {
  const state = $("#from-audio-state");
  const draft = clonePreviewState.completedProfile;
  if (!draft || !clonePreviewState.outputPath) {
    state.textContent = "請先完成本次克隆試聽。";
    return;
  }
  const button = $("#btn-from-audio-create");
  button.disabled = true;
  state.textContent = "建立正式音色中…";
  try {
    const response = await fetch("/api/profile/from_ref", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        character: draft.character_id,
        ref_path: draft.ref_path,
        ref_text: draft.ref_text,
        profile_id: draft.profile_id,
        language: draft.language,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.message || payload.errors?.[0]?.message || `HTTP ${response.status}`);
    }
    state.textContent = "正式音色已建立。";
    toast(`已為「${draft.character_id}」建立正式音色（${payload.profile.profile_id}）。`, "ok", 5000, {
      label: "去寫台詞", run: () => switchTab("lines"),
    });
    auditionState.loaded = false;
    loadAudition();
    refreshCheck(true);
  } catch (error) {
    state.textContent = `建立失敗：${error.message}`;
    toast(`建立正式音色失敗：${error.message}`, "err", 6000);
    button.disabled = false;
  }
});

function renderConfigHint(missing) {
  const hint = $("#config-hint");
  if (!hint) return;
  const dismissed = localStorage.getItem("avbConfigHintDismissed") === "1";
  hint.hidden = !missing || dismissed;
}

$("#btn-config-hint-open").addEventListener("click", () => openToolsDrawer("connection"));
$("#btn-config-hint-dismiss").addEventListener("click", () => {
  localStorage.setItem("avbConfigHintDismissed", "1");
  $("#config-hint").hidden = true;
});

async function openLocalFolder(path) {
  try {
    const response = await fetch("/api/os/open-folder", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    toast(`已開啟 ${path} 資料夾。`, "ok");
    return true;
  } catch (error) {
    toast(`開啟資料夾失敗：${error.message}；請確認資料夾仍存在。`, "err", 6000);
    return false;
  }
}

document.querySelectorAll("[data-open-folder]").forEach(button => {
  button.addEventListener("click", () => openLocalFolder(button.dataset.openFolder));
});

async function refreshSmokePlayer(showToast = false) {
  const shell = $("#smoke-player");
  const audio = $("#smoke-audio");
  try {
    const response = await fetch("/api/audio?path=out/test_one_line.wav", {
      headers: {Range: "bytes=0-0"},
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    shell.hidden = false;
    audio.src = "/api/audio?path=out/test_one_line.wav";
    audio.load();
    $("#smoke-player-state").textContent = "冒煙輸出可播放（既存檔案受不覆蓋規則保護）";
    if (showToast) toast("冒煙輸出已可在頁面內播放。", "ok");
  } catch (error) {
    shell.hidden = true;
    audio.removeAttribute("src");
  }
}

$("#btn-smoke-job").addEventListener("click", () => startWebJob("test_one_line"));
