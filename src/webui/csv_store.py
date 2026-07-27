'''提供 Web 控制台五張 CSV 的驗證、備份與原子寫入。'''

from __future__ import annotations

import csv
import os
import shutil
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

try:
    from voice_design_rules import (
        VOICE_DESCRIPTION_MAX_LENGTH,
        normalize_voice_description,
        voice_description_length_error,
    )
except ModuleNotFoundError:  # pytest 以 src.webui 套件路徑匯入時的相容入口。
    from src.voice_design_rules import (
        VOICE_DESCRIPTION_MAX_LENGTH,
        normalize_voice_description,
        voice_description_length_error,
    )


# 備份數量依規格固定為每張表最近三十份。
BACKUP_LIMIT = 30


@dataclass(frozen=True)
class CsvValidationIssue:
    '''描述一個可直接回傳前端的儲存格驗證錯誤。'''

    row: int
    column: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        '''轉成 FastAPI 可序列化的字典。'''
        return {'row': self.row, 'column': self.column, 'message': self.message}


class CsvValidationError(ValueError):
    '''代表 CSV 資料不符合欄位或逐列驗證規則。'''

    def __init__(self, issues: Sequence[CsvValidationIssue]) -> None:
        self.issues = list(issues)
        message = self.issues[0].message if self.issues else 'CSV 資料驗證失敗'
        super().__init__(message)


RowValidator = Callable[[list[dict[str, str]]], list[CsvValidationIssue]]


@dataclass(frozen=True)
class CsvSchema:
    '''定義一張可由 Web 控制台編輯的 CSV。

    optional_columns：additive 新欄位（如 E4 的 engine）；舊檔表頭缺這些欄仍可讀，
    讀入時補空字串（＝使用預設值），寫出時一律帶上完整欄位。
    '''

    columns: tuple[str, ...]
    validator: RowValidator
    optional_columns: tuple[str, ...] = ()


def _required(row: Mapping[str, str], row_number: int, columns: Sequence[str]) -> list[CsvValidationIssue]:
    '''檢查指定欄位不可為空。'''
    return [
        CsvValidationIssue(row_number, column, f'{column} 不可為空')
        for column in columns
        if not row.get(column, '').strip()
    ]


def _positive_integer(row: Mapping[str, str], row_number: int, column: str) -> list[CsvValidationIssue]:
    '''檢查欄位為大於零的整數。'''
    value = row.get(column, '').strip()
    if not value:
        return [CsvValidationIssue(row_number, column, f'{column} 不可為空')]
    try:
        number = int(value)
    except ValueError:
        return [CsvValidationIssue(row_number, column, f'{column} 必須是正整數')]
    if number < 1:
        return [CsvValidationIssue(row_number, column, f'{column} 必須大於 0')]
    return []


def _unique(rows: Sequence[Mapping[str, str]], column: str) -> list[CsvValidationIssue]:
    '''檢查非空欄位值不得重複。'''
    seen: dict[str, int] = {}
    issues: list[CsvValidationIssue] = []
    for row_number, row in enumerate(rows, start=1):
        value = row.get(column, '').strip()
        if not value:
            continue
        if value in seen:
            issues.append(CsvValidationIssue(row_number, column, f'{column} 與第 {seen[value]} 列重複'))
        else:
            seen[value] = row_number
    return issues


def _validate_voice_design(rows: list[dict[str, str]]) -> list[CsvValidationIssue]:
    '''驗證音色設計表，前三欄允許沿用上一列。'''
    issues: list[CsvValidationIssue] = []
    inherited = {'voice_id': '', 'character_id': '', 'voice_design_prompt': ''}
    for row_number, row in enumerate(rows, start=1):
        for column in inherited:
            value = row.get(column, '').strip()
            if value:
                inherited[column] = value
            elif not inherited[column]:
                issues.append(CsvValidationIssue(row_number, column, f'{column} 不可為空，且沒有前一列可沿用'))
        prompt_error = voice_description_length_error(row.get('voice_design_prompt', ''))
        if prompt_error:
            issues.append(CsvValidationIssue(row_number, 'voice_design_prompt', prompt_error))
        issues.extend(_required(row, row_number, ('audition_text',)))
        issues.extend(_positive_integer(row, row_number, 'audition_count'))
    return issues


