'''驗證全站固定專案／角色工作樹的結構、鍵盤契約與安全 API 邊界。'''

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT_DIR / 'webui' / 'index.html'


def _html() -> str:
    '''讀取單檔 Web UI，供靜態契約測試共用。'''
    return INDEX_HTML.read_text(encoding='utf-8')


def test_project_tree_has_fixed_desktop_and_mobile_drawer_structure() -> None:
    '''桌面固定側欄與窄版抽屜共用同一棵樹，不建立第二套選取狀態。'''
    html = _html()

    for marker in (
        'id="project-sidebar"',
        'id="project-sidebar-backdrop"',
        'id="project-tree-scroll"',
        'id="project-tree" role="tree"',
        'id="project-tree-search"',
        'id="btn-project-create"',
        'id="project-sidebar-resizer"',
        'id="btn-project-sidebar-open"',
        'id="workspace-breadcrumb"',
        '@media (max-width: 860px)',
        '#project-sidebar.open { transform: translateX(0); }',
        'overflow-x: hidden;',
        'overflow-y: auto;',
    ):
        assert marker in html

    assert html.count('id="project-tree"') == 1
    workspace_source = html.split('const workspaceContext = {', 1)[1].split(
        'function characterDisplayName', 1
    )[0]
    assert 'localStorage' not in workspace_source


def test_project_tree_renders_virtual_projects_search_and_compact_status() -> None:
    '''樹包含全部角色／未分類、專案與角色語意，搜尋只重繪既有 payload。'''
    html = _html()

    for marker in (
        'function renderProjectTree()',
        'function projectTreeProjectHtml(',
        'function projectTreeVirtualHtml(',
        'function projectTreeCharacterHtml(',
        'WORKSPACE_ALL_PROJECT',
        'WORKSPACE_UNASSIGNED_PROJECT',
        'role="treeitem"',
        'role="group"',
        'project-character-status',
        'pending_character_count',
        'projectTreeState.searchQuery = event.target.value',
        'setTimeout(() => {',
        '}, 160);',
    ):
        assert marker in html

    search_handler = html.split(
        '$("#project-tree-search").addEventListener("input"', 1
    )[1].split(
        '$("#btn-project-search-clear").addEventListener', 1
    )[0]
    assert 'renderProjectTree()' in search_handler
    assert 'fetch(' not in search_handler
    assert 'loadProjects(' not in search_handler


def test_project_crud_uses_dialogs_and_existing_api_contract() -> None:
    '''建立、改名、封存、取消封存與空專案刪除皆走既有 API 與可存取對話框。'''
    html = _html()

    for marker in (
        'id="project-name-dialog"',
        'id="project-delete-dialog"',
        'function openProjectNameDialog(',
        'async function saveProjectNameDialog()',
        'async function confirmDeleteEmptyProject()',
        'async function runProjectAction(',
        'projectApiRequest("/api/projects"',
        'method: "PATCH"',
        'method: "DELETE"',
        'action === "archive" || action === "unarchive"',
        '/${action}`',
        '只有空專案可以刪除',
    ):
        assert marker in html

    assert 'prompt(' not in html
    assert 'confirm(' not in html


def test_project_tree_keyboard_collapse_and_drawer_focus_contract() -> None:
    '''方向鍵、Esc、焦點圈限、寬度調整與收合偏好都有明確處理。'''
    html = _html()

    for marker in (
        '$("#project-tree").addEventListener("keydown"',
        'event.key === "ArrowRight"',
        'event.key === "ArrowLeft"',
        'event.key === "ArrowDown"',
        'event.key === "ArrowUp"',
        'event.key === "Home"',
        'event.key === "End"',
        'function openProjectSidebarDrawer()',
        'function closeProjectSidebarDrawer(',
        'if (event.key === "Escape")',
        'if (event.key !== "Tab") return;',
        'setPointerCapture',
        'workspaceContext.sidebarCollapsed = !workspaceContext.sidebarCollapsed',
        'workspaceContext.sidebarWidth = Math.max(',
    ):
        assert marker in html

    collapse_handler = html.split(
        '$("#btn-project-sidebar-toggle").addEventListener', 1
    )[1].split(
        '$("#btn-project-create").addEventListener', 1
    )[0]
    assert 'loadProjects(' not in collapse_handler
    assert 'fetch(' not in collapse_handler


def test_project_add_character_reuses_wizard_and_assigns_membership() -> None:
    '''專案列的新增角色入口重用既有精靈，建立後只更新 membership。'''
    html = _html()

    for marker in (
        'data-project-add-character=',
        'openWizard(projectId)',
        'function openWizard(targetProjectId = null)',
        'targetProjectId: null, projectAssigned: false',
        'async function assignWizardCharacterProject()',
        'target_project_id: wizardState.targetProjectId',
        'await assignWizardCharacterProject();',
        '$("#btn-add-character").addEventListener("click", () => openWizard(null))',
    ):
        assert marker in html


