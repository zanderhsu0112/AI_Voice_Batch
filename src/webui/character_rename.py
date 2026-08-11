from __future__ import annotations

import csv
import os
import re
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from pipeline_common import safe_filename_part
from production_batches import ProductionBatchStore

from webui.csv_store import CsvStore
from webui.projects import ProjectStore
from webui.trash import TrashManager, TrashManifestRewrite


CORE_TABLES = ('voice_design', 'voice_selection', 'voice_profiles', 'script')
CHARACTER_AUXILIARY_FILES = (
    ('data/take_selection.csv', ('selected_take_path', 'selected_path', 'output_path')),
    ('logs/voice_design_manifest.csv', ('output_path',)),
    ('logs/production_manifest.csv', ('output_path', 'ref_audio_path')),
    ('logs/manifest.csv', ('output_path',)),
    ('logs/errors.csv', ('output_path',)),
    ('out/clone_preview/preview_log.csv', ('output_path', 'ref_path')),
    ('out/final/final_list.csv', ('selected_take_path', 'source_path', 'output_path')),
)


class CharacterRenameError(RuntimeError):
    '''角色重新命名無法安全完成。'''

    def __init__(self, message: str, *, status_code: int = 409, code: str = 'conflict') -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class AudioMove:
    '''一個不覆寫的音訊搬移步驟。'''

    source: Path
    target: Path
    source_relative: str
    target_relative: str


@dataclass
class CsvDocument:
    '''保留任意輔助 CSV 的表頭、列與原始位元，供安全寫回及回復。'''

    path: Path
    fieldnames: list[str]
    rows: list[dict[str, str]]
    original_bytes: bytes
    path_columns: tuple[str, ...]


_RENAME_LOCK = threading.Lock()


def _effective_characters(rows: Iterable[dict[str, str]], *, inherit_blank: bool) -> list[str]:
    '''展開 voice_design 的留空沿用角色欄。'''
    current = ''
    values: list[str] = []
    for row in rows:
        value = str(row.get('character_id') or '').strip()
        if value:
            current = value
        values.append(current if inherit_blank else value)
    return values


def _replace_profile_id(value: str, old_name: str, new_name: str) -> str:
    '''只改系統自動產生的角色 profile ID，自訂 ID 保持原樣。'''
    raw = str(value or '')
    match = re.fullmatch(rf'{re.escape(old_name)}_PROFILE_(\d+)', raw.strip())
    return f'{new_name}_PROFILE_{match.group(1)}' if match else raw


def _renamed_audio_filename(filename: str, old_safe: str, new_safe: str) -> str:
    '''依兩階段既有檔名規則替換角色片段，不改 voice／line／take 編號。'''
    token = f'_{old_safe}_'
    if token in filename:
        return filename.replace(token, f'_{new_safe}_', 1)
    return filename


