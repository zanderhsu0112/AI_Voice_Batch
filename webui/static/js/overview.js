
/* ===== 工作區切換（v1.1：總覽／音色／台詞＋工具抽屜）===== */
const TAB_TITLES = {overview: "總覽", voices: "音色", lines: "台詞"};

// 舊 8 分頁路由全部映射到新家（§2.7），不留死路由。
const LEGACY_TABS = {
  "dashboard": "overview",
  "voice-design": "voices",
  "audition": "voices",
  "profiles": "voices",
  "script": "lines",
  "production": "lines",
  "logs": "drawer:logs",
  "tools": "drawer:connection",
};

let currentTab = "overview";

function editorsOfTab(tab) {
  return Array.from(CSV_EDITORS.values()).filter(editor => editor.tab === tab);
}

function switchTab(tab, force = false) {
  const mapped = LEGACY_TABS[tab] || tab;
  if (mapped.startsWith("drawer:")) {
    history.replaceState(null, "", `#${currentTab}`);
    openToolsDrawer(mapped.slice(7));
    return true;
  }
  tab = TAB_TITLES[mapped] ? mapped : "overview";
  if (tab !== currentTab && typeof clearAudioSelection === "function") clearAudioSelection();
  const dirtyEditor = editorsOfTab(currentTab).find(editor => editor.dirty);
  if (!force && tab !== currentTab && dirtyEditor) {
    toast(`已保留${dirtyEditor.displayName}的未儲存變更；回到原工作區可繼續編輯。`, "warn");
  }
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("active", a.dataset.tab === tab));
  document.querySelectorAll(".page").forEach(p => p.classList.toggle("active", p.id === `page-${tab}`));
  if (location.hash.replace("#", "") !== tab) history.replaceState(null, "", `#${tab}`);
  currentTab = tab;
  for (const editor of editorsOfTab(tab)) {
    if (!editor.columns.length) editor.load();
  }
  if (tab === "voices") loadAudition();
  if (tab === "lines") {
    if (scriptEditor.columns.length) loadProductionPlan();
    if (!$("#lines-gallery-zone").hidden) loadProductionAudition();
  }
  applyWorkspaceContextToSurfaces();
  return true;
}

window.addEventListener("hashchange", () => switchTab(location.hash.replace("#", "")));

/* ===== 工具抽屜 ===== */
function openToolsDrawer(section = "") {
  $("#tools-drawer").classList.add("open");
  $("#tools-backdrop").classList.add("open");
  $("#tools-drawer").setAttribute("aria-hidden", "false");
  if (section) switchToolsSection(section);
  if (currentToolsSection() === "logs") loadLogs();
  if (currentToolsSection() === "maintenance") { loadTrash(); loadStorageReport(); }
}

function closeToolsDrawer() {
  $("#tools-drawer").classList.remove("open");
  $("#tools-backdrop").classList.remove("open");
  $("#tools-drawer").setAttribute("aria-hidden", "true");
}

function currentToolsSection() {
  return $("#tools-drawer-tabs button.active")?.dataset.toolsSection || "connection";
}

function switchToolsSection(section) {
  section = ({check: "connection", constants: "maintenance"})[section] || section;
  document.querySelectorAll("#tools-drawer-tabs button").forEach(button =>
    button.classList.toggle("active", button.dataset.toolsSection === section)
  );
  document.querySelectorAll(".tools-section").forEach(body =>
    body.classList.toggle("active", body.dataset.toolsBody === section)
  );
  if (section === "logs") loadLogs();
  if (section === "maintenance") loadTrash();
  if (section === "maintenance") loadStorageReport();
}

$("#btn-tools-drawer").addEventListener("click", () => openToolsDrawer());
$("#btn-close-tools-drawer").addEventListener("click", closeToolsDrawer);
$("#tools-backdrop").addEventListener("click", closeToolsDrawer);
$("#tools-drawer-tabs").addEventListener("click", event => {
  const button = event.target.closest("[data-tools-section]");
  if (button) switchToolsSection(button.dataset.toolsSection);
});

/* ===== 流程位置指示（U1.2；v1.1 依工作區顯示）===== */
const FLOW_STEPS = [
  {tab: "voices", label: "① 設計音色", zone: "#voices-design-zone"},
  {tab: "voices", label: "② 試聽・定音", zone: "#voices-audition-zone"},
  {tab: "lines", label: "③ 寫台詞・生成", zone: "#lines-table-zone"},
  {tab: "lines", label: "④ 成品試聽", zone: "#lines-gallery-zone"},
];

document.querySelectorAll(".flow-steps[data-flow-tab]").forEach(host => {
  const workspace = host.dataset.flowTab;
  host.innerHTML = FLOW_STEPS.map((step, index) =>
    `<button type="button" class="step${step.tab === workspace ? " current" : ""}" data-step-index="${index}">${step.label}</button>`
  ).join('<span class="arrow">›</span>');
  host.addEventListener("click", event => {
    const button = event.target.closest("[data-step-index]");
    if (!button) return;
    const step = FLOW_STEPS[Number(button.dataset.stepIndex)];
    location.hash = step.tab;
    setTimeout(() => document.querySelector(step.zone)?.scrollIntoView({block: "start"}), 80);
  });
});

/* ===== 全站鍵盤快捷鍵（v1.1：Alt+1~3 工作區、Alt+0 抽屜）===== */
const TAB_SHORTCUTS = ["overview", "voices", "lines"];

