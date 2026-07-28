from __future__ import annotations

from pathlib import Path
from typing import Iterator


def parse_byte_range(value: str, size: int) -> tuple[int, int]:
    """解析單一 HTTP bytes Range，回傳含頭尾的位元組位置。"""
    if not value.startswith('bytes=') or ',' in value:
        raise ValueError('只支援單一 bytes Range')
    start_text, separator, end_text = value[6:].partition('-')
    if not separator or (not start_text and not end_text):
        raise ValueError('Range 格式錯誤')
    try:
        if not start_text:
            suffix = int(end_text)
            if suffix <= 0:
                raise ValueError
            return max(0, size - suffix), size - 1
        start = int(start_text)
        end = int(end_text) if end_text else size - 1
    except ValueError as error:
        raise ValueError('Range 數值錯誤') from error
    if start < 0 or start >= size or end < start:
        raise ValueError('Range 超出檔案範圍')
    return start, min(end, size - 1)

def iter_file_range(path: Path, start: int, end: int) -> Iterator[bytes]:
    """分段串流指定檔案的閉區間位元組。"""
    remaining = end - start + 1
    with path.open('rb') as file:
        file.seek(start)
        while remaining > 0:
            block = file.read(min(64 * 1024, remaining))
            if not block:
                break
            remaining -= len(block)
            yield block
