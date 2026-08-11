
/* ===== 全域工作上下文：專案／角色選取跨總覽、音色與台詞共用 ===== */
const WORKSPACE_ALL_PROJECT = "__all__";
const WORKSPACE_UNASSIGNED_PROJECT = "__unassigned__";
const workspaceContext = {
  selectedProjectId: WORKSPACE_ALL_PROJECT,
  selectedCharacterId: "",
  expandedProjectIds: new Set(),
  sidebarCollapsed: false,
  sidebarWidth: 300,
  overviewViewMode: "card",
  lastCharacterByProject: {},
};
const projectTreeState = {
  loaded: false,
  loading: false,
  searchQuery: "",
  archivedExpanded: false,
  nameDialogMode: "create",
  nameDialogProjectId: "",
  deleteProjectId: "",
  moveCharacterId: "",
  dragCharacterId: "",
  movePendingCharacters: new Set(),
  suppressClickUntil: 0,
  payload: {projects: [], unassigned_character_ids: [], characters: [], issues: []},
};
let workspaceContextSaveTimer = 0;

function workspaceContextPayload() {
  return {
    selected_project_id: workspaceContext.selectedProjectId,
    selected_character_id: workspaceContext.selectedCharacterId,
    expanded_project_ids: Array.from(workspaceContext.expandedProjectIds),
    sidebar_collapsed: workspaceContext.sidebarCollapsed,
    sidebar_width: workspaceContext.sidebarWidth,
    overview_view_mode: workspaceContext.overviewViewMode,
    last_character_by_project: {...workspaceContext.lastCharacterByProject},
  };
}

function acceptWorkspaceContext(payload = {}) {
  workspaceContext.selectedProjectId = String(payload.selected_project_id || WORKSPACE_ALL_PROJECT);
  workspaceContext.selectedCharacterId = String(payload.selected_character_id || "");
  workspaceContext.expandedProjectIds = new Set(
    Array.isArray(payload.expanded_project_ids) ? payload.expanded_project_ids.map(String) : []
  );
  workspaceContext.sidebarCollapsed = !!payload.sidebar_collapsed;
  workspaceContext.sidebarWidth = Math.max(220, Math.min(480, Number(payload.sidebar_width) || 300));
  workspaceContext.overviewViewMode = payload.overview_view_mode === "list" ? "list" : "card";
  workspaceContext.lastCharacterByProject = (
    payload.last_character_by_project && typeof payload.last_character_by_project === "object"
      ? {...payload.last_character_by_project}
      : {}
  );
  applyWorkspaceLayout();
}

function workspaceCharacterItem(characterId) {
  return (projectTreeState.payload.characters || [])
    .find(item => item.character_id === characterId) || null;
}

function workspaceProjectForCharacter(characterId) {
  const item = workspaceCharacterItem(characterId);
  if (!item) return null;
  return item.project_id || WORKSPACE_UNASSIGNED_PROJECT;
}

function workspaceProjectCharacterIds(projectId = workspaceContext.selectedProjectId) {
  const characters = projectTreeState.payload.characters || [];
  if (projectId === WORKSPACE_ALL_PROJECT) {
    return characters.map(item => item.character_id);
  }
  if (projectId === WORKSPACE_UNASSIGNED_PROJECT) {
    return characters
      .filter(item => !item.project_id)
      .map(item => item.character_id);
  }
  return characters
    .filter(item => item.project_id === projectId)
    .map(item => item.character_id);
}

function workspaceActiveCharacterIds() {
  if (workspaceContext.selectedCharacterId) return [workspaceContext.selectedCharacterId];
  return workspaceProjectCharacterIds();
}

function workspaceScopedFlow({activeCharacter = false} = {}) {
  const ids = new Set(activeCharacter
    ? workspaceActiveCharacterIds()
    : workspaceProjectCharacterIds());
  return characterFlowSnapshot.filter(item => ids.has(item.character_id));
}

function workspaceScopeLabel({activeCharacter = false} = {}) {
  if (activeCharacter && workspaceContext.selectedCharacterId) {
    return `${workspaceProjectName(workspaceContext.selectedProjectId)} › ${characterDisplayName(workspaceContext.selectedCharacterId)}`;
  }
  return workspaceProjectName(workspaceContext.selectedProjectId);
}

function renderWorkspaceScopeBars() {
  const projectIds = workspaceProjectCharacterIds();
  const activeIds = workspaceActiveCharacterIds();
  const overviewTitle = $("#overview-scope-title");
  const overviewCount = $("#overview-scope-count");
  const voicesTitle = $("#voices-scope-title");
  const voicesCount = $("#voices-scope-count");
  const linesTitle = $("#lines-scope-title");
  const linesCount = $("#lines-scope-count");
  if (overviewTitle) overviewTitle.textContent = workspaceScopeLabel();
  if (overviewCount) overviewCount.textContent = `${projectIds.length} 個角色`;
  if (voicesTitle) voicesTitle.textContent = workspaceScopeLabel({activeCharacter: true});
  if (voicesCount) voicesCount.textContent = workspaceContext.selectedCharacterId
    ? "目前角色"
    : `${projectIds.length} 個角色`;
  if (linesTitle) linesTitle.textContent = workspaceScopeLabel({activeCharacter: true});
  if (linesCount) linesCount.textContent = workspaceContext.selectedCharacterId
    ? "只顯示此角色"
    : `${activeIds.length} 個角色`;
  const showProjectAll = $("#btn-lines-project-all");
  if (showProjectAll) {
    showProjectAll.hidden = !workspaceContext.selectedCharacterId
      || workspaceContext.selectedProjectId === WORKSPACE_ALL_PROJECT;
  }
}

function reconcileWorkspaceContext() {
  if (!projectTreeState.loaded) return false;
  const before = JSON.stringify(workspaceContextPayload());
  const projects = projectTreeState.payload.projects || [];
  const activeProjects = new Set(
    projects.filter(project => !project.archived).map(project => project.project_id)
  );
  const allProjects = new Set(projects.map(project => project.project_id));
  const validCharacters = new Set(
    (projectTreeState.payload.characters || []).map(item => item.character_id)
  );
  const validProjectSelection = (
    workspaceContext.selectedProjectId === WORKSPACE_ALL_PROJECT
    || workspaceContext.selectedProjectId === WORKSPACE_UNASSIGNED_PROJECT
    || activeProjects.has(workspaceContext.selectedProjectId)
  );
  if (!validProjectSelection) {
    workspaceContext.selectedProjectId = WORKSPACE_ALL_PROJECT;
    workspaceContext.selectedCharacterId = "";
  }
  if (workspaceContext.selectedCharacterId) {
    const character = workspaceContext.selectedCharacterId;
    const projectId = workspaceProjectForCharacter(character);
    const archived = projectId && projectId !== WORKSPACE_UNASSIGNED_PROJECT
      && !activeProjects.has(projectId);
    if (!validCharacters.has(character) || archived) {
      workspaceContext.selectedCharacterId = "";
      if (archived) workspaceContext.selectedProjectId = WORKSPACE_ALL_PROJECT;
    } else {
      workspaceContext.selectedProjectId = projectId || WORKSPACE_UNASSIGNED_PROJECT;
      workspaceContext.lastCharacterByProject[workspaceContext.selectedProjectId] = character;
    }
  }
  workspaceContext.expandedProjectIds = new Set(
    Array.from(workspaceContext.expandedProjectIds).filter(projectId =>
      allProjects.has(projectId) || projectId === WORKSPACE_UNASSIGNED_PROJECT
    )
  );
  for (const [projectId, characterId] of Object.entries(workspaceContext.lastCharacterByProject)) {
    const itemProject = workspaceProjectForCharacter(characterId);
    if (!validCharacters.has(characterId) || itemProject !== projectId) {
      delete workspaceContext.lastCharacterByProject[projectId];
    }
  }
  return JSON.stringify(workspaceContextPayload()) !== before;
}

