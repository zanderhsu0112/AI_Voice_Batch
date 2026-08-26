'''管理 Web UI 單一併發子行程、進度串流、取消與 WebSocket 訂閱。'''

from __future__ import annotations

import asyncio
import csv
import inspect
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import traceback
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.request import Request, urlopen

from production_batches import ProductionBatchStateError, ProductionBatchStore
from webui.trash import TrashManager


PROGRESS_PREFIX = '@@PROGRESS '
ACTIVE_STATES = {'running', 'cancelling'}
CHARACTER_BLOCKING_STATES = {'queued', *ACTIVE_STATES}
JOB_TYPES = {'voice_design', 'production', 'test_one_line', 'review', 'clone_preview'}


class JobConflictError(RuntimeError):
    '''代表同時間已有任務，不能再啟動第二個。'''


class UnknownJobTypeError(ValueError):
    '''代表 API 傳入不在白名單內的任務類型。'''


class ProtectedOutputExistsError(RuntimeError):
    '''代表任務會覆蓋既存 wav，依全域規則拒絕啟動。'''


class JobPayloadError(ValueError):
    '''代表任務型別正確，但必要參數缺漏或互相矛盾。'''


CommandBuilder = Callable[..., list[str]]
InterruptCallback = Callable[[str], None]
# 任務收斂後的回呼；接受剛結束任務的快照，用於待辦佇列自動接續下一筆。
SettledCallback = Callable[[dict[str, Any]], Awaitable[None]]


