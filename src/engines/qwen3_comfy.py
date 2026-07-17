'''內建引擎：Qwen3-TTS（經 ComfyUI）——現行兩階段管線的引擎化封裝（v1.2 E2）。

封裝範圍（與 v1.1 行為逐位元一致）：
- workflow 欄位替換（沿用 comfy_client.replace_workflow_fields 的「依 key 名遞迴替換」）
- LoadAudio 節點檔名替換（只動 LoadAudio 的 audio 欄，避免破壞節點連線）
- ComfyUI 執行、輸出下載與 flac→wav 轉檔（落地為 `__comfy_tmp` 暫存檔）
- reference 音檔上傳（P2 的 http／copy 雙模式）

seed、檔名、skip-exists、manifest／errors、時長檢查皆不在本模組——那些屬管線層。
'''

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from app_config import get_app_config
from comfy_client import (
    ComfyUIError,
    download_output_file,
    extract_output_files,
    get_input_file_size,
    replace_workflow_fields,
    run_workflow,
    upload_input_file,
)
from engines.base import (
    AudioResult,
    CheckItem,
    DesignVoiceRequest,
    EngineCapabilities,
    SynthesizeRequest,
    TTSEngine,
)
from pipeline_common import move_temporary_audio_to_trash, safe_filename_part

# 專案根目錄與現行兩份 workflow 位置。
ROOT_DIR = Path(__file__).resolve().parents[2]
VOICE_DESIGN_WORKFLOW = ROOT_DIR / 'workflows' / 'qwen_tts_voice_design_api.json'
REFERENCE_WORKFLOW = ROOT_DIR / 'workflows' / 'qwen_tts_reference_voice_api.json'


def build_ref_input_name(source_path: Path, profile_id: str) -> str:
    '''組出 reference 在 ComfyUI input 目錄的檔名：{profile_id}_{sha256(路徑)前10碼}{副檔名}。'''
    safe_profile_id = safe_filename_part(profile_id)
    digest = hashlib.sha256(str(source_path).encode('utf-8')).hexdigest()[:10]
    return f'{safe_profile_id}_{digest}{source_path.suffix.lower() or ".wav"}'


def copy_ref_audio_to_comfy_input(source_path: Path, profile_id: str) -> str:
    '''copy 模式：把 reference wav 複製到本機 ComfyUI input 目錄，回傳 LoadAudio 需要的檔名。'''
    target_name = build_ref_input_name(source_path, profile_id)
    input_dir = Path(get_app_config().get('comfy.input_dir'))
    target_path = input_dir / target_name

    input_dir.mkdir(parents=True, exist_ok=True)
    if target_path.exists():
        if target_path.stat().st_size != source_path.stat().st_size:
            raise FileExistsError(f'ComfyUI input 已有同名但大小不同的 reference audio：{target_path}')
        return target_name

    shutil.copy2(source_path, target_path)
    return target_name


def upload_ref_audio_via_http(source_path: Path, profile_id: str, server: str) -> str:
    '''http 模式：經 ComfyUI 上傳端點把 reference 送進 input 目錄（本機與遠端一體適用）。

    防呆語意與 copy 模式一致：同名同大小→沿用不重傳；同名不同大小→報錯不覆蓋。
    '''
    target_name = build_ref_input_name(source_path, profile_id)
    source_size = source_path.stat().st_size

    existing_size = get_input_file_size(server, target_name)
    if existing_size is not None:
        if existing_size != source_size:
            raise FileExistsError(
                f'ComfyUI input 已有同名但大小不同的 reference audio：{target_name}'
                f'（遠端 {existing_size} bytes，本機 {source_size} bytes）'
            )
        return target_name

    upload_input_file(server, target_name, source_path.read_bytes())
    return target_name


