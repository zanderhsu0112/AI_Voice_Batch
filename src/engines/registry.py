'''引擎註冊表：讀 config/engines.json 決定 active 引擎並建立實例（v1.2 E2；E3 泛用引擎；E4 列表與切換）。'''

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from engines.base import EngineError, TTSEngine
from engines.qwen3_comfy import Qwen3ComfyEngine

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENGINES_CONFIG = ROOT_DIR / 'config' / 'engines.json'

# 未建 config/engines.json 時的預設註冊表：只有內建 qwen3_comfy（＝v1.1 行為）。
BUILTIN_REGISTRY: dict[str, Any] = {
    'active_engine': 'qwen3_comfy',
    'engines': {'qwen3_comfy': {'type': 'builtin'}},
}


def load_engines_config(config_path: Path | None = None) -> dict[str, Any]:
    '''讀取引擎註冊設定；缺檔時回傳內建預設，壞檔時報中文錯誤。'''
    path = config_path or DEFAULT_ENGINES_CONFIG
    if not path.exists():
        return json.loads(json.dumps(BUILTIN_REGISTRY))
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as error:
        raise EngineError(f'無法讀取引擎設定 {path}：{error}') from error
    if not isinstance(payload, dict) or not isinstance(payload.get('engines'), dict):
        raise EngineError(f'{path} 必須是含 "engines" 物件的 JSON object')
    return payload


def create_engine(name: str, spec: dict[str, Any], server: str, config_path: Path | None = None) -> TTSEngine:
    '''依單一引擎設定建立實例。'''
    engine_type = str(spec.get('type', ''))
    if engine_type == 'builtin':
        if name != 'qwen3_comfy':
            raise EngineError(f'未知的內建引擎：{name}（目前內建僅 qwen3_comfy）')
        return Qwen3ComfyEngine(server)
    if engine_type == 'comfy_workflow':
        # 泛用 ComfyUI workflow 引擎（E3）：換模型＝加一段設定＋放一份 workflow。
        from engines.comfy_workflow import ComfyWorkflowEngine

        return ComfyWorkflowEngine(name, spec, server)
    raise EngineError(f'引擎 {name} 的 type 不支援：{engine_type!r}（支援 builtin／comfy_workflow）')


def list_engines(server: str = '', config_path: Path | None = None) -> dict[str, Any]:
    '''列出全部已註冊引擎（跳過底線開頭的範例），含能力宣告與 doctor 結果（E4 引擎區用）。'''
    payload = load_engines_config(config_path)
    active_name = str(payload.get('active_engine', 'qwen3_comfy'))
    engines_out: list[dict[str, Any]] = []
    for name, spec in payload.get('engines', {}).items():
        if name.startswith('_') or not isinstance(spec, dict):
            continue
        entry: dict[str, Any] = {'name': name, 'type': str(spec.get('type', '')), 'active': name == active_name}
        try:
            engine = create_engine(name, spec, server, config_path)
            entry['capabilities'] = asdict(engine.capabilities)
            entry['doctor'] = [
                {'status': item.status, 'message': item.message, 'fix': item.fix}
                for item in engine.doctor()
            ]
        except EngineError as error:
            entry['capabilities'] = None
            entry['doctor'] = [{'status': 'fail', 'message': str(error), 'fix': '請修正 config/engines.json 的該引擎設定。'}]
        engines_out.append(entry)
    return {'active_engine': active_name, 'engines': engines_out}


def save_active_engine(name: str, config_path: Path | None = None) -> dict[str, Any]:
    '''切換 active 引擎並原子寫回 config/engines.json（保留檔內註解鍵）。'''
    path = config_path or DEFAULT_ENGINES_CONFIG
    payload = load_engines_config(path)
    engines = payload.get('engines', {})
    if name.startswith('_') or name not in engines:
        raise EngineError(f'無法切換：引擎未註冊：{name}（已註冊：{", ".join(k for k in sorted(engines) if not k.startswith("_"))}）')
    payload['active_engine'] = name

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return payload


def create_active_engine(server: str, config_path: Path | None = None) -> TTSEngine:
    '''建立 active 引擎實例（全專案單一 active 引擎）。'''
    payload = load_engines_config(config_path)
    active_name = str(payload.get('active_engine', 'qwen3_comfy'))
    engines = payload.get('engines', {})
    if active_name not in engines:
        raise EngineError(f'active_engine 指向未註冊的引擎：{active_name}（已註冊：{", ".join(sorted(engines))}）')
    spec = engines[active_name]
    if not isinstance(spec, dict):
        raise EngineError(f'引擎 {active_name} 的設定必須是 JSON object')
    return create_engine(active_name, spec, server, config_path)