function keyboardInputActive(event) {
  return ["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName) || event.target.isContentEditable;
}

function openGlobalShortcuts() {
  if (!$("#global-shortcuts-dialog").open) $("#global-shortcuts-dialog").showModal();
}

$("#btn-global-shortcuts").addEventListener("click", openGlobalShortcuts);
$("#btn-close-global-shortcuts").addEventListener("click", () => $("#global-shortcuts-dialog").close());
document.addEventListener("keydown", event => {
  if (event.altKey && !event.ctrlKey && !event.metaKey && /^[1-3]$/.test(event.key)) {
    event.preventDefault();
    location.hash = TAB_SHORTCUTS[Number(event.key) - 1];
    return;
  }
  if (event.altKey && !event.ctrlKey && !event.metaKey && event.key === "0") {
    event.preventDefault();
    if ($("#tools-drawer").classList.contains("open")) closeToolsDrawer();
    else openToolsDrawer();
    return;
  }
  if (event.key === "?" && !event.ctrlKey && !event.metaKey && !event.altKey && !keyboardInputActive(event)) {
    event.preventDefault();
    openGlobalShortcuts();
    return;
  }
  if (event.key === "Escape") {
    if ($("#production-replace-dialog").open) $("#production-replace-dialog").close();
    else if ($("#production-regenerate-dialog").open) $("#production-regenerate-dialog").close();
    else if ($("#global-shortcuts-dialog").open) $("#global-shortcuts-dialog").close();
    else if ($("#audition-shortcuts-dialog").open) $("#audition-shortcuts-dialog").close();
    else if ($("#finalize-dialog").open) $("#finalize-dialog").close();
    else if ($("#character-delete-dialog").open) $("#character-delete-dialog").close();
    else if ($("#character-move-dialog").open) $("#character-move-dialog").close();
    else if ($("#project-name-dialog").open) $("#project-name-dialog").close();
    else if ($("#project-delete-dialog").open) $("#project-delete-dialog").close();
    else if ($("#wizard-dialog").open) $("#wizard-dialog").close();
    else if (projectSidebarIsNarrow() && $("#project-sidebar").classList.contains("open")) closeProjectSidebarDrawer();
    else if ($("#tools-drawer").classList.contains("open")) closeToolsDrawer();
    else closeJobDrawer();
  }
});

/* ===== 健康檢查 ===== */
const SECTION_TITLES = { comfyui: "ComfyUI 連線", workflows: "Workflows", csv: "CSV 資料表", outputs: "輸出統計", environment: "環境與依賴", settings: "設定（生效值與來源層）" };

// UX4.1：ffmpeg 只擴充 mp3／m4a，缺少時是明確降級；上傳面板據此列出「現在」可用的格式。
let ffmpegAvailable = null;

function renderUploadFormatHints() {
  const degraded = ffmpegAvailable === false;
  const text = ffmpegAvailable === null
    ? "可用格式偵測中…"
    : (degraded
      ? "目前可用：wav／flac／ogg（未偵測到 ffmpeg，mp3／m4a 暫時不能上傳）"
      : "可用格式：wav／flac／ogg／mp3／m4a");
  document.querySelectorAll("[data-upload-formats]").forEach(host => {
    host.textContent = text;
    host.classList.toggle("degraded", degraded);
  });
}

// UX4.1：每個「被拒絕」的原因對應單一明確下一步；後端驗證規則與訊息一律不動，只補「接下來做什麼」。
// 注意：立體聲與非 PCM16 由後端自動混單聲道＋重新編碼（屬 warnings 不是拒絕），
// 所以這裡刻意不給「請自行轉單聲道／PCM16」——那會叫使用者做系統已經代勞的事。
function refAudioNextStep(message) {
  const text = String(message || "");
  if (text.includes("ffmpeg")) {
    return ffmpegAvailable === false
      ? "下一步：安裝 ffmpeg 並加入 PATH，或改用 wav／flac／ogg。"
      : "下一步：改用 wav／flac／ogg 再試一次。";
  }
  if (text.includes("不支援此格式")) return "下一步：改用 wav／flac／ogg；安裝 ffmpeg 後才能用 mp3／m4a。";
  if (text.includes("不可超過 60 秒")) return "下一步：把錄音裁切到 2–60 秒（建議 5–15 秒）再上傳。";
  if (text.includes("至少需要 2 秒")) return "下一步：換一段長一點的錄音（建議 5–15 秒）。";
  if (text.includes("大小不可超過")) return "下一步：檔案太大，請先裁切或壓縮後再上傳。";
  if (text.includes("無法讀取") || text.includes("無效的取樣值") || text.includes("沒有可用的聲音資料")) {
    return "下一步：這個檔案可能已損毀，請改用另一個音檔。";
  }
  return "";
}

// 讓錯誤自己說清楚是「上傳這一步」失敗，而不是後面的克隆試聽失敗。
function refAudioUploadError(payload, response) {
  const reason = payload.message || `HTTP ${response.status}`;
  const nextStep = refAudioNextStep(reason);
  const error = new Error(`上傳參考音檔失敗：${reason}${nextStep ? `　${nextStep}` : ""}`);
  error.uploadRejected = true;
  return error;
}

function renderCheck(report) {
  characterFlowSnapshot = report.flow || [];
  recentErrorsSnapshot = report.recent_errors || [];
  $("#check-time").textContent = `檢查時間：${report.generated_at}`;
  // 由既有 check 報告推得 ffmpeg 有無，不新增 API。
  const ffmpegItem = (report.sections || [])
    .flatMap(section => section.items || [])
    .find(item => String(item.message || "").includes("ffmpeg"));
  ffmpegAvailable = ffmpegItem ? ffmpegItem.status === "pass" : null;
  renderUploadFormatHints();

  // 頂部 ComfyUI 膠囊
  const comfy = report.sections.find(s => s.id === "comfyui");
  detectedComfyServer = comfy?.server || "";
  const pill = $("#pill-comfy");
  const ok = comfy && comfy.items.every(i => i.status === "pass");
  pill.classList.toggle("on", !!ok);
  if (ok) {
    const queueLine = comfy.items[1] ? comfy.items[1].message : "";
    $("#pill-comfy-text").textContent = `ComfyUI ${comfy.server}（${queueLine.replace("佇列狀態：", "")}）`;
  } else {
    $("#pill-comfy-text").textContent = "ComfyUI 離線";
  }

  // 檢查卡片
  const host = $("#check-sections");
  host.innerHTML = "";
  for (const section of report.sections) {
    const panel = document.createElement("div");
    panel.className = "panel";
    const items = section.items.map(item => `
      <div class="check-item ${item.status}">
        <span class="led"></span>
        <div class="msg">
          <span class="${section.id === "outputs" ? "mono" : ""}">${escapeHtml(item.message)}</span>
          ${item.fix ? `<span class="fix">→ ${escapeHtml(item.fix)}</span>` : ""}
        </div>
      </div>`).join("");
    panel.innerHTML = `<h3>${escapeHtml(SECTION_TITLES[section.id] || section.title)}</h3>${items}`;
    host.appendChild(panel);
  }

  renderOverviewWorkspace();
  renderRecentErrors(recentErrorsSnapshot);
  renderBlockingBanner(report);
}

/* ===== 阻斷橫幅（U2.2）：只在有 A 級健康問題時出現 ===== */
function renderBlockingBanner(report) {
  const banner = $("#blocking-banner");
  const blocking = [];
  for (const section of report.sections || []) {
    for (const item of section.items || []) {
      if (item.status === "fail" || item.status === "warn") blocking.push(item);
    }
  }
  if (!blocking.length) {
    banner.hidden = true;
    banner.innerHTML = "";
    return;
  }
  const first = blocking[0];
  banner.hidden = false;
  banner.innerHTML = `
    <span class="banner-icon">⚠</span>
    <div class="banner-body">
      <div class="banner-title">有 ${blocking.length} 個問題會阻礙生成</div>
      <div class="banner-item">${escapeHtml(first.message)}</div>
      ${first.fix ? `<span class="banner-fix">→ ${escapeHtml(first.fix)}</span>` : ""}
      ${blocking.length > 1 ? `<span class="banner-fix">其餘 ${blocking.length - 1} 項見完整檢查。</span>` : ""}
    </div>
    <div class="banner-actions">
      <button type="button" data-banner-action="recheck">重新偵測</button>
      <button type="button" data-banner-action="check">查看完整檢查</button>
    </div>`;
  banner.querySelector('[data-banner-action="recheck"]').addEventListener("click", () => refreshCheck(true));
  banner.querySelector('[data-banner-action="check"]').addEventListener("click", () => openToolsDrawer("check"));
}

/* ===== 角色卡片牆（U2.2）===== */
function characterCardModel(item) {
  const finalized = item.profile && item.profile_ref_exists;
  if (item.profile && !item.profile_ref_exists) {
    return {
      badge: "音檔缺檔", badgeClass: "broken", weight: 0,
      next: {label: "重新選音", target: "audition"},
    };
  }
  if (!item.candidates && !finalized) {
    return {
      badge: "未設計", badgeClass: "", weight: 1,
      next: {label: "生成候選", target: "design"},
    };
  }
  if (!finalized) {
    return {
      badge: "已有候選", badgeClass: "candidates", weight: 0,
      next: {label: "去選音", target: "audition"},
    };
  }
  if (item.production_takes > 0) {
    const complete = item.script_take_total > 0 && item.production_takes >= item.script_take_total;
    return {
      badge: `成品 ${item.production_takes} take`, badgeClass: "produced", weight: complete ? 4 : 2,
      next: complete ? {label: "試聽成品", target: "gallery"} : {label: "繼續生成", target: "lines"},
    };
  }
  return {
    badge: "已定音", badgeClass: "finalized", weight: 2,
    next: {label: "寫台詞", target: "lines"},
  };
}

let characterWallFocus = "";

function setCharacterWallFocus(card, moveFocus = false) {
  if (!card) return;
  const wall = card.closest(".char-wall");
  if (!wall) return;
  characterWallFocus = card.dataset.character || "";
  wall.querySelectorAll(".char-card").forEach(item => {
    const active = item === card;
    item.tabIndex = active ? 0 : -1;
    item.querySelectorAll("[data-char-menu-trigger], [data-next-target]").forEach(button => {
      button.tabIndex = active ? 0 : -1;
    });
    item.querySelectorAll("[role=menuitem]").forEach(button => { button.tabIndex = -1; });
  });
  if (moveFocus) {
    card.focus();
    card.scrollIntoView({block: "nearest", inline: "nearest"});
  }
}

function moveCharacterWallFocus(card, key) {
  const wall = card.closest(".char-wall");
  const cards = Array.from(wall?.querySelectorAll(".char-card") || []);
  const index = cards.indexOf(card);
  if (index < 0) return;
  const columns = Math.max(1, String(getComputedStyle(wall).gridTemplateColumns || "").split(/\s+/).filter(Boolean).length);
  const offsets = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns};
  const nextIndex = Math.max(0, Math.min(cards.length - 1, index + (offsets[key] || 0)));
  if (nextIndex !== index) setCharacterWallFocus(cards[nextIndex], true);
}