def prepare_ref_audio(source_path: Path, profile_id: str, server: str) -> str:
    '''依 comfy.ref_upload_mode 選擇 http（預設，支援遠端）或 copy（本機直塞 input 目錄）。'''
    mode = get_app_config().get('comfy.ref_upload_mode')
    if mode == 'http':
        return upload_ref_audio_via_http(source_path, profile_id, server)
    return copy_ref_audio_to_comfy_input(source_path, profile_id)


def download_comfy_audio_as_temp_wav(server: str, history: dict[str, Any], output_path: Path, prompt_id: str) -> AudioResult:
    '''下載 ComfyUI 第一個 audio 輸出，必要時轉成 wav，落地為 `__comfy_tmp` 暫存檔（comfy 系引擎共用）。'''
    audio_files = [item for item in extract_output_files(history) if item.get('kind') == 'audio']
    if not audio_files:
        raise ComfyUIError('ComfyUI history 沒有 audio 輸出')

    output_path.parent.mkdir(parents=True, exist_ok=True)
    source = audio_files[0]
    source_name = source['filename']
    source_suffix = Path(source_name).suffix or '.audio'
    temporary_token = uuid.uuid4().hex
    temp_path = output_path.with_name(
        f'{output_path.stem}.__comfy_tmp_{temporary_token}{source_suffix}'
    )
    # 暫存音訊也使用排他建立，避免重試時覆寫任何殘留檔案。
    with temp_path.open('xb') as file:
        file.write(download_output_file(server, source))
    temp_wav_path: Path | None = None

    try:
        if temp_path.suffix.lower() == '.wav':
            temp_wav_path = temp_path
        else:
            try:
                import soundfile as sf
            except ModuleNotFoundError as error:
                raise ComfyUIError('需要安裝 soundfile 才能把 ComfyUI 非 wav 輸出轉成 wav') from error

            audio_data, sample_rate = sf.read(str(temp_path), always_2d=False)
            temp_wav_path = output_path.with_name(
                f'{output_path.stem}.__comfy_tmp_{temporary_token}.wav'
            )
            channels = 1 if audio_data.ndim == 1 else int(audio_data.shape[1])
            # SoundFile 的 x 模式保證轉檔目標不存在，符合音訊不覆寫紅線。
            with sf.SoundFile(
                str(temp_wav_path),
                mode='x',
                samplerate=sample_rate,
                channels=channels,
                format='WAV',
            ) as wav_file:
                wav_file.write(audio_data)
            move_temporary_audio_to_trash(temp_path, trigger='comfy_format_conversion')
    except Exception:
        move_temporary_audio_to_trash(temp_path, trigger='comfy_download_error')
        if temp_wav_path is not None and temp_wav_path != temp_path:
            move_temporary_audio_to_trash(temp_wav_path, trigger='comfy_conversion_error')
        raise

    subfolder = source.get('subfolder', '')
    source_output = f'{subfolder}/{source_name}' if subfolder else source_name
    if temp_wav_path is None:
        raise ComfyUIError('ComfyUI 音訊轉檔未產生暫存 wav')
    return AudioResult(temp_wav_path, source_output, prompt_id)


def replace_load_audio_filename(workflow: dict[str, Any], audio_filename: str) -> None:
    '''只替換 LoadAudio 節點的 audio 檔名，避免破壞 ref_audio 節點連線。'''
    for node in workflow.values():
        if not isinstance(node, dict) or node.get('class_type') != 'LoadAudio':
            continue
        inputs = node.get('inputs')
        if isinstance(inputs, dict) and 'audio' in inputs:
            inputs['audio'] = audio_filename
            inputs['audioUI'] = ''


