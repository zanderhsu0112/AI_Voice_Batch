'''集中管理機器層設定（v1.2 P1 組態集中化）。

讀取優先序：CLI 參數 ＞ 環境變數（前綴 AVB_）＞ config/app_config.json ＞ 內建預設。
CLI 層由各進入點在呼叫處以 resolve() 傳入；本模組負責 env／config／default 三層，
並替每一個設定記錄「生效值來自哪一層」，供 check／doctor 一眼查出為什麼連到這台。

設定檔規則：
- config/app_config.json 是機器層設定（已列入 .gitignore），範本見 config/app_config.example.json。
- 以底線開頭的鍵（如 "_說明"）視為註解，讀取時一律忽略。
- 值為 null 或空字串時視同「未設定」，會往下層（內建預設）尋找，
  因此直接複製範本檔不會覆蓋掉任何內建預設。
'''

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping

from speech_budget import AUTO

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT_DIR / 'config' / 'app_config.json'

# 環境變數前綴：comfy.server → AVB_COMFY_SERVER。
ENV_PREFIX = 'AVB_'


class ConfigError(ValueError):
    '''代表設定值無法解析或不合法。'''


def _builtin_defaults() -> dict[str, Any]:
    '''內建預設值；必須與 v1.1 的散落常數行為完全一致（P1 零行為變化）。'''
    return {
        'comfy.server': 'auto',
        'comfy.probe_hosts': ['127.0.0.1:8000', '127.0.0.1:8188', '127.0.0.1:8189', '127.0.0.1:8190'],
        'comfy.timeout_seconds': 30.0,
        # P2 起預設 http（走 ComfyUI 上傳端點，本機與遠端一體適用）；copy 供離線或特殊安裝。
        'comfy.ref_upload_mode': 'http',
        'comfy.input_dir': str(Path.home() / 'Documents' / 'ComfyUI' / 'input'),
        # v1.5 L2 起三個生成上限預設為 "auto"：依台詞長度逐句推算（見 speech_budget）。
        # 填明確數字即回到 v1.4 的固定上限行為（舊值分別為 64／20／30）。
        'generation.max_new_tokens': AUTO,
        'generation.max_duration_stage1': AUTO,
        'generation.max_duration_stage2': AUTO,
    }


def _parse_server(raw: Any, key: str) -> str:
    '''伺服器位址："auto" 或 "host:port"，不可含空白。'''
    if not isinstance(raw, str):
        raise ConfigError(f'{key} 必須是字串（"auto" 或 "host:port"）')
    value = raw.strip()
    if any(character.isspace() for character in value):
        raise ConfigError(f'{key} 不可含空白：{raw!r}')
    return value


def _parse_host_list(raw: Any, key: str) -> list[str]:
    '''探測主機清單：config 層是字串陣列；env 層是逗號分隔字串。'''
    if isinstance(raw, str):
        items: list[Any] = [part.strip() for part in raw.split(',')]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ConfigError(f'{key} 必須是字串陣列（env 層用逗號分隔）')
    hosts: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f'{key} 內每一項都必須是非空字串：{item!r}')
        host = item.strip()
        if any(character.isspace() for character in host):
            raise ConfigError(f'{key} 內不可含空白：{item!r}')
        if host not in hosts:
            hosts.append(host)
    if not hosts:
        raise ConfigError(f'{key} 至少要有一個主機')
    return hosts


def _parse_positive_float(raw: Any, key: str) -> float:
    '''正浮點數（秒數、時長上限）。'''
    if isinstance(raw, bool):
        raise ConfigError(f'{key} 必須是正數')
    if isinstance(raw, (int, float)):
        value = float(raw)
    elif isinstance(raw, str):
        try:
            value = float(raw.strip())
        except ValueError as error:
            raise ConfigError(f'{key} 必須是正數：{raw!r}') from error
    else:
        raise ConfigError(f'{key} 必須是正數')
    if value <= 0:
        raise ConfigError(f'{key} 必須大於 0：{raw!r}')
    return value


def _parse_positive_int(raw: Any, key: str) -> int:
    '''正整數（max_new_tokens）。'''
    if isinstance(raw, bool):
        raise ConfigError(f'{key} 必須是正整數')
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        try:
            value = int(raw.strip())
        except ValueError as error:
            raise ConfigError(f'{key} 必須是正整數：{raw!r}') from error
    else:
        raise ConfigError(f'{key} 必須是正整數')
    if value < 1:
        raise ConfigError(f'{key} 必須大於等於 1：{raw!r}')
    return value


def _parse_auto_or_positive_float(raw: Any, key: str) -> Any:
    '''時長上限：`"auto"`（依台詞長度推算）或正浮點數（固定上限）。'''
    if isinstance(raw, str) and raw.strip().lower() == AUTO:
        return AUTO
    return _parse_positive_float(raw, key)


def _parse_auto_or_positive_int(raw: Any, key: str) -> Any:
    '''token 上限：`"auto"`（依台詞長度推算）或正整數（固定上限）。'''
    if isinstance(raw, str) and raw.strip().lower() == AUTO:
        return AUTO
    return _parse_positive_int(raw, key)


def _parse_upload_mode(raw: Any, key: str) -> str:
    '''reference 上傳模式白名單。'''
    if not isinstance(raw, str) or raw.strip() not in {'http', 'copy'}:
        raise ConfigError(f'{key} 只接受 "http" 或 "copy"：{raw!r}')
    return raw.strip()