function applyWorkspaceContextToSurfaces() {
  const characterId = workspaceContext.selectedCharacterId;
  if (characterId && typeof voicesState !== "undefined" && voicesState.selected !== characterId) {
    if (voicesCharacterList().some(item => item.name === characterId)) {
      selectVoicesCharacter(characterId, {syncWorkspace: false, ensureVisible: true});
    } else {
      auditionState.pendingCharacter = characterId;
    }
  } else if (!characterId && typeof voicesState !== "undefined") {
    voicesState.selected = "";
  }
  const galleryFilter = $("#production-character-filter");
  if (galleryFilter) {
    refreshProductionCharacterFilter();
    galleryFilter.value = characterId
      && Array.from(galleryFilter.options).some(option => option.value === characterId)
        ? characterId
        : "";
  }
  renderWorkspaceScopeBars();
  if (typeof renderOverviewWorkspace === "function") renderOverviewWorkspace();
  if (typeof renderVoicesWorkspace === "function" && auditionState.loaded) {
    renderVoicesWorkspace({preserveDesignInput: true, ensureSelectedVisible: true});
  }
  if (typeof renderProfileCharacterOptions === "function") renderProfileCharacterOptions();
  if (typeof scriptEditor !== "undefined" && scriptEditor.columns?.length) scriptEditor.renderRows();
  if (typeof productionPlanState !== "undefined" && productionPlanState.payload) {
    renderProductionPlanScope(productionPlanState.payload);
  }
  if (productionAuditionState?.loaded) renderProductionAudition();
}

function selectWorkspaceProject(projectId, options = {}) {
  const nextProjectId = String(projectId || WORKSPACE_ALL_PROJECT);
  if ((workspaceContext.selectedProjectId !== nextProjectId || workspaceContext.selectedCharacterId)
      && typeof clearAudioSelection === "function") clearAudioSelection();
  workspaceContext.selectedProjectId = nextProjectId;
  const remembered = workspaceContext.lastCharacterByProject[workspaceContext.selectedProjectId] || "";
  workspaceContext.selectedCharacterId = options.restoreCharacter === true
    && workspaceProjectForCharacter(remembered) === workspaceContext.selectedProjectId
      ? remembered
      : "";
  reconcileWorkspaceContext();
  if (options.renderTree !== false) renderProjectTree();
  renderWorkspaceBreadcrumb();
  applyWorkspaceContextToSurfaces();
  if (options.persist !== false) scheduleWorkspaceContextSave();
  if (options.closeDrawer !== false) closeProjectSidebarDrawer();
}

function selectWorkspaceCharacter(characterId, options = {}) {
  const character = String(characterId || "").trim();
  if (!character) {
    selectWorkspaceProject(workspaceContext.selectedProjectId, options);
    return;
  }
  if (workspaceContext.selectedCharacterId !== character
      && typeof clearAudioSelection === "function") clearAudioSelection();
  workspaceContext.selectedCharacterId = character;
  workspaceContext.selectedProjectId = workspaceProjectForCharacter(character)
    || WORKSPACE_UNASSIGNED_PROJECT;
  workspaceContext.lastCharacterByProject[workspaceContext.selectedProjectId] = character;
  workspaceContext.expandedProjectIds.add(workspaceContext.selectedProjectId);
  if (options.apply !== false) applyWorkspaceContextToSurfaces();
  if (options.renderTree !== false) renderProjectTree();
  renderWorkspaceBreadcrumb();
  if (options.persist !== false) scheduleWorkspaceContextSave();
  if (options.closeDrawer !== false) closeProjectSidebarDrawer();
}

function scheduleWorkspaceContextSave() {
  clearTimeout(workspaceContextSaveTimer);
  workspaceContextSaveTimer = setTimeout(() => saveWorkspaceContext(), 180);
}

