'''依台詞長度推算生成上限：token 天花板與音長上限（v1.5 Phase L2）。

兩個上限的**作用域不同，必須分開推算**——這是本模組存在的理由：

- `max_new_tokens` 是 Qwen3-TTS 節點**逐段**生效的生成天花板（節點依換行與 `[pause:]`
  標記切段，每段各自呼叫一次 generate），因此要依「**最長一段**」估算。太低會靜默截斷。
- `max_duration` 驗的是**整個合併後的 wav**，因此要依「**全部段落加總 ＋ 顯式停頓**」估算。
  它的用途是雜音偵測（擋住模型跑飛、無限重複），太高會放行胡言亂語。

兩者目的相反，所以套用不同的安全係數：token 寧可多給（寬鬆），時長寧可少給（收緊）。

設定為明確數字時本模組不介入，一律沿用該數字（手動覆寫）；只有 `"auto"` 才推算。
時長的 auto 值另有底線（由呼叫端依階段傳入），保證短文本的嚴格度與 v1.4 之前完全相同。
'''

from __future__ import annotations

import math
import re
from typing import Any

# 設定值的自動推算哨兵；app_config 以此作為三個生成上限鍵的內建預設。
AUTO = 'auto'

# 語速常數：中日韓以字計、拉丁語系以詞計，取一般配音的中等語速。
CJK_CHARACTERS_PER_SECOND = 4.5
LATIN_WORDS_PER_SECOND = 2.8
# 每一段連續標點（含 `...`、`——`）估為一次換氣停頓。
PUNCTUATION_PAUSE_SECONDS = 0.25

# Qwen3-TTS 12Hz 系列的 codec token 率：每秒音訊 12 個 token。
CODEC_TOKENS_PER_SECOND = 12

# 安全係數：兩者刻意取相同倍率，讓兩個上限彼此一致——
# token 已允許每一段跑到估算的 2 倍，時長就不該比這更嚴，否則會出現
# 「每段都在 token 預算內、合起來卻被時長判定為雜音」的假陽性。
# 2 倍同時涵蓋語速誤差：慢速情緒演出約 3 字/秒，是估算基準 4.5 字/秒的 1.5 倍。
# 真正的跑飛生成是數十倍而非 2 倍，因此雜音偵測能力並未實質削弱。
TOKEN_SAFETY_FACTOR = 2.0
DURATION_SAFETY_FACTOR = 2.0
DURATION_HEADROOM_SECONDS = 3.0

# token 邊界：節點宣告 min 64 / max 8192 / step 64（見 custom_nodes/qwen3-tts/nodes.py）。
# 底線刻意取 512（≈42 秒）而非節點最小值 64——512 高於任何階段的時長底線，
# 確保「先被時長檢查擋下」而不是「被靜默截斷」，這是兩個上限該有的先後順序。
MIN_MAX_NEW_TOKENS = 512
MAX_MAX_NEW_TOKENS = 8192
MAX_NEW_TOKENS_STEP = 64

# 與節點 _parse_text_with_pauses 相同的停頓標記規則（`[pause:0.8]` / `[p:0.8]`）。
_PAUSE_MARKER_VALUE = re.compile(r'\[(?:pause|p):(\d+(?:\.\d+)?)\]', re.IGNORECASE)
_PAUSE_MARKER_SPLIT = re.compile(r'\[(?:pause|p):\d+(?:\.\d+)?\]', re.IGNORECASE)

# 中日韓字元（統一表意文字與擴充 A、相容表意文字、假名、諺文）。
_CJK_PATTERN = re.compile(
    r'[㐀-䶿一-鿿豈-﫿぀-ゟ゠-ヿ가-힯]'
)
# 拉丁語系的「詞」：連續字母或數字（含附加符號區段）。
_LATIN_WORD_PATTERN = re.compile(r'[0-9A-Za-zÀ-ɏ]+')
# 一段連續標點算一次停頓，避免 `...` 被當成三次。
_PUNCTUATION_RUN_PATTERN = re.compile(r'[。．.！!？?…⋯—–～~、，,；;：:]+')


def is_auto(configured: Any) -> bool:
    '''判斷設定值是否為自動推算模式。'''
    return isinstance(configured, str) and configured.strip().lower() == AUTO


