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
from webui.csv_store import CsvStore
from webui.jobs import (
    JobConflictError,
    JobManager,
    JobPayloadError,
    ProtectedOutputExistsError,
)
from webui.security import PathSecurity


def _python_command(source: str) -> list[str]:
    '''建立不經 shell 的短命 Python 測試子行程。'''
    return [sys.executable, '-u', '-c', source]


def test_default_commands_use_unbuffered_mode_and_progress_flag(tmp_path: Path) -> None:
    '''五種命令都需使用 python -u，生成任務另帶 progress-json。'''
    manager = JobManager(tmp_path)

    voice = manager._default_command('voice_design', '127.0.0.1:8188')
    production = manager._default_command('production', '')
    scoped_production = manager._default_command(
        'production',
        '',
        {'character_ids': ['AKI', 'MIO']},
    )
    review = manager._default_command('review', '')
    smoke = manager._default_command('test_one_line', '')
    preview = manager._default_command(
        'clone_preview',
        '127.0.0.1:8188',
        {
            'character_id': 'AKI',
            'text': '試聽句',
            'ref_path': 'data/ref_audio/AKI.wav',
            'ref_text': '參考文字',
            'seed': '123',
        },
    )

    assert voice[:2] == [sys.executable, '-u']
    assert '--progress-json' in voice
    assert voice[-2:] == ['--server', '127.0.0.1:8188']
    assert '--progress-json' in production
    assert scoped_production.count('--character-id') == 2
    assert scoped_production[scoped_production.index('--character-id') + 1] == 'AKI'
    assert scoped_production[-2:] == ['--character-id', 'MIO']
    assert review[-1] == 'review'
    assert smoke[-1].endswith('test_one_line.py')
    assert preview[:2] == [sys.executable, '-u']
    assert preview[2].endswith('clone_preview.py')
    assert '--progress-json' in preview
    assert preview[preview.index('--character') + 1] == 'AKI'
    assert preview[preview.index('--text') + 1] == '試聽句'
    assert preview[preview.index('--seed') + 1] == '123'
    assert preview[-2:] == ['--server', '127.0.0.1:8188']


def test_clone_preview_job_validates_required_payload(tmp_path: Path) -> None:
    '''clone_preview 缺角色、試聽句或暫存 ref_text 時在啟動前回報。'''
    manager = JobManager(tmp_path)

    with pytest.raises(JobPayloadError, match='角色名稱'):
        manager._default_command('clone_preview', '', {'text': '句子'})
    with pytest.raises(JobPayloadError, match='試聽句'):
        manager._default_command('clone_preview', '', {'character_id': 'AKI'})
    with pytest.raises(JobPayloadError, match='ref_text'):
        manager._default_command(
            'clone_preview',
            '',
            {'character_id': 'AKI', 'text': '句子', 'ref_path': 'data/ref.wav'},
        )
    with pytest.raises(JobPayloadError, match='seed'):
        manager._default_command(
            'clone_preview',
            '',
            {'character_id': 'AKI', 'text': '句子', 'seed': '-1'},
        )


def test_web_clone_preview_uses_fresh_seed_for_each_started_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''連續兩次 Web 克隆任務必須由後端注入不同 seed，不接受前端沿用結果。'''
    captured: list[dict[str, str]] = []
    seeds = iter((101, 202))
    monkeypatch.setattr('webui.jobs.secrets.randbits', lambda bits: next(seeds))

    def command_builder(
        job_type: str,
        server: str,
        options: dict[str, str],
    ) -> list[str]:
        '''保存 JobManager 實際交給命令建構器的隔離副本。'''
        captured.append(dict(options))
        return _python_command("print('preview-ok',flush=True)\n")

    manager = JobManager(tmp_path, command_builder=command_builder)
    options = {'character_id': 'AKI', 'text': '同一句'}

    async def scenario() -> None:
        '''依序等待第一版完成後再啟動第二版。'''
        await manager.start('clone_preview', options=options)
        await manager.wait(timeout=5)
        await manager.start('clone_preview', options=options)
        await manager.wait(timeout=5)

    asyncio.run(scenario())

    assert [item['seed'] for item in captured] == ['101', '202']
    assert 'seed' not in options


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


def test_job_forces_utf8_for_unicode_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''即使主程序環境為 CP950，中文 progress 路徑仍須完整保留。'''
    source = (
        "import json\n"
        "payload={'event':'item_done','index':1,'total':1,'status':'generated',"
        "'output_path':'out/clone_preview/精靈.wav'}\n"
        "print('@@PROGRESS '+json.dumps(payload,ensure_ascii=False),flush=True)\n"
    )
    monkeypatch.setenv('PYTHONIOENCODING', 'cp950')
    manager = JobManager(
        tmp_path,
        command_builder=lambda job_type, server: _python_command(source),
    )

    async def scenario() -> dict:
        await manager.start('review')
        return await manager.wait(timeout=5)

    result = asyncio.run(scenario())

    assert result['state'] == 'done'
    assert result['progress']['output_path'] == 'out/clone_preview/精靈.wav'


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
    assert not (tmp_path / 'out' / 'cancel.__comfy_tmp.bin').exists()
    assert len(list((tmp_path / 'out' / 'trash').rglob('cancel.__comfy_tmp.bin'))) == 1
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


