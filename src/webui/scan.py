'''掃描候選與正式 wav，提供中繼資料、hash 快取與重複偵測。'''

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import soundfile

from pipeline_common import safe_filename_part
from webui.production_take_resolver import (
    MAPPING_LABELS,
    ProductionTakeResolver,
    normalize_project_path,
)
from webui.trash import TrashManager


class AudioScanner:
    '''管理專案輸出音檔掃描與 sha256 快取。'''

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.candidate_dir = self.root_dir / 'out' / 'voice_design_candidates'
        self.production_dir = self.root_dir / 'out' / 'production'
        self.hash_cache_path = self.root_dir / 'logs' / '.hash_cache.json'
        self.scan_cache_path = self.root_dir / 'logs' / '.scan_cache.json'
        self._hash_cache = self._load_hash_cache()
        self._scan_cache = self._load_scan_cache()
        self._cache_changed = False
        self._scan_cache_changed = False

    def _load_hash_cache(self) -> dict[str, str]:
        '''讀取 hash 快取；損壞或不存在時從空快取開始。'''
        if not self.hash_cache_path.exists():
            return {}
        try:
            payload = json.loads(self.hash_cache_path.read_text(encoding='utf-8'))
            return {
                str(key): str(value)
                for key, value in payload.items()
                if isinstance(key, str) and isinstance(value, str)
            }
        except (OSError, ValueError, TypeError):
            return {}

    def _load_scan_cache(self) -> dict[str, dict[str, Any]]:
        '''讀取增量掃描快取；格式不符時視為空快取。'''
        if not self.scan_cache_path.exists():
            return {}
        try:
            payload = json.loads(self.scan_cache_path.read_text(encoding='utf-8'))
            files = payload.get('files', {}) if isinstance(payload, dict) else {}
            if not isinstance(files, dict):
                return {}
            return {
                str(key): dict(value)
                for key, value in files.items()
                if isinstance(key, str) and isinstance(value, dict)
            }
        except (OSError, ValueError, TypeError):
            return {}

    @staticmethod
    def _write_json_atomically(path: Path, payload: Any) -> None:
        '''以同目錄暫存檔原子更新非音訊快取。'''
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f'.{path.stem}.{uuid.uuid4().hex}.tmp')
        try:
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
                encoding='utf-8',
            )
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def _save_hash_cache(self) -> None:
        '''原子儲存 hash 與增量中繼資料快取。'''
        if self._cache_changed:
            self._write_json_atomically(self.hash_cache_path, self._hash_cache)
            self._cache_changed = False
        if self._scan_cache_changed:
            self._write_json_atomically(
                self.scan_cache_path,
                {'version': 1, 'files': self._scan_cache},
            )
            self._scan_cache_changed = False

    @staticmethod
    def _compute_hash(path: Path) -> str:
        '''分段計算音檔 sha256，避免一次把大檔載入記憶體。'''
        digest = hashlib.sha256()
        with path.open('rb') as file:
            for block in iter(lambda: file.read(1024 * 1024), b''):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _fingerprint_matches(
        entry: dict[str, Any],
        *,
        size: int,
        mtime_ns: int,
    ) -> bool:
        '''確認快取指紋仍與檔案狀態一致。'''
        return entry.get('size') == size and entry.get('mtime_ns') == mtime_ns

    @staticmethod
    def _cached_metadata(entry: dict[str, Any]) -> dict[str, Any] | None:
        '''只接受欄位完整且型別可轉換的音訊中繼資料。'''
        metadata = entry.get('metadata')
        if not isinstance(metadata, dict):
            return None
        try:
            return {
                'duration': round(float(metadata['duration']), 4),
                'sample_rate': int(metadata['sample_rate']),
                'channels': int(metadata['channels']),
                'frames': int(metadata['frames']),
            }
        except (KeyError, TypeError, ValueError):
            return None

    def _legacy_hash(
        self,
        path: Path,
        *,
        size: int,
        mtime_ns: int,
    ) -> tuple[str, str]:
        '''讀取既有絕對路徑 hash 快取，維持舊版相容性。'''
        key = f'{path.resolve()}|{size}|{mtime_ns}'
        return key, self._hash_cache.get(key, '')

    def invalidate_cache(self) -> None:
        '''清除全部音訊掃描快取，供系統級維護動作使用。'''
        self._hash_cache.clear()
        self._scan_cache.clear()
        self._cache_changed = True
        self._scan_cache_changed = True
        self._save_hash_cache()

    def invalidate_characters(self, character_ids: list[str] | tuple[str, ...]) -> None:
        '''只清除指定角色的候選與正式音檔快取。'''
        safe_names = {
            safe_filename_part(str(character_id).strip())
            for character_id in character_ids
            if str(character_id).strip()
        }
        if not safe_names:
            return
        relative_prefixes = tuple(
            prefix
            for safe_name in safe_names
            for prefix in (
                f'out/voice_design_candidates/{safe_name}/',
                f'out/production/{safe_name}/',
            )
        )
        removed_scan = [
            key for key in self._scan_cache
            if key.startswith(relative_prefixes)
        ]
        for key in removed_scan:
            del self._scan_cache[key]
        absolute_prefixes = tuple(
            str((self.root_dir / prefix).resolve()) + os.sep
            for safe_name in safe_names
            for prefix in (
                Path('out') / 'voice_design_candidates' / safe_name,
                Path('out') / 'production' / safe_name,
            )
        )
        removed_hash = [
            key for key in self._hash_cache
            if key.split('|', 1)[0].startswith(absolute_prefixes)
        ]
        for key in removed_hash:
            del self._hash_cache[key]
        self._scan_cache_changed = self._scan_cache_changed or bool(removed_scan)
        self._cache_changed = self._cache_changed or bool(removed_hash)
        self._save_hash_cache()

    def _prune_scan_cache(self, prefix: str, seen_paths: set[str]) -> None:
        '''移除指定掃描領域內已不存在或已排除的路徑。'''
        stale = [
            key for key in self._scan_cache
            if key.startswith(prefix) and key not in seen_paths
        ]
        for key in stale:
            del self._scan_cache[key]
        self._scan_cache_changed = self._scan_cache_changed or bool(stale)

    @staticmethod
    def _safe_scan_file(path: Path, allowed_root: Path) -> bool:
        '''確認掃描檔 resolve 後仍位於允許根目錄，阻擋 symlink 逃逸。'''
        try:
            resolved_root = allowed_root.resolve(strict=True)
            resolved = path.resolve(strict=True)
            return path.is_file() and resolved.is_relative_to(resolved_root)
        except (OSError, RuntimeError):
            return False

    def _audio_item(self, path: Path, with_hash: bool) -> dict[str, Any] | None:
        '''以檔案指紋重用 WAV header，必要時才計算內容 hash。'''
        try:
            relative_path = path.relative_to(self.root_dir).as_posix()
            stat = path.stat()
            entry = self._scan_cache.get(relative_path, {})
            fingerprint_matches = self._fingerprint_matches(
                entry,
                size=stat.st_size,
                mtime_ns=stat.st_mtime_ns,
            )
            metadata = self._cached_metadata(entry) if fingerprint_matches else None
            legacy_key, legacy_digest = self._legacy_hash(
                path,
                size=stat.st_size,
                mtime_ns=stat.st_mtime_ns,
            )
            digest = str(entry.get('sha256') or '') if fingerprint_matches else ''
            digest = digest or legacy_digest
            if metadata is None:
                info = soundfile.info(str(path))
                metadata = {
                    'duration': round(float(info.duration), 4),
                    'sample_rate': int(info.samplerate),
                    'channels': int(info.channels),
                    'frames': int(info.frames),
                }
            if with_hash and not digest:
                digest = self._compute_hash(path)
                self._hash_cache[legacy_key] = digest
                self._cache_changed = True
            refreshed = {
                'size': stat.st_size,
                'mtime_ns': stat.st_mtime_ns,
                'metadata': metadata,
                'sha256': digest,
            }
            if entry != refreshed:
                self._scan_cache[relative_path] = refreshed
                self._scan_cache_changed = True
        except (OSError, RuntimeError, ValueError):
            return None
        return {
            'path': relative_path,
            'name': path.name,
            **metadata,
            'sha256': digest,
            'hash12': digest[:12] if digest else '',
        }

    @staticmethod
    def _mark_duplicates(items: list[dict[str, Any]]) -> None:
        '''依非空 sha256 標示重複數量。'''
        counts = Counter(item['sha256'] for item in items if item.get('sha256'))
        for item in items:
            count = counts.get(item.get('sha256', ''), 0)
            item['duplicate'] = count > 1
            item['duplicate_count'] = count if count > 1 else 0

    @staticmethod
    def _read_csv(path: Path) -> list[dict[str, str]]:
        '''以 Excel 相容編碼讀取輔助索引 CSV。'''
        if not path.exists():
            return []
        with path.open('r', encoding='utf-8-sig', newline='') as file:
            return [
                {str(key): str(value or '') for key, value in row.items()}
                for row in csv.DictReader(file)
            ]

    def _voice_design_lookup(self) -> dict[tuple[str, str, int], str]:
        '''依留空沿用規則建立候選 sample 對應的 audition_text。'''
        rows = self._read_csv(self.root_dir / 'data' / 'voice_design.csv')
        current = {'voice_id': '', 'character_id': '', 'voice_design_prompt': ''}
        counters: Counter[tuple[str, str]] = Counter()
        lookup: dict[tuple[str, str, int], str] = {}
        for row in rows:
            for column in current:
                value = row.get(column, '').strip()
                if value:
                    current[column] = value
            key = (current['voice_id'], current['character_id'])
            counters[key] += 1
            lookup[
                (safe_filename_part(current['voice_id']), current['character_id'], counters[key])
            ] = row.get('audition_text', '').strip()
        return lookup

    def _active_characters(self) -> set[str]:
        '''由四張核心 CSV 建立目前有效角色集合，不採信歷史 manifest。'''
        characters: set[str] = set()
        current_design_character = ''
        for row in self._read_csv(self.root_dir / 'data' / 'voice_design.csv'):
            value = row.get('character_id', '').strip()
            if value:
                current_design_character = value
            if current_design_character:
                characters.add(current_design_character)
        for filename in ('voice_selection.csv', 'voice_profiles.csv', 'script.csv'):
            for row in self._read_csv(self.root_dir / 'data' / filename):
                value = row.get('character_id', '').strip()
                if value:
                    characters.add(value)
        return characters

    @staticmethod
    def _parse_candidate_name(path: Path) -> tuple[str, int, int] | None:
        '''從現行或舊版候選檔名取出 voice_id、sample 與 candidate。'''
        character_id = path.parent.name
        current = re.match(r'^(?P<prefix>.+)_sample(?P<sample>\d+)_candidate(?P<candidate>\d+)$', path.stem)
        legacy = re.match(r'^(?P<prefix>.+)_candidate(?P<candidate>\d+)$', path.stem)
        match = current or legacy
        if not match:
            return None
        prefix = match.group('prefix')
        character_suffix = f'_{safe_filename_part(character_id)}'
        voice_id = prefix[: -len(character_suffix)] if prefix.endswith(character_suffix) else prefix
        sample_number = int(match.groupdict().get('sample') or 1)
        return voice_id, sample_number, int(match.group('candidate'))

    def scan_candidates(self, with_hash: bool = False) -> dict[str, Any]:
        '''掃描候選 wav，依角色、voice_id 與 sample 建立分組。'''
        audition_lookup = self._voice_design_lookup()
        active_characters = self._active_characters()
        active_by_directory = {
            safe_filename_part(character): character for character in active_characters
        }
        items: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        if self.candidate_dir.exists():
            for path in sorted(self.candidate_dir.rglob('*.wav')):
                if (
                    '__comfy_tmp' in path.name
                    or path.parent.name not in active_by_directory
                    or not self._safe_scan_file(path, self.candidate_dir)
                ):
                    continue
                seen_paths.add(path.relative_to(self.root_dir).as_posix())
                parsed = self._parse_candidate_name(path)
                audio = self._audio_item(path, with_hash)
                if not parsed or audio is None:
                    continue
                voice_id, sample_number, candidate_number = parsed
                character_id = active_by_directory[path.parent.name]
                audio.update(
                    {
                        'character_id': character_id,
                        'voice_id': voice_id,
                        'sample_number': sample_number,
                        'candidate_number': candidate_number,
                        'audition_text': audition_lookup.get(
                            (voice_id, character_id, sample_number),
                            '',
                        ),
                    }
                )
                items.append(audio)
        items.sort(
            key=lambda item: (
                item['character_id'].casefold(),
                item['voice_id'].casefold(),
                item['sample_number'],
                item['candidate_number'],
            )
        )
        self._mark_duplicates(items)
        groups = self._group_candidates(items)
        self._prune_scan_cache('out/voice_design_candidates/', seen_paths)
        self._save_hash_cache()
        return self._result(items, groups)

    @staticmethod
    def _group_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        '''把候選平面清單整理成角色 → voice → sample 階層。'''
        grouped: dict[str, dict[str, dict[int, list[dict[str, Any]]]]] = {}
        for item in items:
            grouped.setdefault(item['character_id'], {}).setdefault(item['voice_id'], {}).setdefault(
                item['sample_number'], []
            ).append(item)
        result: list[dict[str, Any]] = []
        for character_id, voices in grouped.items():
            voice_groups = []
            for voice_id, samples in voices.items():
                voice_groups.append(
                    {
                        'voice_id': voice_id,
                        'samples': [
                            {
                                'sample_number': sample_number,
                                'audition_text': candidates[0].get('audition_text', ''),
                                'candidates': candidates,
                            }
                            for sample_number, candidates in samples.items()
                        ],
                    }
                )
            result.append(
                {
                    'character_id': character_id,
                    'candidate_count': sum(
                        len(sample['candidates'])
                        for voice in voice_groups
                        for sample in voice['samples']
                    ),
                    'voices': voice_groups,
                }
            )
        return result

    def scan_production(self, with_hash: bool = False) -> dict[str, Any]:
        '''掃描正式 wav，依角色與 line_id 建立分組。'''
        script_rows = self._read_csv(self.root_dir / 'data' / 'script.csv')
        manifest_rows = self._read_csv(self.root_dir / 'logs' / 'production_manifest.csv')
        resolver = ProductionTakeResolver(self.root_dir, script_rows, manifest_rows)
        active_characters = self._active_characters()
        active_by_directory = {
            safe_filename_part(character): character for character in active_characters
        }
        items: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        if self.production_dir.exists():
            for path in sorted(self.production_dir.rglob('*.wav')):
                if (
                    '__comfy_tmp' in path.name
                    or not self._safe_scan_file(path, self.production_dir)
                ):
                    continue
                seen_paths.add(path.relative_to(self.root_dir).as_posix())
                match = re.match(r'^(?P<prefix>.+)_take(?P<take>\d+)$', path.stem)
                audio = self._audio_item(path, with_hash)
                if not match or audio is None:
                    continue
                fallback_character = active_by_directory.get(path.parent.name, '')
                resolution = resolver.resolve(
                    audio.get('path', ''),
                    match.group('prefix'),
                    fallback_character,
                )
                character_id = resolution.character_id
                if character_id not in active_characters:
                    continue
                audio.update(
                    {
                        **resolution.as_metadata(),
                        'take_number': int(match.group('take')),
                    }
                )
                items.append(audio)
        items.sort(
            key=lambda item: (
                item['character_id'].casefold(),
                item['line_id'].casefold(),
                item['take_number'],
            )
        )
        self._mark_duplicates(items)
        removed_items = self._removed_production_items(
            {self._normalized_project_path(item.get('path', '')) for item in items},
            active_characters,
            manifest_rows,
            resolver,
        )
        display_items = sorted(
            [*items, *removed_items],
            key=lambda item: (
                item['character_id'].casefold(),
                item['line_id'].casefold(),
                item['take_number'],
            ),
        )
        groups = self._group_production(display_items)
        self._prune_scan_cache('out/production/', seen_paths)
        self._save_hash_cache()
        result = self._result(items, groups)
        result['removed_count'] = len(removed_items)
        return result

    def _removed_production_items(
        self,
        existing_paths: set[str],
        active_characters: set[str],
        manifest_rows: list[dict[str, str]] | None = None,
        resolver: ProductionTakeResolver | None = None,
    ) -> list[dict[str, Any]]:
        '''把 production manifest 中已移除的成品補成不可播放的畫廊狀態卡。'''
        rows = manifest_rows
        if rows is None:
            rows = self._read_csv(self.root_dir / 'logs' / 'production_manifest.csv')
        latest: dict[str, dict[str, str]] = {}
        raw_by_key: dict[str, str] = {}
        for row in rows:
            status = str(row.get('status') or '').strip().casefold()
            raw_path = str(row.get('output_path') or '').strip()
            character_id = str(row.get('character_id') or '').strip()
            key = self._normalized_project_path(raw_path)
            if (
                not raw_path
                or not key
                or character_id not in active_characters
                or key in existing_paths
                or ('generated' not in status and not status.startswith('skipped'))
            ):
                continue
            latest[key] = row
            raw_by_key[key] = raw_path
        states = TrashManager(self.root_dir).file_states(list(raw_by_key.values()))
        pending_character_paths = TrashManager(self.root_dir).pending_character_paths()
        items: list[dict[str, Any]] = []
        for key, row in latest.items():
            raw_path = raw_by_key[key]
            if key in pending_character_paths:
                continue
            state = states.get(raw_path, 'cleared')
            # 已永久清空的音訊只留在 append-only manifest，不再回到操作型畫面。
            if state != 'trash':
                continue
            try:
                take_number = int(str(row.get('take') or '0'))
            except ValueError:
                take_number = 0
            if resolver is None:
                mapping_metadata = {
                    'character_id': str(row.get('character_id') or '').strip(),
                    'line_id': str(row.get('line_id') or '').strip(),
                    'text': str(row.get('text') or '').strip(),
                    'emotion': str(row.get('emotion') or '').strip(),
                    'source_line_id': str(row.get('line_id') or '').strip(),
                    'current_line_id': '',
                    'current_text': '',
                    'current_emotion': '',
                    'mapping_status': 'historical_manifest',
                    'mapping_label': MAPPING_LABELS['historical_manifest'],
                }
            else:
                prefix = '_'.join(
                    [
                        safe_filename_part(str(row.get('line_id') or '')),
                        safe_filename_part(str(row.get('character_id') or '')),
                        safe_filename_part(str(row.get('emotion') or '')),
                    ]
                )
                mapping_metadata = resolver.resolve(
                    raw_path,
                    prefix,
                    str(row.get('character_id') or '').strip(),
                ).as_metadata()
            items.append(
                {
                    'path': raw_path,
                    'name': Path(raw_path).name,
                    'duration': 0,
                    'sample_rate': 0,
                    'channels': 0,
                    'frames': 0,
                    'sha256': '',
                    'hash12': '',
                    'duplicate': False,
                    'duplicate_count': 0,
                    **mapping_metadata,
                    'take_number': take_number,
                    'removed_state': state,
                    'removed_label': '已移除（回收站）',
                }
            )
        return items

    @staticmethod
    def _production_mapping_summary(takes: list[dict[str, Any]]) -> tuple[str, str]:
        '''彙整同一列 take 的對應信心，混合來源時採較保守的標示。'''
        statuses = {str(take.get('mapping_status') or 'unresolved') for take in takes}
        if len(statuses) == 1:
            status = next(iter(statuses))
            return status, MAPPING_LABELS.get(status, MAPPING_LABELS['unresolved'])
        current_statuses = {
            'current_exact', 'current_text_exact', 'current_text_inferred',
        }
        if statuses.issubset(current_statuses):
            if 'current_text_inferred' in statuses:
                return 'current_text_inferred', '含推定對應'
            return 'current_text_exact', '含自動對應'
        return 'mixed', MAPPING_LABELS['mixed']

    @staticmethod
    def _group_production(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        '''把正式成品整理成角色 → line 階層。'''
        grouped: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for item in items:
            grouped.setdefault(item['character_id'], {}).setdefault(
                item['line_id'] or item['name'],
                [],
            ).append(item)
        result: list[dict[str, Any]] = []
        for character_id, lines in grouped.items():
            line_groups = []
            for line_id, takes in lines.items():
                mapping_status, mapping_label = AudioScanner._production_mapping_summary(takes)
                current_text = next(
                    (str(take.get('current_text') or '') for take in takes if take.get('current_text')),
                    '',
                )
                current_emotion = next(
                    (
                        str(take.get('current_emotion') or '')
                        for take in takes if take.get('current_emotion')
                    ),
                    '',
                )
                source_line_ids = sorted(
                    {
                        str(take.get('source_line_id') or '')
                        for take in takes
                        if take.get('source_line_id')
                        and str(take.get('source_line_id')) != line_id
                    },
                    key=str.casefold,
                )
                line_groups.append(
                    {
                        'line_id': line_id,
                        'text': current_text or takes[0].get('text', ''),
                        'emotion': current_emotion or takes[0].get('emotion', ''),
                        'mapping_status': mapping_status,
                        'mapping_label': mapping_label,
                        'source_line_ids': source_line_ids,
                        'takes': takes,
                    }
                )
            result.append(
                {
                    'character_id': character_id,
                    'take_count': sum(len(takes) for takes in lines.values()),
                    'lines': line_groups,
                }
            )
        return result

    @staticmethod
    def _result(items: list[dict[str, Any]], groups: list[dict[str, Any]]) -> dict[str, Any]:
        '''建立兩種掃描 API 共用的摘要結構。'''
        return {
            'count': len(items),
            'hashed': sum(1 for item in items if item.get('sha256')),
            'duplicates': sum(1 for item in items if item.get('duplicate')),
            'items': items,
            'groups': groups,
        }

    def _normalized_project_path(self, value: str) -> str:
        '''把相對或絕對路徑正規化成可比較的專案相對 key。'''
        return normalize_project_path(self.root_dir, value)

    @staticmethod
    def _character_rows(
        rows: list[dict[str, str]],
        character_id: str,
        *,
        inherit_blank: bool = False,
    ) -> list[dict[str, str]]:
        '''依角色篩選 CSV；voice_design 可展開留空沿用的角色鍵。'''
        current = ''
        result: list[dict[str, str]] = []
        for row in rows:
            value = row.get('character_id', '').strip()
            if value:
                current = value
            effective = current if inherit_blank else value
            if effective == character_id:
                result.append(row)
        return result

    def _manifest_character_count(self, filename: str, character_id: str) -> int:
        '''計算 append-only 紀錄中指定角色的歷史列數。'''
        rows = self._read_csv(self.root_dir / 'logs' / filename)
        return sum(1 for row in rows if row.get('character_id', '').strip() == character_id)

    def _suspected_comfy_copies(
        self,
        character_id: str,
        profile_id: str,
        comfy_input_dir: Path | None,
    ) -> list[str]:
        '''唯讀列出 ComfyUI input 中名稱疑似屬於角色或 profile 的音檔。'''
        if comfy_input_dir is None:
            return []
        root = Path(comfy_input_dir).expanduser()
        if not root.exists() or not root.is_dir():
            return []
        tokens = {
            safe_filename_part(character_id).casefold(),
            safe_filename_part(profile_id).casefold() if profile_id else '',
        }
        tokens.discard('')
        results: list[str] = []
        try:
            for path in sorted(root.rglob('*')):
                if len(results) >= 200:
                    break
                if not path.is_file() or path.suffix.lower() not in {'.wav', '.flac', '.ogg', '.mp3', '.m4a'}:
                    continue
                if any(token in path.name.casefold() for token in tokens):
                    results.append(str(path.resolve()))
        except OSError:
            return results
        return results

    def character_impact(
        self,
        character_id: str,
        *,
        comfy_input_dir: Path | None = None,
    ) -> dict[str, Any]:
        '''彙整刪除角色前的音檔、CSV、歷史紀錄與外部唯讀提示。'''
        character = str(character_id or '').strip()
        candidate_items = [
            item for item in self.scan_candidates(with_hash=False)['items']
            if item.get('character_id') == character
        ]
        production_items = [
            item for item in self.scan_production(with_hash=False)['items']
            if item.get('character_id') == character
        ]

        take_selection_rows = self._read_csv(self.root_dir / 'data' / 'take_selection.csv')
        selected_paths = {
            self._normalized_project_path(
                row.get('selected_take_path', '')
                or row.get('selected_path', '')
                or row.get('output_path', '')
            )
            for row in take_selection_rows
            if row.get('character_id', '').strip() == character
        }
        selected_paths.discard('')

        final_root = self.root_dir / 'out' / 'final'
        final_relative_paths: set[str] = set()
        final_names: set[str] = set()
        if final_root.exists():
            try:
                for path in final_root.rglob('*.wav'):
                    if not path.is_file():
                        continue
                    final_relative_paths.add(path.relative_to(final_root).as_posix().casefold())
                    final_names.add(path.name.casefold())
            except OSError:
                pass
        final_list_rows = self._read_csv(final_root / 'final_list.csv')
        final_source_paths = {
            self._normalized_project_path(
                row.get('selected_take_path', '')
                or row.get('source_path', '')
                or row.get('output_path', '')
            )
            for row in final_list_rows
            if not row.get('character_id', '').strip()
            or row.get('character_id', '').strip() == character
        }
        final_source_paths.discard('')

        protected_count = 0
        production_details: list[dict[str, Any]] = []
        for item in production_items:
            path_key = self._normalized_project_path(item.get('path', ''))
            try:
                production_tail = Path(item['path']).relative_to('out/production').as_posix().casefold()
            except (KeyError, ValueError):
                production_tail = ''
            selected = path_key in selected_paths
            final_exported = (
                path_key in final_source_paths
                or production_tail in final_relative_paths
                or str(item.get('name', '')).casefold() in final_names
            )
            protected = selected or final_exported
            protected_count += int(protected)
            production_details.append(
                {
                    'path': item.get('path', ''),
                    'line_id': item.get('line_id', ''),
                    'take_number': item.get('take_number', 0),
                    'in_take_selection': selected,
                    'exported_final': final_exported,
                    'protected': protected,
                }
            )

        design_rows = self._read_csv(self.root_dir / 'data' / 'voice_design.csv')
        selection_rows = self._read_csv(self.root_dir / 'data' / 'voice_selection.csv')
        profile_rows = self._read_csv(self.root_dir / 'data' / 'voice_profiles.csv')
        script_rows = self._read_csv(self.root_dir / 'data' / 'script.csv')
        character_profiles = self._character_rows(profile_rows, character)
        profile = character_profiles[0] if character_profiles else {}
        ref_path = profile.get('ref_audio_path', '').strip()
        ref_candidate = Path(ref_path) if ref_path else Path()
        ref_resolved = (
            ref_candidate if ref_candidate.is_absolute() else self.root_dir / ref_candidate
        ) if ref_path else None
        ref_source = profile.get('ref_source', '').strip()
        if not ref_source:
            ref_source = (
                'upload'
                if self._normalized_project_path(ref_path).startswith('data/ref_audio/')
                else 'candidate'
            )
        ref_audio_root = self.root_dir / 'data' / 'ref_audio'
        safe_character = safe_filename_part(character)
        related_uploads = (
            [
                path.relative_to(self.root_dir).as_posix()
                for path in sorted(ref_audio_root.glob(f'{safe_character}_*.wav'))
                if path.is_file()
            ]
            if ref_audio_root.is_dir()
            else []
        )

        history = {
            'voice_design_manifest': self._manifest_character_count(
                'voice_design_manifest.csv', character
            ),
            'production_manifest': self._manifest_character_count(
                'production_manifest.csv', character
            ),
            'legacy_manifest': self._manifest_character_count('manifest.csv', character),
            'errors': self._manifest_character_count('errors.csv', character),
        }
        history['manifest_total'] = (
            history['voice_design_manifest']
            + history['production_manifest']
            + history['legacy_manifest']
        )

        return {
            'character_id': character,
            'candidates': {
                'count': len(candidate_items),
                'paths': [item.get('path', '') for item in candidate_items],
            },
            'production': {
                'count': len(production_items),
                'protected_count': protected_count,
                'items': production_details,
            },
            'ref_audio': {
                'path': ref_path,
                'source': ref_source,
                'profile_id': profile.get('profile_id', '').strip(),
                'exists': bool(ref_resolved and ref_resolved.is_file()),
                'related_upload_count': len(related_uploads),
                'related_uploads': related_uploads,
            },
            'csv_rows': {
                'voice_design': len(
                    self._character_rows(design_rows, character, inherit_blank=True)
                ),
                'voice_selection': len(self._character_rows(selection_rows, character)),
                'voice_profiles': len(character_profiles),
                'script': len(self._character_rows(script_rows, character)),
            },
            'history': history,
            'comfy_input_copies': self._suspected_comfy_copies(
                character,
                profile.get('profile_id', '').strip(),
                comfy_input_dir,
            ),
        }


# FastAPI 正式路由共用的掃描器。
ROOT_DIR = Path(__file__).resolve().parents[2]
audio_scanner = AudioScanner(ROOT_DIR)