class Qwen3ComfyEngine(TTSEngine):
    '''現行 Qwen3-TTS（ComfyUI 兩階段）引擎。'''

    name = 'qwen3_comfy'
    capabilities = EngineCapabilities(
        voice_design=True,
        ref_clone=True,
        emotion_instruct=True,
        languages=(),
        native_output_format='flac',
    )

    # 各階段使用的 workflow 檔案。
    STAGE_WORKFLOWS = {
        'voice_design': VOICE_DESIGN_WORKFLOW,
        'production': REFERENCE_WORKFLOW,
    }

    def __init__(self, server: str) -> None:
        self.server = server
        self._templates: dict[str, dict[str, Any]] = {}

    def _load_workflow(self, stage: str) -> dict[str, Any]:
        '''讀取並快取指定階段的 workflow 範本；錯誤訊息與舊版 load_workflow 相同。'''
        if stage not in self._templates:
            path = self.STAGE_WORKFLOWS[stage]
            if not path.exists():
                raise FileNotFoundError(f'找不到 workflow：{path}')

            with path.open('r', encoding='utf-8') as file:
                workflow = json.load(file)
            if not isinstance(workflow, dict):
                raise ValueError(f'workflow 必須是 JSON object：{path}')
            self._templates[stage] = workflow
        return self._templates[stage]

    def ensure_ready(self, stage: str) -> None:
        '''批次開跑前先載入該階段 workflow，讓缺檔／壞檔在初始化階段就報錯（同舊版時序）。'''
        self._load_workflow(stage)

    def _download_as_temp_wav(self, history: dict[str, Any], output_path: Path, prompt_id: str) -> AudioResult:
        '''下載並落地為暫存 wav（實作抽在模組級 download_comfy_audio_as_temp_wav 供 comfy 系引擎共用）。'''
        return download_comfy_audio_as_temp_wav(self.server, history, output_path, prompt_id)

    def design_voice(self, request: DesignVoiceRequest) -> AudioResult:
        '''階段①：欄位替換與送出行為與 v1.1 的 generate_candidate 逐項相同。'''
        workflow = replace_workflow_fields(
            self._load_workflow('voice_design'),
            text=request.text,
            filename_prefix=request.filename_prefix,
            extra_inputs={
                'voice_instruction': request.voice_prompt,
                'voice_design_prompt': request.voice_prompt,
                'seed': request.seed,
                'max_new_tokens': request.max_new_tokens,
            },
        )
        prompt_id, history = run_workflow(self.server, workflow)
        return self._download_as_temp_wav(history, request.output_path, prompt_id)

    def synthesize(self, request: SynthesizeRequest) -> AudioResult:
        '''階段②：欄位替換、ref 上傳與送出行為與 v1.1 的 generate_take 逐項相同。'''
        workflow = replace_workflow_fields(
            self._load_workflow('production'),
            text=request.text,
            filename_prefix=request.filename_prefix,
            extra_inputs={
                'ref_text': request.ref_text,
                'reference_text': request.ref_text,
                'prompt_text': request.ref_text,
                'language': request.language,
                'target_language': request.language,
                'target_text': request.text,
                'instruct': request.instruct,
                'seed': request.seed,
                'max_new_tokens': request.max_new_tokens,
            },
        )
        ref_filename = prepare_ref_audio(request.ref_audio_path, request.profile_id, self.server)
        replace_load_audio_filename(workflow, ref_filename)

        prompt_id, history = run_workflow(self.server, workflow)
        return self._download_as_temp_wav(history, request.output_path, prompt_id)

    def doctor(self) -> list[CheckItem]:
        '''檢查兩份 workflow 是否在位且為合法 JSON object。'''
        items: list[CheckItem] = []
        for stage, path in self.STAGE_WORKFLOWS.items():
            relative = path.relative_to(ROOT_DIR) if path.is_relative_to(ROOT_DIR) else path
            if not path.exists():
                items.append(CheckItem('fail', f'{stage}：缺 workflow 檔 {relative}',
                                       '請從 ComfyUI 以 API 格式重新匯出並放到 workflows/。'))
                continue
            try:
                self._load_workflow(stage)
                items.append(CheckItem('pass', f'{stage}：workflow {relative} 就緒'))
            except (json.JSONDecodeError, ValueError, OSError) as error:
                items.append(CheckItem('fail', f'{stage}：workflow 無法載入：{error}',
                                       '請重新匯出 API 格式 workflow 覆蓋。'))
        return items