def test_character_move_menu_dialog_and_drag_share_one_function() -> None:
    '''選單、移到未分類與桌面拖放都委派同一個移動函式與 API。'''
    html = _html()

    for marker in (
        'id="character-move-dialog"',
        'id="character-move-search"',
        'data-tree-character-move=',
        'data-tree-character-unassign=',
        'function openCharacterMoveDialog(',
        'async function moveCharacterToProject(',
        'data-project-drop-target=',
        'addEventListener("dragstart"',
        'addEventListener("dragover"',
        'addEventListener("drop"',
        'event.dataTransfer.setDragImage',
        'moveCharacterToProject(characterId, targetProjectId)',
    ):
        assert marker in html

    drag_source = html.split(
        '$("#project-tree").addEventListener("dragstart"', 1
    )[1].split(
        'document.addEventListener("click"', 1
    )[0]
    assert 'fetch(' not in drag_source
    assert 'moveCharacterToProject(characterId, targetProjectId)' in drag_source
    assert 'if (targetProjectId === currentValue) return;' in drag_source


def test_character_move_success_updates_context_and_offers_bounded_undo() -> None:
    '''移動成功更新全域上下文、展開目標，Toast 復原再次使用同一 API。'''
    html = _html()

    move_source = html.split(
        'async function moveCharacterToProject(', 1
    )[1].split(
        'function beginTreeCharacterNameEdit', 1
    )[0]
    for marker in (
        '"/api/projects/move-character"',
        'workspaceContext.expandedProjectIds.add(contextTarget)',
        'selectWorkspaceCharacter(characterId',
        'selectWorkspaceProject(contextTarget',
        'label: "復原"',
        'payload.original_project_id',
        '{offerUndo: false, undo: true}',
    ):
        assert marker in move_source

    assert 'moveHistory' not in html


def test_character_move_patches_only_affected_tree_branches() -> None:
    '''一般移動不得重抓整棵專案樹；只更新本地 payload 與來源／目標分支。'''
    html = _html()
    move_source = html.split(
        'async function moveCharacterToProject(', 1
    )[1].split(
        'function beginTreeCharacterNameEdit', 1
    )[0]

    for marker in (
        'updateProjectTreeMovePayload(',
        'patchProjectTreeAfterCharacterMove(',
        'renderTree: false',
        'characterButton?.focus({preventScroll: true})',
        'movePendingCharacters.has(characterId)',
        'movePendingCharacters.delete(characterId)',
    ):
        assert marker in move_source
    assert 'loadProjects(true)' not in move_source

    patch_source = html.split(
        'function patchProjectTreeAfterCharacterMove(', 1
    )[1].split(
        'function renderCharacterMoveTargets', 1
    )[0]
    assert 'data-project-node=' in html
    assert 'node.outerHTML = html' in patch_source
    assert 'fetch(' not in patch_source


def test_tree_character_rename_reuses_existing_transaction_and_keyboard() -> None:
    '''側欄改名與 F2 都呼叫既有 saveCharacterDisplayName 完整交易。'''
    html = _html()

    for marker in (
        'data-tree-character-rename=',
        'function beginTreeCharacterNameEdit(',
        'const result = await saveCharacterDisplayName(characterId, nextName)',
        'characterButton && event.key === "F2"',
        'event.key === "Enter"',
        'event.key === "Escape"',
        'workspaceContext.selectedCharacterId = renamedCharacter',
        'workspaceContext.lastCharacterByProject[projectId] = renamedCharacter',
    ):
        assert marker in html


def test_character_lifecycle_refreshes_project_tree_and_preserves_context_rules() -> None:
    '''改名、刪除與還原共用 mutation refresh，並依同專案鄰居更新選取。'''
    html = _html()

    refresh_source = html.split(
        'async function refreshAfterCharacterMutation(', 1
    )[1].split(
        'async function restoreCharacterBatch', 1
    )[0]
    delete_source = html.split(
        'async function confirmCharacterDelete()', 1
    )[1].split(
        '\n$("#btn-character-delete-confirm").addEventListener', 1
    )[0]

    assert 'await loadProjects(true)' in refresh_source
    assert 'scheduleWorkspaceContextSave()' in refresh_source
    assert 'projectPeers[projectPeerIndex + 1]' in delete_source
    assert 'projectPeers[projectPeerIndex - 1]' in delete_source
    assert 'workspaceContext.selectedCharacterId === character' in delete_source
