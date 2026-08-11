
"use strict";

/* ===== 全站短期音訊多選：純狀態模型與 DOM adapter ===== */
class AudioSelectionModel {
  constructor() {
    this.items = new Map();
    this.scopeId = "";
  }

  toggle(item) {
    const path = String(item?.path || "").trim();
    const scopeId = String(item?.scopeId || "").trim();
    if (!path || !scopeId) return {status: "invalid", count: this.items.size};
    if (item.protected) return {status: "protected", count: this.items.size};
    if (this.scopeId && this.scopeId !== scopeId) this.clear();
    this.scopeId = scopeId;
    if (this.items.has(path)) {
      this.items.delete(path);
      if (!this.items.size) this.scopeId = "";
      return {status: "deselected", count: this.items.size};
    }
    this.items.set(path, {...item, path, scopeId});
    return {status: "selected", count: this.items.size};
  }

  clear() {
    const count = this.items.size;
    this.items.clear();
    this.scopeId = "";
    return count;
  }

  reconcile(visiblePaths, scopeId = this.scopeId) {
    if (!this.items.size || scopeId !== this.scopeId) return 0;
    const visible = new Set(Array.from(visiblePaths || [], path => String(path)));
    let removed = 0;
    for (const path of Array.from(this.items.keys())) {
      if (!visible.has(path)) {
        this.items.delete(path);
        removed += 1;
      }
    }
    if (!this.items.size) this.scopeId = "";
    return removed;
  }

  paths() {
    return Array.from(this.items.keys());
  }
}

const audioSelection = new AudioSelectionModel();

function normalizedAudioSelectionPath(path) {
  return String(path || "").replaceAll("\\", "/").toLocaleLowerCase();
}

function audioPathIsProtected(path) {
  if (typeof profileRefPaths === "undefined") return false;
  const target = normalizedAudioSelectionPath(path);
  return Array.from(profileRefPaths.values()).some(value => normalizedAudioSelectionPath(value) === target);
}

function audioSelectionAttributes(item = {}) {
  const path = String(item.path || "");
  const protectedAudio = Boolean(item.protected || audioPathIsProtected(path));
  return [
    'data-audio-selectable="true"',
    `data-audio-selection-path="${escapeAttr(path)}"`,
    `data-audio-kind="${escapeAttr(item.kind || "audio")}"`,
    `data-audio-character-id="${escapeAttr(item.characterId || "")}"`,
    `data-audio-line-id="${escapeAttr(item.lineId || "")}"`,
    `data-audio-selection-scope="${escapeAttr(item.scopeId || "audio")}"`,
    `data-audio-protected="${protectedAudio ? "true" : "false"}`,
    'aria-selected="false"',
  ].join(" ");
}

function audioSelectionProtectionBadge(path) {
  if (!audioPathIsProtected(path)) return "";
  return '<span class="audio-protected-badge" aria-label="正式音色參考，無法加入回收選取" title="此音檔目前是角色的正式音色參考。請先更換正式音色，才能移入回收站。">🔒 正式音色參考</span>';
}

function renderAudioSelectionState() {
  if (typeof document === "undefined") return;
  document.querySelectorAll("[data-audio-selectable='true']").forEach(element => {
    const path = element.dataset.audioSelectionPath || "";
    const selected = audioSelection.items.has(path);
    const protectedAudio = element.dataset.audioProtected === "true" || audioPathIsProtected(path);
    element.classList.toggle("audio-multi-selected", selected);
    element.classList.toggle("audio-selection-protected", protectedAudio);
    element.setAttribute("aria-selected", selected ? "true" : "false");
    element.dataset.audioProtected = protectedAudio ? "true" : "false";
  });
  const bar = document.querySelector("#audio-selection-bar");
  if (!bar) return;
  const count = audioSelection.items.size;
  bar.hidden = count === 0;
  const countHost = document.querySelector("#audio-selection-count");
  const trashButton = document.querySelector("#btn-audio-selection-trash");
  if (countHost) countHost.textContent = `已選 ${count} 個音檔`;
  if (trashButton) trashButton.textContent = `移入回收站 ${count} 個`;
}

function clearAudioSelection() {
  const removed = audioSelection.clear();
  if (removed) renderAudioSelectionState();
  return removed;
}

function audioSelectionSyncVisible(scopeId = audioSelection.scopeId) {
  if (typeof document === "undefined" || !audioSelection.items.size) return;
  if (scopeId && scopeId !== audioSelection.scopeId) {
    clearAudioSelection();
    return;
  }
  setTimeout(() => {
    if (!audioSelection.items.size || scopeId !== audioSelection.scopeId) return;
    const visible = Array.from(document.querySelectorAll(
      `[data-audio-selectable='true'][data-audio-selection-scope="${CSS.escape(scopeId)}"]`,
    )).filter(element => !element.hidden && !element.closest("[hidden]"));
    audioSelection.reconcile(visible.map(element => element.dataset.audioSelectionPath), scopeId);
    renderAudioSelectionState();
  }, 0);
}

