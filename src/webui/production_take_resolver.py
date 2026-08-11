'''集中解析正式音檔與目前台詞、生成紀錄之間的關聯。'''

from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Mapping

from pipeline_common import safe_filename_part


MAPPING_LABELS = {
    'current_exact': '',
    'current_text_exact': '自動對應',
    'current_text_inferred': '推定對應',
    'historical_manifest': '歷史台詞',
    'ambiguous': '需要確認',
    'unresolved': '無對應紀錄',
    'mixed': '混合對應',
}


def normalize_project_path(root_dir: Path, value: str | Path) -> str:
    '''把相對或絕對路徑正規化為不分大小寫的專案相對鍵。'''
    raw = str(value or '').strip()
    if not raw:
        return ''
    path = Path(raw)
    candidate = path if path.is_absolute() else root_dir / path
    try:
        resolved_root = root_dir.resolve(strict=False)
        resolved = candidate.resolve(strict=False)
        if resolved.is_relative_to(resolved_root):
            return resolved.relative_to(resolved_root).as_posix().casefold()
    except OSError:
        pass
    return raw.replace('\\', '/').casefold()


def _normalized_identity(value: str) -> str:
    '''正規化角色與 ID，僅消除 Unicode、空白與大小寫表示差異。'''
    return unicodedata.normalize('NFKC', str(value or '')).strip().casefold()


def _normalized_text(value: str) -> str:
    '''正規化完整台詞，保留標點並合併無意義空白。'''
    normalized = unicodedata.normalize('NFKC', str(value or ''))
    return ' '.join(normalized.split()).casefold()


def _loose_text(value: str) -> str:
    '''建立忽略標點的保守推定鍵，不採用編輯距離模糊猜測。'''
    return ''.join(character for character in _normalized_text(value) if character.isalnum())


def _manifest_row_is_successful(row: Mapping[str, str]) -> bool:
    '''只採用成功落地或略過既有檔案的 manifest 紀錄。'''
    status = str(row.get('status') or '').strip().casefold()
    return 'generated' in status or status.startswith('skipped')


@dataclass(frozen=True)
class ProductionTakeResolution:
    '''掃描器與前端共用的單一正式音檔解析結果。'''

    character_id: str
    line_id: str
    text: str
    emotion: str
    source_line_id: str
    current_line_id: str
    current_text: str
    current_emotion: str
    mapping_status: str
    mapping_label: str

    def as_metadata(self) -> dict[str, str]:
        '''轉為可直接併入掃描項目的 JSON 相容欄位。'''
        return asdict(self)


