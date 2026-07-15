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


class AudioScanner:
    '''管理專案輸出音檔掃描與 sha256 快取。'''

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.candidate_dir = self.root_dir / 'out' / 'voice_design_candidates'
        self.production_dir = self.root_dir / 'out' / 'production'
        self.hash_cache_path = self.root_dir / 'logs' / '.hash_cache.json'
        self._hash_cache = self._load_hash_cache()
        self._cache_changed = False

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

    def _save_hash_cache(self) -> None:
        '''用同目錄暫存檔原子更新 hash 快取。'''
        if not self._cache_changed:
            return
        self.hash_cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.hash_cache_path.with_name(f'.hash_cache.{uuid.uuid4().hex}.tmp')
        try:
            temporary.write_text(
                json.dumps(self._hash_cache, ensure_ascii=False, indent=2, sort_keys=True),
                encoding='utf-8',
            )
            os.replace(temporary, self.hash_cache_path)
            self._cache_changed = False
        finally:
            if temporary.exists():
                temporary.unlink()

    @staticmethod
    def _compute_hash(path: Path) -> str:
        '''分段計算音檔 sha256，避免一次把大檔載入記憶體。'''
        digest = hashlib.sha256()
        with path.open('rb') as file:
            for block in iter(lambda: file.read(1024 * 1024), b''):
                digest.update(block)
        return digest.hexdigest()

    def _hash_for(self, path: Path, with_hash: bool) -> str:
        '''優先回快取；只有 with_hash 時才補算缺少的 hash。'''
        stat = path.stat()
        key = f'{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}'
        cached = self._hash_cache.get(key, '')
        if cached or not with_hash:
            return cached
        digest = self._compute_hash(path)
        self._hash_cache[key] = digest
        self._cache_changed = True
        return digest

    def _audio_item(self, path: Path, with_hash: bool) -> dict[str, Any] | None:
        '''讀取單一 wav header 與可選 hash；損壞音檔略過。'''
        try:
            info = soundfile.info(str(path))
            digest = self._hash_for(path, with_hash)
        except (OSError, RuntimeError, ValueError):
            return None
        return {
            'path': path.relative_to(self.root_dir).as_posix(),
            'name': path.name,
            'duration': round(float(info.duration), 4),
            'sample_rate': int(info.samplerate),
            'channels': int(info.channels),
            'frames': int(info.frames),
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
        items: list[dict[str, Any]] = []
        if self.candidate_dir.exists():
            for path in sorted(self.candidate_dir.rglob('*.wav')):
                if '__comfy_tmp' in path.name:
                    continue
                parsed = self._parse_candidate_name(path)
                audio = self._audio_item(path, with_hash)
                if not parsed or audio is None:
                    continue
                voice_id, sample_number, candidate_number = parsed
                character_id = path.parent.name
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

    def _script_lookup(self) -> dict[str, dict[str, str]]:
        '''建立正式檔名前綴到 script.csv 台詞資料的索引。'''
        lookup: dict[str, dict[str, str]] = {}
        for row in self._read_csv(self.root_dir / 'data' / 'script.csv'):
            prefix = '_'.join(
                [
                    safe_filename_part(row.get('line_id', '')),
                    safe_filename_part(row.get('character_id', '')),
                    safe_filename_part(row.get('emotion', '')),
                ]
            )
            lookup[prefix] = row
        return lookup

    def scan_production(self, with_hash: bool = False) -> dict[str, Any]:
        '''掃描正式 wav，依角色與 line_id 建立分組。'''
        script_lookup = self._script_lookup()
        items: list[dict[str, Any]] = []
        if self.production_dir.exists():
            for path in sorted(self.production_dir.rglob('*.wav')):
                if '__comfy_tmp' in path.name:
                    continue
                match = re.match(r'^(?P<prefix>.+)_take(?P<take>\d+)$', path.stem)
                audio = self._audio_item(path, with_hash)
                if not match or audio is None:
                    continue
                script = script_lookup.get(match.group('prefix'), {})
                character_id = script.get('character_id', '').strip() or path.parent.name
                audio.update(
                    {
                        'character_id': character_id,
                        'line_id': script.get('line_id', '').strip(),
                        'text': script.get('text', '').strip(),
                        'emotion': script.get('emotion', '').strip(),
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
        groups = self._group_production(items)
        self._save_hash_cache()
        return self._result(items, groups)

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
            result.append(
                {
                    'character_id': character_id,
                    'take_count': sum(len(takes) for takes in lines.values()),
                    'lines': [
                        {
                            'line_id': line_id,
                            'text': takes[0].get('text', ''),
                            'emotion': takes[0].get('emotion', ''),
                            'takes': takes,
                        }
                        for line_id, takes in lines.items()
                    ],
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


# FastAPI 正式路由共用的掃描器。
ROOT_DIR = Path(__file__).resolve().parents[2]
audio_scanner = AudioScanner(ROOT_DIR)