async function saveWorkspaceContext() {
  clearTimeout(workspaceContextSaveTimer);
  workspaceContextSaveTimer = 0;
  try {
    const response = await fetch("/api/settings", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(currentSettingsPayload()),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    acceptUiDefaults(await response.json());
  } catch (error) {
    console.warn("儲存工作上下文失敗", error);
  }
}

async function loadProjects(force = false) {
  if (projectTreeState.loading && !force) return projectTreeState.payload;
  if (projectTreeState.loaded && !force) return projectTreeState.payload;
  projectTreeState.loading = true;
  try {
    const response = await fetch("/api/projects");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    projectTreeState.payload = payload;
    projectTreeState.loaded = true;
    const changed = reconcileWorkspaceContext();
    renderProjectTree();
    renderWorkspaceBreadcrumb();
    applyWorkspaceContextToSurfaces();
    if (changed) scheduleWorkspaceContextSave();
    return payload;
  } catch (error) {
    const host = $("#project-tree");
    if (host) {
      host.innerHTML = `<div class="project-tree-error">
        <b>專案工作樹無法載入</b><br>${escapeHtml(error.message)}
        <div style="margin-top:8px"><button type="button" data-project-retry>重試</button></div>
      </div>`;
      host.querySelector("[data-project-retry]")?.addEventListener("click", () => {
        loadProjects(true).catch(retryError =>
          toast(`專案工作樹仍無法載入：${retryError.message}`, "err", 6500)
        );
      });
    }
    throw error;
  } finally {
    projectTreeState.loading = false;
  }
}

function projectSidebarIsNarrow() {
  return window.matchMedia("(max-width: 860px)").matches;
}

function applyWorkspaceLayout() {
  document.documentElement.style.setProperty(
    "--project-sidebar-width",
    `${workspaceContext.sidebarWidth}px`
  );
  const sidebar = $("#project-sidebar");
  if (!sidebar) return;
  sidebar.classList.toggle("collapsed", workspaceContext.sidebarCollapsed);
  const toggle = $("#btn-project-sidebar-toggle");
  if (toggle) {
    toggle.setAttribute("aria-label", workspaceContext.sidebarCollapsed
      ? "展開專案工作樹"
      : "收合專案工作樹");
    toggle.title = toggle.getAttribute("aria-label");
  }
}

function workspaceProjectName(projectId) {
  if (projectId === WORKSPACE_ALL_PROJECT) return "全部角色";
  if (projectId === WORKSPACE_UNASSIGNED_PROJECT) return "未分類";
  return (projectTreeState.payload.projects || [])
    .find(project => project.project_id === projectId)?.name || "全部角色";
}

function renderWorkspaceBreadcrumb() {
  const breadcrumb = $("#workspace-breadcrumb");
  if (!breadcrumb) return;
  const parts = [workspaceProjectName(workspaceContext.selectedProjectId)];
  if (workspaceContext.selectedCharacterId) {
    parts.push(characterDisplayName(workspaceContext.selectedCharacterId));
  }
  breadcrumb.textContent = parts.join(" › ");
  breadcrumb.title = parts.join(" › ");
}

function projectCharacterStatus(item) {
  if (Number(item.production_takes || 0) > 0) {
    return {className: "ready", label: "有成品"};
  }
  if (item.profile && item.profile_ref_exists) {
    return {className: "ready", label: "已定音"};
  }
  if (item.selected) return {className: "pending", label: "待套用定音"};
  if (Number(item.candidates || 0) > 0) {
    return {className: "pending", label: "待選音"};
  }
  return {className: "pending", label: "未設計"};
}

function projectTreeCharacterHtml(item, level = 2) {
  const characterId = item.character_id;
  const displayName = characterDisplayName(characterId);
  const status = projectCharacterStatus(item);
  const selected = workspaceContext.selectedCharacterId === characterId;
  return `<div class="project-tree-node" role="none">
    <div class="project-tree-row project-character-row${selected ? " selected" : ""}"
      role="treeitem" aria-level="${level}" aria-selected="${selected}"
      data-tree-character-row="${escapeAttr(characterId)}"
      data-tree-character-project="${escapeAttr(item.project_id || "")}" draggable="true">
      <span class="project-character-status ${status.className}" title="${escapeAttr(status.label)}"></span>
      <button type="button" class="project-tree-select" data-tree-character="${escapeAttr(characterId)}"
        title="${escapeAttr(characterNameTitle(characterId))}">${escapeHtml(displayName)}</button>
      <span class="project-tree-count" title="${escapeAttr(status.label)}">${item.production_takes ? item.production_takes : ""}</span>
      <button type="button" class="project-tree-menu-button" data-tree-character-menu="${escapeAttr(characterId)}"
        aria-label="${escapeAttr(displayName)}的更多動作" aria-haspopup="menu" aria-expanded="false">⋯</button>
    </div>
    <div class="project-tree-menu" role="menu" data-tree-character-menu-body="${escapeAttr(characterId)}" hidden>
      <button type="button" role="menuitem" data-tree-character-open="${escapeAttr(characterId)}">前往角色工作區</button>
      <button type="button" role="menuitem" data-tree-character-rename="${escapeAttr(characterId)}">重新命名</button>
      <button type="button" role="menuitem" data-tree-character-move="${escapeAttr(characterId)}">移動到專案…</button>
      ${item.project_id ? `<button type="button" role="menuitem" data-tree-character-unassign="${escapeAttr(characterId)}">從專案移除</button>` : ""}
      <button type="button" class="danger" role="menuitem" data-tree-character-delete="${escapeAttr(characterId)}">刪除角色…</button>
    </div>
  </div>`;
}

function projectTreeProjectHtml(project, query, archived = false) {
  const allItems = (project.character_ids || [])
    .map(characterId => workspaceCharacterItem(characterId))
    .filter(Boolean);
  const projectMatches = !query || project.name.toLocaleLowerCase().includes(query);
  const matchedItems = !query || projectMatches
    ? allItems
    : allItems.filter(item => {
        const names = `${item.character_id} ${characterDisplayName(item.character_id)}`.toLocaleLowerCase();
        return names.includes(query);
      });
  if (query && !projectMatches && !matchedItems.length) return "";
  const expanded = query
    ? true
    : workspaceContext.expandedProjectIds.has(project.project_id);
  const selected = workspaceContext.selectedProjectId === project.project_id
    && !workspaceContext.selectedCharacterId;
  const count = Number(project.character_count ?? allItems.length);
  const pending = Number(project.pending_character_count || 0);
  const children = expanded
    ? `<div class="project-tree-children" role="group">
        ${matchedItems.map(item => projectTreeCharacterHtml(item)).join("")}
        ${archived ? "" : `<button type="button" class="project-tree-add-character"
          data-project-add-character="${escapeAttr(project.project_id)}">＋ 新增角色</button>`}
      </div>`
    : "";
  return `<div class="project-tree-node" role="none" data-project-node="${escapeAttr(project.project_id)}">
    <div class="project-tree-row${selected ? " selected" : ""}" role="treeitem"
      aria-level="1" aria-selected="${selected}" aria-expanded="${expanded}"
      ${archived ? "" : `data-project-drop-target="${escapeAttr(project.project_id)}"`}>
      <button type="button" class="project-tree-toggle" data-project-toggle="${escapeAttr(project.project_id)}"
        aria-label="${expanded ? "收合" : "展開"}${escapeAttr(project.name)}">${expanded ? "▾" : "▸"}</button>
      <button type="button" class="project-tree-select" data-tree-project="${escapeAttr(project.project_id)}"
        title="${escapeAttr(project.name)}" ${archived ? 'aria-disabled="true"' : ""}>${escapeHtml(project.name)}</button>
      <span class="project-tree-count">${count}${pending ? `<span class="project-tree-pending" title="${pending} 個角色待處理">${pending}</span>` : ""}</span>
      <button type="button" class="project-tree-menu-button" data-project-menu="${escapeAttr(project.project_id)}"
        aria-label="${escapeAttr(project.name)}的更多動作" aria-haspopup="menu" aria-expanded="false">⋯</button>
    </div>
    <div class="project-tree-menu" role="menu" data-project-menu-body="${escapeAttr(project.project_id)}" hidden>
      <button type="button" role="menuitem" data-project-action="rename" data-project-id="${escapeAttr(project.project_id)}">重新命名</button>
      ${archived ? "" : `<button type="button" role="menuitem" data-project-action="add-character" data-project-id="${escapeAttr(project.project_id)}">新增角色</button>`}
      <button type="button" role="menuitem" data-project-action="${archived ? "unarchive" : "archive"}"
        data-project-id="${escapeAttr(project.project_id)}">${archived ? "取消封存" : "封存"}</button>
      <button type="button" class="danger" role="menuitem" data-project-action="delete"
        data-project-id="${escapeAttr(project.project_id)}" ${count ? 'disabled title="請先移動或移除專案內角色"' : ""}>刪除空專案</button>
    </div>
    ${children}
  </div>`;
}

function projectTreeVirtualHtml(id, label, items, query) {
  const labelMatches = !!query && label.toLocaleLowerCase().includes(query);
  const matchedItems = items.filter(item => {
    if (labelMatches) return true;
    if (!query) return true;
    const names = `${item.character_id} ${characterDisplayName(item.character_id)}`.toLocaleLowerCase();
    return names.includes(query);
  });
  if (query && !label.toLocaleLowerCase().includes(query) && !matchedItems.length) return "";
  const expanded = query || workspaceContext.expandedProjectIds.has(id);
  const selected = workspaceContext.selectedProjectId === id
    && !workspaceContext.selectedCharacterId;
  return `<div class="project-tree-node" role="none" data-project-node="${escapeAttr(id)}">
    <div class="project-tree-row${selected ? " selected" : ""}" role="treeitem"
      aria-level="1" aria-selected="${selected}" aria-expanded="${!!expanded}"
      data-project-drop-target="${id}">
      <button type="button" class="project-tree-toggle" data-project-toggle="${id}"
        aria-label="${expanded ? "收合" : "展開"}${label}">${expanded ? "▾" : "▸"}</button>
      <button type="button" class="project-tree-select" data-tree-project="${id}">${label}</button>
      <span class="project-tree-count">${items.length}</span>
      <span></span>
    </div>
    ${expanded ? `<div class="project-tree-children" role="group">
      ${matchedItems.map(item => projectTreeCharacterHtml(item)).join("")}
      <button type="button" class="project-tree-add-character" data-project-add-character="">＋ 新增角色</button>
    </div>` : ""}
  </div>`;
}

function closeProjectTreeMenus(except = null) {
  document.querySelectorAll("#project-tree .project-tree-menu").forEach(menu => {
    if (menu === except) return;
    menu.hidden = true;
    const triggerName = menu.dataset.projectMenuBody
      ? `[data-project-menu="${CSS.escape(menu.dataset.projectMenuBody)}"]`
      : `[data-tree-character-menu="${CSS.escape(menu.dataset.treeCharacterMenuBody || "")}"]`;
    menu.parentElement?.querySelector(triggerName)?.setAttribute("aria-expanded", "false");
  });
}

function renderProjectTree() {
  const host = $("#project-tree");
  if (!host) return;
  if (!projectTreeState.loaded) {
    host.innerHTML = '<div class="project-tree-empty">載入專案工作樹中…</div>';
    return;
  }
  const query = projectTreeState.searchQuery.trim().toLocaleLowerCase();
  const projects = projectTreeState.payload.projects || [];
  const active = projects.filter(project => !project.archived);
  const archived = projects.filter(project => project.archived);
  const allCharacters = projectTreeState.payload.characters || [];
  const unassignedIds = new Set(projectTreeState.payload.unassigned_character_ids || []);
  const unassignedItems = allCharacters.filter(item => unassignedIds.has(item.character_id));
  const allSelected = workspaceContext.selectedProjectId === WORKSPACE_ALL_PROJECT
    && !workspaceContext.selectedCharacterId;
  const allVisible = !query || "全部角色".includes(query);
  const allNode = allVisible ? `<div class="project-tree-node" role="none">
    <div class="project-tree-row${allSelected ? " selected" : ""}" role="treeitem"
      aria-level="1" aria-selected="${allSelected}">
      <span class="project-tree-toggle placeholder"></span>
      <button type="button" class="project-tree-select" data-tree-project="${WORKSPACE_ALL_PROJECT}">全部角色</button>
      <span class="project-tree-count">${allCharacters.length}</span><span></span>
    </div>
  </div>` : "";
  const activeHtml = active.map(project => projectTreeProjectHtml(project, query)).join("");
  const unassignedHtml = projectTreeVirtualHtml(
    WORKSPACE_UNASSIGNED_PROJECT,
    "未分類",
    unassignedItems,
    query
  );
  const archivedChildren = archived.map(project => projectTreeProjectHtml(project, query, true)).join("");
  const showArchived = !!archivedChildren && (query || projectTreeState.archivedExpanded);
  const archivedHtml = archivedChildren ? `<div class="project-tree-section-label">
    <button type="button" id="btn-project-archived-toggle" aria-expanded="${!!showArchived}">
      ${showArchived ? "▾" : "▸"} 已封存 <span class="mono">${archived.length}</span>
    </button>
  </div>${showArchived ? archivedChildren : ""}` : "";
  const body = `${allNode}${activeHtml}${unassignedHtml}${archivedHtml}`;
  host.innerHTML = body || '<div class="project-tree-empty">找不到符合的專案或角色。</div>';
}

function openProjectSidebarDrawer() {
  if (!projectSidebarIsNarrow()) return;
  const sidebar = $("#project-sidebar");
  sidebar.classList.add("open");
  $("#project-sidebar-backdrop").classList.add("open");
  $("#project-sidebar-backdrop").setAttribute("aria-hidden", "false");
  $("#btn-project-sidebar-open").setAttribute("aria-expanded", "true");
  setTimeout(() => $("#project-tree-search")?.focus(), 0);
}

function closeProjectSidebarDrawer(returnFocus = true) {
  if (!projectSidebarIsNarrow()) return;
  const sidebar = $("#project-sidebar");
  if (!sidebar.classList.contains("open")) return;
  sidebar.classList.remove("open");
  $("#project-sidebar-backdrop").classList.remove("open");
  $("#project-sidebar-backdrop").setAttribute("aria-hidden", "true");
  $("#btn-project-sidebar-open").setAttribute("aria-expanded", "false");
  if (returnFocus) $("#btn-project-sidebar-open").focus();
}

async function projectApiRequest(url, options = {}) {
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.message || payload.issues?.[0]?.message || `HTTP ${response.status}`);
  }
  return payload;
}

