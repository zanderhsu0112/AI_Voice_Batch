'''泛用 ComfyUI workflow 引擎（v1.2 E3）：換 TTS 模型＝加一段 engines.json 設定＋放一份 workflow。

設定格式（config/engines.json 的單一引擎區塊）：

```jsonc
{
  "type": "comfy_workflow",
  "capabilities": { "voice_design": false, "ref_clone": true, "emotion_instruct": false },
  "stages": {
    "production": {
      "workflow": "workflows/my_new_tts_api.json",   // 相對專案根目錄
      "map": {
        "by_key":  { "text": "target_text", "seed": "seed" },          // 管線欄位 → workflow 輸入 key（遞迴依 key 名替換）
        "by_node": { "12.inputs.prompt_wav": "@ref_audio_filename" }   // 節點精準指定：值可為 @保留字 或字面值
      },
      "load_audio_node": "12",      // 選用：ref 音檔要塞進哪個節點的 audio 欄（省略時比照 LoadAudio class 泛替換）
      "output_format": "wav"        // 引擎原生輸出格式（僅記錄用；非 wav 一律自動轉檔）
    }
  }
}
```

對映語意：
- `by_key`：鍵＝管線欄位名（見 PIPELINE_FIELDS），值＝workflow 輸入 key 名；沿用「遞迴依 key 名替換」。
- `by_node`：鍵＝`節點id.inputs.欄位`，值＝`@保留字`（由管線注入）或 JSON 字面值；新 workflow 首選，避免誤傷同名欄位。
- 壞 mapping（節點不存在、欄位不存在、未知保留字）在 doctor 階段就報中文錯誤，不會跑到一半炸。
'''

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from comfy_client import run_workflow
from engines.base import (
    AudioResult,
    CheckItem,
    DesignVoiceRequest,
    EngineCapabilities,
    EngineCapabilityError,
    EngineError,
    SynthesizeRequest,
    TTSEngine,
)
from engines.qwen3_comfy import download_comfy_audio_as_temp_wav, prepare_ref_audio, replace_load_audio_filename

ROOT_DIR = Path(__file__).resolve().parents[2]

# by_key 允許的管線欄位名（鍵）；對 design／synthesize 各自有效的子集在 _stage_values 決定。
PIPELINE_FIELDS = (
    'text', 'voice_prompt', 'ref_text', 'language', 'instruct',
    'seed', 'max_new_tokens', 'filename_prefix',
)

# by_node 值允許的保留字（@ 開頭，由管線注入）。
RESERVED_WORDS = tuple(f'@{field}' for field in PIPELINE_FIELDS) + ('@ref_audio_filename',)