function renderCharacterWall(flow) {
  const host = $("#character-wall");
  if (!flow.length) {
    $("#btn-add-character").hidden = false;
    host.innerHTML = `<div class="char-wall">
      <div class="char-wall-empty">
        <b>還沒有任何角色</b><br>從建立第一個角色開始：描述音色 → 試聽定音 → 寫台詞。
        <div><button type="button" class="primary" data-wall-add>建立第一個角色</button></div>
      </div>
    </div>`;
    host.querySelector("[data-wall-add]").addEventListener("click", () => $("#btn-add-character").click());
    return;
  }
  $("#btn-add-character").hidden = false;
  const cards = flow
    .map(item => ({item, model: characterCardModel(item)}))
    .sort((a, b) => a.model.weight - b.model.weight);
  const focusedCharacter = cards.some(({item}) => item.character_id === characterWallFocus)
    ? characterWallFocus
    : cards[0].item.character_id;
  host.innerHTML = `<div class="char-wall">${cards.map(({item, model}) => {
    const displayName = characterDisplayName(item.character_id);
    const refPath = item.profile_ref_exists ? (profileRefPaths.get(item.character_id) || "") : "";
    const source = item.ref_source || profileSources.get(item.character_id) || "";
    const sourceLabel = source === "upload" ? "克隆" : (source ? "設計" : "");
    const folderPath = item.production_takes > 0
      ? `out/production/${item.character_id}`
      : (item.candidates > 0 ? `out/voice_design_candidates/${item.character_id}` : (source === "upload" ? "data/ref_audio" : "out"));
    return `<article class="char-card${model.weight === 0 ? " needs-action" : ""}${item.character_id === workspaceContext.selectedCharacterId ? " selected" : ""}" data-character="${escapeAttr(item.character_id)}" tabindex="${item.character_id === focusedCharacter ? "0" : "-1"}" aria-label="角色 ${escapeAttr(displayName)}；${escapeAttr(model.badge)}；下一步：${escapeAttr(model.next.label)}">
      <div class="char-card-head">
        <b title="${escapeAttr(characterNameTitle(item.character_id))}">${escapeHtml(displayName)}</b>
        <span class="char-badge ${model.badgeClass}">${escapeHtml(model.badge)}</span>
        ${sourceLabel ? `<span class="source-badge ${source === "upload" ? "upload" : ""}">${sourceLabel}</span>` : ""}
        <button type="button" class="char-menu-trigger" data-char-menu-trigger aria-label="${escapeAttr(displayName)}的更多動作" aria-haspopup="menu" aria-expanded="false">⋯</button>
      </div>
      <div class="char-menu" role="menu" hidden>
        <button type="button" role="menuitem" data-char-edit-name="${escapeAttr(item.character_id)}">重新命名角色</button>
        <button type="button" role="menuitem" data-char-move="${escapeAttr(item.character_id)}">移動到專案…</button>
        ${refPath ? `<button type="button" role="menuitem" data-char-play-ref="${escapeAttr(refPath)}">播放正式音色</button>` : ""}
        ${item.profile ? `<button type="button" role="menuitem" data-char-replace-ref="${escapeAttr(item.character_id)}">更換參考音檔…</button>
        <button type="button" role="menuitem" data-char-clone-preview="${escapeAttr(item.character_id)}">克隆試聽</button>` : ""}
        <button type="button" role="menuitem" data-char-open-folder="${escapeAttr(folderPath)}">開啟資料夾</button>
        <button type="button" class="danger" role="menuitem" data-char-delete="${escapeAttr(item.character_id)}">刪除角色…</button>
      </div>
      <div class="char-card-meta">${item.candidates} 候選・${item.production_takes} 成品 take${item.script_take_total ? `／需 ${item.script_take_total}` : ""}</div>
      <div class="char-ring"><span class="ring"></span><span class="ring-label">生成中…</span></div>
      <button type="button" class="char-next" data-next-target="${escapeAttr(model.next.target)}" data-character="${escapeAttr(item.character_id)}">${escapeHtml(model.next.label)}</button>
    </article>`;
  }).join("")}</div>`;
  const initialCard = host.querySelector(`.char-card[data-character="${CSS.escape(focusedCharacter)}"]`);
  setCharacterWallFocus(initialCard);
  host.querySelector(".char-wall").addEventListener("focusin", event => {
    const card = event.target.closest(".char-card");
    if (card) setCharacterWallFocus(card);
  });
  host.querySelector(".char-wall").addEventListener("keydown", event => {
    const card = event.target.closest(".char-card");
    if (!card || event.target !== card || event.ctrlKey || event.metaKey || event.altKey) return;
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
      event.preventDefault();
      moveCharacterWallFocus(card, event.key);
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      card.querySelector("[data-next-target]")?.click();
      return;
    }
    if (event.key === "Delete") {
      event.preventDefault();
      openCharacterDelete(card.dataset.character);
      return;
    }
    if ((event.shiftKey && event.key === "F10") || event.key === "ContextMenu") {
      event.preventDefault();
      card.querySelector("[data-char-menu-trigger]")?.click();
    }
  });
  host.querySelectorAll("[data-next-target]").forEach(button => {
    button.addEventListener("click", () => gotoFlowTarget(button.dataset.nextTarget, button.dataset.character));
  });
  host.querySelectorAll(".char-card-head b").forEach(name => {
    name.addEventListener("click", () => {
      selectWorkspaceCharacter(name.closest(".char-card").dataset.character);
    });
  });
  host.querySelectorAll("[data-char-menu-trigger]").forEach(button => {
    button.addEventListener("click", event => {
      event.stopPropagation();
      const menu = button.closest(".char-card").querySelector(".char-menu");
      const opening = menu.hidden;
      host.querySelectorAll(".char-menu").forEach(other => { other.hidden = true; });
      host.querySelectorAll("[data-char-menu-trigger]").forEach(other => other.setAttribute("aria-expanded", "false"));
      menu.hidden = !opening;
      button.setAttribute("aria-expanded", String(opening));
      if (opening) menu.querySelector("[role=menuitem]")?.focus();
    });
    button.addEventListener("keydown", event => {
      if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
      event.preventDefault();
      if (button.getAttribute("aria-expanded") !== "true") button.click();
      const items = Array.from(button.closest(".char-card").querySelectorAll("[role=menuitem]"));
      (event.key === 'ArrowUp' ? items.at(-1) : items[0])?.focus();
    });
  });
  host.querySelectorAll(".char-menu").forEach(menu => {
    menu.addEventListener("keydown", event => {
      const items = Array.from(menu.querySelectorAll("[role=menuitem]"));
      const index = items.indexOf(document.activeElement);
      let nextIndex = null;
      if (event.key === "ArrowDown") nextIndex = (index + 1) % items.length;
      if (event.key === "ArrowUp") nextIndex = (index - 1 + items.length) % items.length;
      if (event.key === "Home") nextIndex = 0;
      if (event.key === "End") nextIndex = items.length - 1;
      if (nextIndex !== null) {
        event.preventDefault();
        items[nextIndex]?.focus();
      } else if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        menu.hidden = true;
        const trigger = menu.closest(".char-card").querySelector("[data-char-menu-trigger]");
        trigger.setAttribute("aria-expanded", "false");
        trigger.focus();
      }
    });
  });
  host.querySelectorAll("[data-char-play-ref]").forEach(button => {
    button.addEventListener("click", () => playSharedPath(button.dataset.charPlayRef));
  });
  host.querySelectorAll("[data-char-open-folder]").forEach(button => {
    button.addEventListener("click", () => openLocalFolder(button.dataset.charOpenFolder));
  });
  host.querySelectorAll("[data-char-delete]").forEach(button => {
    button.addEventListener("click", () => openCharacterDelete(button.dataset.charDelete));
  });
  host.querySelectorAll("[data-char-move]").forEach(button => {
    button.addEventListener("click", () => openCharacterMoveDialog(button.dataset.charMove));
  });
  host.querySelectorAll("[data-char-edit-name]").forEach(button => {
    button.addEventListener("click", () => beginCharacterNameEdit(button.closest(".char-card")));
  });
  host.querySelectorAll("[data-char-replace-ref], [data-char-clone-preview]").forEach(button => {
    button.addEventListener("click", () => {
      const character = button.dataset.charReplaceRef || button.dataset.charClonePreview;
      openCloneWorkspaceForCharacter(character);
    });
  });
  updateCharacterWallProgress();
}

function renderCharacterList(flow) {
  const host = $("#character-wall");
  $("#btn-add-character").hidden = false;
  if (!flow.length) {
    host.innerHTML = `<div class="char-wall-empty">
      <b>目前範圍還沒有角色</b><br>可直接在這個專案建立第一個角色。
      <div><button type="button" class="primary" data-wall-add>新增角色</button></div>
    </div>`;
    host.querySelector("[data-wall-add]")?.addEventListener("click", () => $("#btn-add-character").click());
    return;
  }
  const rows = flow
    .map(item => ({item, model: characterCardModel(item)}))
    .sort((a, b) => a.model.weight - b.model.weight);
  host.innerHTML = `<div class="panel overview-list-wrap">
    <table class="overview-list">
      <thead><tr>
        <th>角色</th><th>階段</th><th>候選</th><th>台詞</th><th>完成</th><th>下一步</th><th>動作</th>
      </tr></thead>
      <tbody>${rows.map(({item, model}) => {
        const completed = Math.max(0, Number(item.production_completed || 0));
        const target = Math.max(0, Number(item.script_take_total || 0));
        const refPath = item.profile_ref_exists ? (profileRefPaths.get(item.character_id) || "") : "";
        const folderPath = item.production_takes > 0
          ? `out/production/${item.character_id}`
          : (item.candidates > 0
            ? `out/voice_design_candidates/${item.character_id}`
            : (item.ref_source === "upload" ? "data/ref_audio" : "out"));
        return `<tr class="${item.character_id === workspaceContext.selectedCharacterId ? "selected" : ""}" data-list-character="${escapeAttr(item.character_id)}">
          <td><button type="button" class="role-button" data-list-select="${escapeAttr(item.character_id)}" title="${escapeAttr(characterNameTitle(item.character_id))}">${escapeHtml(characterDisplayName(item.character_id))}</button></td>
          <td><span class="char-badge ${model.badgeClass}">${escapeHtml(model.badge)}</span></td>
          <td class="mono">${Number(item.candidates || 0)}</td>
          <td class="mono">${Number(item.script_line_count || 0)}</td>
          <td class="mono">${target ? `${completed} / ${target} take` : "—"}</td>
          <td><button type="button" data-list-next="${escapeAttr(model.next.target)}" data-character="${escapeAttr(item.character_id)}">${escapeHtml(model.next.label)}</button></td>
          <td><div class="list-actions">
            <button type="button" data-list-rename="${escapeAttr(item.character_id)}">重新命名</button>
            <button type="button" data-list-move="${escapeAttr(item.character_id)}">移動</button>
            ${refPath ? `<button type="button" data-list-play="${escapeAttr(refPath)}">播放</button>` : ""}
            ${item.profile ? `<button type="button" data-list-ref="${escapeAttr(item.character_id)}">參考音色</button>` : ""}
            <button type="button" data-list-folder="${escapeAttr(folderPath)}">資料夾</button>
            <button type="button" class="danger" data-list-delete="${escapeAttr(item.character_id)}">刪除</button>
          </div></td>
        </tr>`;
      }).join("")}</tbody>
    </table>
  </div>`;
  host.querySelectorAll("[data-list-select]").forEach(button => {
    button.addEventListener("click", () => selectWorkspaceCharacter(button.dataset.listSelect));
  });
  host.querySelectorAll("[data-list-next]").forEach(button => {
    button.addEventListener("click", () => gotoFlowTarget(button.dataset.listNext, button.dataset.character));
  });
  host.querySelectorAll("[data-list-move]").forEach(button => {
    button.addEventListener("click", () => openCharacterMoveDialog(button.dataset.listMove));
  });
  host.querySelectorAll("[data-list-delete]").forEach(button => {
    button.addEventListener("click", () => openCharacterDelete(button.dataset.listDelete));
  });
  host.querySelectorAll("[data-list-play]").forEach(button => {
    button.addEventListener("click", () => playSharedPath(button.dataset.listPlay));
  });
  host.querySelectorAll("[data-list-ref]").forEach(button => {
    button.addEventListener("click", () => openCloneWorkspaceForCharacter(button.dataset.listRef));
  });
  host.querySelectorAll("[data-list-folder]").forEach(button => {
    button.addEventListener("click", () => openLocalFolder(button.dataset.listFolder));
  });
  host.querySelectorAll("[data-list-rename]").forEach(button => {
    button.addEventListener("click", () => beginOverviewListNameEdit(button));
  });
  updateCharacterWallProgress();
}