class JobManager:
    '''以單一活動任務模型管理 subprocess 與廣播訊息。'''

    def __init__(
        self,
        root_dir: Path,
        *,
        max_logs: int = 2000,
        cancel_timeout: float = 10.0,
        command_builder: CommandBuilder | None = None,
        interrupt_callback: InterruptCallback | None = None,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.max_logs = max_logs
        self.cancel_timeout = cancel_timeout
        self.command_builder = command_builder or self._default_command
        self.interrupt_callback = interrupt_callback or self._interrupt_comfyui
        self._lock = asyncio.Lock()
        self._error_lock = threading.Lock()
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._process: subprocess.Popen[str] | None = None
        self._task: asyncio.Task[None] | None = None
        self._cancel_requested = False
        self._logs: deque[str] = deque(maxlen=max_logs)
        self._job: dict[str, Any] = self._idle_job()
        # 任務收斂後的排空掛勾（由 app 接上待辦佇列）；預設 None 代表沿用單發語意。
        self.on_settled: SettledCallback | None = None

    @staticmethod
    def _idle_job() -> dict[str, Any]:
        '''建立尚未執行任何任務時的狀態。'''
        return {
            'id': '',
            'type': '',
            'character_id': '',
            'character_ids': [],
            'batch_id': '',
            'generation_mode': '',
            'line_id': '',
            'requested_count': 0,
            'state': 'idle',
            'server': '',
            'started_at': '',
            'ended_at': '',
            'returncode': None,
            'error': '',
            'progress': {},
            'logs': [],
        }

    def _default_command(
        self,
        job_type: str,
        server: str,
        options: dict[str, Any] | None = None,
    ) -> list[str]:
        '''依白名單任務類型組出不經 shell 的 python -u 命令。'''
        options = options or {}
        scripts = {
            'voice_design': 'batch_voice_design.py',
            'production': 'batch_generate_from_profile.py',
            'test_one_line': 'test_one_line.py',
            'clone_preview': 'clone_preview.py',
        }
        if job_type == 'review':
            return [sys.executable, '-u', str(self.root_dir / 'src' / 'run_pipeline.py'), 'review']
        try:
            script = scripts[job_type]
        except KeyError as error:
            raise UnknownJobTypeError(f'不支援的任務類型：{job_type}') from error
        command = [sys.executable, '-u', str(self.root_dir / 'src' / script)]
        if job_type in {'voice_design', 'production', 'clone_preview'}:
            command.append('--progress-json')
        if job_type in {'voice_design', 'production'}:
            raw_characters = options.get('character_ids') or []
            if isinstance(raw_characters, str):
                raw_characters = [raw_characters]
            for character_id in raw_characters:
                character = str(character_id or '').strip()
                if character:
                    command.extend(['--character-id', character])
        if job_type == 'production':
            batch_id = str(options.get('batch_id') or '').strip()
            if batch_id:
                command.extend(['--batch-id', batch_id])
        if job_type == 'clone_preview':
            character = str(options.get('character_id') or '').strip()
            text = str(options.get('text') or '').strip()
            if not character:
                raise JobPayloadError('克隆試聽需要角色名稱')
            if not text:
                raise JobPayloadError('克隆試聽句不可為空')
            command.extend(['--character', character, '--text', text])
            optional_flags = {
                'ref_path': '--ref-path',
                'ref_text': '--ref-text',
                'language': '--language',
                'profile_id': '--profile-id',
            }
            for key, flag in optional_flags.items():
                value = str(options.get(key) or '').strip()
                if value:
                    command.extend([flag, value])
            seed_value = str(options.get('seed') or '').strip()
            if seed_value:
                try:
                    seed = int(seed_value)
                except ValueError as error:
                    raise JobPayloadError('克隆試聽 seed 必須是整數') from error
                if seed < 0 or seed >= 2 ** 63:
                    raise JobPayloadError('克隆試聽 seed 必須介於 0 與 2^63-1')
                command.extend(['--seed', str(seed)])
            if options.get('ref_path') and not str(options.get('ref_text') or '').strip():
                raise JobPayloadError('使用暫存參考音檔試聽時，ref_text 不可為空')
        if server and job_type in {'voice_design', 'production', 'clone_preview'}:
            command.extend(['--server', server])
        return command

    def _build_command(
        self,
        job_type: str,
        server: str,
        options: dict[str, Any],
    ) -> list[str]:
        '''相容既有二參數測試 builder；新 builder 可接收第三個 options。'''
        try:
            parameters = list(inspect.signature(self.command_builder).parameters.values())
            accepts_options = any(
                parameter.kind == inspect.Parameter.VAR_POSITIONAL
                for parameter in parameters
            ) or len(
                [
                    parameter
                    for parameter in parameters
                    if parameter.kind in (
                        inspect.Parameter.POSITIONAL_ONLY,
                        inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    )
                ]
            ) >= 3
        except (TypeError, ValueError):
            accepts_options = False
        if accepts_options:
            return self.command_builder(job_type, server, options)
        return self.command_builder(job_type, server)

    async def start(
        self,
        job_type: str,
        server: str = '',
        character_id: str = '',
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        '''啟動白名單任務；已有活動任務時回報衝突。'''
        if job_type not in JOB_TYPES:
            raise UnknownJobTypeError(f'不支援的任務類型：{job_type}')
        if job_type == 'clone_preview':
            preview_options = options or {}
            preview_character = str(
                character_id or preview_options.get('character_id') or ''
            ).strip()
            if not preview_character:
                raise JobPayloadError('克隆試聽需要角色名稱')
            if not str(preview_options.get('text') or '').strip():
                raise JobPayloadError('克隆試聽句不可為空')
            if preview_options.get('ref_path') and not str(
                preview_options.get('ref_text') or ''
            ).strip():
                raise JobPayloadError('使用暫存參考音檔試聽時，ref_text 不可為空')
        if job_type == 'test_one_line':
            smoke_output = self.root_dir / 'out' / 'test_one_line.wav'
            if smoke_output.exists():
                raise ProtectedOutputExistsError(
                    'out/test_one_line.wav 已存在；為避免覆蓋，未啟動冒煙測試。'
                    '可直接播放現有檔案，或由使用者另行移走後再試。'
                )
        job_options = dict(options or {})
        job_options['character_id'] = str(
            character_id or job_options.get('character_id') or ''
        ).strip()
        scoped_characters = [
            str(item or '').strip()
            for item in (job_options.get('character_ids') or [])
            if str(item or '').strip()
        ]
        job_options['character_ids'] = scoped_characters
        async with self._lock:
            if self._job['state'] in ACTIVE_STATES:
                raise JobConflictError('目前有任務執行中')
            # Web 每次克隆試聽都使用新 seed；CLI 未走 JobManager 時仍保留原穩定 seed。
            if job_type == 'clone_preview':
                job_options['seed'] = str(secrets.randbits(60))
            command = self._build_command(job_type, server, job_options)
            self._logs = deque(maxlen=self.max_logs)
            self._cancel_requested = False
            self._job = {
                'id': uuid.uuid4().hex,
                'type': job_type,
                'character_id': str(character_id or '').strip(),
                'character_ids': scoped_characters,
                'batch_id': str(job_options.get('batch_id') or '').strip(),
                'generation_mode': str(job_options.get('generation_mode') or '').strip(),
                'line_id': str(job_options.get('line_id') or '').strip(),
                'requested_count': int(job_options.get('requested_count') or 0),
                'state': 'running',
                'server': server,
                'started_at': datetime.now().isoformat(timespec='seconds'),
                'ended_at': '',
                'returncode': None,
                'error': '',
                'progress': {},
                'logs': [],
            }
            self._task = asyncio.create_task(self._run(command))
            snapshot = self.current()
        self._publish({'type': 'state', 'job': snapshot})
        return snapshot

    def current(self) -> dict[str, Any]:
        '''回傳可安全序列化的目前任務快照與 ring buffer。'''
        snapshot = dict(self._job)
        snapshot['progress'] = dict(self._job.get('progress') or {})
        snapshot['logs'] = list(self._logs)
        return snapshot

    @staticmethod
    def _csv_characters(path: Path, *, inherit_blank: bool = False) -> set[str]:
        '''讀取任務輸入 CSV 的角色集合；voice_design 可展開留空沿用。'''
        if not path.exists():
            return set()
        current = ''
        characters: set[str] = set()
        try:
            with path.open('r', encoding='utf-8-sig', newline='') as file:
                for row in csv.DictReader(file):
                    value = str(row.get('character_id', '') or '').strip()
                    if value:
                        current = value
                    effective = current if inherit_blank else value
                    if effective:
                        characters.add(effective)
        except (OSError, csv.Error):
            return set()
        return characters

    def involves_character(self, character_id: str) -> bool:
        '''判斷排隊／執行中的生成任務是否會處理指定角色。'''
        character = str(character_id or '').strip()
        job = self.current()
        if not character or job.get('state') not in CHARACTER_BLOCKING_STATES:
            return False
        explicit = str(job.get('character_id') or '').strip()
        if explicit:
            return explicit == character
        scoped_characters = {
            str(item or '').strip()
            for item in (job.get('character_ids') or [])
            if str(item or '').strip()
        }
        if scoped_characters:
            return character in scoped_characters
        progress_character = str((job.get('progress') or {}).get('character_id') or '').strip()
        if progress_character == character:
            return True
        job_type = job.get('type')
        if job_type == 'voice_design':
            return character in self._csv_characters(
                self.root_dir / 'data' / 'voice_design.csv',
                inherit_blank=True,
            )
        if job_type == 'production':
            return character in self._csv_characters(self.root_dir / 'data' / 'script.csv')
        return False

    async def wait(self, timeout: float | None = None) -> dict[str, Any]:
        '''等待目前任務結束，主要供 API 協作與隔離測試使用。'''
        task = self._task
        if task is not None:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        return self.current()

    async def cancel(self) -> dict[str, Any]:
        '''送 CTRL_BREAK，逾時後 terminate，並 best-effort 中斷 ComfyUI。'''
        async with self._lock:
            if self._job['state'] not in ACTIVE_STATES:
                return self.current()
            self._cancel_requested = True
            self._job['state'] = 'cancelling'
            process = self._process
            task = self._task
            server = str(self._job.get('server') or '')
            snapshot = self.current()
        self._publish({'type': 'state', 'job': snapshot})

        if server:
            try:
                await asyncio.to_thread(self.interrupt_callback, server)
            except Exception:
                # ComfyUI interrupt 是 best-effort，不可阻止本機子行程取消。
                pass
        if process is None and task is not None:
            for _ in range(50):
                if self._process is not None or task.done():
                    break
                await asyncio.sleep(0.01)
            process = self._process
        if process is not None and process.poll() is None:
            self._send_break(process)
            try:
                await asyncio.to_thread(process.wait, self.cancel_timeout)
            except subprocess.TimeoutExpired:
                process.terminate()
        if task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=3.0)
            except asyncio.TimeoutError:
                if self._process is not None and self._process.poll() is None:
                    self._process.kill()
                await asyncio.wait_for(asyncio.shield(task), timeout=3.0)
        return self.current()

    @staticmethod
    def _send_break(process: subprocess.Popen[str]) -> None:
        '''Windows 使用 CTRL_BREAK；其他平台以 terminate 作測試相容。'''
        try:
            if os.name == 'nt':
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                process.terminate()
        except (OSError, ValueError):
            process.terminate()

    async def _run(self, command: list[str]) -> None:
        '''啟動行程、逐行解析輸出，最後統一收斂任務狀態。'''
        try:
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
            # Windows 的 Python 子程序在 pipe 模式可能沿用 CP950；父程序固定以 UTF-8
            # 解析 progress JSON，因此啟動時也要強制子程序以 UTF-8 輸出中文路徑。
            environment = os.environ.copy()
            environment['PYTHONIOENCODING'] = 'utf-8'
            process = subprocess.Popen(
                command,
                cwd=self.root_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=creationflags,
                env=environment,
            )
            self._process = process
            if self._cancel_requested and process.poll() is None:
                self._send_break(process)
            assert process.stdout is not None
            while True:
                line = await asyncio.to_thread(process.stdout.readline)
                if line == '' and process.poll() is not None:
                    break
                if line:
                    self._consume_line(line.rstrip('\r\n'))
            returncode = await asyncio.to_thread(process.wait)
            self._job['returncode'] = returncode
            if self._cancel_requested:
                self._job['state'] = 'cancelled'
            elif returncode == 0:
                self._job['state'] = 'done'
            else:
                self._job['state'] = 'failed'
                self._job['error'] = f'子行程結束碼：{returncode}'
                self._write_webui_error(self._job['error'])
        except Exception as error:
            self._job['state'] = 'cancelled' if self._cancel_requested else 'failed'
            self._job['error'] = str(error)
            if not self._cancel_requested:
                self._write_webui_error(str(error))
        finally:
            await asyncio.to_thread(self._cleanup_temporary_outputs)
            batch_id = str(self._job.get('batch_id') or '').strip()
            if batch_id:
                try:
                    # 子程序正常路徑會自行關閉 batch；若被取消、崩潰或尚未啟動，
                    # 父程序在 finally 將 queued/running 收斂成可恢復的終止狀態。
                    await asyncio.to_thread(
                        ProductionBatchStore(self.root_dir).recover_interrupted,
                        batch_id,
                        cancelled=self._cancel_requested,
                        error=str(self._job.get('error') or ''),
                    )
                except ProductionBatchStateError as error:
                    self._write_webui_error(f'收斂 generation batch 失敗：{error}')
            self._job['ended_at'] = datetime.now().isoformat(timespec='seconds')
            self._process = None
            settled = self.current()
            self._publish({'type': 'state', 'job': settled})
            # 排空掛勾另起 task：本 task 的 finally 尚未結束，若在此直接啟動下一個任務
            # 會覆寫 self._task 並讓兩者交纏；先讓本任務收工再接續。
            if self.on_settled is not None:
                asyncio.create_task(self._notify_settled(settled))

    async def _notify_settled(self, settled: dict[str, Any]) -> None:
        '''通知排空掛勾；掛勾失敗只留痕，不得影響已收斂的任務狀態。'''
        callback = self.on_settled
        if callback is None:
            return
        try:
            await callback(settled)
        except Exception as error:  # noqa: BLE001 - 掛勾任何失敗都不該讓任務狀態出錯
            self._write_webui_error(f'任務結束後接續待辦失敗：{error}')

    def _consume_line(self, line: str) -> None:
        '''合法進度行轉為 progress；解析失敗或普通行都留在日誌。'''
        if line.startswith(PROGRESS_PREFIX):
            try:
                payload = json.loads(line.removeprefix(PROGRESS_PREFIX))
                if isinstance(payload, dict):
                    self._merge_progress(payload)
                    self._publish({'type': 'progress', 'progress': payload})
                    return
            except (json.JSONDecodeError, TypeError):
                pass
        self._logs.append(line)
        self._publish({'type': 'log', 'line': line})

    def _merge_progress(self, payload: dict[str, Any]) -> None:
        '''累積逐項統計，讓 REST 快照可在 WebSocket 重連後完整對齊。'''
        event = str(payload.get('event') or '')
        if event == 'run_start':
            self._job['progress'] = {
                'event': event,
                'index': 0,
                'total': int(payload.get('total') or 0),
                'generated': 0,
                'skipped': 0,
                'failed': 0,
            }
            return
        current = dict(self._job.get('progress') or {})
        current.update(payload)
        if event == 'item_done':
            if payload.get('status') == 'skipped_exists':
                current['skipped'] = int(current.get('skipped') or 0) + 1
            else:
                current['generated'] = int(current.get('generated') or 0) + 1
        elif event == 'item_error':
            current['failed'] = int(current.get('failed') or 0) + 1
        elif event == 'run_summary':
            current['index'] = int(current.get('total') or current.get('index') or 0)
        self._job['progress'] = current

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        '''新增一個 WebSocket 訂閱佇列。'''
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        '''移除已斷線的 WebSocket 訂閱。'''
        self._subscribers.discard(queue)

    def _publish(self, message: dict[str, Any]) -> None:
        '''非阻塞廣播；慢速訂閱者滿載時丟棄最舊訊息。'''
        for queue in tuple(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(message)

    def _cleanup_temporary_outputs(self) -> None:
        '''只把 out 下明確帶 __comfy_tmp 的暫存檔移入回收站。'''
        out_dir = (self.root_dir / 'out').resolve()
        if not out_dir.exists():
            return
        trash_manager = TrashManager(self.root_dir)
        trash_root = trash_manager.trash_root.resolve()
        candidates: list[Path] = []
        for path in out_dir.rglob('*.__comfy_tmp*'):
            try:
                resolved = path.resolve()
                if (
                    resolved.is_file()
                    and resolved.is_relative_to(out_dir)
                    and not resolved.is_relative_to(trash_root)
                ):
                    candidates.append(resolved)
            except OSError:
                continue
        for resolved in candidates:
            try:
                trash_manager.move_file_to_daily_batch(
                    resolved,
                    trigger='webui_job_cleanup',
                    bucket='temporary_audio',
                )
            except Exception:
                # 清理失敗時保留原檔，避免取消流程造成不可逆資料遺失。
                continue

    @staticmethod
    def _interrupt_comfyui(server: str) -> None:
        '''best-effort 呼叫 ComfyUI interrupt，失敗不影響取消流程。'''
        try:
            request = Request(f'http://{server}/interrupt', data=b'', method='POST')
            with urlopen(request, timeout=2):
                pass
        except Exception:
            return

    def _write_webui_error(self, message: str) -> None:
        '''將任務啟動或子行程重大失敗追加到既有 errors.csv schema。'''
        path = self.root_dir / 'logs' / 'errors.csv'
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._error_lock:
            fieldnames = ['created_at', 'stage', 'error', 'traceback']
            if path.exists():
                try:
                    with path.open('r', encoding='utf-8-sig', newline='') as file:
                        fieldnames = list(csv.DictReader(file).fieldnames or fieldnames)
                except OSError:
                    pass
            should_write_header = not path.exists()
            with path.open('a', encoding='utf-8-sig', newline='') as file:
                writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction='ignore')
                if should_write_header:
                    writer.writeheader()
                writer.writerow(
                    {
                        'created_at': datetime.now().isoformat(timespec='seconds'),
                        'stage': 'webui',
                        'error': message,
                        'traceback': traceback.format_exc(),
                    }
                )

    def write_webui_error(self, message: str) -> None:
        '''供非任務型 Web API 沿用同一 errors.csv 寫入紀律。'''
        self._write_webui_error(message)


ROOT_DIR = Path(__file__).resolve().parents[2]
job_manager = JobManager(ROOT_DIR)
