'''API 型引擎範本（v1.2 E5，選配）：接非 ComfyUI 的 TTS 服務時複製本檔改寫。

使用方式見 docs/ADDING_ENGINES.md「路徑 B」。本檔不會被載入（registry 沒有對應 type），
啟用步驟：①複製改名 ②實作 TODO ③在 engines/registry.py 的 create_engine 加 type 分支。

紅線提醒：暫存檔名必須含 `__comfy_tmp`（任務取消清理靠它）；不覆蓋既有 wav；
seed／檔名／skip-exists／manifest 都在管線層，引擎不要碰。
'''

from __future__ import annotations

from pathlib import Path

from engines.base import (
    AudioResult,
    CheckItem,
    EngineCapabilities,
    EngineError,
    SynthesizeRequest,
    TTSEngine,
)
from pipeline_common import move_temporary_audio_to_trash

# 建議的 API 呼叫逾時秒數；正式實作可改讀自家設定。
DEFAULT_TIMEOUT_SECONDS = 120.0


class StubApiEngine(TTSEngine):
    '''非 ComfyUI 的 API 型 TTS 引擎骨架。'''

    name = 'stub_api'
    capabilities = EngineCapabilities(
        voice_design=False,   # TODO：服務支援文字描述設計音色時改 True 並覆寫 design_voice()
        ref_clone=True,
        emotion_instruct=False,
        languages=(),         # TODO：填服務支援的語言，空 tuple＝不限
        native_output_format='wav',
    )

    def __init__(self, server: str) -> None:
        # server 參數沿用管線介面；API 型引擎通常改吃自己的 base_url／金鑰。
        self.server = server
        # TODO：初始化 API 金鑰（建議走環境變數，不要寫死在版控檔）。

    def synthesize(self, request: SynthesizeRequest) -> AudioResult:
        '''參考音＋文字 → 暫存 wav。'''
        temp_wav_path = request.output_path.with_name(f'{request.output_path.stem}.__comfy_tmp.wav')
        try:
            # TODO：呼叫你的 TTS API。樣板（以 urllib 為例）：
            #   1. 讀取參考音 request.ref_audio_path.read_bytes()，連同
            #      request.text／request.ref_text／request.language／request.seed 組請求。
            #   2. urlopen(..., timeout=DEFAULT_TIMEOUT_SECONDS)；逾時與 HTTP 錯誤都轉成 EngineError（中文訊息）。
            #   3. 把回傳音訊寫入 temp_wav_path（非 wav 格式先用 soundfile 轉檔）。
            raise EngineError(f'引擎 {self.name} 尚未實作：請依 docs/ADDING_ENGINES.md 完成 synthesize()')
        except EngineError:
            raise
        except TimeoutError as error:
            raise EngineError(f'{self.name} API 逾時（>{DEFAULT_TIMEOUT_SECONDS:.0f}s）：{error}') from error
        except OSError as error:
            # 任何半成品都移入回收站，避免失敗回應造成不可逆刪除。
            move_temporary_audio_to_trash(temp_wav_path, trigger='stub_api_error')
            raise EngineError(f'{self.name} API 呼叫失敗：{error}') from error

        return AudioResult(temp_wav_path, source_output=f'{self.name}:TODO-回傳識別')

    def doctor(self) -> list[CheckItem]:
        '''檢查 API 就緒度：金鑰、連線、模型可用性。'''
        items: list[CheckItem] = []
        # TODO：①金鑰存在性（缺→fail＋fix 指引）②打一個輕量的健康檢查端點③模型清單含目標模型。
        items.append(CheckItem('fail', f'{self.name} 是未實作的範本引擎', '請依 docs/ADDING_ENGINES.md 路徑 B 完成實作。'))
        return items
