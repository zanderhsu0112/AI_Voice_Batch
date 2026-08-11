'''提供回收站 batch 建立、音訊安全移入與 manifest 紀錄。'''

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Mapping, Sequence

from pipeline_common import safe_filename_part
from webui.security import PathSecurity, UnsafePathError

if TYPE_CHECKING:
    from webui.csv_store import CsvStore


TRASH_MANIFEST_VERSION = 1
APP_VERSION = '1.3'
ALLOWED_ACTION_TYPES = {'character', 'files'}


class TrashError(RuntimeError):
    '''代表回收站操作無法安全完成。'''


class TrashIntegrityError(TrashError):
    '''代表移動前後檔案雜湊不一致。'''


@dataclass(frozen=True)
class TrashManifestRewrite:
    '''保存角色生命週期改寫前的回收站 manifest 位元與新內容。'''

    batch_id: str
    path: Path
    original_bytes: bytes
    payload: dict[str, Any]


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

    @staticmethod
    def _restore_manifest_bytes(path: Path, content: bytes) -> None:
        '''以原始位元原子回復非音訊 manifest，供跨 manifest 交易 rollback。'''
        temporary = path.parent / f'.{path.name}.{uuid.uuid4().hex}.rollback'
        try:
            with temporary.open('xb') as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def plan_manifest_rewrites(
        self,
        transform: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> list[TrashManifestRewrite]:
        '''唯讀規劃回收站 manifest 改寫；不存在的回收站不會因此建立。'''
        if not self.trash_root.is_dir():
            return []
        rewrites: list[TrashManifestRewrite] = []
        for directory in sorted(self.trash_root.iterdir()):
            if not directory.is_dir():
                continue
            manifest_path = self._manifest_path(directory)
            original = manifest_path.read_bytes()
            payload = self._read_manifest(directory)
            transformed = transform(deepcopy(payload))
            if (
                not isinstance(transformed, dict)
                or transformed.get('batch_id') != directory.name
                or not isinstance(transformed.get('files'), list)
            ):
                raise TrashError(f'角色生命週期產生無效回收站 manifest：{directory.name}')
            if transformed != payload:
                rewrites.append(
                    TrashManifestRewrite(
                        batch_id=directory.name,
                        path=manifest_path,
                        original_bytes=original,
                        payload=transformed,
                    )
                )
        return rewrites

    def apply_manifest_rewrites(
        self,
        rewrites: Sequence[TrashManifestRewrite],
    ) -> int:
        '''套用預先規劃的 manifest；任何失敗都把本輪已寫項目回復。'''
        written: list[TrashManifestRewrite] = []
        try:
            for rewrite in rewrites:
                if rewrite.path.read_bytes() != rewrite.original_bytes:
                    raise TrashError(
                        f'回收站 manifest 在角色改名期間已變更：{rewrite.batch_id}'
                    )
                self._write_manifest(rewrite.path.parent, rewrite.payload)
                written.append(rewrite)
        except Exception as error:
            rollback_errors: list[str] = []
            for rewrite in reversed(written):
                try:
                    self._restore_manifest_bytes(rewrite.path, rewrite.original_bytes)
                except Exception as rollback_error:
                    rollback_errors.append(f'{rewrite.batch_id}: {rollback_error}')
            message = f'更新回收站角色路徑失敗：{error}'
            if rollback_errors:
                message += f'；manifest 回復異常：{"；".join(rollback_errors)}'
            raise TrashError(message) from error
        return len(written)

    def move_to_trash(
        self,
        source_paths: Sequence[str | Path],
        *,
        action_type: str,
        safe_name: str,
        csv_rows: Sequence[Mapping[str, Any]] = (),
        trigger: str = 'webui',
        batch_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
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
                'metadata': dict(metadata or {}),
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
                    'status': 'trashed',
                }
                for plan in moved
            ]
            payload['files'].extend(entries)
            payload['csv_rows'].extend(dict(row) for row in csv_rows)
            payload['state'] = 'active'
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

    def move_file_to_daily_batch(
        self,
        source_path: str | Path,
        *,
        trigger: str = 'webui',
        bucket: str = 'files',
    ) -> dict[str, Any]:
        '''依用途把單檔彙整到同一個 UTC 日期 batch，且沿用既有防覆寫規則。'''
        day = datetime.now(timezone.utc).date().isoformat()
        aggregation_bucket = safe_filename_part(bucket)
        self.ensure_directory()
        batch_id = ''
        for directory in sorted(self.trash_root.iterdir(), reverse=True):
            if not directory.is_dir():
                continue
            try:
                payload = self._read_manifest(directory)
            except TrashError:
                continue
            if (
                payload.get('action_type') == 'files'
                and (payload.get('metadata') or {}).get('aggregation_date') == day
                and str((payload.get('metadata') or {}).get('aggregation_bucket') or 'files')
                == aggregation_bucket
            ):
                batch_id = directory.name
                break
        return self.move_to_trash(
            [source_path],
            action_type='files',
            safe_name=f'{aggregation_bucket}_{day}',
            trigger=trigger,
            batch_id=batch_id or None,
            metadata={
                'aggregation_date': day,
                'aggregation_bucket': aggregation_bucket,
            },
        )

    @staticmethod
    def _directory_size(directory: Path) -> int:
        '''計算 batch 目前實際占用位元組；讀不到的項目略過並由列表續行。'''
        total = 0
        for path in directory.rglob('*'):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except OSError:
                continue
        return total

    def list_batches(self) -> dict[str, Any]:
        '''列出回收 batch 摘要與檔案明細，不提供 trash 內音訊播放路徑。'''
        self.ensure_directory()
        batches: list[dict[str, Any]] = []
        for directory in sorted(self.trash_root.iterdir(), reverse=True):
            if not directory.is_dir():
                continue
            size = self._directory_size(directory)
            try:
                payload = self._read_manifest(directory)
                files = [
                    {
                        'source_path': str(entry.get('source_relative_path') or ''),
                        'size': int(entry.get('size') or 0),
                        'sha256': str(entry.get('sha256') or ''),
                        'status': str(entry.get('status') or 'trashed'),
                    }
                    for entry in payload.get('files', [])
                ]
                csv_rows = payload.get('csv_rows', [])
                batches.append(
                    {
                        'batch_id': directory.name,
                        'created_at': str(payload.get('created_at') or ''),
                        'action_type': str(payload.get('action_type') or ''),
                        'safe_name': str(payload.get('safe_name') or ''),
                        'character_id': str((payload.get('metadata') or {}).get('character_id') or ''),
                        'state': str(payload.get('state') or 'active'),
                        'file_count': len(files),
                        'csv_row_count': len(csv_rows),
                        'item_count': len(files) + len(csv_rows),
                        'size': size,
                        'files': files,
                        'corrupt': False,
                    }
                )
            except TrashError as error:
                batches.append(
                    {
                        'batch_id': directory.name,
                        'created_at': datetime.fromtimestamp(
                            directory.stat().st_mtime,
                            tz=timezone.utc,
                        ).isoformat(),
                        'action_type': 'unknown',
                        'safe_name': directory.name,
                        'character_id': '',
                        'state': 'corrupt',
                        'file_count': 0,
                        'csv_row_count': 0,
                        'item_count': 0,
                        'size': size,
                        'files': [],
                        'corrupt': True,
                        'message': str(error),
                    }
                )
        return {
            'batches': batches,
            'batch_count': len(batches),
            'total_size': sum(int(item['size']) for item in batches),
        }

    def purge_batch(self, batch_id: str) -> dict[str, Any]:
        '''永久刪除單一 batch；呼叫端必須先完成 UI 雙重確認。'''
        batch_dir = self._batch_directory(batch_id)
        released = self._directory_size(batch_dir)
        shutil.rmtree(batch_dir)
        return {'batch_id': batch_id, 'released_size': released}

    def clear_all(self) -> dict[str, Any]:
        '''永久清空回收站內的所有 batch 與零散項目。'''
        self.ensure_directory()
        released = 0
        removed = 0
        for child in list(self.trash_root.iterdir()):
            target = self.path_guard.resolve_trash_destination(str(child), must_exist=True)
            if target.is_dir():
                released += self._directory_size(target)
                shutil.rmtree(target)
            else:
                released += target.stat().st_size
                target.unlink()
            removed += 1
        return {'removed_count': removed, 'released_size': released}

    def cleanup_older_than(self, days: int) -> dict[str, Any]:
        '''永久清除建立時間超過指定天數的 batch，供啟動清理設定使用。'''
        if isinstance(days, bool) or not isinstance(days, int) or days < 1:
            raise TrashError('回收站保留天數必須是大於 0 的整數')
        threshold = datetime.now(timezone.utc) - timedelta(days=days)
        removed: list[str] = []
        released = 0
        for item in self.list_batches()['batches']:
            try:
                created_at = datetime.fromisoformat(str(item['created_at']).replace('Z', '+00:00'))
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
            if created_at >= threshold:
                continue
            result = self.purge_batch(str(item['batch_id']))
            removed.append(str(item['batch_id']))
            released += int(result['released_size'])
        return {'removed_batches': removed, 'released_size': released}

    def file_states(self, source_paths: Sequence[str]) -> dict[str, str]:
        '''判斷原路徑目前可用、仍在回收站，或已不在回收站。'''
        keys: dict[str, str] = {}
        states: dict[str, str] = {}
        for raw in source_paths:
            value = str(raw or '').strip()
            if not value:
                continue
            candidate = Path(value)
            resolved = (
                candidate if candidate.is_absolute() else self.root_dir / candidate
            ).resolve(strict=False)
            try:
                key = resolved.relative_to(self.root_dir).as_posix().casefold()
            except ValueError:
                key = resolved.as_posix().casefold()
            keys[value] = key
            states[value] = 'available' if resolved.is_file() else 'cleared'

        missing_keys = {key for raw, key in keys.items() if states[raw] == 'cleared'}
        if not missing_keys or not self.trash_root.exists():
            return states
        for directory in self.trash_root.iterdir():
            if not directory.is_dir():
                continue
            try:
                payload = self._read_manifest(directory)
            except TrashError:
                continue
            for entry in payload.get('files', []):
                source_key = str(entry.get('source_relative_path') or '').casefold()
                if source_key not in missing_keys:
                    continue
                trash_path = self.trash_root / str(entry.get('trash_relative_path') or '')
                if trash_path.is_file():
                    for raw, key in keys.items():
                        if key == source_key and states[raw] == 'cleared':
                            states[raw] = 'trash'
                    missing_keys.discard(source_key)
            if not missing_keys:
                break
        return states

    def pending_character_paths(self, character_id: str = '') -> set[str]:
        '''列出仍在角色刪除 batch 內的原相對路徑，供目前畫廊排除。'''
        target = str(character_id or '').strip()
        paths: set[str] = set()
        if not self.trash_root.exists():
            return paths
        for directory in self.trash_root.iterdir():
            if not directory.is_dir():
                continue
            try:
                payload = self._read_manifest(directory)
            except TrashError:
                continue
            metadata = payload.get('metadata') or {}
            if payload.get('action_type') != 'character':
                continue
            if target and str(metadata.get('character_id') or '') != target:
                continue
            for entry in payload.get('files', []):
                if entry.get('status') == 'restored':
                    continue
                trash_path = self.trash_root / str(entry.get('trash_relative_path') or '')
                if trash_path.is_file():
                    paths.add(
                        str(entry.get('source_relative_path') or '').replace('\\', '/').casefold()
                    )
        return paths

    def batch_metadata(self, batch_id: str) -> dict[str, Any]:
        '''讀取隔離副本的回收站 metadata，供角色復原交易使用。'''
        batch_dir = self._batch_directory(batch_id)
        payload = self._read_manifest(batch_dir)
        metadata = payload.get('metadata') or {}
        if not isinstance(metadata, Mapping):
            raise TrashError(f'回收站 manifest metadata 結構無效：{batch_id}')
        return deepcopy(dict(metadata))

    @staticmethod
    def _snapshot_key(snapshot: Mapping[str, Any]) -> tuple[str, int, str, str]:
        '''建立 CSV 快照在 manifest 內的穩定識別鍵。'''
        identity = snapshot.get('identity_key') or {}
        return (
            str(snapshot.get('table') or ''),
            int(snapshot.get('row_index') or 0),
            str(identity.get('column') or ''),
            str(identity.get('value') or ''),
        )

    def restore_batch(
        self,
        batch_id: str,
        csv_store: 'CsvStore',
        *,
        source_paths: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        '''不覆寫地還原整個 batch 或指定的原相對路徑。'''
        batch_dir = self._batch_directory(batch_id)
        payload = self._read_manifest(batch_dir)
        selected_paths = (
            {Path(path).as_posix().casefold() for path in source_paths}
            if source_paths is not None
            else None
        )
        report: dict[str, Any] = {
            'batch_id': batch_id,
            'action_type': str(payload.get('action_type') or ''),
            'character_id': str((payload.get('metadata') or {}).get('character_id') or ''),
            'project_id': (payload.get('metadata') or {}).get('project_id'),
            'restored_files': [],
            'file_conflicts': [],
            'missing_files': [],
            'csv_inserted': [],
            'csv_skipped': [],
        }

        for entry in payload.get('files', []):
            relative = str(entry.get('source_relative_path') or '')
            if selected_paths is not None and relative.casefold() not in selected_paths:
                continue
            if entry.get('status') == 'restored':
                continue
            try:
                source = self.path_guard.resolve_restore_source(
                    str(self.trash_root / str(entry.get('trash_relative_path') or ''))
                )
            except UnsafePathError:
                destination = self.path_guard.resolve_restore_destination(
                    str(self.root_dir / relative)
                )
                expected_hash = str(entry.get('sha256') or '')
                if destination.is_file() and expected_hash and sha256_file(destination) == expected_hash:
                    entry['status'] = 'restored'
                    report['restored_files'].append(
                        {'path': relative, 'recovered_manifest': True}
                    )
                else:
                    entry['status'] = 'missing'
                    report['missing_files'].append(relative)
                continue

            destination = self.path_guard.resolve_restore_destination(
                str(self.root_dir / relative)
            )
            expected_hash = str(entry.get('sha256') or '')
            if not expected_hash or sha256_file(source) != expected_hash:
                entry['status'] = 'corrupt'
                report['file_conflicts'].append(
                    {'path': relative, 'reason': '回收站檔案雜湊不符，已保留原檔'}
                )
                continue
            if destination.exists():
                entry['status'] = 'conflict'
                report['file_conflicts'].append(
                    {'path': relative, 'reason': '原位已有同名檔，未覆寫'}
                )
                continue

            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
            if sha256_file(destination) != expected_hash:
                source.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(destination), str(source))
                entry['status'] = 'corrupt'
                report['file_conflicts'].append(
                    {'path': relative, 'reason': '還原後雜湊不符，檔案已搬回回收站'}
                )
                continue
            entry['status'] = 'restored'
            report['restored_files'].append({'path': relative, 'recovered_manifest': False})

        pending_by_table: dict[str, list[dict[str, Any]]] = {}
        if selected_paths is None:
            for snapshot in payload.get('csv_rows', []):
                if snapshot.get('restore_status') == 'restored':
                    continue
                table = str(snapshot.get('table') or '')
                pending_by_table.setdefault(table, []).append(snapshot)

        for table, snapshots in pending_by_table.items():
            result = csv_store.restore_rows(table, snapshots)
            inserted_keys = {self._snapshot_key(item) for item in result['inserted']}
            for snapshot in snapshots:
                key = self._snapshot_key(snapshot)
                if key in inserted_keys:
                    snapshot['restore_status'] = 'restored'
                    report['csv_inserted'].append(
                        {'table': table, 'identity_key': snapshot.get('identity_key', {})}
                    )
            for item in result['skipped']:
                report['csv_skipped'].append(
                    {
                        'table': table,
                        'identity_key': item['snapshot'].get('identity_key', {}),
                        'reason': item['reason'],
                    }
                )

        files_pending = any(
            entry.get('status') != 'restored' for entry in payload.get('files', [])
        )
        csv_pending = any(
            row.get('restore_status') != 'restored' for row in payload.get('csv_rows', [])
        )
        payload['state'] = 'partially_restored' if files_pending or csv_pending else 'restored'
        payload['last_restore_at'] = datetime.now(timezone.utc).isoformat()
        self._write_manifest(batch_dir, payload)
        report['state'] = payload['state']
        return report


# 正式 Web 路由共用的回收站管理實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
trash_manager = TrashManager(ROOT_DIR)