function projectById(projectId) {
  return (projectTreeState.payload.projects || [])
    .find(project => project.project_id === projectId) || null;
}

function openProjectNameDialog(mode, projectId = "") {
  const project = projectById(projectId);
  projectTreeState.nameDialogMode = mode;
  projectTreeState.nameDialogProjectId = projectId;
  $("#project-name-title").textContent = mode === "rename" ? "重新命名專案" : "新增專案";
  $("#btn-project-name-save").textContent = mode === "rename" ? "儲存名稱" : "建立";
  $("#project-name-input").value = project?.name || "";
  $("#project-name-error").textContent = "";
  const dialog = $("#project-name-dialog");
  if (!dialog.open) dialog.showModal();
  setTimeout(() => $("#project-name-input").select(), 0);
}

async function saveProjectNameDialog() {
  const input = $("#project-name-input");
  const button = $("#btn-project-name-save");
  const name = input.value.trim();
  if (!name) {
    $("#project-name-error").textContent = "請輸入專案名稱。";
    input.focus();
    return;
  }
  button.disabled = true;
  try {
    if (projectTreeState.nameDialogMode === "rename") {
      await projectApiRequest(`/api/projects/${encodeURIComponent(projectTreeState.nameDialogProjectId)}`, {
        method: "PATCH",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name}),
      });
      toast(`專案已重新命名為「${name}」。`, "ok");
    } else {
      const payload = await projectApiRequest("/api/projects", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name}),
      });
      const projectId = payload.project.project_id;
      workspaceContext.expandedProjectIds.add(projectId);
      workspaceContext.selectedProjectId = projectId;
      workspaceContext.selectedCharacterId = "";
      toast(`已建立專案「${name}」。`, "ok");
    }
    $("#project-name-dialog").close();
    await loadProjects(true);
    scheduleWorkspaceContextSave();
  } catch (error) {
    $("#project-name-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function openProjectDeleteDialog(projectId) {
  const project = projectById(projectId);
  if (!project || Number(project.character_count || 0) > 0) {
    toast("只有空專案可以刪除；請先移動或移除專案內角色。", "err", 6000);
    return;
  }
  projectTreeState.deleteProjectId = projectId;
  $("#project-delete-name").textContent = project.name;
  $("#project-delete-error").textContent = "";
  if (!$("#project-delete-dialog").open) $("#project-delete-dialog").showModal();
}

async function confirmDeleteEmptyProject() {
  const button = $("#btn-project-delete-confirm");
  button.disabled = true;
  try {
    await projectApiRequest(`/api/projects/${encodeURIComponent(projectTreeState.deleteProjectId)}`, {
      method: "DELETE",
    });
    if (workspaceContext.selectedProjectId === projectTreeState.deleteProjectId) {
      workspaceContext.selectedProjectId = WORKSPACE_ALL_PROJECT;
      workspaceContext.selectedCharacterId = "";
    }
    workspaceContext.expandedProjectIds.delete(projectTreeState.deleteProjectId);
    delete workspaceContext.lastCharacterByProject[projectTreeState.deleteProjectId];
    $("#project-delete-dialog").close();
    await loadProjects(true);
    scheduleWorkspaceContextSave();
    toast("空專案已刪除；角色、CSV 與音訊皆未變更。", "ok");
  } catch (error) {
    $("#project-delete-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function runProjectAction(action, projectId) {
  const project = projectById(projectId);
  if (!project) return;
  closeProjectTreeMenus();
  if (action === "rename") {
    openProjectNameDialog("rename", projectId);
    return;
  }
  if (action === "add-character") {
    workspaceContext.expandedProjectIds.add(projectId);
    openWizard(projectId);
    return;
  }
  if (action === "delete") {
    openProjectDeleteDialog(projectId);
    return;
  }
  try {
    if (action === "archive" || action === "unarchive") {
      await projectApiRequest(
        `/api/projects/${encodeURIComponent(projectId)}/${action}`,
        {method: "POST"}
      );
      if (action === "archive"
        && workspaceContext.selectedProjectId === projectId) {
        workspaceContext.selectedProjectId = WORKSPACE_ALL_PROJECT;
        workspaceContext.selectedCharacterId = "";
      }
      if (action === "unarchive") {
        projectTreeState.archivedExpanded = true;
      }
      await loadProjects(true);
      scheduleWorkspaceContextSave();
      toast(action === "archive" ? `已封存「${project.name}」。` : `已取消封存「${project.name}」。`, "ok");
    }
  } catch (error) {
    toast(`專案操作失敗：${error.message}`, "err", 6500);
  }
}

function moveTargetName(projectId) {
  return projectId ? (projectById(projectId)?.name || "不存在的專案") : "未分類";
}

function updateProjectTreeMovePayload(characterId, originalProjectId, targetProjectId) {
  const item = workspaceCharacterItem(characterId);
  if (!item) return false;
  for (const project of projectTreeState.payload.projects || []) {
    project.character_ids = (project.character_ids || [])
      .filter(id => id !== characterId);
  }
  const target = targetProjectId ? projectById(targetProjectId) : null;
  if (target) target.character_ids.push(characterId);
  const unassigned = new Set(projectTreeState.payload.unassigned_character_ids || []);
  if (targetProjectId) unassigned.delete(characterId);
  else unassigned.add(characterId);
  projectTreeState.payload.unassigned_character_ids = Array.from(unassigned);
  item.project_id = targetProjectId || null;
  for (const projectId of new Set([originalProjectId, targetProjectId].filter(Boolean))) {
    const project = projectById(projectId);
    if (!project) continue;
    const members = (project.character_ids || [])
      .map(id => workspaceCharacterItem(id))
      .filter(Boolean);
    project.character_count = members.length;
    project.pending_character_count = members.filter(member => member.pending).length;
  }
  return true;
}

function projectTreeBranchHtml(projectId) {
  const query = projectTreeState.searchQuery.trim().toLocaleLowerCase();
  if (projectId === WORKSPACE_UNASSIGNED_PROJECT) {
    const unassigned = new Set(projectTreeState.payload.unassigned_character_ids || []);
    const items = (projectTreeState.payload.characters || [])
      .filter(item => unassigned.has(item.character_id));
    return projectTreeVirtualHtml(WORKSPACE_UNASSIGNED_PROJECT, "未分類", items, query);
  }
  const project = projectById(projectId);
  return project ? projectTreeProjectHtml(project, query, !!project.archived) : "";
}

function syncProjectTreeSelection() {
  $("#project-tree").querySelectorAll("[data-tree-project]").forEach(button => {
    const selected = !workspaceContext.selectedCharacterId
      && button.dataset.treeProject === workspaceContext.selectedProjectId;
    const row = button.closest(".project-tree-row");
    row?.classList.toggle("selected", selected);
    row?.setAttribute("aria-selected", String(selected));
  });
  $("#project-tree").querySelectorAll("[data-tree-character-row]").forEach(row => {
    const selected = row.dataset.treeCharacterRow === workspaceContext.selectedCharacterId;
    row.classList.toggle("selected", selected);
    row.setAttribute("aria-selected", String(selected));
  });
}

function patchProjectTreeAfterCharacterMove(originalProjectId, targetProjectId) {
  if (projectTreeState.searchQuery.trim()) {
    // 搜尋結果可能讓整個來源或目標節點出現／消失，此時只用現有 payload 本地重繪。
    renderProjectTree();
    return;
  }
  const branchIds = new Set([
    originalProjectId || WORKSPACE_UNASSIGNED_PROJECT,
    targetProjectId || WORKSPACE_UNASSIGNED_PROJECT,
  ]);
  for (const projectId of branchIds) {
    const node = $("#project-tree").querySelector(
      `[data-project-node="${CSS.escape(projectId)}"]`
    );
    const html = projectTreeBranchHtml(projectId);
    if (!node || !html) {
      renderProjectTree();
      return;
    }
    node.outerHTML = html;
  }
  syncProjectTreeSelection();
}

function renderCharacterMoveTargets() {
  const host = $("#character-move-list");
  const character = projectTreeState.moveCharacterId;
  const item = workspaceCharacterItem(character);
  if (!host || !item) return;
  const query = $("#character-move-search").value.trim().toLocaleLowerCase();
  const currentProjectId = item.project_id || null;
  const targets = [
    {project_id: null, name: "未分類", character_count: (projectTreeState.payload.unassigned_character_ids || []).length},
    ...(projectTreeState.payload.projects || []).filter(project => !project.archived),
  ].filter(project => !query || project.name.toLocaleLowerCase().includes(query));
  host.innerHTML = targets.length ? targets.map(project => {
    const current = project.project_id === currentProjectId;
    const value = project.project_id || WORKSPACE_UNASSIGNED_PROJECT;
    return `<button type="button" data-character-move-target="${escapeAttr(value)}"
      class="${current ? "current" : ""}" ${current ? "disabled" : ""}>
      <span>${escapeHtml(project.name)}</span><span class="spacer"></span>
      <span class="dim">${current ? "目前所在" : `${Number(project.character_count || 0)} 角色`}</span>
    </button>`;
  }).join("") : '<div class="project-tree-empty">找不到符合的專案。</div>';
}

function openCharacterMoveDialog(characterId) {
  const item = workspaceCharacterItem(characterId);
  if (!item) {
    toast(`找不到角色：${characterId}`, "err");
    return;
  }
  projectTreeState.moveCharacterId = characterId;
  $("#character-move-current").textContent = `「${characterDisplayName(characterId)}」目前位於：${moveTargetName(item.project_id)}`;
  $("#character-move-search").value = "";
  $("#character-move-error").textContent = "";
  renderCharacterMoveTargets();
  closeProjectTreeMenus();
  const dialog = $("#character-move-dialog");
  if (!dialog.open) dialog.showModal();
  setTimeout(() => $("#character-move-search").focus(), 0);
}

async function moveCharacterToProject(characterId, targetProjectId, options = {}) {
  if (projectTreeState.movePendingCharacters.has(characterId)) return null;
  projectTreeState.movePendingCharacters.add(characterId);
  const targetId = targetProjectId || null;
  const movingSelected = workspaceContext.selectedCharacterId === characterId;
  try {
    const payload = await projectApiRequest("/api/projects/move-character", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        character_id: characterId,
        target_project_id: targetId,
      }),
    });
    if (payload.no_op) {
      if ($("#character-move-dialog").open) $("#character-move-dialog").close();
      toast(`「${characterDisplayName(characterId)}」已在${moveTargetName(targetId)}。`, "warn");
      return payload;
    }
    const contextTarget = targetId || WORKSPACE_UNASSIGNED_PROJECT;
    workspaceContext.expandedProjectIds.add(contextTarget);
    if (!updateProjectTreeMovePayload(
      characterId,
      payload.original_project_id,
      payload.target_project_id,
    )) {
      throw new Error("角色已移動，但本地專案樹找不到對應角色；請重新整理頁面。");
    }
    if (movingSelected) {
      selectWorkspaceCharacter(characterId, {closeDrawer: false, renderTree: false});
    } else {
      selectWorkspaceProject(contextTarget, {closeDrawer: false, renderTree: false});
    }
    patchProjectTreeAfterCharacterMove(
      payload.original_project_id,
      payload.target_project_id,
    );
    if ($("#character-move-dialog").open) $("#character-move-dialog").close();
    setTimeout(() => {
      const characterButton = $("#project-tree").querySelector(
        `[data-tree-character="${CSS.escape(characterId)}"]`
      );
      characterButton?.scrollIntoView({block: "nearest"});
      characterButton?.focus({preventScroll: true});
    }, 0);
    const destinationName = moveTargetName(targetId);
    const message = options.undo
      ? `已復原「${characterDisplayName(characterId)}」的專案位置。`
      : `已將「${characterDisplayName(characterId)}」移至「${destinationName}」。`;
    const undo = options.offerUndo === false ? null : {
      label: "復原",
      run: () => moveCharacterToProject(
        characterId,
        payload.original_project_id,
        {offerUndo: false, undo: true},
      ),
    };
    toast(message, "ok", 9000, undo);
    return payload;
  } catch (error) {
    if ($("#character-move-dialog").open) {
      $("#character-move-error").textContent = error.message;
    }
    toast(`移動角色失敗：${error.message}`, "err", 6500);
    return null;
  } finally {
    projectTreeState.movePendingCharacters.delete(characterId);
  }
}