def _validate_voice_selection(rows: list[dict[str, str]]) -> list[CsvValidationIssue]:
    '''驗證選音表；尚未選音時只允許候選路徑留空。'''
    issues: list[CsvValidationIssue] = []
    for row_number, row in enumerate(rows, start=1):
        issues.extend(_required(row, row_number, ('character_id', 'ref_text', 'language', 'profile_id')))
    issues.extend(_unique(rows, 'character_id'))
    return issues


def _validate_voice_profiles(rows: list[dict[str, str]]) -> list[CsvValidationIssue]:
    '''驗證角色檔案表，但不因 reference wav 缺檔阻止儲存。'''
    issues: list[CsvValidationIssue] = []
    required = ('character_id', 'profile_id', 'ref_audio_path', 'ref_text', 'language')
    for row_number, row in enumerate(rows, start=1):
        issues.extend(_required(row, row_number, required))
        ref_source = row.get('ref_source', '').strip()
        if ref_source not in {'candidate', 'upload'}:
            issues.append(
                CsvValidationIssue(
                    row_number,
                    'ref_source',
                    'ref_source 必須是 candidate 或 upload',
                )
            )
    issues.extend(_unique(rows, 'character_id'))
    return issues


def _validate_script(rows: list[dict[str, str]]) -> list[CsvValidationIssue]:
    '''驗證正式台詞表與 take 數量。'''
    issues: list[CsvValidationIssue] = []
    for row_number, row in enumerate(rows, start=1):
        issues.extend(_required(row, row_number, ('line_id', 'character_id', 'text')))
        issues.extend(_positive_integer(row, row_number, 'take_count'))
    issues.extend(_unique(rows, 'line_id'))
    return issues


def _validate_character_labels(rows: list[dict[str, str]]) -> list[CsvValidationIssue]:
    '''驗證角色顯示名稱；技術 ID 與顯示名稱都必須保持唯一。'''
    issues: list[CsvValidationIssue] = []
    seen_names: dict[str, int] = {}
    for row_number, row in enumerate(rows, start=1):
        issues.extend(_required(row, row_number, ('character_id', 'display_name', 'updated_at')))
        display_name = row.get('display_name', '').strip()
        if len(display_name) > 80:
            issues.append(
                CsvValidationIssue(row_number, 'display_name', 'display_name 最多 80 個字元')
            )
        if any(unicodedata.category(character).startswith('C') for character in display_name):
            issues.append(
                CsvValidationIssue(
                    row_number,
                    'display_name',
                    'display_name 不可包含控制或不可見字元',
                )
            )
        folded = display_name.casefold()
        if folded:
            if folded in seen_names:
                issues.append(
                    CsvValidationIssue(
                        row_number,
                        'display_name',
                        f'display_name 與第 {seen_names[folded]} 列重複',
                    )
                )
            else:
                seen_names[folded] = row_number
    issues.extend(_unique(rows, 'character_id'))
    return issues


SCHEMAS: dict[str, CsvSchema] = {
    'voice_design': CsvSchema(
        ('voice_id', 'character_id', 'voice_design_prompt', 'audition_text', 'audition_count'),
        _validate_voice_design,
    ),
    'voice_selection': CsvSchema(
        ('character_id', 'selected_candidate_path', 'ref_text', 'language', 'profile_id'),
        _validate_voice_selection,
    ),
    'voice_profiles': CsvSchema(
        # E4 新增 engine 欄（additive）：舊檔缺欄讀入為空字串＝預設 qwen3_comfy，不需手動遷移。
        (
            'character_id',
            'profile_id',
            'ref_audio_path',
            'ref_text',
            'language',
            'engine',
            'ref_source',
        ),
        _validate_voice_profiles,
        optional_columns=('engine', 'ref_source'),
    ),
    'script': CsvSchema(
        ('line_id', 'character_id', 'text', 'emotion', 'take_count'),
        _validate_script,
    ),
    'character_labels': CsvSchema(
        ('character_id', 'display_name', 'updated_at'),
        _validate_character_labels,
    ),
}