function beginOverviewListNameEdit(button) {
  const characterId = button.dataset.listRename;
  const row = button.closest("[data-list-character]");
  const nameButton = row?.querySelector("[data-list-select]");
  if (!nameButton || row.querySelector(".project-tree-name-input")) return;
  const input = document.createElement("input");
  input.className = "project-tree-name-input";
  input.value = characterDisplayName(characterId);
  input.maxLength = 80;
  input.setAttribute("aria-label", `重新命名${characterDisplayName(characterId)}`);
  nameButton.hidden = true;
  nameButton.after(input);
  let finished = false;
  const cancel = () => {
    if (finished) return;
    finished = true;
    input.remove();
    nameButton.hidden = false;
    nameButton.focus();
  };
  const save = async () => {
    if (finished) return;
    const nextName = input.value.trim();
    if (!nextName || nextName === characterDisplayName(characterId)) {
      cancel();
      return;
    }
    input.disabled = true;
    try {
      finished = true;
      await saveCharacterDisplayName(characterId, nextName);
      toast(`角色已重新命名為「${nextName}」。`, "ok");
    } catch (error) {
      finished = false;
      input.disabled = false;
      input.setCustomValidity(error.message);
      input.reportValidity();
      input.focus();
    }
  };
  input.addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      save();
    } else if (event.key === "Escape") {
      event.preventDefault();
      cancel();
    }
  });
  input.addEventListener("blur", () => {
    if (!finished) save();
  });
  input.focus();
  input.select();
}

function renderProjectFlow(flow) {
  const host = $("#flow-rows");
  const count = flow.length;
  if (!count) {
    host.innerHTML = '<div class="dim">目前專案尚無角色；新增角色後會在這裡顯示專案流程。</div>';
    return;
  }
  const totals = flow.reduce((result, item) => {
    const uploadRoute = item.ref_source === "upload" && item.profile;
    const candidateTarget = Math.max(0, Number(item.candidate_target || 0));
    result.designTotal += uploadRoute ? 1 : Math.max(1, candidateTarget);
    result.designDone += uploadRoute
      ? 1
      : (candidateTarget
        ? Math.min(candidateTarget, Number(item.candidate_completed || 0))
        : Number(item.candidates || 0) > 0 ? 1 : 0);
    result.selectionDone += uploadRoute || item.selected_ref_exists
      || (item.profile_ref_exists && item.ref_source === "candidate") ? 1 : 0;
    result.profileDone += item.profile && item.profile_ref_exists ? 1 : 0;
    result.productionTotal += Math.max(0, Number(item.script_take_total || 0));
    result.productionDone += Math.max(0, Number(item.production_completed || 0));
    return result;
  }, {
    designDone: 0, designTotal: 0, selectionDone: 0, profileDone: 0,
    productionDone: 0, productionTotal: 0,
  });
  const productionStage = totals.productionTotal
    ? stageCell(
      totals.productionDone,
      totals.productionTotal,
      `${totals.productionDone} / ${totals.productionTotal} take`,
      "lines",
      false,
      "",
      `${workspaceScopeLabel()}的正式生成完成度`,
    )
    : stageCell(0, 1, "尚無台詞", "lines", false, "", `${workspaceScopeLabel()}目前沒有台詞`);
  host.innerHTML = `<div class="flow-row">
    <span class="name" title="${escapeAttr(workspaceScopeLabel())}">${escapeHtml(workspaceScopeLabel())}</span>
    ${stageCell(totals.designDone, totals.designTotal, `${totals.designDone} / ${totals.designTotal}`, "design", false, "", "專案音色設計完成度")}
    ${stageCell(totals.selectionDone, count, `${totals.selectionDone} / ${count}`, "audition", false, "", "專案選音完成度")}
    ${stageCell(totals.profileDone, count, `${totals.profileDone} / ${count}`, "audition", totals.profileDone < count, "", "專案定音完成度")}
    ${productionStage}
  </div>`;
  host.querySelectorAll("[data-goto]").forEach(button => {
    button.addEventListener("click", () => gotoFlowTarget(button.dataset.goto));
  });
}

function renderOverviewWorkspace() {
  renderWorkspaceScopeBars();
  const flow = workspaceScopedFlow();
  if (workspaceContext.selectedProjectId === WORKSPACE_ALL_PROJECT) renderFlow(flow);
  else renderProjectFlow(flow);
  const listMode = workspaceContext.overviewViewMode === "list";
  $("#btn-overview-card")?.classList.toggle("active", !listMode);
  $("#btn-overview-list")?.classList.toggle("active", listMode);
  $("#btn-overview-card")?.setAttribute("aria-pressed", String(!listMode));
  $("#btn-overview-list")?.setAttribute("aria-pressed", String(listMode));
  if (listMode) renderCharacterList(flow);
  else renderCharacterWall(flow);
}

$("#btn-overview-card").addEventListener("click", () => {
  workspaceContext.overviewViewMode = "card";
  renderOverviewWorkspace();
  scheduleWorkspaceContextSave();
});

$("#btn-overview-list").addEventListener("click", () => {
  workspaceContext.overviewViewMode = "list";
  renderOverviewWorkspace();
  scheduleWorkspaceContextSave();
});

$("#btn-lines-project-all").addEventListener("click", () => {
  selectWorkspaceProject(workspaceContext.selectedProjectId);
});

document.addEventListener("click", event => {
  if (event.target.closest(".char-menu") || event.target.closest("[data-char-menu-trigger]")) return;
  document.querySelectorAll(".char-menu").forEach(menu => { menu.hidden = true; });
  document.querySelectorAll("[data-char-menu-trigger]").forEach(button => button.setAttribute("aria-expanded", "false"));
});

const characterDeleteState = {character: "", impact: null};

