"""驗證全站音訊多選的純狀態、事件隔離與卡片接線契約。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from webui_source import read_webui_html, read_webui_js, read_webui_source


ROOT_DIR = Path(__file__).resolve().parents[1]
SELECTION_JS = ROOT_DIR / "webui" / "static" / "js" / "audio-selection.js"


def _run_model(script: str) -> dict[str, object]:
    """用 Node 執行不依賴瀏覽器的選取模型，避免只靠字串測試。"""
    command = (
        "const {AudioSelectionModel}=require(" + json.dumps(str(SELECTION_JS)) + ");"
        + script
    )
    result = subprocess.run(
        ["node", "-e", command],
        cwd=ROOT_DIR,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(result.stdout)


def test_audio_selection_model_toggles_and_keeps_one_surface_scope() -> None:
    """同一卡片可切換；跨表面時必須先捨棄舊選取。"""
    payload = _run_model(
        """
const model=new AudioSelectionModel();
const first=model.toggle({path:'out/a.wav',scopeId:'voices:A'});
const second=model.toggle({path:'out/b.wav',scopeId:'voices:A'});
const removed=model.toggle({path:'out/a.wav',scopeId:'voices:A'});
const switched=model.toggle({path:'out/c.wav',scopeId:'lines:gallery'});
console.log(JSON.stringify({first,second,removed,switched,paths:model.paths(),scope:model.scopeId}));
"""
    )

    assert payload["first"] == {"status": "selected", "count": 1}
    assert payload["second"] == {"status": "selected", "count": 2}
    assert payload["removed"] == {"status": "deselected", "count": 1}
    assert payload["switched"] == {"status": "selected", "count": 1}
    assert payload["paths"] == ["out/c.wav"]
    assert payload["scope"] == "lines:gallery"


def test_audio_selection_model_rejects_protected_and_reconciles_hidden_cards() -> None:
    """正式參考音不得加入；篩選後只保留仍可見的路徑。"""
    payload = _run_model(
        """
const model=new AudioSelectionModel();
const protectedResult=model.toggle({path:'data/ref.wav',scopeId:'voices:A',protected:true});
model.toggle({path:'out/a.wav',scopeId:'voices:A'});
model.toggle({path:'out/b.wav',scopeId:'voices:A'});
const removed=model.reconcile(['out/b.wav'],'voices:A');
console.log(JSON.stringify({protectedResult,removed,paths:model.paths(),scope:model.scopeId}));
"""
    )

    assert payload["protectedResult"] == {"status": "protected", "count": 0}
    assert payload["removed"] == 1
    assert payload["paths"] == ["out/b.wav"]
    assert payload["scope"] == "voices:A"


def test_ctrl_click_capture_never_reaches_play_seek_or_card_actions() -> None:
    """Ctrl＋左鍵由 capture 階段攔截，不能觸發既有播放與卡片操作。"""
    source = SELECTION_JS.read_text(encoding="utf-8")

    assert 'if (!event.ctrlKey || event.metaKey || event.button !== 0) return;' in source
    assert 'event.preventDefault();' in source
    assert 'event.stopImmediatePropagation();' in source
    assert 'document.addEventListener("click", event =>' in source
    assert '}, true);' in source


def test_all_required_audio_surfaces_publish_selection_metadata() -> None:
    """候選、成品表格、成品畫廊、克隆預覽與精靈都必須接同一 adapter。"""
    javascript = read_webui_js()

    assert 'selectionScope: "lines:gallery"' in javascript
    assert 'selectionScope: `lines:inline:${lineId}`' in javascript
    assert 'scopeId: `voices:candidates:${group.character_id}' in javascript
    assert 'selectionScope: "overview:clone-preview"' in javascript
    assert 'selectionScope: `wizard:candidates:${wizardState.name}`' in javascript
    assert 'selectionScope: `wizard:clone:${wizardState.name}`' in javascript
    assert 'aria-selected="false"' in javascript
    assert '正式音色參考' in javascript


def test_selection_toolbar_and_lifecycle_hooks_are_present() -> None:
    """浮動操作列與跨情境清理規則必須隨入口資產一併交付。"""
    html = read_webui_html()
    source = read_webui_source()

    assert 'id="audio-selection-bar"' in html
    assert '<script src="/static/js/audio-selection.js"></script>' in html
    assert 'if (tab !== currentTab' in source
    assert 'workspaceContext.selectedCharacterId !== character' in source
    assert 'gallery !== $("#lines-table-zone").hidden' in source
    assert 'new MutationObserver' in source
    assert 'if (typeof clearAudioSelection === "function") clearAudioSelection();' in source


def test_batch_trash_ui_has_no_confirmation_and_keeps_reasons_plus_undo() -> None:
    """批次操作直接送出，partial result 同時提供略過原因與可復原 batch。"""
    source = read_webui_source()

    assert 'fetch("/api/audio/trash/batch"' in source
    assert 'JSON.stringify({paths})' in source
    assert 'id="audio-batch-result-dialog"' in source
    assert 'label: "查看原因"' in source
    assert 'dismiss: false' in source
    assert 'label: "復原"' in source
    assert 'async function refreshAfterAudioBatchTrash(payload)' in source
    assert 'const candidateChanged' in source
    assert 'const productionChanged' in source
    assert 'confirm(' not in SELECTION_JS.read_text(encoding="utf-8")