# 回插時用穩定識別欄判斷原位是否已有同一筆資料；script 以 line_id 為列鍵。
CSV_IDENTITY_COLUMNS: dict[str, str] = {
    'voice_design': 'character_id',
    'voice_selection': 'character_id',
    'voice_profiles': 'character_id',
    'script': 'line_id',
    'character_labels': 'character_id',
}


class CsvStore:
    '''管理指定專案根目錄下的 Web UI CSV 資料。'''

    # 前端透過 CSV API 取得此值，避免在兩端各自維護魔術數字。
    voice_description_max_length = VOICE_DESCRIPTION_MAX_LENGTH

    def __init__(self, root_dir: Path, backup_limit: int = BACKUP_LIMIT) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.data_dir = self.root_dir / 'data'
        self.backup_dir = self.data_dir / 'backups'
        self.backup_limit = backup_limit

    def schema(self, name: str) -> CsvSchema:
        '''取得白名單內資料表 schema。'''
        try:
            return SCHEMAS[name]
        except KeyError as error:
            raise KeyError(f'不支援的 CSV：{name}') from error

    def path(self, name: str) -> Path:
        '''取得白名單內資料表路徑。'''
        self.schema(name)
        return self.data_dir / f'{name}.csv'

    def validate(self, name: str, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
        '''把輸入正規化成固定欄序，並在失敗時一次回報所有錯誤。'''
        schema = self.schema(name)
        clean_rows: list[dict[str, str]] = []
        structural_issues: list[CsvValidationIssue] = []
        for row_number, row in enumerate(rows, start=1):
            if not isinstance(row, Mapping):
                structural_issues.append(CsvValidationIssue(row_number, '__row__', '每一列必須是物件'))
                continue
            clean_rows.append(
                {
                    column: '' if row.get(column) is None else str(row.get(column, ''))
                    for column in schema.columns
                }
            )

        # ref_source 是 additive 欄；舊檔與既有呼叫未提供時一律視為候選來源。
        if name == 'voice_profiles':
            for row in clean_rows:
                if not row.get('ref_source', '').strip():
                    row['ref_source'] = 'candidate'
        elif name == 'voice_design':
            for row in clean_rows:
                row['voice_design_prompt'] = normalize_voice_description(
                    row.get('voice_design_prompt', '')
                )

        issues = [*structural_issues, *schema.validator(clean_rows)]
        if issues:
            raise CsvValidationError(issues)
        return clean_rows

    def read(self, name: str) -> list[dict[str, str]]:
        '''以 UTF-8 BOM 相容模式讀取並驗證一張 CSV。'''
        schema = self.schema(name)
        csv_path = self.path(name)
        with csv_path.open('r', encoding='utf-8-sig', newline='') as file:
            reader = csv.DictReader(file)
            fieldnames = tuple(reader.fieldnames or ())
            missing = [
                column for column in schema.columns
                if column not in fieldnames and column not in schema.optional_columns
            ]
            if missing:
                raise CsvValidationError(
                    [CsvValidationIssue(0, column, f'CSV 缺少欄位：{column}') for column in missing]
                )
            rows = [{column: row.get(column, '') or '' for column in schema.columns} for row in reader]
        return self.validate(name, rows)

    def write(self, name: str, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
        '''驗證後先備份，再以同目錄暫存檔原子替換正式 CSV。'''
        schema = self.schema(name)
        clean_rows = self.validate(name, rows)
        csv_path = self.path(name)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        if csv_path.exists():
            self._backup(name, csv_path)

        temporary = self.data_dir / f'.{name}.{uuid.uuid4().hex}.tmp'
        try:
            with temporary.open('w', encoding='utf-8-sig', newline='') as file:
                writer = csv.DictWriter(file, fieldnames=schema.columns, extrasaction='ignore')
                writer.writeheader()
                writer.writerows(clean_rows)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, csv_path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return clean_rows

    def upsert_by_key(
        self,
        name: str,
        key_column: str,
        row: Mapping[str, Any],
    ) -> dict[str, Any]:
        '''依唯一鍵新增或取代一列，沿用完整驗證、備份與原子寫入。'''
        schema = self.schema(name)
        if key_column not in schema.columns:
            raise KeyError(f'{name} 沒有欄位：{key_column}')
        key_value = str(row.get(key_column, '') or '').strip()
        if not key_value:
            raise CsvValidationError(
                [CsvValidationIssue(0, key_column, f'{key_column} 不可為空')]
            )

        try:
            current = self.read(name)
        except FileNotFoundError:
            current = []
        previous: dict[str, str] | None = None
        target_index: int | None = None
        for index, existing in enumerate(current):
            if str(existing.get(key_column, '') or '').strip() == key_value:
                previous = dict(existing)
                target_index = index
                break

        candidate = dict(row)
        if target_index is None:
            current.append(candidate)
        else:
            current[target_index] = candidate
        saved_rows = self.write(name, current)
        saved = next(
            item
            for item in saved_rows
            if str(item.get(key_column, '') or '').strip() == key_value
        )
        return {
            'created': target_index is None,
            'row': saved,
            'previous': previous,
            'rows': saved_rows,
        }

    @staticmethod
    def _effective_values(
        rows: Sequence[Mapping[str, str]],
        column: str,
        *,
        inherit_blank: bool,
    ) -> list[str]:
        '''依需求展開留空沿用欄，供角色群組刪除與重複判斷使用。'''
        current = ''
        values: list[str] = []
        for row in rows:
            value = str(row.get(column, '') or '').strip()
            if value:
                current = value
            values.append(current if inherit_blank else value)
        return values

    def delete_rows_by_key(
        self,
        name: str,
        key_column: str,
        key_value: str,
        *,
        inherit_blank: bool = False,
    ) -> list[dict[str, Any]]:
        '''依鍵刪除列並回傳可寫入 trash manifest 的完整快照。

        無命中時不寫檔也不建立備份；voice_design 可用 inherit_blank=True
        連同角色首列後的留空沿用列一起刪除。
        '''
        schema = self.schema(name)
        if key_column not in schema.columns:
            raise KeyError(f'{name} 沒有欄位：{key_column}')
        target = str(key_value).strip()
        rows = self.read(name)
        effective_keys = self._effective_values(rows, key_column, inherit_blank=inherit_blank)
        identity_column = CSV_IDENTITY_COLUMNS[name]
        identity_inherits = name == 'voice_design' and identity_column == 'character_id'
        effective_identities = self._effective_values(
            rows,
            identity_column,
            inherit_blank=identity_inherits,
        )
        inherited_columns = ('voice_id', 'character_id', 'voice_design_prompt')
        effective_inherited: list[dict[str, str]] = []
        if name == 'voice_design':
            expanded = {
                column: self._effective_values(rows, column, inherit_blank=True)
                for column in inherited_columns
            }
            effective_inherited = [
                {column: expanded[column][index] for column in inherited_columns}
                for index in range(len(rows))
            ]

        kept: list[dict[str, str]] = []
        kept_effective: list[dict[str, str]] = []
        kept_original_indexes: list[int] = []
        snapshots: list[dict[str, Any]] = []
        for index, (row, effective_key, identity_value) in enumerate(
            zip(rows, effective_keys, effective_identities, strict=True)
        ):
            if effective_key != target:
                kept.append(row)
                if effective_inherited:
                    kept_effective.append(effective_inherited[index])
                    kept_original_indexes.append(index)
                continue
            snapshots.append(
                {
                    'source_csv': f'data/{name}.csv',
                    'table': name,
                    'row_index': index,
                    'match_key': {'column': key_column, 'value': target},
                    'identity_key': {'column': identity_column, 'value': identity_value},
                    'row': dict(row),
                }
            )

        if snapshots:
            if name == 'voice_design':
                reanchored_rows: list[dict[str, Any]] = []
                previous_effective: dict[str, str] | None = None
                for kept_index, (row, effective) in enumerate(
                    zip(kept, kept_effective, strict=True)
                ):
                    anchored = dict(row)
                    for column in inherited_columns:
                        needs_anchor = (
                            not str(anchored.get(column, '') or '').strip()
                            and (
                                previous_effective is None
                                or effective[column] != previous_effective[column]
                            )
                        )
                        if needs_anchor:
                            anchored[column] = effective[column]
                    if anchored != row:
                        reanchored_rows.append(
                            {
                                'original_row_index': kept_original_indexes[kept_index],
                                'original_row': dict(row),
                                'anchored_row': dict(anchored),
                            }
                        )
                        kept[kept_index] = anchored
                    previous_effective = effective
                if reanchored_rows:
                    snapshots[0]['reanchored_rows'] = reanchored_rows
            self.write(name, kept)
        return snapshots

    def restore_rows(
        self,
        name: str,
        snapshots: Sequence[Mapping[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        '''依原列序回插 trash 快照；原表已有相同識別鍵時整組略過且不覆蓋。'''
        self.schema(name)
        expected_source = f'data/{name}.csv'
        normalized: list[dict[str, Any]] = []
        for snapshot in snapshots:
            if snapshot.get('table') != name or snapshot.get('source_csv') != expected_source:
                raise ValueError(f'CSV 快照來源不符：預期 {expected_source}')
            row = snapshot.get('row')
            identity = snapshot.get('identity_key')
            if not isinstance(row, Mapping) or not isinstance(identity, Mapping):
                raise ValueError('CSV 快照缺少 row 或 identity_key')
            normalized.append(dict(snapshot))

        current = self.read(name)
        identity_column = CSV_IDENTITY_COLUMNS[name]
        identity_inherits = name == 'voice_design' and identity_column == 'character_id'
        existing_identities = set(
            self._effective_values(
                current,
                identity_column,
                inherit_blank=identity_inherits,
            )
        )
        existing_identities.discard('')

        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for snapshot in normalized:
            identity = snapshot['identity_key']
            identity_pair = (str(identity.get('column', '')), str(identity.get('value', '')).strip())
            if identity_pair[0] != identity_column or not identity_pair[1]:
                raise ValueError('CSV 快照的 identity_key 無效')
            groups.setdefault(identity_pair, []).append(snapshot)

        inserted: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for (_, identity_value), group in groups.items():
            if identity_value in existing_identities:
                skipped.extend(
                    {'snapshot': item, 'reason': f'{identity_column} 已存在：{identity_value}'}
                    for item in group
                )
                continue
            inserted.extend(group)

        for snapshot in sorted(inserted, key=lambda item: int(item.get('row_index', 0))):
            index = max(0, min(int(snapshot.get('row_index', len(current))), len(current)))
            current.insert(index, dict(snapshot['row']))
        if inserted and name == 'voice_design':
            reanchored_rows = [
                change
                for snapshot in inserted
                for change in snapshot.get('reanchored_rows', [])
                if isinstance(change, Mapping)
            ]
            for change in reanchored_rows:
                original_row = change.get('original_row')
                anchored_row = change.get('anchored_row')
                if not isinstance(original_row, Mapping) or not isinstance(anchored_row, Mapping):
                    continue
                anchored = {
                    column: str(anchored_row.get(column, '') or '')
                    for column in self.schema(name).columns
                }
                original = {
                    column: str(original_row.get(column, '') or '')
                    for column in self.schema(name).columns
                }
                matches = [index for index, row in enumerate(current) if row == anchored]
                if len(matches) == 1:
                    current[matches[0]] = original
        if inserted:
            self.write(name, current)
        return {'inserted': inserted, 'skipped': skipped}

    def _backup(self, name: str, csv_path: Path) -> Path:
        '''建立不覆寫的時間戳備份，並清除超過上限的舊檔。'''
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = self.backup_dir / f'{name}.{timestamp}.csv'
        counter = 1
        while backup_path.exists():
            backup_path = self.backup_dir / f'{name}.{timestamp}_{counter:02d}.csv'
            counter += 1
        shutil.copy2(csv_path, backup_path)
        self._rotate_backups(name)
        return backup_path

    def _rotate_backups(self, name: str) -> None:
        '''每張表只保留依修改時間排序的最近備份。'''
        backups = sorted(
            self.backup_dir.glob(f'{name}.*.csv'),
            key=lambda path: (path.stat().st_mtime_ns, path.name),
            reverse=True,
        )
        for old_backup in backups[self.backup_limit :]:
            old_backup.unlink()


# 實際 API 共用的專案根目錄儲存實例。
ROOT_DIR = Path(__file__).resolve().parents[2]
csv_store = CsvStore(ROOT_DIR)