function renderCharacterDeleteImpact() {
  const impact = characterDeleteState.impact;
  if (!impact) return;
  const batchImpact = impact.production_batches || {};
  const batchTotalCount = Number(batchImpact.total_count || 0);
  const openBatchCount = Number(batchImpact.open_count || 0);
  const batchBlocking = Boolean(batchImpact.blocking || openBatchCount > 0);
  $("#character-delete-summary").textContent = batchBlocking
    ? `「${characterDisplayName(characterDeleteState.character)}」尚有未關閉的台詞生成批次，現在不能刪除。`
    : `「${characterDisplayName(characterDeleteState.character)}」的下列內容將依勾選範圍移至回收站。`;
  const protectedCount = Number(impact.production?.protected_count || 0);
  $("#character-delete-production-label").classList.toggle("impact-protected", protectedCount > 0);
  $("#character-delete-dialog").querySelector(".impact-scopes").disabled = batchBlocking;
  $("#btn-character-delete-confirm").disabled = batchBlocking;
  $("#character-delete-impact").innerHTML = `
    <div class="impact-grid">
      ${batchBlocking ? `<div class="impact-item impact-protected"><b>未關閉生成批次</b><span class="mono">${openBatchCount} 個</span><div>請先到台詞工作區完成或取消這些批次，避免留下指向已刪除角色的取代交易。</div></div>` : ""}
      ${batchTotalCount ? `<div class="impact-item"><b>台詞生成批次</b><span class="mono">共 ${batchTotalCount} 個・舊 snapshot ${Number(batchImpact.old_snapshot_count || 0)} 個・新 take ${Number(batchImpact.successful_new_count || 0)} 個</span><div class="dim">完整刪除時，已關閉紀錄會隨同一回收站 batch 保存，復原角色時接回。</div></div>` : ""}
      <div class="impact-item"><b>候選音檔</b><span class="mono">${Number(impact.candidates?.count || 0)} 個</span></div>
      <div class="impact-item"><b>成品 take</b><span class="mono">${Number(impact.production?.count || 0)} 個</span>${protectedCount ? `<div class="impact-protected">其中 ${protectedCount} 個已定案或匯出</div>` : ""}</div>
      <div class="impact-item"><b>參考音檔</b><span class="mono">${escapeHtml(impact.ref_audio?.path || "無")}</span><div class="dim">來源：${impact.ref_audio?.source === "upload" ? "上傳克隆" : "候選設計"}</div></div>
      <div class="impact-item"><b>核心 CSV 列</b><span class="mono">設計 ${impact.csv_rows?.voice_design || 0}・選音 ${impact.csv_rows?.voice_selection || 0}・音色 ${impact.csv_rows?.voice_profiles || 0}・台詞 ${impact.csv_rows?.script || 0}</span></div>
      <div class="impact-item"><b>歷史紀錄（不會刪除）</b><span class="mono">manifest ${impact.history?.manifest_total || 0}・errors ${impact.history?.errors || 0}</span></div>
      <div class="impact-item"><b>ComfyUI input（僅列出，不動作）</b>${impact.comfy_input_copies?.length ? `<div class="impact-comfy-list">${impact.comfy_input_copies.map(path => `<div>${escapeHtml(path)}</div>`).join("")}</div>` : `<span class="dim">未發現疑似副本</span>`}</div>
      ${Array.from(CSV_EDITORS.values()).some(editor => editor.dirty) ? `<div class="impact-item impact-protected"><b>未儲存草稿</b><span>刪除成功只會捨棄「${escapeHtml(characterDisplayName(characterDeleteState.character))}」的草稿；其他角色草稿與 dirty 狀態會保留。</span></div>` : ""}
    </div>`;
}

async function openCharacterDelete(character) {
  const dialog = $("#character-delete-dialog");
  characterDeleteState.character = character;
  characterDeleteState.impact = null;
  $("#character-delete-summary").textContent = `正在計算「${characterDisplayName(character)}」的影響範圍…`;
  $("#character-delete-impact").innerHTML = `<p class="dim">載入中…</p>`;
  dialog.querySelectorAll("[data-delete-scope]").forEach(input => { input.checked = true; });
  dialog.querySelector(".impact-scopes").disabled = true;
  $("#btn-character-delete-confirm").disabled = true;
  if (!dialog.open) dialog.showModal();
  try {
    const response = await fetch(`/api/character/${encodeURIComponent(character)}/impact`);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    characterDeleteState.impact = payload;
    renderCharacterDeleteImpact();
    const confirmButton = $("#btn-character-delete-confirm");
    (confirmButton.disabled ? $("#btn-character-delete-cancel") : confirmButton).focus();
  } catch (error) {
    dialog.close();
    toast(`無法預覽刪除影響：${error.message}`, "err", 6500);
  }
}

function captureDirtyEditorDrafts() {
  return new Map(
    Array.from(CSV_EDITORS.values())
      .filter(editor => editor.dirty)
      .map(editor => [editor.name, editor.rows.map(row => ({...row}))])
  );
}

function renamedCharacterProfileId(value, oldName, newName) {
  const raw = String(value || "");
  const prefix = `${oldName}_PROFILE_`;
  const suffix = raw.startsWith(prefix) ? raw.slice(prefix.length) : "";
  return /^\d+$/.test(suffix) ? `${newName}_PROFILE_${suffix}` : raw;
}

function renamedCharacterPath(value, pathMap) {
  const raw = String(value || "");
  return pathMap[raw.replaceAll("\\", "/")] || raw;
}

function renameCharacterDraftRows(name, rows, oldName, newName, pathMap = {}) {
  const materialized = name === "voice_design"
    ? materializeVoiceDesignRows(rows)
    : rows.map(row => ({...row}));
  const renamed = materialized.map(sourceRow => {
    const row = {...sourceRow};
    if (String(row.character_id || "").trim() === oldName) row.character_id = newName;
    if ("profile_id" in row) {
      row.profile_id = renamedCharacterProfileId(row.profile_id, oldName, newName);
    }
    for (const column of ["selected_candidate_path", "ref_audio_path"]) {
      if (column in row) row[column] = renamedCharacterPath(row[column], pathMap);
    }
    return row;
  });
  return name === "voice_design" ? compactVoiceDesignRows(renamed) : renamed;
}

function remapCharacterPathState(pathMap = {}) {
  let favouritesChanged = false;
  for (const [oldPath, newPath] of Object.entries(pathMap)) {
    if (auditionFavourites.delete(oldPath)) {
      auditionFavourites.add(newPath);
      favouritesChanged = true;
    }
    if (auditionHeard.delete(oldPath)) auditionHeard.add(newPath);
    for (const slots of [auditionState.pins, galleryState.pins]) {
      for (const slot of ["A", "B"]) {
        if (slots[slot] === oldPath) slots[slot] = newPath;
      }
    }
  }
  if (favouritesChanged) persistFavourites();
}

function removeCharacterFromDraftRows(name, rows, character, scopes = {}) {
  const scopeByEditor = {
    voice_design: "design_rows",
    voice_selection: "design_rows",
    voice_profiles: "ref_and_profile",
    script: "script_rows",
  };
  if (!scopes[scopeByEditor[name]]) return rows.map(row => ({...row}));
  if (name === "voice_design") {
    return compactVoiceDesignRows(
      materializeVoiceDesignRows(rows).filter(row => row.character_id !== character)
    );
  }
  return rows.filter(row => String(row.character_id || "").trim() !== character).map(row => ({...row}));
}

function mergeRestoredCharacterDraftRows(name, draftRows, diskRows, character) {
  if (!character) return draftRows.map(row => ({...row}));
  if (name === "voice_design") {
    const disk = materializeVoiceDesignRows(diskRows);
    const draft = materializeVoiceDesignRows(draftRows).filter(row => row.character_id !== character);
    const restored = disk.filter(row => row.character_id === character);
    if (!restored.length) return compactVoiceDesignRows(draft);
    const first = disk.findIndex(row => row.character_id === character);
    const last = disk.findLastIndex(row => row.character_id === character);
    const nextCharacter = disk.slice(last + 1).find(row => row.character_id !== character)?.character_id || "";
    const previousCharacter = disk.slice(0, first).reverse().find(row => row.character_id !== character)?.character_id || "";
    let insertAt = nextCharacter ? draft.findIndex(row => row.character_id === nextCharacter) : -1;
    if (insertAt < 0 && previousCharacter) {
      insertAt = draft.findLastIndex(row => row.character_id === previousCharacter) + 1;
    }
    if (insertAt < 0) insertAt = Math.min(first, draft.length);
    draft.splice(insertAt, 0, ...restored.map(row => ({...row})));
    return compactVoiceDesignRows(draft);
  }

  const draft = draftRows.filter(row => String(row.character_id || "").trim() !== character)
    .map(row => ({...row}));
  const restored = diskRows.filter(row => String(row.character_id || "").trim() === character)
    .map(row => ({...row}));
  if (!restored.length) return draft;
  const first = diskRows.findIndex(row => String(row.character_id || "").trim() === character);
  const last = diskRows.findLastIndex(row => String(row.character_id || "").trim() === character);
  const nextCharacter = diskRows.slice(last + 1)
    .map(row => String(row.character_id || "").trim()).find(value => value && value !== character) || "";
  const previousCharacter = diskRows.slice(0, first).reverse()
    .map(row => String(row.character_id || "").trim()).find(value => value && value !== character) || "";
  let insertAt = nextCharacter
    ? draft.findIndex(row => String(row.character_id || "").trim() === nextCharacter)
    : -1;
  if (insertAt < 0 && previousCharacter) {
    insertAt = draft.findLastIndex(row => String(row.character_id || "").trim() === previousCharacter) + 1;
  }
  if (insertAt < 0) insertAt = Math.min(first, draft.length);
  draft.splice(insertAt, 0, ...restored);
  return draft;
}

function characterAudioPaths(character, impact = null, scopes = {}) {
  const paths = new Set();
  if (scopes.candidates) {
    (impact?.candidates?.paths || []).filter(Boolean).forEach(path => paths.add(path));
    for (const group of auditionState.groups || []) {
      if (group.character_id !== character) continue;
      for (const sample of auditionSamples(group)) {
        sample.candidates.forEach(candidate => paths.add(candidate.path));
      }
    }
  }
  if (scopes.production) {
    (impact?.production?.items || []).map(item => item.path).filter(Boolean)
      .forEach(path => paths.add(path));
    for (const group of productionAuditionState.payload.groups || []) {
      if (group.character_id !== character) continue;
      group.lines.forEach(line => line.takes.forEach(take => paths.add(take.path)));
    }
  }
  for (const [path, item] of audioCatalog) {
    if (String(item?.character_id || "").trim() !== character) continue;
    const normalizedPath = String(path || "").replaceAll("\\", "/");
    if (
      (scopes.candidates && normalizedPath.startsWith("out/voice_design_candidates/"))
      || (scopes.production && normalizedPath.startsWith("out/production/"))
    ) paths.add(path);
  }
  return paths;
}

