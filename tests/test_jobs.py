'''驗證單一任務併發、逐行串流、進度解析、取消與 API。'''

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.app import create_app
from webui.jobs import JobConflictError, JobManager, ProtectedOutputExistsError


def _python_command(source: str) -> list[str]:
    '''建立不經 shell 的短命 Python 測試子行程。'''
    return [sys.executable, '-u', '-c', source]


def test_default_commands_use_unbuffered_mode_and_progress_flag(tmp_path: Path) -> None:
    '''六種命令都需使用 python -u，兩階段任務另帶 progress-json。'''
    manager = JobManager(tmp_path)

    voice = manager._default_command('voice_design', '127.0.0.1:8188')
    production = manager._default_command('production', '')
    review = manager._default_command('review', '')
    smoke = manager._default_command('test_one_line', '')
    v1 = manager._default_command('v1', '')
    v2 = manager._default_command('v2', '127.0.0.1:8188')

    assert voice[:2] == [sys.executable, '-u']
    assert '--progress-json' in voice
    assert voice[-2:] == ['--server', '127.0.0.1:8188']
    assert '--progress-json' in production
    assert review[-1] == 'review'
    assert smoke[-1].endswith('test_one_line.py')
    assert v1[-1].endswith('batch_generate.py')
    assert v2[-3].endswith('batch_generate_comfy.py')
    assert v2[-2:] == ['--server', '127.0.0.1:8188']


def test_smoke_job_never_overwrites_existing_wav(tmp_path: Path) -> None:
    '''冒煙輸出已存在時必須拒絕啟動，保留原始位元內容。'''
    output = tmp_path / 'out' / 'test_one_line.wav'
    output.parent.mkdir(parents=True)
    output.write_bytes(b'original-wav')
    manager = JobManager(tmp_path)

    async def scenario() -> None:
        '''確認保護錯誤在建立子行程前發生。'''
        try:
            await manager.start('test_one_line')
        except ProtectedOutputExistsError as error:
            assert '避免覆蓋' in str(error)
        else:
            raise AssertionError('既存冒煙 wav 不應允許啟動')

    asyncio.run(scenario())
    assert output.read_bytes() == b'original-wav'


def test_job_streams_progress_keeps_ring_and_rejects_concurrency(tmp_path: Path) -> None:
    '''合法 progress 不進 log，非法 progress 留作日誌，活動中拒絕第二任務。'''
    source = (
        "import json,time\n"
        "print('first',flush=True)\n"
        "print('@@PROGRESS '+json.dumps({'event':'run_start','total':1}),flush=True)\n"
        "print('second',flush=True)\n"
        "print('@@PROGRESS not-json',flush=True)\n"
        "time.sleep(0.2)\n"
        "print('third',flush=True)\n"
        "print('fourth',flush=True)\n"
    )
    manager = JobManager(
        tmp_path,
        max_logs=3,
        command_builder=lambda job_type, server: _python_command(source),
    )

    async def scenario() -> tuple[dict, list[dict]]:
        '''在同一 event loop 完成啟動、衝突與廣播收集。'''
        queue = manager.subscribe()
        await manager.start('review')
        with pytest.raises(JobConflictError, match='目前有任務執行中'):
            await manager.start('review')
        result = await manager.wait(timeout=5)
        messages = []
        while not queue.empty():
            messages.append(queue.get_nowait())
        manager.unsubscribe(queue)
        return result, messages

    result, messages = asyncio.run(scenario())

    assert result['state'] == 'done'
    assert result['progress'] == {
        'event': 'run_start',
        'index': 0,
        'total': 1,
        'generated': 0,
        'skipped': 0,
        'failed': 0,
    }
    assert result['logs'] == ['@@PROGRESS not-json', 'third', 'fourth']
    assert any(message['type'] == 'progress' for message in messages)
    assert any(message['type'] == 'log' for message in messages)
    assert messages[-1]['type'] == 'state'
    assert messages[-1]['job']['state'] == 'done'


def test_progress_snapshot_accumulates_for_reconnect(tmp_path: Path) -> None:
    '''逐項事件需累積成 REST 可還原的 index 與三種統計。'''
    manager = JobManager(tmp_path)
    manager._consume_line('@@PROGRESS {"event":"run_start","total":3}')
    manager._consume_line('@@PROGRESS {"event":"item_done","index":1,"total":3,"status":"generated"}')
    manager._consume_line('@@PROGRESS {"event":"item_done","index":2,"total":3,"status":"skipped_exists"}')
    manager._consume_line('@@PROGRESS {"event":"item_error","index":3,"total":3,"error":"mock"}')
    manager._consume_line('@@PROGRESS {"event":"run_summary","generated":1,"skipped":1,"failed":1}')

    progress = manager.current()['progress']

    assert progress['index'] == 3
    assert progress['total'] == 3
    assert progress['generated'] == 1
    assert progress['skipped'] == 1
    assert progress['failed'] == 1


