'''管理 Web 控制台本機設定，使用 JSON 原子寫入避免半份檔案。'''

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


# v1.1 新增 expert_mode 與 last_defaults（候選數、take 數、常用情緒），舊設定檔缺鍵時自動補預設值。
DEFAULT_LAST_DEFAULTS = {'audition_count': 10, 'take_count': 3, 'emotions': []}
DEFAULT_TRASH_AUTO_CLEANUP = {'enabled': False, 'days': 30}
DEFAULT_SETTINGS = {
    'server': '',
    'expert_mode': False,
    'last_defaults': DEFAULT_LAST_DEFAULTS,
    'trash_auto_cleanup': DEFAULT_TRASH_AUTO_CLEANUP,
    'ref_audio_trim_silence': True,
}

# 常用情緒清單的保護上限，避免設定檔被塞爆。
MAX_EMOTIONS = 30
MAX_EMOTION_LENGTH = 60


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