class CharacterRenamer:
    '''同步角色 ID、路徑與歷史索引，音訊只做不覆寫的 rename。'''

    def __init__(
        self,
        root_dir: Path,
        store: CsvStore,
        projects: ProjectStore | None = None,
        batch_store: ProductionBatchStore | None = None,
        trash: TrashManager | None = None,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.store = store
        self.projects = projects
        self.batch_store = batch_store or ProductionBatchStore(self.root_dir)
        self.trash = trash or TrashManager(self.root_dir)

    @staticmethod
    def _validate_name(name: str) -> str:
        '''套用角色名稱的前端契約，拒絕空白、過長與不可見字元。'''
        value = str(name or '').strip()
        if not value:
            raise CharacterRenameError(
                '角色名稱不可為空',
                status_code=422,
                code='invalid_name',
            )
        if len(value) > 80:
            raise CharacterRenameError(
                '角色名稱最多 80 個字元',
                status_code=422,
                code='invalid_name',
            )
        if any(unicodedata.category(character).startswith('C') for character in value):
            raise CharacterRenameError(
                '角色名稱不可包含控制或不可見字元',
                status_code=422,
                code='invalid_name',
            )
        return value

    def _read_core(self) -> tuple[dict[str, list[dict[str, str]]], bool]:
        '''讀取四張核心表與可選的舊版顯示名稱表。'''
        rows = {table: self.store.read(table) for table in CORE_TABLES}
        try:
            rows['character_labels'] = self.store.read('character_labels')
            labels_exist = True
        except FileNotFoundError:
            rows['character_labels'] = []
            labels_exist = False
        return rows, labels_exist

    @staticmethod
    def _active_characters(core: dict[str, list[dict[str, str]]]) -> set[str]:
        '''從核心資料收集目前有效的技術 ID。'''
        active: set[str] = set()
        for table in CORE_TABLES:
            values = _effective_characters(
                core[table],
                inherit_blank=table == 'voice_design',
            )
            active.update(value for value in values if value)
        return active

    @staticmethod
    def _legacy_mapping_matches(
        labels: list[dict[str, str]],
        old_name: str,
        new_name: str,
    ) -> bool:
        '''辨識舊版「只改顯示名稱」留下的明確修復意圖。'''
        return any(
            str(row.get('character_id') or '').strip() == old_name
            and str(row.get('display_name') or '').strip() == new_name
            for row in labels
        )

    def _preflight_identity(
        self,
        core: dict[str, list[dict[str, str]]],
        old_name: str,
        new_name: str,
    ) -> bool:
        '''檢查目標角色衝突；僅舊版別名可進入部分手動同步修復模式。'''
        active = self._active_characters(core)
        labels = core['character_labels']
        legacy_repair = self._legacy_mapping_matches(labels, old_name, new_name)
        old_exists = old_name in active or any(
            str(row.get('character_id') or '').strip() == old_name for row in labels
        )
        if not old_exists:
            raise CharacterRenameError(
                f'找不到角色：{old_name}',
                status_code=404,
                code='not_found',
            )

        old_key = old_name.casefold()
        new_key = new_name.casefold()
        target_exists = any(
            character.casefold() == new_key and character.casefold() != old_key
            for character in active
        )
        if target_exists and not legacy_repair:
            raise CharacterRenameError(
                f'角色「{new_name}」已存在，無法合併兩個不同角色',
                code='target_exists',
            )

        safe_new = safe_filename_part(new_name).casefold()
        safe_conflict = next(
            (
                character for character in active
                if character.casefold() not in {old_key, new_key}
                and safe_filename_part(character).casefold() == safe_new
            ),
            '',
        )
        if safe_conflict:
            raise CharacterRenameError(
                f'角色「{new_name}」的資料夾名稱會與「{safe_conflict}」衝突',
                code='folder_collision',
            )

        if legacy_repair:
            for table in ('voice_selection', 'voice_profiles'):
                explicit = {
                    str(row.get('character_id') or '').strip()
                    for row in core[table]
                }
                if old_name in explicit and new_name in explicit:
                    raise CharacterRenameError(
                        f'{table}.csv 同時有「{old_name}」與「{new_name}」，無法判斷應保留哪一列',
                        code='row_collision',
                    )
            design = set(
                _effective_characters(core['voice_design'], inherit_blank=True)
            )
            if old_name in design and new_name in design:
                raise CharacterRenameError(
                    f'voice_design.csv 同時有「{old_name}」與「{new_name}」兩組設計，無法安全合併',
                    code='row_collision',
                )
        return legacy_repair

    def _build_audio_moves(
        self,
        old_name: str,
        new_name: str,
        *,
        legacy_repair: bool,
        target_active: bool,
    ) -> list[AudioMove]:
        '''建立候選與成品音訊搬移表，任何目標存在都先拒絕。'''
        old_safe = safe_filename_part(old_name)
        new_safe = safe_filename_part(new_name)
        moves: list[AudioMove] = []
        target_keys: set[str] = set()
        for bucket in ('voice_design_candidates', 'production'):
            bucket_root = (self.root_dir / 'out' / bucket).resolve()
            source_dir = bucket_root / old_safe
            target_dir = bucket_root / new_safe
            if not source_dir.is_dir():
                continue
            if source_dir.is_symlink() or target_dir.is_symlink():
                raise CharacterRenameError(
                    f'角色音訊資料夾不可為符號連結：{source_dir if source_dir.is_symlink() else target_dir}',
                    code='unsafe_audio_path',
                )
            same_directory = os.path.normcase(str(source_dir.resolve())) == os.path.normcase(
                str(target_dir.resolve())
            )
            if target_dir.exists() and not same_directory and not (legacy_repair and target_active):
                raise CharacterRenameError(
                    f'目標音訊資料夾已存在，停止改名以避免混入其他角色：{target_dir}',
                    code='audio_folder_exists',
                )
            for source in sorted(source_dir.rglob('*.wav')):
                if not source.is_file():
                    continue
                resolved_source = source.resolve()
                if source.is_symlink() or not resolved_source.is_relative_to(source_dir.resolve()):
                    raise CharacterRenameError(
                        f'角色音訊不可透過符號連結移出受控資料夾：{source}',
                        code='unsafe_audio_path',
                    )
                relative_tail = source.relative_to(source_dir)
                renamed_name = _renamed_audio_filename(
                    relative_tail.name,
                    old_safe,
                    new_safe,
                )
                target = target_dir / relative_tail.parent / renamed_name
                if not target.resolve(strict=False).is_relative_to(bucket_root):
                    raise CharacterRenameError(
                        f'角色音訊目標超出受控資料夾：{target}',
                        code='unsafe_audio_path',
                    )
                if os.path.normcase(str(source.resolve())) == os.path.normcase(
                    str(target.resolve())
                ):
                    continue
                key = os.path.normcase(str(target.resolve()))
                if key in target_keys or target.exists():
                    raise CharacterRenameError(
                        f'目標音訊已存在，停止改名且不覆寫：{target}',
                        code='audio_file_exists',
                    )
                target_keys.add(key)
                moves.append(
                    AudioMove(
                        source=source,
                        target=target,
                        source_relative=source.relative_to(self.root_dir).as_posix(),
                        target_relative=target.relative_to(self.root_dir).as_posix(),
                    )
                )
        return moves

    def _replace_path(self, value: str, moves_by_source: dict[str, AudioMove]) -> str:
        '''把相對或絕對專案路徑映到搬移後位置，並保留原本的路徑型態。'''
        raw = str(value or '').strip()
        if not raw:
            return str(value or '')
        candidate = Path(raw)
        resolved = (
            candidate if candidate.is_absolute() else self.root_dir / candidate
        ).resolve(strict=False)
        move = moves_by_source.get(os.path.normcase(str(resolved)))
        if move is None:
            return str(value or '')
        return str(move.target) if candidate.is_absolute() else move.target_relative

    def _replace_lifecycle_path(
        self,
        value: str,
        old_name: str,
        new_name: str,
        moves_by_source: dict[str, AudioMove],
    ) -> str:
        '''改寫 active 與已回收的候選／成品路徑；回收站實體位置保持不動。'''
        raw = str(value or '').strip()
        if not raw:
            return str(value or '')
        candidate = Path(raw)
        resolved = (
            candidate if candidate.is_absolute() else self.root_dir / candidate
        ).resolve(strict=False)
        exact = moves_by_source.get(os.path.normcase(str(resolved)))
        if exact is not None:
            return str(exact.target) if candidate.is_absolute() else exact.target_relative
        try:
            relative = resolved.relative_to(self.root_dir)
        except ValueError:
            return str(value or '')
        parts = list(relative.parts)
        old_safe = safe_filename_part(old_name)
        new_safe = safe_filename_part(new_name)
        if (
            len(parts) < 4
            or parts[0].casefold() != 'out'
            or parts[1].casefold() not in {'voice_design_candidates', 'production'}
            or parts[2].casefold() != old_safe.casefold()
        ):
            return str(value or '')
        parts[2] = new_safe
        parts[-1] = _renamed_audio_filename(parts[-1], old_safe, new_safe)
        target_relative = Path(*parts)
        target = self.root_dir / target_relative
        return str(target) if candidate.is_absolute() else target_relative.as_posix()

    def _transform_lifecycle_document(
        self,
        value: Any,
        old_name: str,
        new_name: str,
        moves: list[AudioMove],
        *,
        field: str = '',
    ) -> Any:
        '''遞迴同步 batch state／trash manifest 的角色、profile 與來源路徑欄位。'''
        moves_by_source = {
            os.path.normcase(str(move.source.resolve())): move for move in moves
        }

        def transform(item: Any, key: str = '') -> Any:
            '''保留未知 additive 欄位，只改明確具角色語意的值。'''
            if isinstance(item, dict):
                return {
                    child_key: transform(child_value, str(child_key))
                    for child_key, child_value in item.items()
                }
            if isinstance(item, list):
                return [transform(child, key) for child in item]
            if not isinstance(item, str):
                return item
            if key in {'character_id', 'character', 'character_ids'} and item == old_name:
                return new_name
            if key == 'profile_id':
                return _replace_profile_id(item, old_name, new_name)
            if key == 'safe_name' and item == safe_filename_part(old_name):
                return safe_filename_part(new_name)
            if key != 'trash_relative_path' and (
                'path' in key or key == 'trash_recovery_required'
            ):
                return self._replace_lifecycle_path(
                    item,
                    old_name,
                    new_name,
                    moves_by_source,
                )
            return item

        return transform(value, field)

    @staticmethod
    def _changed_batch_count(
        before: dict[str, Any],
        after: dict[str, Any],
    ) -> int:
        '''計算 production batch record 的實際變更筆數。'''
        previous = {
            str(item.get('batch_id') or ''): item
            for item in before.get('batches', [])
            if isinstance(item, dict)
        }
        return sum(
            previous.get(str(item.get('batch_id') or '')) != item
            for item in after.get('batches', [])
            if isinstance(item, dict)
        )

    def _transform_core(
        self,
        core: dict[str, list[dict[str, str]]],
        old_name: str,
        new_name: str,
        moves: list[AudioMove],
    ) -> tuple[dict[str, list[dict[str, str]]], dict[str, int]]:
        '''同步四張核心表、profile ID、參考路徑並移除舊版顯示別名。'''
        moves_by_source = {
            os.path.normcase(str(move.source.resolve())): move for move in moves
        }
        transformed: dict[str, list[dict[str, str]]] = {}
        counts: dict[str, int] = {}
        for table in CORE_TABLES:
            next_rows: list[dict[str, str]] = []
            changed = 0
            for source_row in core[table]:
                row = dict(source_row)
                if str(row.get('character_id') or '').strip() == old_name:
                    row['character_id'] = new_name
                if 'profile_id' in row:
                    row['profile_id'] = _replace_profile_id(
                        row.get('profile_id', ''),
                        old_name,
                        new_name,
                    )
                for column in ('selected_candidate_path', 'ref_audio_path'):
                    if column in row:
                        row[column] = self._replace_path(row.get(column, ''), moves_by_source)
                changed += int(row != source_row)
                next_rows.append(row)
            transformed[table] = self.store.validate(table, next_rows)
            counts[table] = changed

        labels = [
            dict(row)
            for row in core['character_labels']
            if str(row.get('character_id') or '').strip() not in {old_name, new_name}
        ]
        transformed['character_labels'] = self.store.validate('character_labels', labels)
        counts['character_labels'] = len(core['character_labels']) - len(labels)
        return transformed, counts

    def _read_auxiliary_documents(self) -> list[CsvDocument]:
        '''讀取可能存在的索引、manifest 與錯誤 CSV，保留未知欄位。'''
        documents: list[CsvDocument] = []
        for relative, path_columns in CHARACTER_AUXILIARY_FILES:
            path = self.root_dir / relative
            if not path.is_file():
                continue
            original = path.read_bytes()
            with path.open('r', encoding='utf-8-sig', newline='') as file:
                reader = csv.DictReader(file)
                fieldnames = list(reader.fieldnames or [])
                rows = [dict(row) for row in reader]
            if not fieldnames:
                continue
            documents.append(
                CsvDocument(
                    path=path,
                    fieldnames=fieldnames,
                    rows=rows,
                    original_bytes=original,
                    path_columns=tuple(path_columns),
                )
            )
        return documents

    def _transform_auxiliary(
        self,
        documents: list[CsvDocument],
        old_name: str,
        new_name: str,
        moves: list[AudioMove],
    ) -> tuple[dict[Path, list[dict[str, str]]], dict[str, int]]:
        '''同步輔助索引與歷史紀錄中的角色、profile 與受控音訊路徑。'''
        moves_by_source = {
            os.path.normcase(str(move.source.resolve())): move for move in moves
        }
        transformed: dict[Path, list[dict[str, str]]] = {}
        counts: dict[str, int] = {}
        for document in documents:
            next_rows: list[dict[str, str]] = []
            changed = 0
            for source_row in document.rows:
                row = dict(source_row)
                if str(row.get('character_id') or '').strip() == old_name:
                    row['character_id'] = new_name
                if 'profile_id' in row:
                    row['profile_id'] = _replace_profile_id(
                        row.get('profile_id', ''),
                        old_name,
                        new_name,
                    )
                for column in document.path_columns:
                    if column in row:
                        row[column] = self._replace_path(row.get(column, ''), moves_by_source)
                changed += int(row != source_row)
                next_rows.append(row)
            transformed[document.path] = next_rows
            counts[document.path.relative_to(self.root_dir).as_posix()] = changed
        return transformed, counts

    def _write_auxiliary(self, document: CsvDocument, rows: list[dict[str, str]]) -> None:
        '''備份後以同目錄暫存檔原子替換輔助 CSV。'''
        backup_name = 'aux_' + '_'.join(
            document.path.relative_to(self.root_dir).with_suffix('').parts
        )
        self.store._backup(backup_name, document.path)
        temporary = document.path.parent / f'.{document.path.name}.{uuid.uuid4().hex}.tmp'
        try:
            with temporary.open('w', encoding='utf-8-sig', newline='') as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=document.fieldnames,
                    extrasaction='ignore',
                )
                writer.writeheader()
                writer.writerows(rows)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, document.path)
        finally:
            if temporary.exists():
                temporary.unlink()

    @staticmethod
    def _restore_bytes(path: Path, content: bytes) -> None:
        '''失敗時以原始位元原子回復輔助 CSV。'''
        temporary = path.parent / f'.{path.name}.{uuid.uuid4().hex}.rollback'
        try:
            with temporary.open('xb') as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    @staticmethod
    def _cleanup_empty_directories(moves: list[AudioMove]) -> list[str]:
        '''只移除搬空後的空資料夾；任何非空內容都原樣保留。'''
        warnings: list[str] = []
        candidates = sorted(
            {
                directory
                for move in moves
                for directory in (move.source.parent, move.target.parent)
            },
            key=lambda path: len(path.parts),
            reverse=True,
        )
        for directory in candidates:
            try:
                directory.rmdir()
            except FileNotFoundError:
                continue
            except OSError:
                # 有其他檔案或系統占用時保留空殼，不影響音訊與資料一致性。
                continue
        return warnings

    def rename(self, old_name: str, new_name: str, *, dry_run: bool = False) -> dict[str, Any]:
        '''完整重新命名角色；支援舊版別名造成的部分手動同步修復。'''
        old_character = self._validate_name(old_name)
        new_character = self._validate_name(new_name)
        if old_character == new_character:
            return {
                'previous_character_id': old_character,
                'character_id': new_character,
                'display_name': new_character,
                'dry_run': dry_run,
                'changed_rows': {},
                'moved_audio': 0,
                'path_map': {},
                'legacy_repair': False,
                'rewritten_trash_manifests': 0,
                'warnings': [],
            }

        with _RENAME_LOCK:
            core, labels_exist = self._read_core()
            # projects.json 先完成讀取與驗證；損壞時整筆改名在搬音訊前即阻斷。
            projects_snapshot = (
                self.projects.read(create=not dry_run)
                if self.projects is not None
                else None
            )
            legacy_repair = self._preflight_identity(
                core,
                old_character,
                new_character,
            )
            target_active = new_character in self._active_characters(core)
            moves = self._build_audio_moves(
                old_character,
                new_character,
                legacy_repair=legacy_repair,
                target_active=target_active,
            )
            transformed_core, core_counts = self._transform_core(
                core,
                old_character,
                new_character,
                moves,
            )
            documents = self._read_auxiliary_documents()
            transformed_auxiliary, auxiliary_counts = self._transform_auxiliary(
                documents,
                old_character,
                new_character,
                moves,
            )
            batch_snapshot = self.batch_store.read()
            transformed_batches = self._transform_lifecycle_document(
                batch_snapshot,
                old_character,
                new_character,
                moves,
            )
            batch_count = self._changed_batch_count(
                batch_snapshot,
                transformed_batches,
            )
            trash_rewrites: list[TrashManifestRewrite] = self.trash.plan_manifest_rewrites(
                lambda payload: self._transform_lifecycle_document(
                    payload,
                    old_character,
                    new_character,
                    moves,
                )
            )
            changed_rows = {
                **core_counts,
                **auxiliary_counts,
                'data/production_batches.json': batch_count,
                'out/trash/*/trash_manifest.json': len(trash_rewrites),
            }
            if projects_snapshot is not None:
                changed_rows['data/projects.json'] = int(
                    self.projects.membership(projects_snapshot, old_character) is not None
                )
            path_map = {
                move.source_relative: move.target_relative for move in moves
            }
            result = {
                'previous_character_id': old_character,
                'character_id': new_character,
                'display_name': new_character,
                'dry_run': dry_run,
                'changed_rows': changed_rows,
                'moved_audio': len(moves),
                'path_map': path_map,
                'legacy_repair': legacy_repair,
                'rewritten_trash_manifests': len(trash_rewrites),
                'warnings': [],
            }
            if dry_run:
                return result

            moved: list[AudioMove] = []
            written_core: list[str] = []
            written_auxiliary: list[CsvDocument] = []
            projects_changed = False
            projects_attempted = False
            batches_written = False
            try:
                for move in moves:
                    move.target.parent.mkdir(parents=True, exist_ok=True)
                    if move.target.exists():
                        raise FileExistsError(f'目標音訊已存在，停止覆寫：{move.target}')
                    move.source.rename(move.target)
                    moved.append(move)

                for table in (*CORE_TABLES, 'character_labels'):
                    if table == 'character_labels' and not labels_exist and not core_counts[table]:
                        continue
                    if not core_counts[table]:
                        continue
                    self.store.write(table, transformed_core[table])
                    written_core.append(table)

                by_path = {document.path: document for document in documents}
                for path, rows in transformed_auxiliary.items():
                    relative = path.relative_to(self.root_dir).as_posix()
                    if not auxiliary_counts[relative]:
                        continue
                    document = by_path[path]
                    self._write_auxiliary(document, rows)
                    written_auxiliary.append(document)
                if self.projects is not None:
                    projects_attempted = True
                    projects_changed = self.projects.replace_character_id(
                        old_character,
                        new_character,
                    )
                    changed_rows['data/projects.json'] = int(projects_changed)
                if batch_count:
                    self.batch_store.replace_document(transformed_batches)
                    batches_written = True
                # trash manifest 最後套用；內部保證跨 manifest 失敗時回復本輪已寫項目。
                self.trash.apply_manifest_rewrites(trash_rewrites)
            except Exception as error:
                rollback_errors: list[str] = []
                if batches_written:
                    try:
                        self.batch_store.replace_document(batch_snapshot)
                    except Exception as rollback_error:
                        rollback_errors.append(f'production_batches.json: {rollback_error}')
                if projects_attempted and projects_snapshot is not None:
                    try:
                        self.projects.restore_snapshot(projects_snapshot)
                    except Exception as rollback_error:
                        rollback_errors.append(f'projects.json: {rollback_error}')
                for document in reversed(written_auxiliary):
                    try:
                        self._restore_bytes(document.path, document.original_bytes)
                    except Exception as rollback_error:
                        rollback_errors.append(f'{document.path.name}: {rollback_error}')
                for table in reversed(written_core):
                    try:
                        self.store.write(table, core[table])
                    except Exception as rollback_error:
                        rollback_errors.append(f'{table}: {rollback_error}')
                for move in reversed(moved):
                    try:
                        move.source.parent.mkdir(parents=True, exist_ok=True)
                        if move.source.exists():
                            raise FileExistsError(f'原位已被占用：{move.source}')
                        move.target.rename(move.source)
                    except Exception as rollback_error:
                        rollback_errors.append(f'{move.target.name}: {rollback_error}')
                # 回復後只清理由本交易建立且已搬空的目錄；含任何檔案時 rmdir 會保留。
                self._cleanup_empty_directories(moves)
                message = f'角色重新命名失敗，已嘗試回復：{error}'
                if rollback_errors:
                    message += f'；回復異常：{"；".join(rollback_errors)}'
                raise CharacterRenameError(
                    message,
                    status_code=500,
                    code='rename_failed',
                ) from error

            result['warnings'] = self._cleanup_empty_directories(moves)
            return result
