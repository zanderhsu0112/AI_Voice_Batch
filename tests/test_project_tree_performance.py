'''驗證 100 角色資料量與收合專案的渲染成本。'''

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from webui.projects import ProjectStore


ROOT_DIR = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT_DIR / 'webui' / 'index.html'


def test_tree_summary_handles_one_hundred_characters_without_audio_scan(
    tmp_path: Path,
) -> None:
    '''已提供角色摘要時，100 角色樹只讀 projects JSON，不碰任何音訊內容。'''
    characters = [f'ROLE_{index:03d}' for index in range(100)]
    path = tmp_path / 'data' / 'projects.json'
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                'version': 1,
                'projects': [
                    {
                        'project_id': 'proj_large',
                        'name': '大型專案',
                        'archived': False,
                        'sort_order': 10,
                        'character_ids': characters,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    summaries = [
        {
            'character_id': character,
            'profile_ref_exists': index % 2 == 0,
            'script_take_total': 2,
            'production_completed': index % 3,
        }
        for index, character in enumerate(characters)
    ]

    started = time.perf_counter()
    payload = ProjectStore(tmp_path).tree_summary(characters, summaries)
    elapsed = time.perf_counter() - started

    assert elapsed < 2
    assert payload['projects'][0]['character_count'] == 100
    assert len(payload['characters']) == 100
    assert payload['unassigned_character_ids'] == []


def test_collapsed_project_does_not_render_one_hundred_character_rows() -> None:
    '''收合專案只能輸出專案列；展開後才建立 100 個角色子列。'''
    html = INDEX_HTML.read_text(encoding='utf-8')
    source = html.split(
        'function projectTreeProjectHtml(', 1
    )[1].split(
        '\nfunction projectTreeVirtualHtml', 1
    )[0]
    function_source = 'function projectTreeProjectHtml(' + source
    node_source = f'''
const items = Array.from({{length: 100}}, (_, index) => ({{
  character_id: `ROLE_${{String(index).padStart(3, "0")}}`,
  project_id: "proj_large",
}}));
const byId = new Map(items.map(item => [item.character_id, item]));
const workspaceContext = {{
  expandedProjectIds: new Set(),
  selectedProjectId: "__all__",
  selectedCharacterId: "",
}};
let renderedCharacters = 0;
function workspaceCharacterItem(characterId) {{ return byId.get(characterId) || null; }}
function characterDisplayName(characterId) {{ return characterId; }}
function escapeAttr(value) {{ return String(value); }}
function escapeHtml(value) {{ return String(value); }}
function projectTreeCharacterHtml(item) {{
  renderedCharacters += 1;
  return `<span data-character="${{item.character_id}}"></span>`;
}}
{function_source}
const project = {{
  project_id: "proj_large",
  name: "大型專案",
  archived: false,
  character_count: 100,
  pending_character_count: 50,
  character_ids: items.map(item => item.character_id),
}};
const started = Date.now();
const collapsed = projectTreeProjectHtml(project, "", false);
const collapsedCount = renderedCharacters;
workspaceContext.expandedProjectIds.add("proj_large");
const expanded = projectTreeProjectHtml(project, "", false);
const elapsed = Date.now() - started;
process.stdout.write(JSON.stringify({{
  collapsedCount,
  expandedCount: renderedCharacters,
  collapsedHasGroup: collapsed.includes('role="group"'),
  expandedHasLast: expanded.includes('ROLE_099'),
  elapsed,
}}));
'''
    result = subprocess.run(
        ['node', '-'],
        input=node_source,
        text=True,
        encoding='utf-8',
        capture_output=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload['collapsedCount'] == 0
    assert payload['expandedCount'] == 100
    assert payload['collapsedHasGroup'] is False
    assert payload['expandedHasLast'] is True
    assert payload['elapsed'] < 1000
