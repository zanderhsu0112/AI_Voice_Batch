'''管理 Web 控制台本機設定，使用 JSON 原子寫入避免半份檔案。'''

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


DEFAULT_SETTINGS = {'server': ''}


class SettingsValidationError(ValueError):
    '''代表設定內容的型別或值無法接受。'''


class SettingsStore:
    '''讀寫專案根目錄的 webui_config.json。'''

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.path = self.root_dir / 'webui_config.json'

    def read(self) -> dict[str, str]:
        '''讀取設定；首次執行時建立含預設值的設定檔。'''
        if not self.path.exists():
            return self.write(DEFAULT_SETTINGS)
        try:
            payload = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as error:
            raise SettingsValidationError(f'無法讀取 webui_config.json：{error}') from error
        return self.validate(payload)

    def validate(self, payload: Any) -> dict[str, str]:
        '''只接受字串型別的 server 覆寫；空字串代表自動偵測。'''
        if not isinstance(payload, dict):
            raise SettingsValidationError('設定內容必須是物件')
        server = payload.get('server', '')
        if not isinstance(server, str):
            raise SettingsValidationError('server 必須是字串')
        server = server.strip()
        if len(server) > 255 or any(character.isspace() for character in server):
            raise SettingsValidationError('server 不可含空白且長度不得超過 255 字元')
        return {'server': server}

    def write(self, payload: Any) -> dict[str, str]:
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
