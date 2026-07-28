'''管理 Web 控制台本機設定，使用 JSON 原子寫入避免半份檔案。'''

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


# v1.1 新增 expert_mode 與 last_defaults（候選數、take 數、常用情緒），舊設定檔缺鍵時自動補預設值。
DEFAULT_LAST_DEFAULTS = {'audition_count': 10, 'take_count': 3, 'emotions': []}
DEFAULT_TRASH_AUTO_CLEANUP = {'enabled': False, 'days': 30}
DEFAULT_WORKSPACE_CONTEXT = {
    'selected_project_id': '__all__',
    'selected_character_id': '',
    'expanded_project_ids': [],
    'sidebar_collapsed': False,
    'sidebar_width': 300,
    'overview_view_mode': 'card',
    'last_character_by_project': {},
}
DEFAULT_SETTINGS = {
    'server': '',
    'expert_mode': False,
    'last_defaults': DEFAULT_LAST_DEFAULTS,
    'trash_auto_cleanup': DEFAULT_TRASH_AUTO_CLEANUP,
    'ref_audio_trim_silence': True,
    'workspace_context': DEFAULT_WORKSPACE_CONTEXT,
}

# 常用情緒清單的保護上限，避免設定檔被塞爆。
MAX_EMOTIONS = 30
MAX_EMOTION_LENGTH = 60
MAX_WORKSPACE_IDS = 500
MAX_WORKSPACE_ID_LENGTH = 160


class SettingsValidationError(ValueError):
    '''代表設定內容的型別或值無法接受。'''