def _parse_directory(raw: Any, key: str) -> str:
    '''目錄路徑：保留原字串（不強制存在，存在性由 doctor 檢查）。'''
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f'{key} 必須是非空字串路徑')
    return raw.strip()


# 每個設定鍵對應的解析／驗證函式。
_PARSERS: dict[str, Callable[[Any, str], Any]] = {
    'comfy.server': _parse_server,
    'comfy.probe_hosts': _parse_host_list,
    'comfy.timeout_seconds': _parse_positive_float,
    'comfy.ref_upload_mode': _parse_upload_mode,
    'comfy.input_dir': _parse_directory,
    'generation.max_new_tokens': _parse_auto_or_positive_int,
    'generation.max_duration_stage1': _parse_auto_or_positive_float,
    'generation.max_duration_stage2': _parse_auto_or_positive_float,
}


def _env_name(key: str) -> str:
    '''comfy.server → AVB_COMFY_SERVER。'''
    return ENV_PREFIX + key.replace('.', '_').upper()


def _flatten_config(payload: Any, path: Path) -> dict[str, Any]:
    '''把巢狀 JSON 攤平成點記法鍵；忽略底線開頭的註解鍵。'''
    if not isinstance(payload, dict):
        raise ConfigError(f'{path} 內容必須是 JSON object')
    flat: dict[str, Any] = {}
    for section_name, section in payload.items():
        if section_name.startswith('_'):
            continue
        if not isinstance(section, dict):
            raise ConfigError(f'{path} 的 "{section_name}" 必須是 JSON object（分區）')
        for field_name, value in section.items():
            if field_name.startswith('_'):
                continue
            flat[f'{section_name}.{field_name}'] = value
    unknown = sorted(set(flat) - set(_PARSERS))
    if unknown:
        raise ConfigError(f'{path} 含未知設定鍵：{", ".join(unknown)}（支援的鍵：{", ".join(sorted(_PARSERS))}）')
    return flat


def _is_unset(value: Any) -> bool:
    '''null 或空字串視同未設定，往下層 fallback。'''
    return value is None or (isinstance(value, str) and not value.strip())


class AppConfig:
    '''已解析的設定集合，含每個鍵的生效值與來源層。'''

    def __init__(self, values: dict[str, Any], sources: dict[str, str], config_path: Path) -> None:
        self._values = values
        self._sources = sources
        self.config_path = config_path

    def get(self, key: str) -> Any:
        '''取得生效值；未知鍵直接視為程式錯誤。'''
        if key not in self._values:
            raise KeyError(f'未知設定鍵：{key}')
        return self._values[key]

    def source(self, key: str) -> str:
        '''取得生效值來源層：env／config／default。'''
        if key not in self._sources:
            raise KeyError(f'未知設定鍵：{key}')
        return self._sources[key]

    def resolve(self, key: str, cli_value: Any = None) -> tuple[Any, str]:
        '''套上最高優先的 CLI 層：有 CLI 值時來源為 cli，否則回傳本層結果。'''
        if cli_value is not None and not _is_unset(cli_value):
            return _PARSERS[key](cli_value, key), 'cli'
        return self.get(key), self.source(key)

    def report(self) -> list[dict[str, Any]]:
        '''供 check／doctor 輸出：每鍵的生效值與來源層。'''
        return [
            {'key': key, 'value': self._values[key], 'source': self._sources[key]}
            for key in sorted(self._values)
        ]


def load_app_config(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppConfig:
    '''依 env ＞ config 檔 ＞ 內建預設 三層載入設定。'''
    path = config_path or DEFAULT_CONFIG_PATH
    env = environ if environ is not None else os.environ

    file_values: dict[str, Any] = {}
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as error:
            raise ConfigError(f'無法讀取 {path}：{error}') from error
        file_values = _flatten_config(payload, path)

    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for key, default in _builtin_defaults().items():
        env_raw = env.get(_env_name(key))
        if env_raw is not None and not _is_unset(env_raw):
            values[key] = _PARSERS[key](env_raw, _env_name(key))
            sources[key] = 'env'
            continue
        if key in file_values and not _is_unset(file_values[key]):
            values[key] = _PARSERS[key](file_values[key], key)
            sources[key] = 'config'
            continue
        values[key] = default
        sources[key] = 'default'
    return AppConfig(values, sources, path)


def save_machine_config(payload: Any, config_path: Path | None = None) -> AppConfig:
    '''驗證並原子寫入 config/app_config.json，成功後重新載入全域設定。

    payload 為巢狀結構（同設定檔格式）；null／空字串代表該鍵回到內建預設。
    驗證失敗時拋 ConfigError（中文訊息），檔案不會被動到。
    '''
    path = config_path or DEFAULT_CONFIG_PATH
    flat = _flatten_config(payload, path)
    for key, value in flat.items():
        if not _is_unset(value):
            _PARSERS[key](value, key)

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
            encoding='utf-8',
        )
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return reload_app_config(config_path)


# 全域單例：pipeline、webui、CLI 共用；測試可用 reload_app_config 重新載入。
_app_config: AppConfig | None = None


def get_app_config() -> AppConfig:
    '''取得全域設定單例（首次呼叫時載入）。'''
    global _app_config
    if _app_config is None:
        _app_config = load_app_config()
    return _app_config


def reload_app_config(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppConfig:
    '''重新載入全域設定；供測試與（未來）設定頁保存後刷新。'''
    global _app_config
    _app_config = load_app_config(config_path, environ)
    return _app_config
