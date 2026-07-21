'''集中定義音色描述的正規化與長度規則。'''

from __future__ import annotations


# 音色描述以 Unicode code point 計數；前端由 CSV API 取得同一個上限。
VOICE_DESCRIPTION_MAX_LENGTH = 2000


def normalize_voice_description(value: object) -> str:
    '''統一換行並移除描述前後空白，保留內容內部格式。'''
    text = '' if value is None else str(value)
    return text.replace('\r\n', '\n').replace('\r', '\n').strip()


def voice_description_length(value: object) -> int:
    '''回傳正規化後的 Unicode code point 數量。'''
    return len(normalize_voice_description(value))


def voice_description_length_error(value: object) -> str:
    '''描述超過上限時回傳共用錯誤文案，合法時回傳空字串。'''
    length = voice_description_length(value)
    if length <= VOICE_DESCRIPTION_MAX_LENGTH:
        return ''
    return f'音色描述不可超過 {VOICE_DESCRIPTION_MAX_LENGTH} 字（目前 {length} 字）'
