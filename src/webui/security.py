'''集中處理 Web UI 音檔與資料夾路徑白名單，防止目錄穿越。'''

from __future__ import annotations

from pathlib import Path
from typing import Iterable


AUDIO_SUFFIXES = {'.wav', '.flac', '.mp3', '.ogg', '.m4a', '.aac'}


class UnsafePathError(ValueError):
    '''代表輸入路徑不在允許根目錄或不是允許檔案。'''


class PathSecurity:
    '''解析專案相對路徑，並限制在 out、data、logs 白名單內。'''

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.allowed_roots = {
            name: (self.root_dir / name).resolve()
            for name in ('out', 'data', 'logs')
        }

    def resolve(
        self,
        value: str,
        *,
        allowed: Iterable[str] = ('out', 'data', 'logs'),
        must_exist: bool = True,
    ) -> Path:
        '''解析路徑並確認最終位置位於指定白名單根目錄。'''
        raw = str(value or '').strip()
        if not raw:
            raise UnsafePathError('路徑不可為空')
        source = Path(raw)
        candidate = source if source.is_absolute() else self.root_dir / source
        try:
            resolved = candidate.resolve(strict=False)
        except OSError as error:
            raise UnsafePathError(f'無法解析路徑：{raw}') from error

        roots: list[Path] = []
        for name in allowed:
            root = self.allowed_roots.get(name)
            if root is None:
                raise UnsafePathError(f'未知的白名單根目錄：{name}')
            roots.append(root)
        if not any(resolved == root or resolved.is_relative_to(root) for root in roots):
            raise UnsafePathError('路徑超出允許範圍，只能存取 out、data、logs')
        if must_exist and not resolved.exists():
            raise UnsafePathError(f'找不到檔案：{raw}')
        return resolved

    def resolve_audio(self, value: str) -> Path:
        '''解析白名單內音檔，並拒絕資料夾或非音訊副檔名。'''
        path = self.resolve(value)
        if not path.is_file():
            raise UnsafePathError('指定路徑不是檔案')
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            raise UnsafePathError('只允許存取音訊檔案')
        return path


# FastAPI 正式路由共用的路徑安全實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
path_security = PathSecurity(ROOT_DIR)
