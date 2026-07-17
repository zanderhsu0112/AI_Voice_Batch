'''提供回收站 batch 建立、音訊安全移入與 manifest 紀錄。'''

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from pipeline_common import safe_filename_part
from webui.security import PathSecurity, UnsafePathError


TRASH_MANIFEST_VERSION = 1
APP_VERSION = '1.3'
ALLOWED_ACTION_TYPES = {'character', 'files'}


class TrashError(RuntimeError):
    '''代表回收站操作無法安全完成。'''


class TrashIntegrityError(TrashError):
    '''代表移動前後檔案雜湊不一致。'''


def sha256_file(path: Path) -> str:
    '''以串流方式計算檔案 SHA-256，避免大音檔一次載入記憶體。'''
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


class TrashManager:
    '''管理專案 out/trash 下不覆寫的回收站 batch。'''

    def __init__(
        self,
        root_dir: Path,
        *,
        path_guard: PathSecurity | None = None,
        app_version: str = APP_VERSION,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path_guard = path_guard or PathSecurity(self.root_dir)
        self.trash_root = self.path_guard.trash_root
        self.app_version = app_version

    def ensure_directory(self) -> Path:
        '''建立回收站根目錄並回傳解析後路徑。'''
        self.trash_root.mkdir(parents=True, exist_ok=True)
        return self.trash_root

    @staticmethod
    def _validate_action_type(action_type: str) -> str:
        '''限制 manifest 動作類型為規格允許值。'''
        value = str(action_type).strip()
        if value not in ALLOWED_ACTION_TYPES:
            raise TrashError(f'不支援的回收站動作類型：{value}')
        return value

    def _new_batch_directory(self, action_type: str, safe_name: str) -> Path:
        '''以 UTC 時間與安全名稱建立不覆寫的 batch 目錄。'''
        self.ensure_directory()
        timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        stem = f'{timestamp}_{safe_filename_part(safe_name)}__{action_type}'
        candidate = self.trash_root / stem
        counter = 2
        while candidate.exists():
            candidate = self.trash_root / f'{stem}_{counter:02d}'
            counter += 1
        candidate.mkdir(parents=False, exist_ok=False)
        return candidate

    def _batch_directory(self, batch_id: str) -> Path:
        '''解析既有 batch id，拒絕斜線與目錄穿越。'''
        value = str(batch_id or '').strip()
        if not value or Path(value).name != value:
            raise UnsafePathError('回收站 batch id 無效')
        path = self.path_guard.resolve_trash_destination(
            str(self.trash_root / value),
            must_exist=True,
        )
        if not path.is_dir():
            raise TrashError('指定的回收站 batch 不是資料夾')
        return path

    @staticmethod
    def _unique_destination(candidate: Path, reserved: set[Path]) -> Path:
        '''目的地同名時在副檔名前加序號，永不覆寫既有項目。'''
        if not candidate.exists() and candidate not in reserved:
            return candidate
        counter = 2
        while True:
            numbered = candidate.with_name(f'{candidate.stem}_{counter:02d}{candidate.suffix}')
            if not numbered.exists() and numbered not in reserved:
                return numbered
            counter += 1

    @staticmethod
    def _manifest_path(batch_dir: Path) -> Path:
        '''取得 batch 的固定 manifest 路徑。'''
        return batch_dir / 'trash_manifest.json'

    def _read_manifest(self, batch_dir: Path) -> dict[str, Any]:
        '''讀取並做最低限度結構驗證。'''
        path = self._manifest_path(batch_dir)
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as error:
            raise TrashError(f'無法讀取回收站 manifest：{batch_dir.name}') from error
        if payload.get('batch_id') != batch_dir.name or not isinstance(payload.get('files'), list):
            raise TrashError(f'回收站 manifest 結構無效：{batch_dir.name}')
        return payload

    def _write_manifest(self, batch_dir: Path, payload: Mapping[str, Any]) -> None:
        '''以同目錄暫存檔原子替換 manifest。'''
        destination = self._manifest_path(batch_dir)
        temporary = batch_dir / f'.trash_manifest.{uuid.uuid4().hex}.tmp'
        try:
            with temporary.open('x', encoding='utf-8', newline='\n') as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
                file.write('\n')
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()

    def move_to_trash(
        self,
        source_paths: Sequence[str | Path],
        *,
        action_type: str,
        safe_name: str,
        csv_rows: Sequence[Mapping[str, Any]] = (),
        trigger: str = 'webui',
        batch_id: str | None = None,
    ) -> dict[str, Any]:
        '''把檔案移入 batch、保留專案相對結構並原子更新 manifest。

        若中途失敗，已移動的本輪檔案會搬回原位；既有 batch 內容不受影響。
        '''
        action = self._validate_action_type(action_type)
        sources = [self.path_guard.resolve_trash_source(str(path)) for path in source_paths]
        if len(set(sources)) != len(sources):
            raise TrashError('同一次回收站操作不可包含重複來源')

        if batch_id is None:
            batch_dir = self._new_batch_directory(action, safe_name)
            payload: dict[str, Any] = {
                'manifest_version': TRASH_MANIFEST_VERSION,
                'batch_id': batch_dir.name,
                'action_type': action,
                'safe_name': safe_filename_part(safe_name),
                'created_at': datetime.now(timezone.utc).isoformat(),
                'trigger': str(trigger or 'webui'),
                'app_version': self.app_version,
                'files': [],
                'csv_rows': [],
            }
        else:
            batch_dir = self._batch_directory(batch_id)
            payload = self._read_manifest(batch_dir)
            if payload.get('action_type') != action:
                raise TrashError('既有 batch 的動作類型不符')

        reserved: set[Path] = set()
        plans: list[dict[str, Any]] = []
        for source in sources:
            relative_source = source.relative_to(self.root_dir)
            candidate = batch_dir / relative_source
            destination = self._unique_destination(candidate, reserved)
            self.path_guard.resolve_trash_destination(str(destination), must_exist=False)
            reserved.add(destination)
            plans.append(
                {
                    'source': source,
                    'destination': destination,
                    'sha256': sha256_file(source),
                    'size': source.stat().st_size,
                }
            )

        moved: list[dict[str, Any]] = []
        try:
            for plan in plans:
                source = plan['source']
                destination = plan['destination']
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
                if sha256_file(destination) != plan['sha256']:
                    raise TrashIntegrityError(f'移入回收站後雜湊不一致：{source}')
                moved.append(plan)

            entries = [
                {
                    'source_absolute_path': str(plan['source']),
                    'source_relative_path': plan['source'].relative_to(self.root_dir).as_posix(),
                    'trash_relative_path': plan['destination'].relative_to(self.trash_root).as_posix(),
                    'sha256': plan['sha256'],
                    'size': plan['size'],
                }
                for plan in moved
            ]
            payload['files'].extend(entries)
            payload['csv_rows'].extend(dict(row) for row in csv_rows)
            self._write_manifest(batch_dir, payload)
            return payload
        except Exception:
            for plan in reversed(moved):
                source = plan['source']
                destination = plan['destination']
                if destination.exists() and not source.exists():
                    source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(destination), str(source))
            raise


# 正式 Web 路由共用的回收站管理實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
trash_manager = TrashManager(ROOT_DIR)