function clearCharacterAudioState(character, impact = null, scopes = {}) {
  const paths = characterAudioPaths(character, impact, scopes);
  if (paths.has(auditionState.audioPath) || paths.has(auditionState.playingPath)) {
    auditionPlayer.pause();
    auditionPlayer.removeAttribute("src");
    auditionPlayer.load();
    if (sharedAudioObjectUrl) URL.revokeObjectURL(sharedAudioObjectUrl);
    sharedAudioObjectUrl = "";
    sharedAudioLoadedPath = "";
    auditionState.audioPath = "";
    auditionState.playingPath = "";
    auditionState.pendingSeek = null;
    heardAccumulator.path = "";
    heardAccumulator.seconds = 0;
  }
  for (const slot of ["A", "B"]) {
    if (paths.has(auditionState.pins[slot])) auditionState.pins[slot] = null;
    if (paths.has(galleryState.pins[slot])) galleryState.pins[slot] = null;
  }
  paths.forEach(path => {
    auditionHeard.delete(path);
    audioCatalog.delete(path);
  });
  if (scopes.candidates) {
    auditionState.groups = auditionState.groups.filter(group => group.character_id !== character);
    if (auditionState.pendingCharacter === character) auditionState.pendingCharacter = "";
  }
  if (scopes.design_rows) {
    auditionState.selectionRows = auditionState.selectionRows.filter(
      row => String(row.character_id || "").trim() !== character
    );
  }
  if (scopes.production) {
    productionAuditionState.payload.groups = (productionAuditionState.payload.groups || [])
      .filter(group => group.character_id !== character);
  }
  const remainingTakes = productionAuditionState.payload.groups.flatMap(group =>
    group.lines.flatMap(line => line.takes)
  );
  productionAuditionState.payload.count = remainingTakes.filter(take => !take.removed_state).length;
  productionAuditionState.payload.removed_count = remainingTakes.filter(take => take.removed_state).length;
  productionAuditionState.payload.duplicates = remainingTakes.filter(take => take.duplicate).length;
  galleryState.rows = galleryState.rows.filter(row => !paths.has(row.path));
  galleryState.order = galleryState.order.filter(path => !paths.has(path));
  if (paths.has(galleryState.focusPath)) galleryState.focusPath = "";
  galleryState.windowStart = 0;
  continuousState.preloader = null;
  if (scopes.production && $("#production-character-filter").value === character) {
    $("#production-character-filter").value = "";
  }
  if (scopes.production) {
    document.querySelectorAll(".inline-takes-row").forEach(row => row.remove());
  }
  updateAuditionPlaybackClasses();
}

async function refreshAfterCharacterMutation(options = {}) {
  const drafts = options.drafts || new Map();
  const removedCharacter = options.removedCharacter || "";
  const removedScopes = options.removedScopes || {};
  const restoredCharacter = options.restoredCharacter || "";
  const renamedFrom = options.renamedFrom || "";
  const renamedTo = options.renamedTo || "";
  const renamedPaths = options.renamedPaths || {};
  auditionState.loaded = false;
  productionAuditionState.loaded = false;
  logState.loaded = false;
  await Promise.all(Array.from(CSV_EDITORS.values()).map(editor => editor.load()));
  for (const [name, draftRows] of drafts) {
    const editor = CSV_EDITORS.get(name);
    if (!editor) continue;
    const diskRows = editor.rows.map(row => ({...row}));
    const nextRows = renamedFrom
      ? renameCharacterDraftRows(name, draftRows, renamedFrom, renamedTo, renamedPaths)
      : (
        removedCharacter
          ? removeCharacterFromDraftRows(name, draftRows, removedCharacter, removedScopes)
          : mergeRestoredCharacterDraftRows(name, draftRows, diskRows, restoredCharacter)
      );
    editor.rows = nextRows;
    editor.render();
    editor.setDirty(JSON.stringify(nextRows) !== JSON.stringify(diskRows));
  }
  await loadCharacterLabels().catch(error => {
    toast(`重新載入角色顯示名稱失敗：${error.message}`, "err", 6000);
  });
  if (renamedFrom && voicesState.selected === renamedFrom) voicesState.selected = renamedTo;
  if (profilesEditor.dirty) setProfileCharacters(profilesEditor.rows);
  await Promise.all([
    loadAudition(true),
    loadProductionAudition(true),
    loadProductionPlan(),
    refreshCheck(false, true),
  ]);
  await loadProjects(true);
  scheduleWorkspaceContextSave();
  if (profilesEditor.dirty) setProfileCharacters(profilesEditor.rows);
  renderVoicesWorkspace({ensureSelectedVisible: true});
  if (scriptEditor.dirty) scriptEditor.refreshDerived();
}

async function restoreCharacterBatch(batchId) {
  const drafts = captureDirtyEditorDrafts();
  try {
    const response = await fetch(`/api/trash/${encodeURIComponent(batchId)}/restore`, {method: "POST"});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    await refreshAfterCharacterMutation({drafts, restoredCharacter: payload.character_id || ""});
    const batchStateIssues = (payload.production_batches?.conflicts?.length || 0) + (payload.production_batches?.error ? 1 : 0);
    const conflicts = (payload.file_conflicts?.length || 0) + (payload.csv_skipped?.length || 0) + (payload.missing_files?.length || 0) + batchStateIssues;
    toast(conflicts ? `已還原可復原項目；${conflicts} 項因原位衝突仍留在回收站。` : "已從回收站完整還原。", conflicts ? "warn" : "ok", 6500);
  } catch (error) {
    toast(`還原失敗：${error.message}`, "err", 6500);
  }
}