def test_cancel_cleans_temp_and_allows_immediate_restart(tmp_path: Path) -> None:
    '''取消需在時限內結束子行程、清除暫存，並可立刻再啟動。'''
    calls = 0

    def command_builder(job_type: str, server: str) -> list[str]:
        '''第一次回長任務，第二次回立即完成任務。'''
        nonlocal calls
        calls += 1
        if calls == 1:
            source = (
                "import pathlib,time\n"
                "p=pathlib.Path('out')/'cancel.__comfy_tmp.bin'\n"
                "p.parent.mkdir(parents=True,exist_ok=True)\n"
                "p.write_bytes(b'temp')\n"
                "print('ready',flush=True)\n"
                "time.sleep(30)\n"
            )
        else:
            source = "print('restart-ok',flush=True)\n"
        return _python_command(source)

    manager = JobManager(
        tmp_path,
        cancel_timeout=0.5,
        command_builder=command_builder,
        interrupt_callback=lambda server: None,
    )

    async def scenario() -> tuple[dict, dict, float]:
        '''等待長任務就緒後取消，再啟動短任務。'''
        await manager.start('review', '127.0.0.1:8188')
        for _ in range(100):
            if 'ready' in manager.current()['logs']:
                break
            await asyncio.sleep(0.02)
        started = time.monotonic()
        cancelled = await manager.cancel()
        elapsed = time.monotonic() - started
        await manager.start('review')
        restarted = await manager.wait(timeout=5)
        return cancelled, restarted, elapsed

    cancelled, restarted, elapsed = asyncio.run(scenario())

    assert elapsed < 4
    assert cancelled['state'] == 'cancelled'
    assert not list((tmp_path / 'out').rglob('*__comfy_tmp*'))
    assert restarted['state'] == 'done'
    assert restarted['logs'] == ['restart-ok']


def test_launch_failure_is_recorded_as_webui_error(tmp_path: Path) -> None:
    '''重大啟動失敗需回 failed，並追加 stage=webui 的 errors.csv。'''
    manager = JobManager(
        tmp_path,
        command_builder=lambda job_type, server: [str(tmp_path / 'missing.exe')],
    )

    async def scenario() -> dict:
        await manager.start('review')
        return await manager.wait(timeout=5)

    result = asyncio.run(scenario())

    assert result['state'] == 'failed'
    errors = (tmp_path / 'logs' / 'errors.csv').read_text(encoding='utf-8-sig')
    assert 'webui' in errors
    assert result['error'] in errors


def test_jobs_rest_api_returns_conflict_and_current_state(tmp_path: Path) -> None:
    '''REST API 應可啟動、查詢，並在重複啟動時回 409。'''
    source = "import time\nprint('api-running',flush=True)\ntime.sleep(0.4)\n"
    manager = JobManager(
        tmp_path,
        command_builder=lambda job_type, server: _python_command(source),
    )

    with TestClient(create_app(manager=manager)) as client:
        started = client.post('/api/jobs', json={'type': 'review'})
        conflict = client.post('/api/jobs', json={'type': 'review'})
        current = client.get('/api/jobs/current')
        unknown = client.post('/api/jobs', json={'type': 'unknown'})

        assert started.status_code == 200
        assert conflict.status_code == 409
        assert current.json()['state'] in {'running', 'done'}
        assert unknown.status_code == 422

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            final = client.get('/api/jobs/current').json()
            if final['state'] == 'done':
                break
            time.sleep(0.02)
        assert final['state'] == 'done'
        assert 'api-running' in final['logs']


def test_jobs_websocket_sends_initial_state_and_disconnects(tmp_path: Path) -> None:
    '''WebSocket 連線先收到 state，client 關閉時 handler 可正常離開。'''
    manager = JobManager(tmp_path)

    with TestClient(create_app(manager=manager)) as client:
        with client.websocket_connect('/ws/jobs') as websocket:
            message = websocket.receive_json()

    assert message['type'] == 'state'
    assert message['job']['state'] == 'idle'
    assert manager._subscribers == set()
