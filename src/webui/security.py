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
        self.trash_root = (self.root_dir / 'out' / 'trash').resolve()
        self.production_root = (self.root_dir / 'out' / 'production').resolve()
        self.ref_audio_root = (self.root_dir / 'data' / 'ref_audio').resolve()

    @staticmethod
    def _inside(path: Path, root: Path) -> bool:
        '''判斷解析後路徑是否等於或位於指定根目錄內。'''
        return path == root or path.is_relative_to(root)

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
        except (OSError, RuntimeError, ValueError) as error:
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
        if self._inside(path, self.trash_root):
            raise UnsafePathError('回收站內音檔不提供試聽')
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            raise UnsafePathError('只允許存取音訊檔案')
        return path

    def resolve_production_audio(self, value: str, *, must_exist: bool = True) -> Path:
        '''解析正式台詞成品音檔；下載用途只允許 out/production 且拒絕符號連結逸出。'''
        # WebUI 掃描器一律回傳 POSIX 相對路徑；先統一分隔符，讓跨平台測試也能攔住反斜線穿越。
        normalized = str(value or '').strip().replace('\\', '/')
        path = self.resolve(normalized, allowed=('out',), must_exist=False)
        if not self._inside(path, self.production_root):
            raise UnsafePathError('下載只允許正式台詞畫廊內的音訊檔案')
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            raise UnsafePathError('只允許下載支援的音訊格式')
        if must_exist and not path.exists():
            raise UnsafePathError('音訊檔案不存在')
        if must_exist and not path.is_file():
            raise UnsafePathError('指定的音訊項目不是一般檔案')
        return path

    def resolve_ref_audio_destination(self, value: str, *, must_exist: bool = False) -> Path:
        '''解析上傳參考音檔目的地，只允許 data/ref_audio 內的 wav。'''
        path = self.resolve(value, allowed=('data',), must_exist=must_exist)
        if not self._inside(path, self.ref_audio_root):
            raise UnsafePathError('參考音檔目的地只允許 data/ref_audio')
        if path.suffix.casefold() != '.wav':
            raise UnsafePathError('正規化參考音檔必須是 wav')
        if must_exist and not path.is_file():
            raise UnsafePathError('參考音檔不存在')
        return path

    def resolve_profile_ref_audio(self, value: str) -> Path:
        '''解析 profile 參考音檔，只允許 out 或 data/ref_audio 內的音訊。'''
        path = self.resolve_audio(value)
        if not (
            self._inside(path, self.allowed_roots['out'])
            or self._inside(path, self.ref_audio_root)
        ):
            raise UnsafePathError('profile 參考音檔只允許 out 或 data/ref_audio')
        return path

    def resolve_trash_source(self, value: str, *, must_exist: bool = True) -> Path:
        '''解析移入回收站的來源，只允許 out（排除 trash）與 data/ref_audio。'''
        path = self.resolve(value, allowed=('out', 'data'), must_exist=must_exist)
        in_out = self._inside(path, self.allowed_roots['out'])
        in_ref_audio = self._inside(path, self.ref_audio_root)
        if self._inside(path, self.trash_root):
            raise UnsafePathError('回收站內的檔案不可再次移入回收站')
        if not (in_out or in_ref_audio):
            raise UnsafePathError('移入回收站的來源只允許 out 或 data/ref_audio')
        if must_exist and not path.is_file():
            raise UnsafePathError('移入回收站的來源必須是檔案')
        return path

    def resolve_trash_destination(self, value: str, *, must_exist: bool = False) -> Path:
        '''解析回收站目的地，並限制在 out/trash 內。'''
        path = self.resolve(value, allowed=('out',), must_exist=must_exist)
        if not self._inside(path, self.trash_root):
            raise UnsafePathError('回收站目的地只能位於 out/trash')
        return path

    def resolve_restore_source(self, value: str) -> Path:
        '''解析還原來源，只接受回收站內已存在的檔案。'''
        path = self.resolve_trash_destination(value, must_exist=True)
        if not path.is_file():
            raise UnsafePathError('還原來源必須是檔案')
        return path

    def resolve_restore_destination(self, value: str) -> Path:
        '''解析還原目的地，只允許 out（排除 trash）與 data/ref_audio。'''
        path = self.resolve(value, allowed=('out', 'data'), must_exist=False)
        if self._inside(path, self.trash_root):
            raise UnsafePathError('還原目的地不可位於回收站內')
        if not (
            self._inside(path, self.allowed_roots['out'])
            or self._inside(path, self.ref_audio_root)
        ):
            raise UnsafePathError('還原目的地只允許 out 或 data/ref_audio')
        return path


# FastAPI 正式路由共用的路徑安全實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
path_security = PathSecurity(ROOT_DIR)