async function restoreAudioTrashBatch(batchId) {
  try {
    const response = await fetch(`/api/trash/${encodeURIComponent(batchId)}/restore`, {method: "POST"});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    const conflicts = payload.file_conflicts?.length || 0;
    toast(
      conflicts ? `已復原其餘音檔；${conflicts} 個原位衝突未覆寫。` : "已復原本次批次音檔。",
      conflicts ? "warn" : "ok",
      6500,
    );
    if (typeof refreshAfterAudioBatchTrash === "function") await refreshAfterAudioBatchTrash(payload);
  } catch (error) {
    toast(`批次復原失敗：${error.message}`, "err", 7000);
  }
}

async function batchTrashSelectedAudioPaths() {
  const paths = audioSelection.paths();
  if (!paths.length) return;
  const button = document.querySelector("#btn-audio-selection-trash");
  if (button) button.disabled = true;
  try {
    const response = await fetch("/api/audio/trash/batch", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({paths}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    clearAudioSelection();
    if (typeof refreshAfterAudioBatchTrash === "function") await refreshAfterAudioBatchTrash(payload);
    const moved = payload.moved?.length || 0;
    const skipped = payload.skipped?.length || 0;
    const summary = skipped ? `已將 ${moved} 個音檔移入回收站，${skipped} 個未處理。` : `已將 ${moved} 個音檔移入回收站。`;
    const actions = [];
    if (skipped && typeof showAudioBatchSkipReasons === "function") {
      actions.push({
        label: "查看原因",
        dismiss: false,
        run: () => showAudioBatchSkipReasons(payload.skipped),
      });
    }
    if (payload.batch_id) {
      actions.push({label: "復原", run: () => restoreAudioTrashBatch(payload.batch_id)});
    }
    toast(summary, skipped ? "warn" : "ok", 8000, actions);
  } catch (error) {
    toast(`批次移入回收站失敗：${error.message}`, "err", 7000);
  } finally {
    if (button) button.disabled = false;
  }
}

const audioSelectionItemFromElement = element => ({
  path: element.dataset.audioSelectionPath || "",
  kind: element.dataset.audioKind || "audio",
  characterId: element.dataset.audioCharacterId || "",
  lineId: element.dataset.audioLineId || "",
  scopeId: element.dataset.audioSelectionScope || "audio",
  protected: element.dataset.audioProtected === "true" || audioPathIsProtected(element.dataset.audioSelectionPath),
});

const toggleAudioSelectionElement = element => {
  const result = audioSelection.toggle(audioSelectionItemFromElement(element));
  if (result.status === "protected") {
    toast("此音檔是正式音色參考；請先更換正式音色，才能移入回收站。", "warn", 6500);
  }
  renderAudioSelectionState();
};

if (typeof document !== "undefined") {
  // 波形 seek 會在 pointerdown 取消預設行為，瀏覽器可能因此不再送 click；
  // 多選必須更早在 capture pointerdown 完成，才能同時阻止 seek／play 與保證選取。
  let pointerSelectionGesture = null;
  document.addEventListener("pointerdown", event => {
    pointerSelectionGesture = null;
    if (!event.ctrlKey || event.metaKey || event.button !== 0) return;
    const element = event.target.closest?.("[data-audio-selectable='true']");
    if (!element) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    toggleAudioSelectionElement(element);
    pointerSelectionGesture = {
      path: element.dataset.audioSelectionPath || "",
      expiresAt: Date.now() + 1500,
    };
  }, true);

  // click fallback 支援只合成 click 的輔助工具；真實 pointer 手勢只攔截，不可再次 toggle。
  document.addEventListener("click", event => {
    if (!event.ctrlKey || event.metaKey || event.button !== 0) return;
    const element = event.target.closest?.("[data-audio-selectable='true']");
    if (!element) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const path = element.dataset.audioSelectionPath || "";
    if (pointerSelectionGesture?.path === path && pointerSelectionGesture.expiresAt >= Date.now()) {
      pointerSelectionGesture = null;
      return;
    }
    pointerSelectionGesture = null;
    toggleAudioSelectionElement(element);
  }, true);

  document.addEventListener("keydown", event => {
    if (!audioSelection.items.size) return;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName) || event.target.isContentEditable) return;
    if (event.key === "Escape" && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      event.stopImmediatePropagation();
      clearAudioSelection();
    } else if (event.key === "Delete") {
      event.preventDefault();
      event.stopImmediatePropagation();
      batchTrashSelectedAudioPaths();
    }
  }, true);

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelector("#btn-audio-selection-clear")?.addEventListener("click", clearAudioSelection);
    document.querySelector("#btn-audio-selection-trash")?.addEventListener("click", batchTrashSelectedAudioPaths);
    document.querySelector("#btn-audio-batch-result-close")?.addEventListener("click", () => {
      document.querySelector("#audio-batch-result-dialog")?.close();
    });
    // 對話框開關代表操作情境已切換；觀察 open 屬性可涵蓋所有既有與未來 dialog。
    const dialogObserver = new MutationObserver(mutations => {
      if (audioSelection.items.size && mutations.some(item => item.target instanceof HTMLDialogElement)) {
        clearAudioSelection();
      }
    });
    dialogObserver.observe(document.body, {
      subtree: true,
      attributes: true,
      attributeFilter: ["open"],
    });
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {AudioSelectionModel};
}
