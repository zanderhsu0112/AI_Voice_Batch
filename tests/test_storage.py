'''儲存盤點、快取安全與 API 錯誤紀律測試。'''

from __future__ import annotations

import csv
import hashlib
import sys
from pathlib import Path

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
    _write_file(root, 'data/ref_audio/orphan.wav', b'RIFF-orphan')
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
    assert refs['orphans'][0]['path'] == 'data/ref_audio/orphan.wav'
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
