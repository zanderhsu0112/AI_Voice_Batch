"""驗證全站音訊多選的純狀態、事件隔離與卡片接線契約。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from webui_source import read_webui_html, read_webui_js, read_webui_source


ROOT_DIR = Path(__file__).resolve().parents[1]
SELECTION_JS = ROOT_DIR / "webui" / "static" / "js" / "audio-selection.js"
VOICE_WORKSPACE_JS = ROOT_DIR / "webui" / "static" / "js" / "voice-workspace.js"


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


def test_ctrl_pointer_capture_never_reaches_play_seek_or_card_actions() -> None:
    """Ctrl＋左鍵須從 pointer capture 攔截，並保留不重複切換的 click fallback。"""
    source = SELECTION_JS.read_text(encoding="utf-8")

    assert 'if (!event.ctrlKey || event.metaKey || event.button !== 0) return;' in source
    assert 'event.preventDefault();' in source
    assert 'event.stopImmediatePropagation();' in source
    assert 'document.addEventListener("pointerdown", event =>' in source
    assert 'document.addEventListener("click", event =>' in source
    assert "pointerSelectionGesture?.path === path" in source
    assert '}, true);' in source


def test_ctrl_pointerdown_on_waveform_selects_before_seek_can_suppress_click() -> None:
    """Ctrl 點波形時須在 seek 的 pointerdown 之前選取，不能依賴可能不送出的 click。"""
    voice_source = VOICE_WORKSPACE_JS.read_text(encoding="utf-8")
    start = voice_source.index('document.addEventListener("pointerdown", event => {')
    end = voice_source.index('document.addEventListener("pointermove", event => {', start)
    pointerdown_source = voice_source[start:end]
    harness = r'''
const listeners = new Map();
function eventTarget() {
  return {
    dataset: {seekPath: "out/production/角色甲/L001_take1.wav"},
    closest(selector) {
      if (selector === ".waveform-shell") return shell;
      if (selector === "[data-audio-selectable='true']") return card;
      return null;
    },
  };
}
const classes = new Set();
const card = {
  dataset: {
    audioSelectionPath: "out/production/角色甲/L001_take1.wav",
    audioKind: "production",
    audioCharacterId: "角色甲",
    audioLineId: "L001",
    audioSelectionScope: "lines:gallery",
    audioProtected: "false",
  },
  hidden: false,
  classList: {
    toggle(name, enabled) { if (enabled) classes.add(name); else classes.delete(name); },
    contains(name) { return classes.has(name); },
  },
  setAttribute() {},
  closest(selector) { return selector === "[hidden]" ? null : card; },
};
const shell = {
  dataset: {seekPath: card.dataset.audioSelectionPath},
  classList: {add() {}, remove() {}},
  setPointerCapture() {},
};
const bar = {hidden: true};
const countHost = {textContent: ""};
const trashButton = {textContent: "", disabled: false};
global.document = {
  body: {},
  addEventListener(type, listener, capture = false) {
    if (!listeners.has(type)) listeners.set(type, []);
    listeners.get(type).push({listener, capture});
  },
  querySelectorAll(selector) {
    return selector.includes("data-audio-selectable") ? [card] : [];
  },
  querySelector(selector) {
    if (selector === "#audio-selection-bar") return bar;
    if (selector === "#audio-selection-count") return countHost;
    if (selector === "#btn-audio-selection-trash") return trashButton;
    return null;
  },
};
global.profileRefPaths = new Map();
global.escapeAttr = value => String(value);
global.toast = () => {};
global.CSS = {escape: value => String(value)};
global.MutationObserver = class { observe() {} };
global.HTMLDialogElement = class {};
let seekCalls = 0;
function seekAuditionFromPointer() { seekCalls += 1; }

require(SELECTION_PATH);
POINTERDOWN_SOURCE

function dispatch(type, init) {
  const event = {
    ...init,
    defaultPrevented: false,
    immediateStopped: false,
    preventDefault() { this.defaultPrevented = true; },
    stopImmediatePropagation() { this.immediateStopped = true; },
  };
  for (const {listener} of listeners.get(type) || []) {
    listener(event);
    if (event.immediateStopped) break;
  }
  return event;
}

const pointer = dispatch("pointerdown", {
  target: eventTarget(), ctrlKey: true, metaKey: false, button: 0, pointerId: 1,
});
// 瀏覽器可在 pointerdown 被取消時省略相容 click；這正是實機失效路徑。
if (!pointer.defaultPrevented) {
  dispatch("click", {target: eventTarget(), ctrlKey: true, metaKey: false, button: 0});
}
if (!card.classList.contains("audio-multi-selected")) {
  throw new Error("Ctrl 點波形後沒有加入多選");
}
if (seekCalls !== 0) throw new Error("Ctrl 多選仍觸發了波形 seek");

// 即使瀏覽器仍送出相容 click，同一 pointer 手勢也只能切換一次。
const secondPointer = dispatch("pointerdown", {
  target: eventTarget(), ctrlKey: true, metaKey: false, button: 0, pointerId: 2,
});
dispatch("click", {target: eventTarget(), ctrlKey: true, metaKey: false, button: 0});
if (card.classList.contains("audio-multi-selected")) {
  throw new Error("同一手勢被 pointerdown 與 click 重複切換");
}
if (!secondPointer.defaultPrevented || seekCalls !== 0) {
  throw new Error("第二次 Ctrl 多選未完整攔截既有互動");
}
'''
    script = harness.replace("SELECTION_PATH", json.dumps(str(SELECTION_JS))).replace(
        "POINTERDOWN_SOURCE",
        pointerdown_source,
    )
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT_DIR,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert result.returncode == 0, result.stderr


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