function beginTreeCharacterNameEdit(characterId) {
  closeProjectTreeMenus();
  const button = $("#project-tree").querySelector(
    `[data-tree-character="${CSS.escape(characterId)}"]`
  );
  if (!button || button.parentElement.querySelector(".project-tree-name-input")) return;
  const input = document.createElement("input");
  input.className = "project-tree-name-input";
  input.value = characterDisplayName(characterId);
  input.maxLength = 80;
  input.setAttribute("aria-label", `重新命名${characterDisplayName(characterId)}`);
  button.hidden = true;
  button.after(input);
  let finished = false;
  const cancel = () => {
    if (finished) return;
    finished = true;
    input.remove();
    button.hidden = false;
    button.focus();
  };
  const save = async () => {
    if (finished) return;
    const nextName = input.value.trim();
    if (nextName === characterDisplayName(characterId)) {
      cancel();
      return;
    }
    input.disabled = true;
    try {
      finished = true;
      const result = await saveCharacterDisplayName(characterId, nextName);
      const renamedCharacter = result.character_id || nextName;
      const changedRows = Object.values(result.changed_rows || {})
        .reduce((total, count) => total + Number(count || 0), 0);
      toast(
        `角色已重新命名為「${renamedCharacter}」；同步 ${changedRows} 列資料、搬移 ${Number(result.moved_audio || 0)} 個音檔。`,
        "ok",
        7000,
      );
      setTimeout(() => {
        $("#project-tree").querySelector(
          `[data-tree-character="${CSS.escape(renamedCharacter)}"]`
        )?.focus();
      }, 0);
    } catch (error) {
      finished = false;
      input.disabled = false;
      input.focus();
      input.select();
      toast(`更新角色名稱失敗：${error.message}`, "err", 6500);
    }
  };
  input.addEventListener("keydown", event => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      save();
    } else if (event.key === "Escape") {
      event.preventDefault();
      cancel();
    }
  });
  input.addEventListener("blur", cancel);
  input.focus();
  input.select();
}

