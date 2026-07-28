'''管理專案／角色邏輯工作樹，提供驗證、備份、原子寫入與一致性診斷。'''

from __future__ import annotations

import csv
import json
import os
import shutil
import threading
import unicodedata
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


PROJECTS_SCHEMA_VERSION = 1
PROJECTS_BACKUP_LIMIT = 30
PROJECT_NAME_MAX_LENGTH = 80
PROJECT_ID_MAX_LENGTH = 80
VIRTUAL_PROJECT_NAMES = {'全部角色', '未分類', '已封存'}


class ProjectsError(RuntimeError):
    '''專案資料層無法完成要求的操作。'''

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 409,
        code: str = 'projects_error',
        issues: Iterable[Mapping[str, Any]] = (),
        backups: Iterable[str] = (),
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.issues = [dict(issue) for issue in issues]
        self.backups = [str(path) for path in backups]


class ProjectsValidationError(ProjectsError):
    '''準備寫入的專案資料不符合固定 schema。'''

    def __init__(self, issues: Iterable[Mapping[str, Any]]) -> None:
        normalized = [dict(issue) for issue in issues]
        message = normalized[0]['message'] if normalized else 'projects.json 格式不正確'
        super().__init__(
            message,
            status_code=422,
            code='validation_error',
            issues=normalized,
        )


class ProjectsDataError(ProjectsError):
    '''正式 projects.json 已損壞，必須先由使用者修復。'''


_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.RLock] = {}


def _lock_for(path: Path) -> threading.RLock:
    '''讓同一正式檔的不同 store 實例仍共用同一把程序內鎖。'''
    key = os.path.normcase(str(path.resolve(strict=False)))
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _read_csv_characters(path: Path, *, inherit_blank: bool = False) -> list[str]:
    '''從單張核心 CSV 讀出角色技術 ID，必要時展開留空沿用。'''
    if not path.is_file():
        return []
    characters: list[str] = []
    current = ''
    with path.open('r', encoding='utf-8-sig', newline='') as file:
        for row in csv.DictReader(file):
            character_id = str(row.get('character_id') or '').strip()
            if character_id:
                current = character_id
            elif inherit_blank:
                character_id = current
            if character_id and character_id not in characters:
                characters.append(character_id)
    return characters


def project_character_ids(root_dir: Path) -> list[str]:
    '''從四張核心 CSV 收集目前有效角色，保留第一次出現順序。'''
    data_dir = Path(root_dir) / 'data'
    characters: list[str] = []
    for filename, inherit_blank in (
        ('voice_design.csv', True),
        ('voice_selection.csv', False),
        ('voice_profiles.csv', False),
        ('script.csv', False),
    ):
        for character_id in _read_csv_characters(
            data_dir / filename,
            inherit_blank=inherit_blank,
        ):
            if character_id not in characters:
                characters.append(character_id)
    return characters


