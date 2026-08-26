'''儲存盤點、快取安全與 API 錯誤紀律測試。'''

from __future__ import annotations

import csv
import hashlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.storage import StorageReporter


def _write_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
) -> None:
    '''以正式資料相同的 utf-8-sig 格式建立隔離 CSV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_file(root: Path, relative: str, content: bytes) -> Path:
    '''建立隔離檔案並回傳路徑。'''
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    '''記錄目前所有檔案大小與 SHA-256，供唯讀前後比對。'''
    result: dict[str, tuple[int, str]] = {}
    for path in sorted(item for item in root.rglob('*') if item.is_file()):
        content = path.read_bytes()
        result[path.relative_to(root).as_posix()] = (
            len(content),
            hashlib.sha256(content).hexdigest(),
        )
    return result


def _storage_fixture(root: Path) -> None:
    '''建立使用中、未選用、挑選中與孤兒音訊的最小資料樹。'''
    _write_csv(
        root / 'data' / 'voice_selection.csv',
        ['character_id', 'selected_candidate_path'],
        [
            {
                'character_id': 'HERO',
                'selected_candidate_path':
                    'out/voice_design_candidates/HERO/selected.wav',
            }
        ],
    )
    _write_csv(
        root / 'data' / 'voice_profiles.csv',
        ['character_id', 'ref_audio_path'],
        [
            {
                'character_id': 'HERO',
                'ref_audio_path':
                    'out/voice_design_candidates/HERO/selected.wav',
            },
            {
                'character_id': 'CLONE',
                'ref_audio_path': 'data/ref_audio/referenced.wav',
            },
        ],
    )
    _write_file(
        root,
        'out/voice_design_candidates/HERO/selected.wav',
        b'RIFF-selected',
    )
    _write_file(
        root,
        'out/voice_design_candidates/HERO/unused.wav',
        b'RIFF-unused-longer',
    )
    _write_file(
        root,
        'out/voice_design_candidates/PENDING/choice.wav',
        b'RIFF-pending',
    )
    _write_file(root, 'data/ref_audio/referenced.wav', b'RIFF-ref')
    _write_file(
        root,
        'data/ref_audio/OLD_HERO_1234abcd.wav',
        b'RIFF-orphan',
    )
    _write_file(root, 'out/production/HERO/line_take01.wav', b'RIFF-take')


def _client(root: Path) -> TestClient:
    '''以隔離 root 建立 storage API 測試客戶端。'''
    scanner = AudioScanner(root)
    return TestClient(
        create_app(
            store=CsvStore(root),
            scanner=scanner,
            path_guard=PathSecurity(root),
            manager=JobManager(root),
        )
    )


def test_report_is_read_only_and_classifies_protected_audio(
    tmp_path: Path,
) -> None:
    '''盤點不得改檔，且使用中／挑選中／被引用音訊不得算可回收。'''
    _storage_fixture(tmp_path)
    before = _snapshot(tmp_path)

    report = StorageReporter(tmp_path).report()

    assert _snapshot(tmp_path) == before
    categories = {item['key']: item for item in report['categories']}
    candidates = categories['candidates']['detail']
    assert candidates['total_count'] == 3
    assert candidates['protected_count'] == 1
    assert candidates['reclaimable_count'] == 1
    assert candidates['pending_count'] == 1
    assert candidates['reclaimable_bytes'] == len(b'RIFF-unused-longer')
    refs = categories['orphan_refs']['detail']
    assert refs['referenced_count'] == 1
    assert refs['orphan_count'] == 1
    assert refs['orphans'][0]['path'] == 'data/ref_audio/OLD_HERO_1234abcd.wav'
    assert refs['orphans'][0]['character_hint'] == 'OLD_HERO'
    assert categories['production']['reclaimable_bytes'] == 0


def test_clear_caches_removes_only_regenerable_non_audio(
    tmp_path: Path,
) -> None:
    '''快取目錄若混入音訊必須整批跳過，其餘可再生檔才可移除。'''
    removable = _write_file(
        tmp_path,
        'safe/__pycache__/module.pyc',
        b'python-cache',
    )
    hash_cache = _write_file(
        tmp_path,
        'logs/.hash_cache.json',
        b'{}',
    )
    scan_cache = _write_file(
        tmp_path,
        'logs/.scan_cache.json',
        b'{"version": 1, "files": {}}',
    )
    protected_audio = _write_file(
        tmp_path,
        'blocked/__pycache__/unexpected.wav',
        b'RIFF-protected',
    )
    audio_hash = hashlib.sha256(protected_audio.read_bytes()).hexdigest()

    result = StorageReporter(tmp_path).clear_caches()

    assert not removable.exists()
    assert not hash_cache.exists()
    assert not scan_cache.exists()
    assert protected_audio.exists()
    assert hashlib.sha256(protected_audio.read_bytes()).hexdigest() == audio_hash
    assert result['removed_files'] == 3
    assert len(result['errors']) == 1
    assert '內含非預期音訊，已跳過' in result['errors'][0]


def test_storage_report_api_uses_injected_root_and_stays_read_only(
    tmp_path: Path,
) -> None:
    '''API 必須使用注入的專案根目錄，並維持 report 唯讀。'''
    _storage_fixture(tmp_path)
    before = _snapshot(tmp_path)

    response = _client(tmp_path).get('/api/storage/report')

    assert response.status_code == 200
    assert response.json()['root_dir'] == str(tmp_path.resolve())
    assert _snapshot(tmp_path) == before


def test_storage_report_failure_writes_errors_csv(
    tmp_path: Path,
    monkeypatch,
) -> None:
    '''盤點失敗須回 500，並追加到隔離 root 的 logs/errors.csv。'''
    _storage_fixture(tmp_path)

    def fail_report(_reporter: StorageReporter) -> dict:
        '''模擬底層檔案系統拒絕盤點。'''
        raise OSError('report denied')

    monkeypatch.setattr(StorageReporter, 'report', fail_report)

    response = _client(tmp_path).get('/api/storage/report')

    assert response.status_code == 500
    assert response.json()['message'] == '儲存盤點失敗：report denied'
    errors = (tmp_path / 'logs' / 'errors.csv').read_text(
        encoding='utf-8-sig'
    )
    assert 'stage' in errors
    assert '儲存盤點失敗：report denied' in errors


def test_storage_cache_partial_failure_writes_errors_csv(
    tmp_path: Path,
    monkeypatch,
) -> None:
    '''快取清理部分失敗仍回統計，但不可只在回應中靜默帶過。'''

    def partial_failure(_reporter: StorageReporter) -> dict:
        '''模擬一個快取目標清理失敗。'''
        return {
            'removed_files': 1,
            'freed_bytes': 10,
            'errors': ['cache denied'],
        }

    monkeypatch.setattr(StorageReporter, 'clear_caches', partial_failure)

    response = _client(tmp_path).post('/api/storage/reclaim/caches')

    assert response.status_code == 200
    assert response.json()['errors'] == ['cache denied']
    errors = (tmp_path / 'logs' / 'errors.csv').read_text(
        encoding='utf-8-sig'
    )
    assert '清理快取部分失敗：cache denied' in errors


def test_storage_reclaim_rejects_invalid_character_ids_without_changes(
    tmp_path: Path,
) -> None:
    '''候選回收只接受字串陣列，錯誤 payload 不得搬動任何檔案。'''
    _storage_fixture(tmp_path)
    before = _snapshot(tmp_path)

    response = _client(tmp_path).post(
        '/api/storage/reclaim/candidates',
        json={'character_ids': 'HERO'},
    )

    assert response.status_code == 422
    assert response.json()['message'] == 'character_ids 必須是字串陣列'
    assert _snapshot(tmp_path) == before


def test_storage_orphan_ref_reclaim_moves_only_orphan_and_can_restore(
    tmp_path: Path,
) -> None:
    '''B4 公開 API 只回收孤兒 ref，引用中檔案須受保護且整批可還原。'''
    _storage_fixture(tmp_path)
    client = _client(tmp_path)
    referenced = tmp_path / 'data' / 'ref_audio' / 'referenced.wav'
    orphan = tmp_path / 'data' / 'ref_audio' / 'OLD_HERO_1234abcd.wav'
    referenced_hash = hashlib.sha256(referenced.read_bytes()).hexdigest()
    orphan_content = orphan.read_bytes()
    preview = client.get('/api/storage/report').json()
    preview_category = next(
        item for item in preview['categories']
        if item['key'] == 'orphan_refs'
    )
    preview_paths = [
        item['path'] for item in preview_category['detail']['orphans']
    ]
    late_orphan = _write_file(
        tmp_path,
        'data/ref_audio/LATE_87654321.wav',
        b'RIFF-late',
    )

    response = client.post(
        '/api/storage/reclaim/orphan-refs',
        json={'paths': preview_paths},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['moved'] == 1
    assert payload['batch_id']
    assert referenced.is_file()
    assert hashlib.sha256(referenced.read_bytes()).hexdigest() == referenced_hash
    assert not orphan.exists()
    assert late_orphan.is_file()

    trash = client.get('/api/trash').json()
    batch = next(
        item for item in trash['batches']
        if item['batch_id'] == payload['batch_id']
    )
    assert [item['source_path'] for item in batch['files']] == [
        'data/ref_audio/OLD_HERO_1234abcd.wav'
    ]

    restored = client.post(f"/api/trash/{payload['batch_id']}/restore")

    assert restored.status_code == 200
    assert orphan.read_bytes() == orphan_content
    assert hashlib.sha256(referenced.read_bytes()).hexdigest() == referenced_hash
    playable = client.get(
        '/api/audio',
        params={'path': 'data/ref_audio/OLD_HERO_1234abcd.wav'},
    )
    assert playable.status_code == 200
    assert playable.content == orphan_content


def test_storage_orphan_ref_reclaim_rejects_invalid_preview_paths(
    tmp_path: Path,
) -> None:
    '''B4 確認 payload 必須是路徑陣列，格式錯誤時不得移動檔案。'''
    _storage_fixture(tmp_path)
    before = _snapshot(tmp_path)

    response = _client(tmp_path).post(
        '/api/storage/reclaim/orphan-refs',
        json={'paths': 'data/ref_audio/OLD_HERO_1234abcd.wav'},
    )

    assert response.status_code == 422
    assert response.json()['message'] == 'paths 必須是非空路徑字串陣列'
    assert _snapshot(tmp_path) == before


def test_storage_orphan_ref_reclaim_failure_writes_errors_csv(
    tmp_path: Path,
    monkeypatch,
) -> None:
    '''B4 掃描遇到 CSV 解碼錯誤時必須回 500 並寫入隔離 errors.csv。'''
    _storage_fixture(tmp_path)

    def fail_reclaim(_reporter: StorageReporter, _trash, *, paths=None) -> dict:
        '''模擬 voice_profiles.csv 無法解碼。'''
        raise UnicodeError('profile decode failed')

    monkeypatch.setattr(StorageReporter, 'reclaim_orphan_refs', fail_reclaim)

    response = _client(tmp_path).post(
        '/api/storage/reclaim/orphan-refs',
        json={'paths': ['data/ref_audio/OLD_HERO_1234abcd.wav']},
    )

    assert response.status_code == 500
    assert response.json()['message'] == '回收孤兒參考音檔失敗：profile decode failed'
    errors = (tmp_path / 'logs' / 'errors.csv').read_text(
        encoding='utf-8-sig'
    )
    assert '回收孤兒參考音檔失敗：profile decode failed' in errors


# ---- 測試工作區 .tmp 輪替 ----


def _test_workspace_fixture(root: Path, names: list[str]) -> None:
    '''建立 .tmp 快照，依 names 順序給遞增 mtime（越後面越新）。

    每份都放一個 wav，重現真實情況：.tmp 內含測試執行期產生的合成音訊。
    '''
    base = root / '.tmp'
    for index, name in enumerate(names):
        _write_file(base, f'{name}/case0/out.wav', b'RIFF-tmp-' + name.encode())
        _write_file(base, f'{name}/case0/data.csv', b'a,b\n1,2\n')
        stamp = 1_700_000_000 + index * 60
        os.utime(base / name, (stamp, stamp))


def test_prune_test_workspace_keeps_newest_snapshots_only(
    tmp_path: Path,
) -> None:
    '''輪替後只留最近 keep 份（依 mtime 由新到舊），其餘整份移除。'''
    _test_workspace_fixture(tmp_path, ['oldest', 'middle', 'newer', 'newest'])

    result = StorageReporter(tmp_path).prune_test_workspace(keep=2)

    assert result['removed_dirs'] == 2
    assert result['removed_files'] == 4
    assert result['errors'] == []
    remaining = sorted(item.name for item in (tmp_path / '.tmp').iterdir())
    assert remaining == ['newer', 'newest']


def test_prune_test_workspace_refuses_workspace_outside_root(
    tmp_path: Path,
) -> None:
    '''守門：測試工作區不在專案根目錄下時必須拒絕，不得擴大刪除範圍。

    這道斷言是 AGENTS.md 紅線例外的護欄——例外只授權 .tmp/，
    任何把它指向 out/、data/ 的嘗試都必須失敗。
    '''
    root = tmp_path / 'project'
    root.mkdir()
    outside = tmp_path / 'elsewhere'
    _write_file(outside, 'snapshot/keepme.wav', b'RIFF-must-survive')

    reporter = StorageReporter(root)
    reporter.test_workspace_dir = outside

    with pytest.raises(ValueError):
        reporter.prune_test_workspace(keep=0)
    assert (outside / 'snapshot' / 'keepme.wav').read_bytes() == b'RIFF-must-survive'


def test_report_lists_test_workspace_and_excludes_retained_snapshots(
    tmp_path: Path,
) -> None:
    '''盤點須列出 .tmp 分類，且保留份數不得算進可回收。'''
    _storage_fixture(tmp_path)
    _test_workspace_fixture(tmp_path, ['old', 'new'])
    before = _snapshot(tmp_path)

    report = StorageReporter(tmp_path).report()

    assert _snapshot(tmp_path) == before
    workspace = {item['key']: item for item in report['categories']}['test_workspace']
    detail = workspace['detail']
    assert detail['snapshot_count'] == 2
    assert detail['retained_count'] == 2
    assert detail['reclaimable_count'] == 0
    assert workspace['reclaimable_bytes'] == 0
    assert [item['name'] for item in detail['snapshots']] == ['new', 'old']


def test_cache_targets_skip_test_workspace(tmp_path: Path) -> None:
    '''.tmp 內的 __pycache__ 不得被當成可清快取。

    未剪枝時 clear_caches() 會走進測試快照，撞上測試刻意植入的音訊防呆素材
    並把它們寫成 errors.csv 假警報（實際發生過 4 次）。
    '''
    _write_file(tmp_path, 'src/__pycache__/real.pyc', b'real-cache')
    _write_file(tmp_path, '.tmp/snap/case0/__pycache__/inner.pyc', b'tmp-cache')

    targets, _bytes, _count = StorageReporter(tmp_path)._cache_targets()

    relative = {Path(item).relative_to(tmp_path).as_posix() for item in targets}
    assert 'src/__pycache__' in relative
    assert not any(item.startswith('.tmp/') for item in relative)


def test_storage_reclaim_test_workspace_endpoint_prunes_and_validates(
    tmp_path: Path,
) -> None:
    '''端點須刪除超額快照，並擋下非法 keep 值。'''
    _storage_fixture(tmp_path)
    _test_workspace_fixture(tmp_path, ['old', 'new'])
    client = _client(tmp_path)

    rejected = client.post(
        '/api/storage/reclaim/test-workspace', json={'keep': -1}
    )
    assert rejected.status_code == 422
    assert sorted(item.name for item in (tmp_path / '.tmp').iterdir()) == ['new', 'old']

    response = client.post(
        '/api/storage/reclaim/test-workspace', json={'keep': 1}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['removed_dirs'] == 1
    assert payload['kept_dirs'] == 1
    assert [item.name for item in (tmp_path / '.tmp').iterdir()] == ['new']