function clearProjectDragState() {
  projectTreeState.dragCharacterId = "";
  $("#project-tree").querySelectorAll(".dragging, .drop-target").forEach(row => {
    row.classList.remove("dragging", "drop-target");
  });
}

let projectSearchTimer = 0;
let projectResizePointerId = null;

$("#project-tree-search").addEventListener("input", event => {
  clearTimeout(projectSearchTimer);
  $("#btn-project-search-clear").hidden = !event.target.value;
  projectSearchTimer = setTimeout(() => {
    projectTreeState.searchQuery = event.target.value;
    renderProjectTree();
  }, 160);
});

$("#btn-project-search-clear").addEventListener("click", () => {
  clearTimeout(projectSearchTimer);
  $("#project-tree-search").value = "";
  $("#btn-project-search-clear").hidden = true;
  projectTreeState.searchQuery = "";
  renderProjectTree();
  $("#project-tree-search").focus();
});

$("#project-tree").addEventListener("click", event => {
  const archivedToggle = event.target.closest("#btn-project-archived-toggle");
  if (archivedToggle) {
    projectTreeState.archivedExpanded = !projectTreeState.archivedExpanded;
    renderProjectTree();
    return;
  }
  const projectToggle = event.target.closest("[data-project-toggle]");
  if (projectToggle) {
    const projectId = projectToggle.dataset.projectToggle;
    if (workspaceContext.expandedProjectIds.has(projectId)) {
      workspaceContext.expandedProjectIds.delete(projectId);
    } else {
      workspaceContext.expandedProjectIds.add(projectId);
    }
    renderProjectTree();
    scheduleWorkspaceContextSave();
    return;
  }
  const projectSelect = event.target.closest("[data-tree-project]");
  if (projectSelect) {
    if (projectSelect.getAttribute("aria-disabled") === "true") {
      toast("封存專案需先取消封存才能選取。", "warn");
      return;
    }
    selectWorkspaceProject(projectSelect.dataset.treeProject, {restoreCharacter: false});
    return;
  }
  const characterSelect = event.target.closest("[data-tree-character]");
  if (characterSelect) {
    if (Date.now() < projectTreeState.suppressClickUntil) return;
    selectWorkspaceCharacter(characterSelect.dataset.treeCharacter);
    return;
  }
  const projectMenuButton = event.target.closest("[data-project-menu]");
  const characterMenuButton = event.target.closest("[data-tree-character-menu]");
  if (projectMenuButton || characterMenuButton) {
    const button = projectMenuButton || characterMenuButton;
    const attribute = projectMenuButton ? "projectMenuBody" : "treeCharacterMenuBody";
    const key = projectMenuButton ? projectMenuButton.dataset.projectMenu : characterMenuButton.dataset.treeCharacterMenu;
    const menu = Array.from(button.parentElement.parentElement.children)
      .find(item => item.dataset?.[attribute] === key);
    const opening = !!menu?.hidden;
    closeProjectTreeMenus(menu);
    if (menu) menu.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
    if (opening) menu.querySelector("[role=menuitem]:not(:disabled)")?.focus();
    return;
  }
  const action = event.target.closest("[data-project-action]");
  if (action) {
    runProjectAction(action.dataset.projectAction, action.dataset.projectId);
    return;
  }
  const addCharacter = event.target.closest("[data-project-add-character]");
  if (addCharacter) {
    const projectId = addCharacter.dataset.projectAddCharacter || null;
    if (projectId) workspaceContext.expandedProjectIds.add(projectId);
    openWizard(projectId);
    return;
  }
  const openCharacter = event.target.closest("[data-tree-character-open]");
  if (openCharacter) {
    selectWorkspaceCharacter(openCharacter.dataset.treeCharacterOpen);
    return;
  }
  const renameCharacter = event.target.closest("[data-tree-character-rename]");
  if (renameCharacter) {
    beginTreeCharacterNameEdit(renameCharacter.dataset.treeCharacterRename);
    return;
  }
  const moveCharacter = event.target.closest("[data-tree-character-move]");
  if (moveCharacter) {
    openCharacterMoveDialog(moveCharacter.dataset.treeCharacterMove);
    return;
  }
  const unassignCharacter = event.target.closest("[data-tree-character-unassign]");
  if (unassignCharacter) {
    closeProjectTreeMenus();
    moveCharacterToProject(unassignCharacter.dataset.treeCharacterUnassign, null);
    return;
  }
  const deleteCharacter = event.target.closest("[data-tree-character-delete]");
  if (deleteCharacter) {
    closeProjectTreeMenus();
    openCharacterDelete(deleteCharacter.dataset.treeCharacterDelete);
  }
});