class SettingsStore:
    '''讀寫專案根目錄的 webui_config.json。'''

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path = self.root_dir / 'webui_config.json'

    def read(self) -> dict[str, Any]:
        '''讀取設定；首次執行時建立含預設值的設定檔。'''
        if not self.path.exists():
            return self.write(DEFAULT_SETTINGS)
        try:
            payload = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as error:
            raise SettingsValidationError(f'無法讀取 webui_config.json：{error}') from error
        return self.validate(payload)

    def _validate_server(self, payload: dict[str, Any]) -> str:
        '''只接受字串型別的 server 覆寫；空字串代表自動偵測。'''
        server = payload.get('server', '')
        if not isinstance(server, str):
            raise SettingsValidationError('server 必須是字串')
        server = server.strip()
        if len(server) > 255 or any(character.isspace() for character in server):
            raise SettingsValidationError('server 不可含空白且長度不得超過 255 字元')
        return server

    def _validate_last_defaults(self, payload: dict[str, Any]) -> dict[str, Any]:
        '''驗證預設值記憶：候選數與 take 數為正整數、情緒為字串清單。'''
        raw = payload.get('last_defaults', DEFAULT_LAST_DEFAULTS)
        if not isinstance(raw, dict):
            raise SettingsValidationError('last_defaults 必須是物件')
        defaults: dict[str, Any] = {}
        for key in ('audition_count', 'take_count'):
            value = raw.get(key, DEFAULT_LAST_DEFAULTS[key])
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 999:
                raise SettingsValidationError(f'last_defaults.{key} 必須是 1～999 的整數')
            defaults[key] = value
        emotions = raw.get('emotions', [])
        if not isinstance(emotions, list) or any(not isinstance(item, str) for item in emotions):
            raise SettingsValidationError('last_defaults.emotions 必須是字串清單')
        cleaned: list[str] = []
        for item in emotions:
            text = item.strip()
            if not text or len(text) > MAX_EMOTION_LENGTH or text in cleaned:
                continue
            cleaned.append(text)
        defaults['emotions'] = cleaned[:MAX_EMOTIONS]
        return defaults

    @staticmethod
    def _workspace_id(value: Any, path: str, *, allow_empty: bool = True) -> str:
        '''驗證純 UI 工作上下文使用的 project／character 識別字串。'''
        if not isinstance(value, str):
            raise SettingsValidationError(f'{path} 必須是字串')
        cleaned = value.strip()
        if not allow_empty and not cleaned:
            raise SettingsValidationError(f'{path} 不可空白')
        if len(cleaned) > MAX_WORKSPACE_ID_LENGTH:
            raise SettingsValidationError(
                f'{path} 最多 {MAX_WORKSPACE_ID_LENGTH} 個字元'
            )
        if any(ord(character) < 32 for character in cleaned):
            raise SettingsValidationError(f'{path} 不可包含控制字元')
        return cleaned

    def _validate_workspace_context(self, payload: dict[str, Any]) -> dict[str, Any]:
        '''驗證跨頁簽選取與側欄偏好；membership 不得存入此設定。'''
        raw = payload.get('workspace_context', DEFAULT_WORKSPACE_CONTEXT)
        if not isinstance(raw, dict):
            raise SettingsValidationError('workspace_context 必須是物件')
        selected_project_id = self._workspace_id(
            raw.get(
                'selected_project_id',
                DEFAULT_WORKSPACE_CONTEXT['selected_project_id'],
            ),
            'workspace_context.selected_project_id',
        )
        selected_character_id = self._workspace_id(
            raw.get('selected_character_id', ''),
            'workspace_context.selected_character_id',
        )
        expanded = raw.get('expanded_project_ids', [])
        if (
            not isinstance(expanded, list)
            or len(expanded) > MAX_WORKSPACE_IDS
            or any(not isinstance(item, str) for item in expanded)
        ):
            raise SettingsValidationError(
                f'workspace_context.expanded_project_ids 必須是不超過 {MAX_WORKSPACE_IDS} 筆的字串陣列'
            )
        expanded_ids: list[str] = []
        for item in expanded:
            project_id = self._workspace_id(
                item,
                'workspace_context.expanded_project_ids',
                allow_empty=False,
            )
            if project_id not in expanded_ids:
                expanded_ids.append(project_id)

        sidebar_collapsed = raw.get('sidebar_collapsed', False)
        if not isinstance(sidebar_collapsed, bool):
            raise SettingsValidationError(
                'workspace_context.sidebar_collapsed 必須是布林值'
            )
        sidebar_width = raw.get('sidebar_width', 300)
        if (
            isinstance(sidebar_width, bool)
            or not isinstance(sidebar_width, int)
            or not 220 <= sidebar_width <= 480
        ):
            raise SettingsValidationError(
                'workspace_context.sidebar_width 必須是 220～480 的整數'
            )
        overview_view_mode = raw.get('overview_view_mode', 'card')
        if overview_view_mode not in {'card', 'list'}:
            raise SettingsValidationError(
                'workspace_context.overview_view_mode 必須是 card 或 list'
            )
        last_character = raw.get('last_character_by_project', {})
        if (
            not isinstance(last_character, dict)
            or len(last_character) > MAX_WORKSPACE_IDS
        ):
            raise SettingsValidationError(
                f'workspace_context.last_character_by_project 必須是不超過 {MAX_WORKSPACE_IDS} 筆的物件'
            )
        last_character_by_project: dict[str, str] = {}
        for raw_project_id, raw_character_id in last_character.items():
            project_id = self._workspace_id(
                raw_project_id,
                'workspace_context.last_character_by_project.project_id',
                allow_empty=False,
            )
            character_id = self._workspace_id(
                raw_character_id,
                f'workspace_context.last_character_by_project.{project_id}',
                allow_empty=False,
            )
            last_character_by_project[project_id] = character_id
        return {
            'selected_project_id': selected_project_id or '__all__',
            'selected_character_id': selected_character_id,
            'expanded_project_ids': expanded_ids,
            'sidebar_collapsed': sidebar_collapsed,
            'sidebar_width': sidebar_width,
            'overview_view_mode': overview_view_mode,
            'last_character_by_project': last_character_by_project,
        }

    def validate(self, payload: Any) -> dict[str, Any]:
        '''驗證整份設定；缺少的新欄位以預設值補齊，維持舊設定檔相容。'''
        if not isinstance(payload, dict):
            raise SettingsValidationError('設定內容必須是物件')
        expert_mode = payload.get('expert_mode', False)
        if not isinstance(expert_mode, bool):
            raise SettingsValidationError('expert_mode 必須是布林值')
        cleanup = payload.get('trash_auto_cleanup', DEFAULT_TRASH_AUTO_CLEANUP)
        if not isinstance(cleanup, dict):
            raise SettingsValidationError('trash_auto_cleanup 必須是物件')
        cleanup_enabled = cleanup.get('enabled', False)
        cleanup_days = cleanup.get('days', 30)
        if not isinstance(cleanup_enabled, bool):
            raise SettingsValidationError('trash_auto_cleanup.enabled 必須是布林值')
        if (
            isinstance(cleanup_days, bool)
            or not isinstance(cleanup_days, int)
            or not 1 <= cleanup_days <= 3650
        ):
            raise SettingsValidationError('trash_auto_cleanup.days 必須是 1～3650 的整數')
        trim_silence = payload.get('ref_audio_trim_silence', True)
        if not isinstance(trim_silence, bool):
            raise SettingsValidationError('ref_audio_trim_silence 必須是布林值')
        return {
            'server': self._validate_server(payload),
            'expert_mode': expert_mode,
            'last_defaults': self._validate_last_defaults(payload),
            'trash_auto_cleanup': {
                'enabled': cleanup_enabled,
                'days': cleanup_days,
            },
            'ref_audio_trim_silence': trim_silence,
            'workspace_context': self._validate_workspace_context(payload),
        }

    def write(self, payload: Any) -> dict[str, Any]:
        '''驗證後寫入暫存檔，再以 replace 原子替換正式設定檔。'''
        settings = self.validate(payload)
        self.root_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f'.{self.path.name}.{os.getpid()}.tmp')
        try:
            temporary.write_text(
                json.dumps(settings, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )
            temporary.replace(self.path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return settings


# 正式 Web UI 共用的設定儲存實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
settings_store = SettingsStore(ROOT_DIR)