def _replace_by_keys(workflow: dict[str, Any], replacements: dict[str, Any]) -> dict[str, Any]:
    '''deepcopy 後遞迴依 key 名替換值（與現行 replace_workflow_fields 同語意，但不含隱含欄位）。'''
    def replace_value(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: replacements[key] if key in replacements else replace_value(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [replace_value(item) for item in value]
        return value

    replaced = replace_value(copy.deepcopy(workflow))
    if not isinstance(replaced, dict):
        raise EngineError('workflow 替換後不是 JSON object')
    return replaced


def _parse_node_path(raw: str) -> tuple[str, str]:
    '''把 "節點id.inputs.欄位" 解析成 (node_id, field)。'''
    parts = raw.split('.')
    if len(parts) != 3 or parts[1] != 'inputs' or not parts[0] or not parts[2]:
        raise EngineError(f'by_node 的鍵必須是「節點id.inputs.欄位」格式：{raw!r}')
    return parts[0], parts[2]


class ComfyWorkflowEngine(TTSEngine):
    '''以宣告式 mapping 驅動任意 ComfyUI TTS workflow 的引擎。'''

    def __init__(self, name: str, spec: dict[str, Any], server: str) -> None:
        self.name = name
        self.server = server
        self.spec = spec
        caps = spec.get('capabilities', {})
        if not isinstance(caps, dict):
            raise EngineError(f'引擎 {name} 的 capabilities 必須是 JSON object')
        self.capabilities = EngineCapabilities(
            voice_design=bool(caps.get('voice_design', False)),
            ref_clone=bool(caps.get('ref_clone', False)),
            emotion_instruct=bool(caps.get('emotion_instruct', False)),
            languages=tuple(caps.get('languages', []) or []),
            native_output_format=str(caps.get('native_output_format', 'wav')),
            max_text_len=int(caps.get('max_text_len', 0) or 0),
        )
        stages = spec.get('stages', {})
        if not isinstance(stages, dict) or not stages:
            raise EngineError(f'引擎 {name} 必須至少定義一個 stage（voice_design／production）')
        self.stages = stages
        self._templates: dict[str, dict[str, Any]] = {}

    # ---- workflow 載入與驗證 -------------------------------------------------

    def _stage_spec(self, stage: str) -> dict[str, Any]:
        '''取得階段設定；未定義該階段＝能力缺口。'''
        spec = self.stages.get(stage)
        if not isinstance(spec, dict):
            raise EngineCapabilityError(f'引擎 {self.name} 未定義 {stage} 階段')
        return spec

    def _workflow_path(self, stage: str) -> Path:
        raw = str(self._stage_spec(stage).get('workflow', ''))
        if not raw:
            raise EngineError(f'引擎 {self.name} 的 {stage} 缺少 workflow 路徑')
        path = Path(raw)
        return path if path.is_absolute() else ROOT_DIR / path

    def _load_workflow(self, stage: str) -> dict[str, Any]:
        if stage not in self._templates:
            path = self._workflow_path(stage)
            if not path.exists():
                raise FileNotFoundError(f'找不到 workflow：{path}')
            workflow = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(workflow, dict):
                raise ValueError(f'workflow 必須是 JSON object：{path}')
            self._templates[stage] = workflow
        return self._templates[stage]

    def _validate_stage_mapping(self, stage: str) -> list[str]:
        '''驗證單一階段的 mapping；回傳中文錯誤清單（空＝通過）。'''
        problems: list[str] = []
        try:
            workflow = self._load_workflow(stage)
        except Exception as error:
            return [str(error)]

        stage_spec = self._stage_spec(stage)
        mapping = stage_spec.get('map', {})
        if not isinstance(mapping, dict):
            return [f'{stage} 的 map 必須是 JSON object']

        by_key = mapping.get('by_key', {}) or {}
        for field, target_key in by_key.items():
            if field not in PIPELINE_FIELDS:
                problems.append(f'{stage}.by_key 含未知管線欄位：{field}（支援：{", ".join(PIPELINE_FIELDS)}）')
            if not any(
                isinstance(node, dict) and isinstance(node.get('inputs'), dict) and target_key in node['inputs']
                for node in workflow.values()
            ):
                problems.append(f'{stage}.by_key 的目標 key 在 workflow 任何節點的 inputs 都找不到：{target_key}')

        by_node = mapping.get('by_node', {}) or {}
        for raw_path, value in by_node.items():
            try:
                node_id, field = _parse_node_path(str(raw_path))
            except EngineError as error:
                problems.append(str(error))
                continue
            node = workflow.get(node_id)
            if not isinstance(node, dict) or not isinstance(node.get('inputs'), dict):
                problems.append(f'{stage}.by_node 指定的節點不存在或沒有 inputs：{node_id}')
                continue
            if field not in node['inputs']:
                problems.append(f'{stage}.by_node 指定的欄位在節點 {node_id} 的 inputs 不存在：{field}')
            if isinstance(value, str) and value.startswith('@') and value not in RESERVED_WORDS:
                problems.append(f'{stage}.by_node 含未知保留字：{value}（支援：{", ".join(RESERVED_WORDS)}）')

        load_audio_node = stage_spec.get('load_audio_node')
        if load_audio_node is not None:
            node = workflow.get(str(load_audio_node))
            if not isinstance(node, dict) or not isinstance(node.get('inputs'), dict) or 'audio' not in node['inputs']:
                problems.append(f'{stage}.load_audio_node 指定的節點不存在或沒有 audio 輸入：{load_audio_node}')
        return problems

    def ensure_ready(self, stage: str) -> None:
        '''載入 workflow 並驗證 mapping；壞 mapping 在批次開跑前就報中文錯誤。'''
        problems = self._validate_stage_mapping(stage)
        if problems:
            raise EngineError(f'引擎 {self.name} 的 {stage} 設定有誤：' + '；'.join(problems))

    # ---- 生成 ---------------------------------------------------------------

    def _apply_mapping(self, stage: str, values: dict[str, Any]) -> dict[str, Any]:
        '''依 by_key／by_node 把管線值套進 workflow 複本。'''
        stage_spec = self._stage_spec(stage)
        mapping = stage_spec.get('map', {}) or {}

        by_key = mapping.get('by_key', {}) or {}
        replacements = {}
        for field, target_key in by_key.items():
            if field not in values:
                raise EngineError(f'{stage}.by_key 的欄位 {field} 在本階段不可用')
            replacements[str(target_key)] = values[field]
        workflow = _replace_by_keys(self._load_workflow(stage), replacements)

        by_node = mapping.get('by_node', {}) or {}
        for raw_path, raw_value in by_node.items():
            node_id, field = _parse_node_path(str(raw_path))
            if isinstance(raw_value, str) and raw_value.startswith('@'):
                reserved_field = raw_value[1:]
                if reserved_field not in values:
                    raise EngineError(f'{stage}.by_node 的保留字 {raw_value} 在本階段不可用')
                value = values[reserved_field]
            else:
                value = raw_value
            node = workflow.get(node_id)
            if not isinstance(node, dict) or not isinstance(node.get('inputs'), dict) or field not in node['inputs']:
                raise EngineError(f'{stage}.by_node 指定位置不存在：{raw_path}（請先跑 doctor 驗證設定）')
            node['inputs'][field] = value
        return workflow

    def design_voice(self, request: DesignVoiceRequest) -> AudioResult:
        if not self.capabilities.voice_design:
            raise EngineCapabilityError(f'引擎 {self.name} 不支援 voice_design（文字描述設計音色）')
        values = {
            'text': request.text,
            'voice_prompt': request.voice_prompt,
            'language': request.language,
            'seed': request.seed,
            'max_new_tokens': request.max_new_tokens,
            'filename_prefix': request.filename_prefix,
        }
        workflow = self._apply_mapping('voice_design', values)
        prompt_id, history = run_workflow(self.server, workflow)
        return download_comfy_audio_as_temp_wav(self.server, history, request.output_path, prompt_id)

    def synthesize(self, request: SynthesizeRequest) -> AudioResult:
        if not self.capabilities.ref_clone:
            raise EngineCapabilityError(f'引擎 {self.name} 不支援 ref_clone（參考音檔克隆）')
        ref_filename = prepare_ref_audio(request.ref_audio_path, request.profile_id, self.server)
        values = {
            'text': request.text,
            'ref_text': request.ref_text,
            'language': request.language,
            'instruct': request.instruct,
            'seed': request.seed,
            'max_new_tokens': request.max_new_tokens,
            'filename_prefix': request.filename_prefix,
            'ref_audio_filename': ref_filename,
        }
        workflow = self._apply_mapping('production', values)

        stage_spec = self._stage_spec('production')
        load_audio_node = stage_spec.get('load_audio_node')
        if load_audio_node is not None:
            workflow[str(load_audio_node)]['inputs']['audio'] = ref_filename
        else:
            replace_load_audio_filename(workflow, ref_filename)

        prompt_id, history = run_workflow(self.server, workflow)
        return download_comfy_audio_as_temp_wav(self.server, history, request.output_path, prompt_id)

    # ---- doctor --------------------------------------------------------------

    def doctor(self) -> list[CheckItem]:
        '''逐階段驗證 workflow 與 mapping，全部以中文回報。'''
        items: list[CheckItem] = []
        for stage in self.stages:
            problems = self._validate_stage_mapping(stage)
            if problems:
                for problem in problems:
                    items.append(CheckItem('fail', f'{self.name}／{problem}',
                                           '請依 docs/ADDING_ENGINES.md 修正 config/engines.json 的 mapping。'))
            else:
                items.append(CheckItem('pass', f'{self.name}／{stage}：workflow 與 mapping 驗證通過'))

            mapping = (self.stages[stage] or {}).get('map', {}) or {}
            mapped_fields = set((mapping.get('by_key') or {}).keys()) | {
                str(value)[1:]
                for value in (mapping.get('by_node') or {}).values()
                if isinstance(value, str) and value.startswith('@')
            }
            for essential in ('text', 'seed'):
                if essential not in mapped_fields:
                    items.append(CheckItem('warn', f'{self.name}／{stage}：mapping 未對映 {essential}，'
                                                   f'生成結果可能不受{ "文本" if essential == "text" else "seed" }控制'))
        return items