async function confirmCharacterDelete() {
  if (!characterDeleteState.impact) return;
  if (characterDeleteState.impact.production_batches?.blocking) {
    toast("請先完成或取消這個角色的未關閉生成批次。", "warn", 6500);
    return;
  }
  const button = $("#btn-character-delete-confirm");
  const scopes = Object.fromEntries(
    Array.from($("#character-delete-dialog").querySelectorAll("[data-delete-scope]"))
      .map(input => [input.dataset.deleteScope, input.checked])
  );
  if (!Object.values(scopes).some(Boolean)) {
    toast("至少勾選一個刪除範圍。", "warn");
    return;
  }
  button.disabled = true;
  try {
    const character = characterDeleteState.character;
    const displayName = characterDisplayName(character);
    const list = voicesCharacterList();
    const removedIndex = list.findIndex(item => item.name === character);
    const preferredCharacter = list[removedIndex + 1]?.name || list[removedIndex - 1]?.name || "";
    const treeItem = workspaceCharacterItem(character);
    const originalContextProject = treeItem?.project_id || WORKSPACE_UNASSIGNED_PROJECT;
    const projectPeers = (projectTreeState.payload.characters || []).filter(item =>
      (item.project_id || WORKSPACE_UNASSIGNED_PROJECT) === originalContextProject
    );
    const projectPeerIndex = projectPeers.findIndex(item => item.character_id === character);
    const preferredContextCharacter = (
      projectPeers[projectPeerIndex + 1]?.character_id
      || projectPeers[projectPeerIndex - 1]?.character_id
      || ""
    );
    const drafts = captureDirtyEditorDrafts();
    if (auditionState.saveTimer !== null) {
      clearTimeout(auditionState.saveTimer);
      auditionState.saveTimer = null;
      await queueSelectionSave(false, true);
    }
    await auditionState.saveQueue;
    const response = await fetch(`/api/character/${encodeURIComponent(character)}/delete`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(scopes),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    $("#character-delete-dialog").close();
    const rowCounts = characterDeleteState.impact?.csv_rows || {};
    const characterWillBeRemoved = (
      (!Number(rowCounts.voice_design || 0) && !Number(rowCounts.voice_selection || 0))
        || scopes.design_rows
    ) && (!Number(rowCounts.voice_profiles || 0) || scopes.ref_and_profile)
      && (!Number(rowCounts.script || 0) || scopes.script_rows);
    const stateScopes = characterWillBeRemoved
      ? {...scopes, candidates: true, production: true, design_rows: true}
      : scopes;
    clearCharacterAudioState(character, characterDeleteState.impact, stateScopes);
    if (characterWillBeRemoved && voicesState.selected === character) {
      voicesState.selected = preferredCharacter;
    }
    if (characterWillBeRemoved && workspaceContext.selectedCharacterId === character) {
      workspaceContext.selectedProjectId = originalContextProject;
      workspaceContext.selectedCharacterId = preferredContextCharacter;
      if (preferredContextCharacter) {
        workspaceContext.lastCharacterByProject[originalContextProject] = preferredContextCharacter;
      } else {
        delete workspaceContext.lastCharacterByProject[originalContextProject];
      }
    }
    renderVoicesWorkspace({ensureSelectedVisible: true});
    renderProductionAudition();
    await refreshAfterCharacterMutation({
      drafts,
      removedCharacter: character,
      removedScopes: scopes,
    });
    toast(`已將「${displayName}」移入回收站。`, "warn", 10000, {
      label: "復原",
      run: () => restoreCharacterBatch(payload.batch_id),
    });
  } catch (error) {
    toast(`刪除角色失敗：${error.message}`, "err", 6500);
  } finally {
    button.disabled = false;
  }
}

$("#btn-character-delete-confirm").addEventListener("click", confirmCharacterDelete);
$("#btn-character-delete-cancel").addEventListener("click", () => $("#character-delete-dialog").close());

// 任務進行中，把進度環就地畫在該角色的卡片上。
function updateCharacterWallProgress() {
  const progress = jobSnapshot.progress || {};
  const active = ACTIVE_JOB_STATES.has(jobSnapshot.state);
  const busyCharacter = active ? String(progress.character_id || "") : "";
  const total = Number(progress.total || 0);
  const percent = total > 0 ? Math.min(100, Math.round(Number(progress.index || 0) * 100 / total)) : 0;
  document.querySelectorAll(".char-card").forEach(card => {
    const busy = !!busyCharacter && card.dataset.character === busyCharacter;
    card.classList.toggle("busy", busy);
    if (busy) {
      card.querySelector(".ring")?.style.setProperty("--pct", String(percent));
      const label = card.querySelector(".ring-label");
      if (label) label.textContent = total ? `生成中 ${percent}%` : "生成中…";
    }
  });
  document.querySelectorAll("[data-list-character]").forEach(row => {
    const busy = !!busyCharacter && row.dataset.listCharacter === busyCharacter;
    row.classList.toggle("busy", busy);
    row.title = busy ? (total ? `生成中 ${percent}%` : "生成中…") : "";
  });
}

/* ===== 流程訊號條（LED 亮起段數＝實際完成度；每段可點直達該角色）===== */
const FLOW_METER_SEGMENTS = 6;

function flowLitSegments(completed, total) {
  const safeCompleted = Math.max(0, Number(completed || 0));
  const safeTotal = Math.max(0, Number(total || 0));
  if (!safeCompleted || !safeTotal) return 0;
  return Math.min(FLOW_METER_SEGMENTS, Math.ceil(safeCompleted * FLOW_METER_SEGMENTS / safeTotal));
}

function stageCell(completed, total, label, targetTab, warn = false, characterId = "", detail = "") {
  const safeCompleted = Math.max(0, Number(completed || 0));
  const safeTotal = Math.max(0, Number(total || 0));
  const lit = flowLitSegments(safeCompleted, safeTotal);
  const cls = `stage${lit ? " on" : ""}${warn ? " warn" : ""}`;
  const segs = Array.from({length: FLOW_METER_SEGMENTS}, (_, index) =>
    `<span class="seg${index < lit ? " lit" : ""}"></span>`
  ).join("");
  const title = detail || `${label}（${safeCompleted} / ${safeTotal}）`;
  return `<button type="button" class="${cls}" data-goto="${targetTab}" data-character="${escapeAttr(characterId)}" title="${escapeAttr(title)}" aria-label="${escapeAttr(`${characterId}：${label}`)}">
    <span class="meter" role="progressbar" aria-label="${escapeAttr(label)}" aria-valuemin="0" aria-valuemax="${safeTotal || 1}" aria-valuenow="${Math.min(safeCompleted, safeTotal || 1)}">${segs}</span>
    <span class="label">${escapeHtml(label)}</span>
  </button>`;
}

function renderFlow(flow) {
  const host = $("#flow-rows");
  if (!flow.length) {
    host.innerHTML = `<div class="dim">尚無角色資料——先到「音色設計」建立第一個角色。</div>`;
    return;
  }
  host.innerHTML = flow.map(c => {
    const uploadRoute = c.ref_source === "upload" && c.profile;
    const applyWarn = c.profile && !c.profile_ref_exists;
    const candidateTarget = Math.max(0, Number(c.candidate_target || 0));
    const candidateCompleted = Math.max(0, Number(c.candidate_completed ?? Math.min(Number(c.candidates || 0), candidateTarget)));
    const productionTarget = Math.max(0, Number(c.script_take_total || 0));
    const productionCompleted = Math.max(0, Number(c.production_completed ?? Math.min(Number(c.production_takes || 0), productionTarget)));

    let designStage;
    if (uploadRoute) {
      designStage = stageCell(1, 1, "參考音檔建立", "clone", false, c.character_id, "此角色走參考音檔克隆路徑，不需生成設計候選");
    } else if (candidateTarget > 0) {
      const extra = Math.max(0, Number(c.candidates || 0) - candidateCompleted);
      designStage = stageCell(
        candidateCompleted, candidateTarget, `${candidateCompleted} / ${candidateTarget} 候選`, "design", false, c.character_id,
        extra ? `目前設計完成 ${candidateCompleted} / ${candidateTarget}；另有 ${extra} 個非本次設計表要求的既有候選` : `目前設計完成 ${candidateCompleted} / ${candidateTarget}`,
      );
    } else if (Number(c.candidates || 0) > 0) {
      designStage = stageCell(1, 1, `${c.candidates} 舊候選`, "audition", false, c.character_id, "目前設計表沒有要求候選，但目錄仍有既有候選可試聽");
    } else {
      designStage = stageCell(0, 1, "未設定", "design", false, c.character_id);
    }

    let selectionStage;
    if (uploadRoute) {
      selectionStage = stageCell(1, 1, "克隆免選音", "clone", false, c.character_id, "參考音檔克隆路徑不經候選選音");
    } else if (c.selected && !c.selected_ref_exists) {
      selectionStage = stageCell(0, 1, "選音檔缺檔", "audition", true, c.character_id, "選音表已有路徑，但實際候選音檔不存在");
    } else if (c.selected_ref_exists || (c.profile && c.profile_ref_exists && c.ref_source === "candidate")) {
      selectionStage = stageCell(1, 1, "已選音", "audition", false, c.character_id);
    } else {
      selectionStage = stageCell(0, 1, "待選音", "audition", false, c.character_id);
    }

    const profileTarget = uploadRoute ? "clone" : "audition";
    const profileStage = stageCell(
      c.profile && c.profile_ref_exists ? 1 : 0,
      1,
      c.profile ? (applyWarn ? "音檔缺檔" : "已定音") : "未定音",
      profileTarget,
      applyWarn,
      c.character_id,
      applyWarn ? "角色檔案已建立，但 reference audio 實際不存在" : "",
    );

    let productionStage;
    if (productionTarget > 0) {
      const extra = Math.max(0, Number(c.production_takes || 0) - productionCompleted);
      productionStage = stageCell(
        productionCompleted, productionTarget, `${productionCompleted} / ${productionTarget} take`, "lines", false, c.character_id,
        extra ? `目前台詞完成 ${productionCompleted} / ${productionTarget}；另有 ${extra} 個非本次台詞表要求的既有 take` : `目前台詞完成 ${productionCompleted} / ${productionTarget}`,
      );
    } else if (Number(c.production_takes || 0) > 0) {
      productionStage = stageCell(1, 1, `${c.production_takes} 舊 take`, "lines", false, c.character_id, "目前台詞表沒有要求 take，但目錄仍有既有成品");
    } else {
      productionStage = stageCell(0, 1, "尚無台詞", "lines", false, c.character_id);
    }

    return `<div class="flow-row">
      <span class="name" title="${escapeAttr(characterNameTitle(c.character_id))}">${escapeHtml(characterDisplayName(c.character_id))}</span>
      ${designStage}
      ${selectionStage}
      ${profileStage}
      ${productionStage}
    </div>`;
  }).join("");
  host.querySelectorAll("[data-goto]").forEach(btn => {
    btn.addEventListener("click", () => gotoFlowTarget(btn.dataset.goto, btn.dataset.character || ""));
  });
}

// 訊號條與卡片牆共用的跳轉：克隆角色回到參考音檔面板，其餘直達實際工作區。
function gotoFlowTarget(target, characterId = "") {
  if (characterId) selectWorkspaceCharacter(characterId, {apply: false});
  if (target === "clone") {
    openCloneWorkspaceForCharacter(characterId);
    return;
  }
  if (target === "audition") {
    gotoAuditionCharacter(characterId);
    return;
  }
  const zones = {
    design: {tab: "voices", zone: "#voices-design-zone"},
    profiles: {tab: "voices", zone: "#voices-profiles-zone"},
    lines: {tab: "lines", zone: "#lines-table-zone"},
    gallery: {tab: "lines", zone: "#lines-gallery-zone"},
  };
  const goal = zones[target] || {tab: target, zone: ""};
  location.hash = goal.tab;
  if (goal.zone) setTimeout(() => document.querySelector(goal.zone)?.scrollIntoView({block: "start"}), 80);
}

/* ===== 最近錯誤 ===== */
function renderRecentErrors(errors) {
  const host = $("#recent-errors");
  if (!errors.length) {
    host.innerHTML = `<div class="dim">沒有錯誤紀錄。</div>`;
    return;
  }
  host.innerHTML = errors.map(e => `
    <div class="err-row">
      <span class="when">${escapeHtml(e.created_at)}</span>
      <span class="stage-tag">${escapeHtml(e.stage || "-")}</span>
      <span class="what mono" title="${escapeHtml(e.error)}">${escapeHtml((e.character_id ? characterDisplayName(e.character_id) + "：" : "") + e.error)}</span>
    </div>`).join("");
}

/* ===== 紀錄分頁 ===== */
const logState = {
  name: "voice_design_manifest", offset: 0, limit: 50, total: 0,
  sortBy: "", sortDir: "asc", rows: [], columns: [], loaded: false, loading: false,
};

function logQueryParameters() {
  const params = new URLSearchParams({
    offset: String(logState.offset),
    limit: String(logState.limit),
    character_id: $("#log-character-filter").value.trim(),
    status: $("#log-status-filter").value.trim(),
    q: $("#log-query-filter").value.trim(),
  });
  if (logState.sortBy) {
    params.set("sort_by", logState.sortBy);
    params.set("sort_dir", logState.sortDir);
  }
  return params;
}

function renderLogTable() {
  const host = $("#log-table-wrap");
  const columns = logState.columns.filter(column => column !== "traceback");
  if (!logState.columns.length) {
    host.innerHTML = '<div class="empty"><b>尚無這份紀錄</b>執行相關流程後會在此顯示。<br><button type="button" data-empty-log-refresh>重新整理紀錄</button></div>';
  } else if (!logState.rows.length) {
    host.innerHTML = '<div class="empty"><b>沒有符合條件的紀錄</b>請清除篩選或換一個關鍵字。<br><button type="button" data-empty-log-clear>清除紀錄篩選</button></div>';
  } else {
    const headers = columns.map(column => {
      const mark = logState.sortBy === column ? (logState.sortDir === "asc" ? " ▲" : " ▼") : "";
      return `<th><button type="button" data-log-sort="${escapeAttr(column)}">${escapeHtml(column)}${mark}</button></th>`;
    }).join("");
    const actionHeader = logState.name === "errors" ? "<th>traceback</th>" : "";
    const body = logState.rows.map((row, index) => {
      const cells = columns.map(column => {
        const value = String(row[column] || "");
        const errorClass = column === "error" ? " log-error" : "";
        if (["output_path", "output_wav", "wav_path"].includes(column) && row._file_state && row._file_state !== "available") {
          return `<td title="${escapeAttr(value)}"><span class="removed-audio-status">${escapeHtml(row._file_status)}</span></td>`;
        }
        if (column === "character_id" && value) {
          return `<td class="${errorClass}" title="${escapeAttr(characterNameTitle(value))}">${escapeHtml(characterDisplayName(value))}</td>`;
        }
        return `<td class="${errorClass}" title="${escapeAttr(value)}">${escapeHtml(value || "—")}</td>`;
      }).join("");
      const action = logState.name === "errors"
        ? `<td><button type="button" data-log-trace="${index}">${row.traceback ? "展開" : "無內容"}</button></td>`
        : "";
      const trace = logState.name === "errors" && row.traceback
        ? `<tr class="log-trace-row" data-log-trace-row="${index}" hidden><td class="log-traceback" colspan="${columns.length + 1}"><div class="log-traceback"><button type="button" data-copy-trace="${index}">複製 traceback</button><pre>${escapeHtml(row.traceback)}</pre></div></td></tr>`
        : "";
      return `<tr>${cells}${action}</tr>${trace}`;
    }).join("");
    host.innerHTML = `<table class="log-table"><thead><tr>${headers}${actionHeader}</tr></thead><tbody>${body}</tbody></table>`;
  }

  const first = logState.total ? logState.offset + 1 : 0;
  const last = Math.min(logState.total, logState.offset + logState.rows.length);
  $("#log-page-label").textContent = `${first}–${last} / ${logState.total} 筆`;
  $("#btn-log-prev").disabled = logState.offset <= 0 || logState.loading;
  $("#btn-log-next").disabled = logState.offset + logState.limit >= logState.total || logState.loading;
}

async function loadLogs(force = false) {
  if (logState.loading || (logState.loaded && !force)) return;
  logState.loading = true;
  $("#log-table-wrap").setAttribute("aria-busy", "true");
  try {
    const response = await fetch(`/api/logs/${encodeURIComponent(logState.name)}?${logQueryParameters()}`);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    logState.columns = payload.columns || [];
    logState.rows = payload.rows || [];
    logState.total = Number(payload.total || 0);
    logState.loaded = true;
    renderLogTable();
  } catch (error) {
    logState.loaded = false;
    $("#log-table-wrap").innerHTML = `<div class="empty"><b>載入紀錄失敗</b>${escapeHtml(error.message)}；請確認檔案可讀後重新整理。</div>`;
    toast(`載入紀錄失敗：${error.message}`, "err", 6000);
  } finally {
    logState.loading = false;
    $("#log-table-wrap").removeAttribute("aria-busy");
  }
}

function reloadLogsFromStart() {
  logState.offset = 0;
  logState.loaded = false;
  loadLogs(true);
}

$("#log-tabs").addEventListener("click", event => {
  const button = event.target.closest("[data-log-name]");
  if (!button || button.dataset.logName === logState.name) return;
  logState.name = button.dataset.logName;
  logState.sortBy = "";
  logState.sortDir = "asc";
  $("#log-tabs").querySelectorAll(".log-tab").forEach(tab => {
    const active = tab === button;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  reloadLogsFromStart();
});

$("#btn-log-filter").addEventListener("click", reloadLogsFromStart);
$("#btn-log-refresh").addEventListener("click", reloadLogsFromStart);
$("#btn-log-clear").addEventListener("click", () => {
  for (const selector of ["#log-character-filter", "#log-status-filter", "#log-query-filter"]) $(selector).value = "";
  reloadLogsFromStart();
});
$("#log-page-size").addEventListener("change", event => {
  logState.limit = Number(event.target.value);
  reloadLogsFromStart();
});
for (const selector of ["#log-character-filter", "#log-status-filter", "#log-query-filter"]) {
  $(selector).addEventListener("keydown", event => {
    if (event.key === "Enter") reloadLogsFromStart();
  });
}
$("#btn-log-prev").addEventListener("click", () => {
  logState.offset = Math.max(0, logState.offset - logState.limit);
  logState.loaded = false;
  loadLogs(true);
});
$("#btn-log-next").addEventListener("click", () => {
  logState.offset += logState.limit;
  logState.loaded = false;
  loadLogs(true);
});
$("#log-table-wrap").addEventListener("click", async event => {
  if (event.target.closest("[data-empty-log-refresh]")) {
    reloadLogsFromStart();
    return;
  }
  if (event.target.closest("[data-empty-log-clear]")) {
    $("#btn-log-clear").click();
    return;
  }
  const sortButton = event.target.closest("[data-log-sort]");
  if (sortButton) {
    const column = sortButton.dataset.logSort;
    logState.sortDir = logState.sortBy === column && logState.sortDir === "asc" ? "desc" : "asc";
    logState.sortBy = column;
    reloadLogsFromStart();
    return;
  }
  const traceButton = event.target.closest("[data-log-trace]");
  if (traceButton) {
    const row = $("#log-table-wrap").querySelector(`[data-log-trace-row="${traceButton.dataset.logTrace}"]`);
    if (row) {
      row.hidden = !row.hidden;
      traceButton.textContent = row.hidden ? "展開" : "收合";
    }
    return;
  }
  const copyButton = event.target.closest("[data-copy-trace]");
  if (copyButton) {
    try {
      await navigator.clipboard.writeText(logState.rows[Number(copyButton.dataset.copyTrace)].traceback || "");
      toast("已複製 traceback。", "ok");
    } catch (error) {
      toast(`複製 traceback 失敗：${error.message}`, "err");
    }
  }
});

/* ===== 載入 ===== */
let checking = false;
let checkRequestId = 0;
async function refreshCheck(showToast = false, force = false) {
  if (checking && !force) return;
  const requestId = ++checkRequestId;
  checking = true;
  $("#pill-comfy-text").textContent = "偵測中…";
  try {
    const checkUrl = configuredComfyServer
      ? `/api/check?server=${encodeURIComponent(configuredComfyServer)}`
      : "/api/check";
    // 同步更新 profile 快取，卡片牆的正式音色快速播放才有路徑可用。
    const [res] = await Promise.all([fetch(checkUrl), loadProfileCharacters().catch(() => {})]);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    if (requestId !== checkRequestId) return;
    renderCheck(payload);
    if (showToast) toast("已重新整理健康檢查", "ok");
  } catch (err) {
    if (requestId !== checkRequestId) return;
    $("#pill-comfy-text").textContent = "後端無回應";
    toast(`載入健康檢查失敗：${err.message}。請確認 run_webui.bat 仍在執行。`, "err", 6000);
  } finally {
    if (requestId === checkRequestId) checking = false;
  }
}