$("#project-tree").addEventListener("keydown", event => {
  const menu = event.target.closest("[role=menu]");
  if (menu) {
    const items = Array.from(menu.querySelectorAll("[role=menuitem]:not(:disabled)"));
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
      const node = menu.closest(".project-tree-node");
      const trigger = node?.querySelector("[aria-haspopup=menu]");
      closeProjectTreeMenus();
      trigger?.focus();
    }
    return;
  }
  const characterButton = event.target.closest("[data-tree-character]");
  if (characterButton && event.key === "F2") {
    event.preventDefault();
    beginTreeCharacterNameEdit(characterButton.dataset.treeCharacter);
    return;
  }
  if (
    characterButton
    && ((event.shiftKey && event.key === "F10") || event.key === "ContextMenu")
  ) {
    event.preventDefault();
    characterButton.closest(".project-tree-node")
      ?.querySelector("[data-tree-character-menu]")?.click();
    return;
  }
  const button = event.target.closest(".project-tree-select");
  if (!button || !["ArrowDown", "ArrowUp", "Home", "End", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
  const buttons = Array.from($("#project-tree").querySelectorAll(".project-tree-select:not([disabled])"))
    .filter(item => item.offsetParent !== null);
  const index = buttons.indexOf(button);
  if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    let nextIndex = index;
    if (event.key === "ArrowDown") nextIndex = Math.min(buttons.length - 1, index + 1);
    if (event.key === "ArrowUp") nextIndex = Math.max(0, index - 1);
    if (event.key === "Home") nextIndex = 0;
    if (event.key === "End") nextIndex = buttons.length - 1;
    buttons[nextIndex]?.focus();
    return;
  }
  const row = button.closest(".project-tree-row");
  const toggle = row?.querySelector("[data-project-toggle]");
  if (!toggle) return;
  const projectId = toggle.dataset.projectToggle;
  const expanded = workspaceContext.expandedProjectIds.has(projectId);
  if (event.key === "ArrowRight" && !expanded) {
    event.preventDefault();
    workspaceContext.expandedProjectIds.add(projectId);
    renderProjectTree();
    scheduleWorkspaceContextSave();
    $("#project-tree").querySelector(`[data-tree-project="${CSS.escape(projectId)}"]`)?.focus();
  } else if (event.key === "ArrowLeft" && expanded) {
    event.preventDefault();
    workspaceContext.expandedProjectIds.delete(projectId);
    renderProjectTree();
    scheduleWorkspaceContextSave();
    $("#project-tree").querySelector(`[data-tree-project="${CSS.escape(projectId)}"]`)?.focus();
  }
});

$("#project-tree").addEventListener("dragstart", event => {
  if (projectSidebarIsNarrow()) {
    event.preventDefault();
    return;
  }
  const row = event.target.closest("[data-tree-character-row]");
  if (!row || event.target.closest(".project-tree-menu")) {
    event.preventDefault();
    return;
  }
  const characterId = row.dataset.treeCharacterRow;
  projectTreeState.dragCharacterId = characterId;
  projectTreeState.suppressClickUntil = Date.now() + 500;
  row.classList.add("dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", characterId);
  const ghost = document.createElement("div");
  ghost.className = "project-drag-ghost";
  ghost.textContent = characterDisplayName(characterId);
  document.body.appendChild(ghost);
  event.dataTransfer.setDragImage(ghost, 12, 12);
  setTimeout(() => ghost.remove(), 0);
});

$("#project-tree").addEventListener("dragover", event => {
  const target = event.target.closest("[data-project-drop-target]");
  if (!target || !projectTreeState.dragCharacterId) return;
  const targetValue = target.dataset.projectDropTarget;
  const targetProjectId = targetValue === WORKSPACE_UNASSIGNED_PROJECT ? null : targetValue;
  const currentProjectId = workspaceProjectForCharacter(projectTreeState.dragCharacterId);
  const currentValue = currentProjectId === WORKSPACE_UNASSIGNED_PROJECT ? null : currentProjectId;
  $("#project-tree").querySelectorAll(".drop-target").forEach(row => {
    if (row !== target) row.classList.remove("drop-target");
  });
  if (targetProjectId === currentValue) {
    target.classList.remove("drop-target");
    return;
  }
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
  target.classList.add("drop-target");
});

$("#project-tree").addEventListener("dragleave", event => {
  const target = event.target.closest("[data-project-drop-target]");
  if (!target) return;
  if (event.relatedTarget instanceof Node && target.contains(event.relatedTarget)) return;
  target.classList.remove("drop-target");
});

$("#project-tree").addEventListener("drop", event => {
  const target = event.target.closest("[data-project-drop-target]");
  const characterId = projectTreeState.dragCharacterId;
  if (!target || !characterId) return;
  event.preventDefault();
  const targetValue = target.dataset.projectDropTarget;
  const targetProjectId = targetValue === WORKSPACE_UNASSIGNED_PROJECT ? null : targetValue;
  const currentProjectId = workspaceProjectForCharacter(characterId);
  const currentValue = currentProjectId === WORKSPACE_UNASSIGNED_PROJECT ? null : currentProjectId;
  clearProjectDragState();
  if (targetProjectId === currentValue) return;
  moveCharacterToProject(characterId, targetProjectId);
});

$("#project-tree").addEventListener("dragend", () => {
  projectTreeState.suppressClickUntil = Date.now() + 300;
  clearProjectDragState();
});

document.addEventListener("click", event => {
  if (!event.target.closest("#project-tree .project-tree-node")) closeProjectTreeMenus();
});

$("#btn-project-sidebar-open").addEventListener("click", openProjectSidebarDrawer);
$("#btn-project-sidebar-close").addEventListener("click", () => closeProjectSidebarDrawer());
$("#project-sidebar-backdrop").addEventListener("click", () => closeProjectSidebarDrawer());
$("#btn-project-sidebar-toggle").addEventListener("click", () => {
  workspaceContext.sidebarCollapsed = !workspaceContext.sidebarCollapsed;
  applyWorkspaceLayout();
  scheduleWorkspaceContextSave();
});
$("#btn-project-create").addEventListener("click", () => openProjectNameDialog("create"));
$("#btn-project-name-cancel").addEventListener("click", () => $("#project-name-dialog").close());
$("#btn-project-name-save").addEventListener("click", saveProjectNameDialog);
$("#project-name-input").addEventListener("keydown", event => {
  if (event.key === "Enter") {
    event.preventDefault();
    saveProjectNameDialog();
  }
});
$("#btn-project-delete-cancel").addEventListener("click", () => $("#project-delete-dialog").close());
$("#btn-project-delete-confirm").addEventListener("click", confirmDeleteEmptyProject);
$("#btn-character-move-cancel").addEventListener("click", () => $("#character-move-dialog").close());
$("#character-move-search").addEventListener("input", renderCharacterMoveTargets);
$("#character-move-list").addEventListener("click", event => {
  const target = event.target.closest("[data-character-move-target]");
  if (!target || target.disabled) return;
  const projectId = target.dataset.characterMoveTarget === WORKSPACE_UNASSIGNED_PROJECT
    ? null
    : target.dataset.characterMoveTarget;
  moveCharacterToProject(projectTreeState.moveCharacterId, projectId);
});

