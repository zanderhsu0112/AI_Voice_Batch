'''TTS 引擎介面定義（v1.2 Phase E1）。

分工原則（引擎抽象的邊界）：
- **管線層**（batch 腳本與 run_pipeline）：seed 計算、輸出檔名、skip-exists、
  manifest／errors 紀錄、時長檢查、CSV 讀寫——全部引擎無關。
- **引擎層**（本介面的實作）：只負責「文字（＋參考音）→ 音訊」，把成品落地為
  **暫存 wav**（檔名含 `__comfy_tmp` 標記，供任務取消時清理）；最終搬檔由管線層執行。

新增引擎時實作 `TTSEngine`，宣告 `EngineCapabilities`，並在 config/engines.json 註冊
（見 docs/ADDING_ENGINES.md）。
'''

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


class EngineError(RuntimeError):
    '''引擎執行失敗的共用例外基底。'''


class EngineCapabilityError(EngineError):
    '''呼叫了引擎未宣告支援的能力。'''


@dataclass(frozen=True)
class EngineCapabilities:
    '''引擎能力宣告；UI 依此決定顯示哪些工作流程（能力感知，E4）。'''

    voice_design: bool
    '''是否支援「用文字描述設計音色」（階段①）。'''
    ref_clone: bool
    '''是否支援「參考音檔克隆」（階段②）。'''
    emotion_instruct: bool
    '''是否支援情緒／指令文字（script.csv 的 emotion 欄）。'''
    languages: tuple[str, ...] = ()
    '''支援語言清單；空 tuple 代表不限制。'''
    native_output_format: str = 'wav'
    '''引擎原生輸出格式（如 wav、flac）；引擎內部負責轉成 wav 落地。'''
    max_text_len: int = 0
    '''單句文字長度上限；0 代表不限制。'''


@dataclass(frozen=True)
class DesignVoiceRequest:
    '''階段①「文字描述 → 候選音色」請求；seed 與檔名皆由管線層算好帶入。'''

    text: str
    '''試音文本。'''
    voice_prompt: str
    '''音色描述 prompt。'''
    seed: int
    '''穩定 seed（管線層以 sha256 計算，引擎不得改動）。'''
    max_new_tokens: int
    '''生成 token 上限（來自 app_config）。'''
    filename_prefix: str
    '''引擎端輸出檔名前綴（沿用現行 ComfyUI SaveAudio 規則）。'''
    output_path: Path
    '''最終輸出路徑；引擎只用它決定暫存檔位置，**不得**寫入最終檔。'''
    language: str = ''
    '''選用語言；qwen3_comfy 不使用（workflow 內建），泛用引擎可對映。'''


@dataclass(frozen=True)
class SynthesizeRequest:
    '''階段②「參考音＋文字 → 正式台詞」請求。'''

    text: str
    '''目標台詞。'''
    ref_audio_path: Path
    '''參考音檔絕對路徑（管線層已驗證存在）。'''
    ref_text: str
    '''參考音檔說的文字。'''
    language: str
    '''語言（如 Chinese）。'''
    instruct: str
    '''情緒／指令文字（emotion 欄；引擎無 emotion_instruct 能力時可忽略）。'''
    seed: int
    '''穩定 seed（管線層計算）。'''
    max_new_tokens: int
    '''生成 token 上限。'''
    filename_prefix: str
    '''引擎端輸出檔名前綴。'''
    output_path: Path
    '''最終輸出路徑；引擎只用它決定暫存檔位置。'''
    profile_id: str
    '''角色 profile 識別，供 ref 上傳檔名規則使用。'''


@dataclass(frozen=True)
class AudioResult:
    '''引擎輸出：暫存 wav 路徑＋manifest 需要的來源描述。'''

    temp_wav_path: Path
    '''已落地的暫存 wav（檔名含 `__comfy_tmp` 標記）；管線層時長檢查後搬到最終位置。'''
    source_output: str
    '''引擎端來源描述（如 ComfyUI 輸出相對路徑），寫入 manifest 的 source_output 欄。'''
    prompt_id: str = ''
    '''引擎端工作識別；source_output 為空時 manifest 的後備值。'''


@dataclass(frozen=True)
class CheckItem:
    '''doctor 檢查單項結果；status 沿用 check 報告的 pass／warn／fail。'''

    status: str
    message: str
    fix: str = ''


class TTSEngine(ABC):
    '''TTS 引擎介面。

    實作規則：
    - 不支援的能力保持預設實作（拋 EngineCapabilityError），支援的才覆寫。
    - 暫存檔一律放在 `request.output_path` 同目錄、檔名含 `__comfy_tmp` 標記。
    - 失敗時拋例外（訊息中文）即可；manifest／errors 由管線層記錄。
    '''

    name: str = ''
    capabilities: EngineCapabilities

    def ensure_ready(self, stage: str) -> None:
        '''初始化指定階段（如載入 workflow 範本）；失敗要在批次開跑前就拋例外。

        stage 取值：'voice_design'（階段①）或 'production'（階段②）。
        預設不做事；需要前置載入的引擎覆寫本方法。
        '''

    def design_voice(self, request: DesignVoiceRequest) -> AudioResult:
        '''階段①：文字描述 → 候選音色（暫存 wav）。無 voice_design 能力時拋錯。'''
        raise EngineCapabilityError(f'引擎 {self.name or type(self).__name__} 不支援 voice_design（文字描述設計音色）')

    def synthesize(self, request: SynthesizeRequest) -> AudioResult:
        '''階段②：參考音＋文字 → 正式台詞（暫存 wav）。無 ref_clone 能力時拋錯。'''
        raise EngineCapabilityError(f'引擎 {self.name or type(self).__name__} 不支援 ref_clone（參考音檔克隆）')

    @abstractmethod
    def doctor(self) -> list[CheckItem]:
        '''引擎健康檢查：workflow／設定／依賴是否就緒，回傳逐項結果。'''
