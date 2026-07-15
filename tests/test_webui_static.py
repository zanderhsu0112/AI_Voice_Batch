'''檢查單檔 Web UI 的離線與通用編輯器契約。'''

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT_DIR / 'webui' / 'index.html'


def test_csv_editor_features_are_embedded() -> None:
    '''通用表格所需能力必須全部留在單檔 HTML。'''
    html = INDEX_HTML.read_text(encoding='utf-8')

    expected_markers = (
        'class CsvEditor',
        'function parseClipboard',
        'data-action="add"',
        'data-action="duplicate"',
        'data-action="delete"',
        'data-action="save"',
        'beforeunload',
        'event.clipboardData',
        'method: "PUT"',
        'showErrors(payload.errors)',
        'const voiceDesignEditor = new CsvEditor',
        'function voiceDesignMetadata',
        'function voiceDesignFilenamePreview',
        'sample 編號；已生成的 wav 不會重新命名',
        'const scriptEditor = new CsvEditor',
        'btn-fill-line-ids',
        'profile-character-options',
        '生成前預估',
        'Phase 3 接上',
        'const profilesEditor = new CsvEditor',
        'data-profile-check',
        '找不到 reference wav',
        '/api/audio?path=',
        '刪除列只會修改 CSV，不會刪除任何 reference wav',
    )
    for marker in expected_markers:
        assert marker in html


def test_webui_keeps_offline_resource_rule() -> None:
    '''前端不得因新增元件而引用外網資源。'''
    html = INDEX_HTML.read_text(encoding='utf-8').lower()

    assert 'cdn' not in html
    assert 'googleapis' not in html
    assert 'http://' not in html
    assert 'https://' not in html