$("#project-sidebar-resizer").addEventListener("pointerdown", event => {
  if (projectSidebarIsNarrow()) return;
  projectResizePointerId = event.pointerId;
  event.currentTarget.setPointerCapture(event.pointerId);
});
$("#project-sidebar-resizer").addEventListener("pointermove", event => {
  if (projectResizePointerId !== event.pointerId) return;
  workspaceContext.sidebarWidth = Math.max(220, Math.min(480, Math.round(event.clientX)));
  applyWorkspaceLayout();
});
$("#project-sidebar-resizer").addEventListener("pointerup", event => {
  if (projectResizePointerId !== event.pointerId) return;
  projectResizePointerId = null;
  event.currentTarget.releasePointerCapture(event.pointerId);
  scheduleWorkspaceContextSave();
});
$("#project-sidebar-resizer").addEventListener("keydown", event => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  workspaceContext.sidebarWidth = Math.max(
    220,
    Math.min(480, workspaceContext.sidebarWidth + (event.key === "ArrowRight" ? 10 : -10))
  );
  applyWorkspaceLayout();
  scheduleWorkspaceContextSave();
});

document.addEventListener("keydown", event => {
  const sidebar = $("#project-sidebar");
  if (!projectSidebarIsNarrow() || !sidebar.classList.contains("open")) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    closeProjectSidebarDrawer();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = Array.from(sidebar.querySelectorAll(
    'button:not(:disabled):not([hidden]), input:not(:disabled), [tabindex="0"]'
  )).filter(item => item.offsetParent !== null);
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable.at(-1);
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
});

window.addEventListener("resize", () => {
  if (!projectSidebarIsNarrow()) {
    $("#project-sidebar").classList.remove("open");
    $("#project-sidebar-backdrop").classList.remove("open");
    $("#project-sidebar-backdrop").setAttribute("aria-hidden", "true");
    $("#btn-project-sidebar-open").setAttribute("aria-expanded", "false");
  }
});

function characterDisplayName(characterId) {
  const id = String(characterId || "").trim();
  return characterLabels.get(id) || id;
}

function characterNameTitle(characterId) {
  const id = String(characterId || "").trim();
  const displayName = characterDisplayName(id);
  return displayName === id ? id : `${displayName}（技術 ID：${id}）`;
}

async function loadCharacterLabels() {
  const response = await fetch("/api/character-labels");
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.errors?.[0]?.message || payload.message || `HTTP ${response.status}`);
  characterLabels.clear();
  Object.entries(payload.labels || {}).forEach(([characterId, displayName]) => {
    if (characterId && displayName) characterLabels.set(characterId, displayName);
  });
}

function refreshCharacterLabelViews() {
  if (characterFlowSnapshot.length) {
    renderOverviewWorkspace();
  }
  renderRecentErrors(recentErrorsSnapshot);
  if (typeof renderVoicesWorkspace === "function") {
    renderVoicesWorkspace({preserveDesignInput: true});
  }
  if (typeof renderProfileCharacterOptions === "function") renderProfileCharacterOptions();
  if (typeof refreshProductionCharacterFilter === "function") refreshProductionCharacterFilter();
  if (productionAuditionState?.loaded) renderProductionAudition();
  if (logState?.loaded) renderLogTable();
  if (scriptEditor?.columns?.length) scriptEditor.refreshDerived();
}

async function saveCharacterDisplayName(characterId, displayName) {
  if (auditionState.saveTimer !== null) {
    clearTimeout(auditionState.saveTimer);
    auditionState.saveTimer = null;
    await queueSelectionSave(false, true);
  }
  await auditionState.saveQueue;
  const drafts = captureDirtyEditorDrafts();
  const response = await fetch(`/api/character/${encodeURIComponent(characterId)}/display-name`, {
    method: "PUT",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({display_name: displayName}),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.errors?.[0]?.message || payload.message || `HTTP ${response.status}`);
  const renamedCharacter = payload.character_id || displayName;
  remapCharacterPathState(payload.path_map || {});
  clearCharacterAudioState(characterId, null, {
    candidates: true,
    production: true,
    design_rows: true,
  });
  if (voicesState.selected === characterId) voicesState.selected = renamedCharacter;
  if ($("#production-character-filter").value === characterId) {
    $("#production-character-filter").value = renamedCharacter;
  }
  characterLabels.delete(characterId);
  characterLabels.delete(renamedCharacter);
  if (workspaceContext.selectedCharacterId === characterId) {
    workspaceContext.selectedCharacterId = renamedCharacter;
  }
  for (const [projectId, lastCharacter] of Object.entries(workspaceContext.lastCharacterByProject)) {
    if (lastCharacter === characterId) {
      workspaceContext.lastCharacterByProject[projectId] = renamedCharacter;
    }
  }
  await refreshAfterCharacterMutation({
    drafts,
    renamedFrom: characterId,
    renamedTo: renamedCharacter,
    renamedPaths: payload.path_map || {},
  });
  return payload;
}

function beginCharacterNameEdit(card) {
  if (!card || card.querySelector(".char-name-input")) return;
  const characterId = card.dataset.character || "";
  const heading = card.querySelector(".char-card-head b");
  const menu = card.querySelector(".char-menu");
  if (!characterId || !heading) return;
  menu.hidden = true;
  card.querySelector("[data-char-menu-trigger]")?.setAttribute("aria-expanded", "false");
  heading.hidden = true;
  const input = document.createElement("input");
  input.className = "char-name-input";
  input.value = characterDisplayName(characterId);
  input.maxLength = 80;
  input.setAttribute("aria-label", `重新命名${characterDisplayName(characterId)}`);
  heading.after(input);
  let finished = false;
  const cancel = () => {
    if (finished) return;
    finished = true;
    input.remove();
    heading.hidden = false;
    heading.focus?.();
  };
  const save = async () => {
    if (finished) return;
    const value = input.value.trim();
    if (value === characterDisplayName(characterId)) {
      cancel();
      return;
    }
    input.disabled = true;
    try {
      finished = true;
      const result = await saveCharacterDisplayName(characterId, value);
      const changedRows = Object.values(result.changed_rows || {})
        .reduce((total, count) => total + Number(count || 0), 0);
      toast(
        `角色已重新命名為「${result.display_name || value}」；同步 ${changedRows} 列資料、搬移 ${Number(result.moved_audio || 0)} 個音檔。`,
        "ok",
        7000,
      );
    } catch (error) {
      finished = false;
      input.disabled = false;
      input.focus();
      input.select();
      toast(`更新角色名稱失敗：${error.message}`, "err", 6500);
    }
  };
  input.addEventListener("keydown", event => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      save();
    } else if (event.key === "Escape") {
      event.preventDefault();
      cancel();
    }
  });
  input.addEventListener("blur", () => save());
  input.focus();
  input.select();
}