def test_generation_job_accepts_only_known_scoped_characters(tmp_path: Path) -> None:
    '''專案範圍只展開為已存在技術角色 ID，並完整傳給任務命令。'''
    store = CsvStore(tmp_path)
    store.write(
        'script',
        [
            {
                'line_id': 'L1',
                'character_id': 'AKI',
                'text': '測試',
                'emotion': '',
                'take_count': '1',
            },
        ],
    )
    captured: dict[str, object] = {}

    def command_builder(
        job_type: str,
        server: str,
        options: dict[str, object],
    ) -> list[str]:
        '''保存專案範圍並回傳立即完成的隔離命令。'''
        captured.update(options)
        return _python_command("print('scoped-ok',flush=True)\n")

    manager = JobManager(tmp_path, command_builder=command_builder)
    with TestClient(create_app(manager=manager, store=store)) as client:
        unknown = client.post(
            '/api/jobs',
            json={'type': 'production', 'character_ids': ['UNKNOWN']},
        )
        started = client.post(
            '/api/jobs',
            json={'type': 'production', 'character_ids': ['AKI']},
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if client.get('/api/jobs/current').json()['state'] == 'done':
                break
            time.sleep(0.02)

    assert unknown.status_code == 422
    assert started.status_code == 200
    assert captured['character_ids'] == ['AKI']


def test_clone_preview_rest_api_forwards_uncommitted_profile_fields(tmp_path: Path) -> None:
    '''Web API 驗證 ref 白名單後，把未落檔 profile 參數安全傳給新腳本任務。'''
    reference = tmp_path / 'data' / 'ref_audio' / 'AKI.wav'
    reference.parent.mkdir(parents=True)
    reference.write_bytes(b'mock-audio')
    captured: dict[str, str] = {}

    def command_builder(job_type: str, server: str, options: dict[str, str]) -> list[str]:
        '''保存三參數 builder 收到的資料並立即完成。'''
        captured.update(options)
        return _python_command("print('preview-ok',flush=True)\n")

    manager = JobManager(tmp_path, command_builder=command_builder)
    client = TestClient(
        create_app(
            manager=manager,
            store=CsvStore(tmp_path),
            path_guard=PathSecurity(tmp_path),
        )
    )
    payload = {
        'type': 'clone_preview',
        'character_id': 'AKI',
        'text': '試聽句',
        'ref_path': 'data/ref_audio/AKI.wav',
        'ref_text': '參考文字',
        'language': 'Chinese',
        'profile_id': 'AKI_PROFILE_001',
    }

    with client:
        response = client.post('/api/jobs', json=payload)
        assert response.status_code == 200
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if client.get('/api/jobs/current').json()['state'] == 'done':
                break
            time.sleep(0.02)

    assert captured['character_id'] == 'AKI'
    assert captured['ref_path'] == 'data/ref_audio/AKI.wav'
    assert captured['ref_text'] == '參考文字'


def test_clone_preview_rest_api_rejects_missing_text_and_unsafe_ref(tmp_path: Path) -> None:
    '''缺試聽句或越界 ref 在建立子行程前回 422。'''
    manager = JobManager(tmp_path)
    client = TestClient(
        create_app(
            manager=manager,
            store=CsvStore(tmp_path),
            path_guard=PathSecurity(tmp_path),
        )
    )

    missing = client.post(
        '/api/jobs',
        json={'type': 'clone_preview', 'character_id': 'AKI'},
    )
    unsafe = client.post(
        '/api/jobs',
        json={
            'type': 'clone_preview',
            'character_id': 'AKI',
            'text': '句子',
            'ref_path': '../outside.wav',
            'ref_text': '參考',
        },
    )

    assert missing.status_code == 422
    assert '試聽句' in missing.json()['message']
    assert unsafe.status_code == 422
    assert '超出允許範圍' in unsafe.json()['message']


def test_jobs_websocket_sends_initial_state_and_disconnects(tmp_path: Path) -> None:
    '''WebSocket 連線先收到 state，client 關閉時 handler 可正常離開。'''
    manager = JobManager(tmp_path)

    with TestClient(create_app(manager=manager)) as client:
        with client.websocket_connect('/ws/jobs') as websocket:
            message = websocket.receive_json()

    assert message['type'] == 'state'
    assert message['job']['state'] == 'idle'
    assert manager._subscribers == set()