class ProductionTakeResolver:
    '''以一個 Interface 封裝檔名、manifest 與目前台詞的對應政策。'''

    def __init__(
        self,
        root_dir: Path,
        script_rows: Iterable[Mapping[str, str]],
        manifest_rows: Iterable[Mapping[str, str]],
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self._script_by_prefix: dict[str, Mapping[str, str]] = {}
        self._script_by_identity: dict[tuple[str, str], list[Mapping[str, str]]] = defaultdict(list)
        self._script_by_text: dict[tuple[str, str], list[Mapping[str, str]]] = defaultdict(list)
        self._script_by_loose_text: dict[tuple[str, str], list[Mapping[str, str]]] = defaultdict(list)
        self._manifest_by_path: dict[str, Mapping[str, str]] = {}
        self._index_script(script_rows)
        self._index_manifest(manifest_rows)

    def _index_script(self, rows: Iterable[Mapping[str, str]]) -> None:
        '''一次建立所有目前台詞索引，避免逐音檔重掃 CSV。'''
        for row in rows:
            line_id = str(row.get('line_id') or '').strip()
            character_id = str(row.get('character_id') or '').strip()
            text = str(row.get('text') or '').strip()
            emotion = str(row.get('emotion') or '').strip()
            prefix = '_'.join(
                [
                    safe_filename_part(line_id),
                    safe_filename_part(character_id),
                    safe_filename_part(emotion),
                ]
            )
            self._script_by_prefix[prefix] = row
            character_key = _normalized_identity(character_id)
            self._script_by_identity[(character_key, _normalized_identity(line_id))].append(row)
            exact_text = _normalized_text(text)
            if exact_text:
                self._script_by_text[(character_key, exact_text)].append(row)
            loose_text = _loose_text(text)
            if loose_text:
                self._script_by_loose_text[(character_key, loose_text)].append(row)

    def _index_manifest(self, rows: Iterable[Mapping[str, str]]) -> None:
        '''以正規化 output_path 保留每個音檔最後一筆成功生成紀錄。'''
        path_keys: dict[str, str] = {}
        for row in rows:
            if not _manifest_row_is_successful(row):
                continue
            raw_path = str(row.get('output_path') or '').strip()
            if raw_path not in path_keys:
                path_keys[raw_path] = normalize_project_path(self.root_dir, raw_path)
            key = path_keys[raw_path]
            if key:
                self._manifest_by_path[key] = row

    @staticmethod
    def _current_resolution(
        row: Mapping[str, str],
        *,
        status: str,
        source: Mapping[str, str] | None = None,
    ) -> ProductionTakeResolution:
        '''建立已關聯目前台詞的結果，並保留生成當時的原始中繼資料。'''
        source_row = source or row
        line_id = str(row.get('line_id') or '').strip()
        return ProductionTakeResolution(
            character_id=str(row.get('character_id') or '').strip(),
            line_id=line_id,
            text=str(source_row.get('text') or '').strip(),
            emotion=str(source_row.get('emotion') or '').strip(),
            source_line_id=str(source_row.get('line_id') or '').strip() or line_id,
            current_line_id=line_id,
            current_text=str(row.get('text') or '').strip(),
            current_emotion=str(row.get('emotion') or '').strip(),
            mapping_status=status,
            mapping_label=MAPPING_LABELS[status],
        )

    @staticmethod
    def _historical_resolution(
        row: Mapping[str, str],
        *,
        fallback_character: str,
        status: str,
    ) -> ProductionTakeResolution:
        '''建立只顯示生成真相、不掛入目前台詞列的歷史結果。'''
        character_id = str(row.get('character_id') or '').strip() or fallback_character
        line_id = str(row.get('line_id') or '').strip()
        return ProductionTakeResolution(
            character_id=character_id,
            line_id=line_id,
            text=str(row.get('text') or '').strip(),
            emotion=str(row.get('emotion') or '').strip(),
            source_line_id=line_id,
            current_line_id='',
            current_text='',
            current_emotion='',
            mapping_status=status,
            mapping_label=MAPPING_LABELS[status],
        )

    @staticmethod
    def _unresolved_resolution(fallback_character: str) -> ProductionTakeResolution:
        '''建立 script 與 manifest 都沒有可信紀錄時的明確未辨識結果。'''
        return ProductionTakeResolution(
            character_id=fallback_character,
            line_id='',
            text='',
            emotion='',
            source_line_id='',
            current_line_id='',
            current_text='',
            current_emotion='',
            mapping_status='unresolved',
            mapping_label=MAPPING_LABELS['unresolved'],
        )

    def _current_candidates(
        self,
        manifest: Mapping[str, str],
        fallback_character: str,
    ) -> tuple[list[Mapping[str, str]], str]:
        '''依穩定身份、完整文字、最後才忽略標點，回傳候選與信心級別。'''
        character_id = str(manifest.get('character_id') or '').strip() or fallback_character
        character_key = _normalized_identity(character_id)
        manifest_line_id = _normalized_identity(str(manifest.get('line_id') or ''))
        text = str(manifest.get('text') or '')
        exact_text = _normalized_text(text)
        identity_rows = self._script_by_identity.get((character_key, manifest_line_id), [])
        identity_matches = [
            row for row in identity_rows
            if exact_text and _normalized_text(str(row.get('text') or '')) == exact_text
        ]
        if identity_matches:
            return identity_matches, 'current_text_exact'
        exact_matches = self._script_by_text.get((character_key, exact_text), []) if exact_text else []
        if exact_matches:
            return exact_matches, 'current_text_exact'
        loose_text = _loose_text(text)
        loose_matches = (
            self._script_by_loose_text.get((character_key, loose_text), [])
            if loose_text else []
        )
        return loose_matches, 'current_text_inferred'

    def resolve(
        self,
        path: str | Path,
        filename_prefix: str,
        fallback_character: str = '',
    ) -> ProductionTakeResolution:
        '''依固定優先序解析單一音檔；歧義時絕不自動挑選。'''
        current = self._script_by_prefix.get(filename_prefix)
        if current is not None:
            return self._current_resolution(current, status='current_exact')

        manifest = self._manifest_by_path.get(normalize_project_path(self.root_dir, path))
        if manifest is None:
            return self._unresolved_resolution(fallback_character)

        candidates, status = self._current_candidates(manifest, fallback_character)
        if len(candidates) == 1:
            return self._current_resolution(candidates[0], status=status, source=manifest)
        if len(candidates) > 1:
            return self._historical_resolution(
                manifest,
                fallback_character=fallback_character,
                status='ambiguous',
            )
        return self._historical_resolution(
            manifest,
            fallback_character=fallback_character,
            status='historical_manifest',
        )
