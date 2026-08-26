'''待辦佇列（逐句暫存決定、右上生成一次執行）的排程與安全行為測試。'''

from __future__ import annotations

import asyncio
import csv
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from pipeline_common import build_production_filename
from production_queue import ProductionQueueStateError, ProductionQueueStore
from production_takes import clear_production_take_history_cache
from webui.app import create_app
from webui.csv_store import CsvStore
from webui.jobs import JobManager
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.services.production_queue import (
    ProductionQueueRequestError,
    ProductionQueueService,
)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    '''以正式資料相同的 utf-8-sig 格式建立隔離 CSV。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _queue_fixture(root: Path) -> None:
    '''建立兩句可生成台詞、對應音色與各自一個既有 take。'''
    _write_csv(
        root / 'data' / 'script.csv',
        ['line_id', 'character_id', 'text', 'emotion', 'take_count'],
        [
            {
                'line_id': 'S01_001',
                'character_id': 'HERO',
                'text': '第一句',
                'emotion': '',
                'take_count': '2',
            },
            {
                'line_id': 'S01_002',
                'character_id': 'HERO',
                'text': '第二句',
                'emotion': '',
                'take_count': '2',
            },
        ],
    )
    _write_csv(
        root / 'data' / 'voice_profiles.csv',
        ['character_id', 'profile_id', 'ref_audio_path', 'ref_text', 'language', 'engine'],
        [
            {
                'character_id': 'HERO',
                'profile_id': 'HERO_P1',
                'ref_audio_path': 'data/ref_audio/hero.wav',
                'ref_text': '參考',
                'language': 'zh',
                'engine': 'qwen3_comfy',
            }
        ],
    )
    reference = root / 'data' / 'ref_audio' / 'hero.wav'
    reference.parent.mkdir(parents=True, exist_ok=True)
    reference.write_bytes(b'RIFF-hero-ref')
    # 檔名一律由生產程式碼產生，避免測試自行拼出與實際規則不符的名稱。
    for line_id in ('S01_001', 'S01_002'):
        line = {'line_id': line_id, 'character_id': 'HERO', 'emotion': ''}
        take = (
            root / 'out' / 'production' / 'HERO' / build_production_filename(line, 1)
        )
        take.parent.mkdir(parents=True, exist_ok=True)
        take.write_bytes(b'RIFF-existing-' + line_id.encode())
    clear_production_take_history_cache()


def _client(root: Path) -> TestClient:
    '''以隔離 root 建立待辦佇列 API 測試客戶端。'''
    return TestClient(
        create_app(
            store=CsvStore(root),
            scanner=AudioScanner(root),
            path_guard=PathSecurity(root),
            manager=JobManager(root),
        )
    )


def test_stage_only_records_intent_and_starts_nothing(tmp_path: Path) -> None:
    '''排入待辦不得啟動任何任務，也不得建立 production batch。'''
    _queue_fixture(tmp_path)
    client = _client(tmp_path)

    response = client.post(
        '/api/production/queue',
        json={
            'line_id': 'S01_001',
            'character_id': 'HERO',
            'mode': 'append',
            'requested_count': 3,
        },
    )

    assert response.status_code == 201
    entry = response.json()['entry']
    assert entry['status'] == 'pending'
    assert entry['mode'] == 'append'
    assert entry['requested_count'] == 3
    # 關鍵不變式：暫存階段完全不碰任務與批次狀態。
    assert client.get('/api/jobs/current').json()['state'] == 'idle'
    assert not (tmp_path / 'data' / 'production_batches.json').exists()


def test_restaging_same_line_overwrites_instead_of_accumulating(tmp_path: Path) -> None:
    '''同一句重新決定要覆寫舊待辦，避免累積互相矛盾的意圖。'''
    _queue_fixture(tmp_path)
    client = _client(tmp_path)
    body = {'line_id': 'S01_001', 'character_id': 'HERO'}

    client.post('/api/production/queue', json={**body, 'mode': 'append', 'requested_count': 3})
    client.post('/api/production/queue', json={**body, 'mode': 'replace', 'requested_count': 5})

    state = client.get('/api/production/queue').json()
    assert state['pending_count'] == 1
    assert state['pending_take_count'] == 5
    assert state['entries'][0]['mode'] == 'replace'


def test_queue_state_reports_pending_totals_for_two_lines(tmp_path: Path) -> None:
    '''佇列現況要能讓前端算出「含 N 句待辦」的按鈕文案。'''
    _queue_fixture(tmp_path)
    client = _client(tmp_path)

    client.post(
        '/api/production/queue',
        json={'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 2},
    )
    client.post(
        '/api/production/queue',
        json={'line_id': 'S01_002', 'character_id': 'HERO', 'mode': 'replace', 'requested_count': 4},
    )

    state = client.get('/api/production/queue').json()
    assert state['pending_count'] == 2
    assert state['pending_take_count'] == 6


def test_stage_rejects_unknown_line_and_missing_profile(tmp_path: Path) -> None:
    '''排入時就要跑完整驗證，避免排到執行時才失敗的待辦。'''
    _queue_fixture(tmp_path)
    client = _client(tmp_path)

    unknown = client.post(
        '/api/production/queue',
        json={'line_id': 'NOPE', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1},
    )
    mismatched = client.post(
        '/api/production/queue',
        json={'line_id': 'S01_001', 'character_id': 'VILLAIN', 'mode': 'append', 'requested_count': 1},
    )
    bad_mode = client.post(
        '/api/production/queue',
        json={'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'delete', 'requested_count': 1},
    )
    bad_count = client.post(
        '/api/production/queue',
        json={'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 0},
    )

    assert unknown.status_code == 404
    assert mismatched.status_code == 422
    assert bad_mode.status_code == 422
    assert bad_count.status_code == 422
    assert client.get('/api/production/queue').json()['pending_count'] == 0


def test_remove_and_clear_only_touch_pending_entries(tmp_path: Path) -> None:
    '''待辦可自由增刪；已交棒給 batch 的項目不得被移除。'''
    _queue_fixture(tmp_path)
    client = _client(tmp_path)
    staged = client.post(
        '/api/production/queue',
        json={'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 2},
    ).json()['entry']

    removed = client.delete(f"/api/production/queue/{staged['entry_id']}")
    assert removed.status_code == 200
    assert client.get('/api/production/queue').json()['pending_count'] == 0

    client.post(
        '/api/production/queue',
        json={'line_id': 'S01_002', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1},
    )
    cleared = client.delete('/api/production/queue')
    assert cleared.json()['removed'] == 1
    assert client.get('/api/production/queue').json()['pending_count'] == 0


def test_store_refuses_to_remove_running_entry(tmp_path: Path) -> None:
    '''已開始執行的待辦不可被撤掉，否則排空掛勾會失去收斂對象。'''
    store = ProductionQueueStore(tmp_path)
    entry = store.stage(
        {'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1}
    )
    store.mark(str(entry['entry_id']), 'running', batch_id='PB_X')

    with pytest.raises(ProductionQueueStateError):
        store.remove(str(entry['entry_id']))


def test_end_run_settles_orphan_running_entry(tmp_path: Path) -> None:
    '''中斷後殘留的 running 必須收斂，否則下一次按生成會被幽靈項目卡住。'''
    store = ProductionQueueStore(tmp_path)
    entry = store.stage(
        {'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1}
    )
    store.begin_run(include_backfill=False)
    store.mark(str(entry['entry_id']), 'running', batch_id='PB_X')

    store.end_run()

    settled = store.read()['entries'][0]
    assert settled['status'] == 'failed'
    assert settled['error']
    assert store.read()['run']['active'] is False


def test_run_starts_first_entry_and_marks_it_running(tmp_path: Path) -> None:
    '''按下生成後只啟動第一筆；其餘維持 pending 等排空掛勾接續。'''
    _queue_fixture(tmp_path)
    store = CsvStore(tmp_path)
    manager = JobManager(tmp_path)
    started: list[tuple[str, dict]] = []

    async def fake_start(job_type, server='', character_id='', options=None):
        '''攔截子程序啟動，只記錄呼叫並回傳假快照。'''
        started.append((job_type, dict(options or {})))
        return {'id': 'job1', 'type': job_type, 'state': 'running'}

    manager.start = fake_start  # type: ignore[assignment]
    service = ProductionQueueService(store=store, manager=manager)
    for line_id in ('S01_001', 'S01_002'):
        service.stage(
            {
                'line_id': line_id,
                'character_id': 'HERO',
                'mode': 'append',
                'requested_count': 1,
            }
        )

    asyncio.run(service.run({'server': '127.0.0.1:8188', 'include_backfill': True}))

    assert len(started) == 1
    assert started[0][1]['generation_mode'] == 'append_batch'
    assert started[0][1]['line_id'] == 'S01_001'
    state = service.state()
    statuses = {entry['line_id']: entry['status'] for entry in state['entries']}
    assert statuses == {'S01_001': 'running', 'S01_002': 'pending'}
    assert state['run']['active'] is True


def test_advance_runs_next_entry_then_backfill_then_ends(tmp_path: Path) -> None:
    '''排空順序：待辦逐筆 → 補缺 job → 結束本輪，且補缺只跑一次。'''
    _queue_fixture(tmp_path)
    manager = JobManager(tmp_path)
    started: list[dict] = []

    async def fake_start(job_type, server='', character_id='', options=None):
        '''記錄每次啟動的 options，用來斷言排空順序。'''
        started.append(dict(options or {}))
        return {'id': f'job{len(started)}', 'type': job_type, 'state': 'running'}

    manager.start = fake_start  # type: ignore[assignment]
    service = ProductionQueueService(store=CsvStore(tmp_path), manager=manager)
    for line_id in ('S01_001', 'S01_002'):
        service.stage(
            {
                'line_id': line_id,
                'character_id': 'HERO',
                'mode': 'append',
                'requested_count': 1,
            }
        )

    async def drive() -> None:
        '''模擬每個任務成功結束後由排空掛勾接續。'''
        await service.run({'server': '', 'include_backfill': True})
        for _ in range(3):
            running = service.queue_store.running_entry()
            settled = {
                'state': 'done',
                'batch_id': str((running or {}).get('batch_id') or ''),
                'generation_mode': 'append_batch' if running else 'queue_backfill',
            }
            await service.advance(settled)

    asyncio.run(drive())

    modes = [item.get('generation_mode') for item in started]
    assert modes == ['append_batch', 'append_batch', 'queue_backfill']
    state = service.state()
    assert [entry['status'] for entry in state['entries']] == ['done', 'done']
    assert state['run']['active'] is False


def test_failed_entry_does_not_stop_the_rest_of_the_queue(tmp_path: Path) -> None:
    '''單句排不動時標記原因並續跑下一句，不得中斷整輪。'''
    _queue_fixture(tmp_path)
    manager = JobManager(tmp_path)
    started: list[dict] = []

    async def fake_start(job_type, server='', character_id='', options=None):
        '''只記錄啟動，讓失敗來自 batch 建立階段而非任務本身。'''
        started.append(dict(options or {}))
        return {'id': 'job', 'type': job_type, 'state': 'running'}

    manager.start = fake_start  # type: ignore[assignment]
    service = ProductionQueueService(store=CsvStore(tmp_path), manager=manager)
    service.stage(
        {'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1}
    )
    service.stage(
        {'line_id': 'S01_002', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1}
    )
    # 讓第一句在執行時才失敗：抽掉它唯一的既有 take，append 便無 take 可延續。
    doomed = build_production_filename(
        {'line_id': 'S01_001', 'character_id': 'HERO', 'emotion': ''}, 1
    )
    (tmp_path / 'out' / 'production' / 'HERO' / doomed).unlink()
    clear_production_take_history_cache()

    asyncio.run(service.run({'server': '', 'include_backfill': False}))

    statuses = {entry['line_id']: entry['status'] for entry in service.state()['entries']}
    assert statuses['S01_001'] == 'skipped'
    assert statuses['S01_002'] == 'running'
    assert len(started) == 1
    assert started[0]['line_id'] == 'S01_002'


def test_create_app_wires_the_drain_hook_onto_the_job_manager(tmp_path: Path) -> None:
    '''掛勾接線本身要有測試：沒接上的話「一次全部生成」只會跑第一句就停。'''
    _queue_fixture(tmp_path)
    manager = JobManager(tmp_path)
    started: list[dict] = []

    async def fake_start(job_type, server='', character_id='', options=None):
        '''攔截啟動，讓測試不需真的跑子程序。'''
        started.append(dict(options or {}))
        return {'id': f'job{len(started)}', 'type': job_type, 'state': 'running'}

    manager.start = fake_start  # type: ignore[assignment]
    create_app(
        store=CsvStore(tmp_path),
        scanner=AudioScanner(tmp_path),
        path_guard=PathSecurity(tmp_path),
        manager=manager,
    )

    assert callable(manager.on_settled)

    service = ProductionQueueService(store=CsvStore(tmp_path), manager=manager)
    for line_id in ('S01_001', 'S01_002'):
        service.stage(
            {
                'line_id': line_id,
                'character_id': 'HERO',
                'mode': 'append',
                'requested_count': 1,
            }
        )

    async def drive() -> None:
        '''第一句由 run 啟動，第二句必須由掛勾自動接上。'''
        await service.run({'server': '', 'include_backfill': False})
        running = service.queue_store.running_entry()
        await manager.on_settled(
            {
                'state': 'done',
                'batch_id': str((running or {}).get('batch_id') or ''),
                'generation_mode': 'append_batch',
            }
        )

    asyncio.run(drive())

    assert [item['line_id'] for item in started] == ['S01_001', 'S01_002']


def test_run_rejects_when_a_job_is_already_active(tmp_path: Path) -> None:
    '''全站單任務語意不變：已有任務執行中時不得再啟動一輪。'''
    _queue_fixture(tmp_path)
    manager = JobManager(tmp_path)
    manager._job['state'] = 'running'
    service = ProductionQueueService(store=CsvStore(tmp_path), manager=manager)
    service.stage(
        {'line_id': 'S01_001', 'character_id': 'HERO', 'mode': 'append', 'requested_count': 1}
    )

    with pytest.raises(ProductionQueueRequestError) as error:
        asyncio.run(service.run({'server': ''}))

    assert error.value.status_code == 409