class ProjectStore:
    '''讀寫 data/projects.json，membership 只保存技術角色 ID。'''

    def __init__(
        self,
        root_dir: Path,
        *,
        backup_limit: int = PROJECTS_BACKUP_LIMIT,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path = self.root_dir / 'data' / 'projects.json'
        self.backup_dir = self.root_dir / 'data' / 'backups'
        self.backup_limit = max(1, int(backup_limit))
        self._lock = _lock_for(self.path)

    @staticmethod
    def empty_payload() -> dict[str, Any]:
        '''建立第一版的空專案結構。'''
        return {'version': PROJECTS_SCHEMA_VERSION, 'projects': []}

    @staticmethod
    def _issue(path: str, message: str, *, severity: str = 'error') -> dict[str, str]:
        '''建立 API 與 doctor 共用的一致性問題格式。'''
        return {'path': path, 'message': message, 'severity': severity}

    @staticmethod
    def _valid_name(value: Any, path: str, issues: list[dict[str, str]]) -> str:
        '''正規化專案名稱並拒絕空白、控制字元與系統虛擬節點。'''
        if not isinstance(value, str):
            issues.append(ProjectStore._issue(path, '專案名稱必須是字串'))
            return ''
        name = value.strip()
        if not name:
            issues.append(ProjectStore._issue(path, '專案名稱不可空白'))
        elif len(name) > PROJECT_NAME_MAX_LENGTH:
            issues.append(
                ProjectStore._issue(path, f'專案名稱最多 {PROJECT_NAME_MAX_LENGTH} 個字元')
            )
        elif any(unicodedata.category(character).startswith('C') for character in name):
            issues.append(ProjectStore._issue(path, '專案名稱不可包含控制或不可見字元'))
        elif name.casefold() in {item.casefold() for item in VIRTUAL_PROJECT_NAMES}:
            issues.append(ProjectStore._issue(path, f'「{name}」是系統保留名稱'))
        return name

    @staticmethod
    def _valid_project_id(value: Any, path: str, issues: list[dict[str, str]]) -> str:
        '''驗證穩定 project_id；建立後不因改名而變更。'''
        if not isinstance(value, str):
            issues.append(ProjectStore._issue(path, 'project_id 必須是字串'))
            return ''
        project_id = value.strip()
        if (
            not project_id
            or len(project_id) > PROJECT_ID_MAX_LENGTH
            or any(not (character.isascii() and (character.isalnum() or character in '_-')) for character in project_id)
        ):
            issues.append(
                ProjectStore._issue(
                    path,
                    'project_id 只可使用 1～80 個 ASCII 英數字、底線或連字號',
                )
            )
        return project_id

    def validate(self, payload: Any) -> dict[str, Any]:
        '''驗證整份 projects.json 並回傳欄位固定、可安全寫入的資料。'''
        issues: list[dict[str, str]] = []
        if not isinstance(payload, dict):
            raise ProjectsValidationError(
                [self._issue('$', 'projects.json 根節點必須是物件')]
            )
        version = payload.get('version')
        if version != PROJECTS_SCHEMA_VERSION:
            issues.append(
                self._issue(
                    'version',
                    f'projects.json version 必須是 {PROJECTS_SCHEMA_VERSION}',
                )
            )
        raw_projects = payload.get('projects')
        if not isinstance(raw_projects, list):
            issues.append(self._issue('projects', 'projects 必須是陣列'))
            raise ProjectsValidationError(issues)

        projects: list[dict[str, Any]] = []
        seen_ids: dict[str, str] = {}
        seen_names: dict[str, str] = {}
        seen_characters: dict[str, str] = {}
        for index, raw_project in enumerate(raw_projects):
            base = f'projects[{index}]'
            if not isinstance(raw_project, dict):
                issues.append(self._issue(base, '每個專案都必須是物件'))
                continue
            project_id = self._valid_project_id(
                raw_project.get('project_id'),
                f'{base}.project_id',
                issues,
            )
            name = self._valid_name(raw_project.get('name'), f'{base}.name', issues)
            id_key = project_id.casefold()
            name_key = name.casefold()
            if project_id and id_key in seen_ids:
                issues.append(
                    self._issue(
                        f'{base}.project_id',
                        f'project_id「{project_id}」與 {seen_ids[id_key]} 重複',
                    )
                )
            elif project_id:
                seen_ids[id_key] = f'{base}.project_id'
            if name and name_key in seen_names:
                issues.append(
                    self._issue(
                        f'{base}.name',
                        f'專案名稱「{name}」與 {seen_names[name_key]} 重複',
                    )
                )
            elif name:
                seen_names[name_key] = f'{base}.name'

            archived = raw_project.get('archived', False)
            if not isinstance(archived, bool):
                issues.append(self._issue(f'{base}.archived', 'archived 必須是布林值'))
                archived = False
            sort_order = raw_project.get('sort_order', (index + 1) * 10)
            if isinstance(sort_order, bool) or not isinstance(sort_order, int):
                issues.append(self._issue(f'{base}.sort_order', 'sort_order 必須是整數'))
                sort_order = (index + 1) * 10

            raw_characters = raw_project.get('character_ids', [])
            character_ids: list[str] = []
            local_characters: set[str] = set()
            if not isinstance(raw_characters, list):
                issues.append(
                    self._issue(f'{base}.character_ids', 'character_ids 必須是字串陣列')
                )
                raw_characters = []
            for character_index, raw_character in enumerate(raw_characters):
                character_path = f'{base}.character_ids[{character_index}]'
                if not isinstance(raw_character, str) or not raw_character.strip():
                    issues.append(self._issue(character_path, '角色 ID 必須是非空白字串'))
                    continue
                character_id = raw_character.strip()
                character_key = character_id.casefold()
                if character_key in local_characters:
                    issues.append(
                        self._issue(character_path, f'角色「{character_id}」在同一專案重複')
                    )
                    continue
                local_characters.add(character_key)
                if character_key in seen_characters:
                    issues.append(
                        self._issue(
                            character_path,
                            f'角色「{character_id}」已屬於 {seen_characters[character_key]}',
                        )
                    )
                else:
                    seen_characters[character_key] = name or project_id or base
                character_ids.append(character_id)

            projects.append(
                {
                    'project_id': project_id,
                    'name': name,
                    'archived': archived,
                    'sort_order': sort_order,
                    'character_ids': character_ids,
                }
            )
        if issues:
            raise ProjectsValidationError(issues)
        return {'version': PROJECTS_SCHEMA_VERSION, 'projects': projects}

    def _backup_paths(self) -> list[Path]:
        '''列出目前可供人工修復的 projects.json 備份，最新者在前。'''
        if not self.backup_dir.is_dir():
            return []
        return sorted(
            self.backup_dir.glob('projects_*.json'),
            key=lambda path: path.stat().st_mtime_ns,
            reverse=True,
        )

    def _data_error(
        self,
        message: str,
        *,
        issues: Iterable[Mapping[str, Any]] = (),
    ) -> ProjectsDataError:
        '''建立不會靜默清空正式檔的阻斷錯誤。'''
        return ProjectsDataError(
            message,
            status_code=409,
            code='projects_data_invalid',
            issues=issues,
            backups=[
                path.relative_to(self.root_dir).as_posix()
                for path in self._backup_paths()
            ],
        )

    def _read_locked(self, *, create: bool = True) -> dict[str, Any]:
        '''在鎖內讀取與驗證正式資料；缺檔時才建立空結構。'''
        if not self.path.exists():
            payload = self.empty_payload()
            if create:
                self._write_locked(payload, create_backup=False)
            return payload
        try:
            payload = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as error:
            raise self._data_error(f'projects.json 損壞或無法讀取：{error}') from error
        try:
            return self.validate(payload)
        except ProjectsValidationError as error:
            raise self._data_error(
                f'projects.json 驗證失敗：{error}',
                issues=error.issues,
            ) from error

    def read(self, *, create: bool = True) -> dict[str, Any]:
        '''讀取正式專案資料，回傳副本避免呼叫端就地污染。'''
        with self._lock:
            return deepcopy(self._read_locked(create=create))

    def _backup_current(self) -> None:
        '''在每次正式資料變更前保存可還原副本，並沿用 30 份保留策略。'''
        if not self.path.is_file():
            return
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
        destination = self.backup_dir / f'projects_{stamp}_{uuid.uuid4().hex[:6]}.json'
        shutil.copy2(self.path, destination)
        backups = self._backup_paths()
        for stale in backups[self.backup_limit:]:
            stale.unlink()

    def _write_locked(
        self,
        payload: Any,
        *,
        create_backup: bool = True,
    ) -> dict[str, Any]:
        '''在鎖內備份並以同目錄暫存檔原子替換正式 JSON。'''
        normalized = self.validate(payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if create_backup:
            self._backup_current()
        temporary = self.path.parent / f'.projects.{uuid.uuid4().hex}.tmp'
        try:
            with temporary.open('x', encoding='utf-8', newline='\n') as file:
                json.dump(normalized, file, ensure_ascii=False, indent=2)
                file.write('\n')
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return normalized

    def write(self, payload: Any) -> dict[str, Any]:
        '''驗證、備份並原子寫入整份專案資料。'''
        with self._lock:
            return deepcopy(self._write_locked(payload))

    def snapshot(self) -> dict[str, Any]:
        '''取得生命週期交易使用的 projects.json 完整快照。'''
        return self.read()

    def restore_snapshot(self, snapshot: Mapping[str, Any]) -> dict[str, Any]:
        '''交易失敗時把已驗證快照原子寫回，不刪除任何其他資料。'''
        with self._lock:
            return deepcopy(self._write_locked(dict(snapshot)))

    @staticmethod
    def _project(payload: Mapping[str, Any], project_id: str) -> dict[str, Any]:
        '''依穩定 ID 找專案，不以顯示名稱當鍵。'''
        target = str(project_id or '').strip()
        for project in payload.get('projects', []):
            if project['project_id'] == target:
                return project
        raise ProjectsError(
            f'找不到專案：{target}',
            status_code=404,
            code='project_not_found',
        )

    @staticmethod
    def membership(payload: Mapping[str, Any], character_id: str) -> str | None:
        '''回傳角色目前所屬 project_id；未分類回傳 None。'''
        character_key = str(character_id or '').strip().casefold()
        for project in payload.get('projects', []):
            if any(str(item).casefold() == character_key for item in project['character_ids']):
                return project['project_id']
        return None

    def create_project(self, name: str) -> dict[str, Any]:
        '''建立不含角色的新專案並回傳穩定 project_id。'''
        with self._lock:
            payload = self._read_locked()
            project_id = f'proj_{uuid.uuid4().hex[:12]}'
            sort_order = max(
                (int(project['sort_order']) for project in payload['projects']),
                default=0,
            ) + 10
            project = {
                'project_id': project_id,
                'name': str(name or '').strip(),
                'archived': False,
                'sort_order': sort_order,
                'character_ids': [],
            }
            payload['projects'].append(project)
            saved = self._write_locked(payload)
            return deepcopy(self._project(saved, project_id))

    def rename_project(self, project_id: str, name: str) -> dict[str, Any]:
        '''只修改專案顯示名稱，穩定 ID 與 membership 完全不變。'''
        with self._lock:
            payload = self._read_locked()
            project = self._project(payload, project_id)
            project['name'] = str(name or '').strip()
            saved = self._write_locked(payload)
            return deepcopy(self._project(saved, project_id))

    def set_archived(self, project_id: str, archived: bool) -> dict[str, Any]:
        '''封存或取消封存；角色 membership 保持原樣。'''
        with self._lock:
            payload = self._read_locked()
            project = self._project(payload, project_id)
            project['archived'] = bool(archived)
            saved = self._write_locked(payload)
            return deepcopy(self._project(saved, project_id))

    def delete_empty_project(self, project_id: str) -> dict[str, Any]:
        '''只允許刪除完全空白的專案，不涉及角色、CSV 或音訊。'''
        with self._lock:
            payload = self._read_locked()
            project = self._project(payload, project_id)
            if project['character_ids']:
                raise ProjectsError(
                    '非空專案不可刪除；請先移動或移除專案內角色',
                    status_code=409,
                    code='project_not_empty',
                )
            payload['projects'] = [
                item for item in payload['projects']
                if item['project_id'] != project_id
            ]
            self._write_locked(payload)
            return {'project_id': project_id, 'deleted': True}

    def move_character(
        self,
        character_id: str,
        target_project_id: str | None,
        *,
        valid_character_ids: Iterable[str] | None = None,
        allow_archived_target: bool = False,
    ) -> dict[str, Any]:
        '''一次原子更新角色歸屬；target=None 表示移到未分類。'''
        character = str(character_id or '').strip()
        if not character:
            raise ProjectsError('角色 ID 不可空白', status_code=422, code='invalid_character')
        valid = list(valid_character_ids) if valid_character_ids is not None else project_character_ids(self.root_dir)
        canonical = next(
            (item for item in valid if item.casefold() == character.casefold()),
            '',
        )
        if not canonical:
            raise ProjectsError(
                f'找不到角色：{character}',
                status_code=404,
                code='character_not_found',
            )
        character = canonical
        with self._lock:
            payload = self._read_locked()
            original_project_id = self.membership(payload, character)
            target_id = str(target_project_id or '').strip() or None
            if target_id is not None:
                target = self._project(payload, target_id)
                if target['archived'] and not allow_archived_target:
                    raise ProjectsError(
                        '封存專案不可作為移動目標',
                        status_code=409,
                        code='archived_target',
                    )
            if original_project_id == target_id:
                return {
                    'character_id': character,
                    'original_project_id': original_project_id,
                    'target_project_id': target_id,
                    'no_op': True,
                }
            for project in payload['projects']:
                project['character_ids'] = [
                    item for item in project['character_ids']
                    if item.casefold() != character.casefold()
                ]
            if target_id is not None:
                self._project(payload, target_id)['character_ids'].append(character)
            self._write_locked(payload)
            return {
                'character_id': character,
                'original_project_id': original_project_id,
                'target_project_id': target_id,
                'no_op': False,
            }

    def remove_character(self, character_id: str) -> str | None:
        '''角色真正刪除時移除 membership，回傳原 project_id 供 trash metadata。'''
        character = str(character_id or '').strip()
        with self._lock:
            payload = self._read_locked()
            original_project_id = self.membership(payload, character)
            if original_project_id is None:
                return None
            for project in payload['projects']:
                project['character_ids'] = [
                    item for item in project['character_ids']
                    if item.casefold() != character.casefold()
                ]
            self._write_locked(payload)
            return original_project_id

    def replace_character_id(self, old_name: str, new_name: str) -> bool:
        '''角色完整改名交易中同步 membership；未歸類角色不建立新歸屬。'''
        old_key = str(old_name or '').strip().casefold()
        new_character = str(new_name or '').strip()
        if not old_key or not new_character:
            raise ProjectsError('角色新舊 ID 不可空白', status_code=422, code='invalid_character')
        with self._lock:
            payload = self._read_locked()
            changed = False
            for project in payload['projects']:
                next_ids: list[str] = []
                for character_id in project['character_ids']:
                    if character_id.casefold() == old_key:
                        next_ids.append(new_character)
                        changed = True
                    else:
                        next_ids.append(character_id)
                project['character_ids'] = next_ids
            if changed:
                self._write_locked(payload)
            return changed

    def restore_character_membership(
        self,
        character_id: str,
        original_project_id: str | None,
    ) -> dict[str, Any]:
        '''角色還原時優先回原專案；原專案不存在則保持未分類。'''
        target_id = str(original_project_id or '').strip() or None
        with self._lock:
            payload = self._read_locked()
            if target_id is not None and not any(
                project['project_id'] == target_id for project in payload['projects']
            ):
                target_id = None
        return self.move_character(
            character_id,
            target_id,
            valid_character_ids=[character_id],
            allow_archived_target=True,
        )

    def doctor(self, valid_character_ids: Iterable[str] | None = None) -> dict[str, Any]:
        '''回報 schema、損壞、重複歸屬與不存在角色，不做自動修復。'''
        valid = list(valid_character_ids) if valid_character_ids is not None else project_character_ids(self.root_dir)
        valid_keys = {item.casefold() for item in valid}
        try:
            payload = self.read()
        except ProjectsError as error:
            return {
                'status': 'fail',
                'schema_version': PROJECTS_SCHEMA_VERSION,
                'issues': error.issues or [
                    self._issue('data/projects.json', str(error))
                ],
                'backups': error.backups,
            }
        issues: list[dict[str, str]] = []
        for project in payload['projects']:
            for character_id in project['character_ids']:
                if character_id.casefold() not in valid_keys:
                    issues.append(
                        self._issue(
                            f"projects.{project['project_id']}.character_ids",
                            f'角色「{character_id}」目前不存在於核心資料',
                            severity='warning',
                        )
                    )
        return {
            'status': 'warn' if issues else 'pass',
            'schema_version': payload['version'],
            'issues': issues,
            'backups': [
                path.relative_to(self.root_dir).as_posix()
                for path in self._backup_paths()
            ],
        }

    @staticmethod
    def _pending(summary: Mapping[str, Any]) -> bool:
        '''沿用現有角色流程摘要判斷是否仍有待處理事項。'''
        if not summary:
            return True
        if not summary.get('profile_ref_exists'):
            return True
        required = int(summary.get('script_take_total') or 0)
        completed = int(summary.get('production_completed') or 0)
        return required > completed

    def tree_summary(
        self,
        valid_character_ids: Iterable[str] | None = None,
        character_summaries: Iterable[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        '''組成 GET /api/projects 所需樹資料，不把衍生完成度寫回 JSON。'''
        characters = list(valid_character_ids) if valid_character_ids is not None else project_character_ids(self.root_dir)
        payload = self.read()
        valid_by_key = {
            character_id.casefold(): character_id
            for character_id in characters
        }
        summary_by_key = {
            str(item.get('character_id') or '').casefold(): dict(item)
            for item in character_summaries
            if str(item.get('character_id') or '')
        }
        membership_by_key = {
            character_id.casefold(): project['project_id']
            for project in payload['projects']
            for character_id in project['character_ids']
        }
        assigned_keys = set(membership_by_key)
        projects: list[dict[str, Any]] = []
        for project in sorted(
            payload['projects'],
            key=lambda item: (item['sort_order'], item['name'].casefold()),
        ):
            item = deepcopy(project)
            active_ids = [
                valid_by_key[character_id.casefold()]
                for character_id in project['character_ids']
                if character_id.casefold() in valid_by_key
            ]
            item['character_count'] = len(active_ids)
            item['pending_character_count'] = sum(
                int(self._pending(summary_by_key.get(character_id.casefold(), {})))
                for character_id in active_ids
            )
            projects.append(item)
        unassigned = [
            character_id for character_id in characters
            if character_id.casefold() not in assigned_keys
        ]
        doctor = self.doctor(characters)
        character_items = []
        for character_id in characters:
            key = character_id.casefold()
            summary = {'character_id': character_id, **summary_by_key.get(key, {})}
            summary['project_id'] = membership_by_key.get(key)
            summary['pending'] = self._pending(summary)
            character_items.append(summary)
        return {
            'version': payload['version'],
            'projects': projects,
            'unassigned_character_ids': unassigned,
            'characters': character_items,
            'issues': doctor['issues'],
            'doctor_status': doctor['status'],
        }


# 正式 Web 路由共用的專案資料管理實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
project_store = ProjectStore(ROOT_DIR)