def split_speech_segments(text: str) -> list[str]:
    '''依節點的切段規則（換行＋`[pause:]` 標記）拆出實際會逐段生成的文字。

    對齊 custom_nodes/qwen3-tts 的 `_parse_text_with_pauses`：先依換行切行，
    行內再被停頓標記切開，空白段落一律捨棄。
    '''
    segments: list[str] = []
    for line in str(text).split('\n'):
        for part in _PAUSE_MARKER_SPLIT.split(line):
            cleaned = part.strip()
            if cleaned:
                segments.append(cleaned)
    return segments


def sum_pause_seconds(text: str) -> float:
    '''加總文字裡所有 `[pause:N]` 顯式停頓的秒數。'''
    total = 0.0
    for raw in _PAUSE_MARKER_VALUE.findall(str(text)):
        try:
            total += float(raw)
        except ValueError:
            # 與節點一致：解析不出來的標記直接忽略，不讓估算因此中斷。
            continue
    return total


def estimate_segment_seconds(text: str) -> float:
    '''估算單一段落的語音秒數（不含 `[pause:]` 顯式停頓）。'''
    content = _PAUSE_MARKER_SPLIT.sub(' ', str(text))
    cjk_characters = len(_CJK_PATTERN.findall(content))
    latin_words = len(_LATIN_WORD_PATTERN.findall(content))
    punctuation_runs = len(_PUNCTUATION_RUN_PATTERN.findall(content))
    return (
        cjk_characters / CJK_CHARACTERS_PER_SECOND
        + latin_words / LATIN_WORDS_PER_SECOND
        + punctuation_runs * PUNCTUATION_PAUSE_SECONDS
    )


def estimate_longest_segment_seconds(text: str) -> float:
    '''估算最長一段的語音秒數——`max_new_tokens` 逐段生效，因此以此為準。'''
    segments = split_speech_segments(text)
    if not segments:
        return 0.0
    return max(estimate_segment_seconds(segment) for segment in segments)


def estimate_total_seconds(text: str) -> float:
    '''估算整段輸出的總秒數（全部段落加總 ＋ 顯式停頓）——時長上限以此為準。'''
    segments = split_speech_segments(text)
    speech = sum(estimate_segment_seconds(segment) for segment in segments)
    return speech + sum_pause_seconds(text)


def auto_max_new_tokens(text: str) -> int:
    '''依最長一段推算 token 天花板，clamp 至節點值域並取 64 的倍數。'''
    seconds = estimate_longest_segment_seconds(text)
    raw = seconds * TOKEN_SAFETY_FACTOR * CODEC_TOKENS_PER_SECOND
    stepped = int(math.ceil(raw / MAX_NEW_TOKENS_STEP) * MAX_NEW_TOKENS_STEP)
    return max(MIN_MAX_NEW_TOKENS, min(MAX_MAX_NEW_TOKENS, stepped))


def auto_max_duration_seconds(text: str, minimum_seconds: float) -> float:
    '''依總長推算時長上限；不低於呼叫端傳入的階段底線。

    底線＝v1.4 之前的固定上限，因此短文本的雜音偵測嚴格度完全不變，
    只有長文本才會把上限往上帶——這個改動對既有內容是純粹加法。
    '''
    estimated = estimate_total_seconds(text) * DURATION_SAFETY_FACTOR + DURATION_HEADROOM_SECONDS
    return max(float(minimum_seconds), estimated)


def resolve_max_new_tokens(text: str, configured: Any) -> int:
    '''設定為 `"auto"` 時依台詞推算；填明確數字則原樣沿用（手動覆寫）。'''
    if is_auto(configured):
        return auto_max_new_tokens(text)
    return int(configured)


def resolve_max_duration_seconds(
    text: str,
    configured: Any,
    *,
    minimum_seconds: float,
) -> float:
    '''設定為 `"auto"` 時依台詞推算；填明確數字則原樣沿用（固定上限，同 v1.4 行為）。'''
    if is_auto(configured):
        return auto_max_duration_seconds(text, minimum_seconds)
    return float(configured)


def describe_setting(configured: Any, *, unit: str = '') -> str:
    '''供 check／設定頁顯示：auto 標明是依台詞推算，數字則直接呈現。'''
    if is_auto(configured):
        return '自動（依台詞長度）'
    return f'{configured}{unit}'
