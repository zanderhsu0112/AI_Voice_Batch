'''驗證專案工作樹範圍已貫穿總覽、音色、台詞、畫廊與生成任務。'''

from __future__ import annotations

import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import character_flow_status
from webui.csv_store import CsvStore


INDEX_HTML = ROOT_DIR / 'webui' / 'index.html'


def test_project_scope_is_shared_by_all_primary_workspaces() -> None:
    '''各主工作區必須取用同一份專案／角色上下文，不另存第二份選取狀態。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

    expected_markers = (
        'function workspaceProjectCharacterIds',
        'function workspaceActiveCharacterIds',
        'function applyWorkspaceContextToSurfaces',
        'function renderOverviewWorkspace',
        'function renderProjectFlow',
        'id="btn-overview-card"',
        'id="btn-overview-list"',
        '<th>角色</th><th>階段</th><th>候選</th><th>台詞</th><th>完成</th><th>下一步</th><th>動作</th>',
        'overview_view_mode',
        'rowFilter: row =>',
        'emptyFilterMessage: "目前專案／角色還沒有台詞',
        'new Set(workspaceActiveCharacterIds())',
        'function scopedProductionPlanPayload',
        'function filteredGalleryRows',
        'function refreshProductionCharacterFilter',
        '{character_ids: workspaceActiveCharacterIds()}',
        'id="btn-lines-project-all"',
        'class="panel audition-sidebar" hidden aria-hidden="true"',
        '.audition-sidebar {\n    display: none',
    )
    for marker in expected_markers:
        assert marker in html


def test_flow_summary_exposes_script_line_count(tmp_path: Path) -> None:
    '''角色清單的台詞欄應使用後端真實句數，而不是拿 take 數代替。'''
    store = CsvStore(tmp_path)
    store.write(
        'voice_design',
        [
            {
                'voice_id': '1',
                'character_id': 'AKI',
                'voice_design_prompt': '清楚',
                'audition_text': '試聽',
                'audition_count': '1',
            },
        ],
    )
    store.write(
        'script',
        [
            {
                'line_id': 'L1',
                'character_id': 'AKI',
                'text': '第一句',
                'emotion': '',
                'take_count': '2',
            },
            {
                'line_id': 'L2',
                'character_id': 'AKI',
                'text': '第二句',
                'emotion': '',
                'take_count': '3',
            },
        ],
    )

    summary = character_flow_status(tmp_path, store)

    assert summary[0]['character_id'] == 'AKI'
    assert summary[0]['script_line_count'] == 2
    assert summary[0]['script_take_total'] == 5


def test_two_stage_cli_accepts_repeated_character_scope() -> None:
    '''兩階段 CLI 僅新增角色 ID 篩選參數，不接收 project 物件。'''
    for filename in ('batch_voice_design.py', 'batch_generate_from_profile.py'):
        source = (ROOT_DIR / 'src' / filename).read_text(encoding='utf-8')
        assert '"--character-id"' in source
        assert 'action="append"' in source
        assert 'selected_characters = set(scoped_character_ids)' in source
        assert '--project' not in source
