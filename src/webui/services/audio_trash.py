"""集中處理單檔與批次音訊回收的路徑、引用與交易守門。"""

from __future__ import annotations

import csv
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, Iterable, Mapping, Sequence

from pipeline_common import safe_filename_part
from production_batches import OPEN_BATCH_STATES, ProductionBatchStateError, ProductionBatchStore
from webui.csv_store import CsvStore, CsvValidationError
from webui.jobs import JobManager
from webui.scan import AudioScanner
from webui.security import AUDIO_SUFFIXES, PathSecurity, UnsafePathError
from webui.services.cache_invalidation import invalidate_character_caches
from webui.services.workspace_scope import character_ids_from_store, normalized_project_path
from webui.trash import TrashError, TrashManager


MAX_BATCH_AUDIO_PATHS = 500


class AudioTrashRequestError(ValueError):
    """代表批次 payload 結構不合法，尚未觸碰任何檔案。"""

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


class AudioTrashOperationError(RuntimeError):
    """代表引用索引、batch state 或回收交易無法安全完成。"""


@dataclass(frozen=True)
class ValidatedAudio:
    """保存已通過所有後端守門的單一音檔。"""

    path: Path
    relative_path: str
    character_ids: tuple[str, ...]
    in_take_selection: bool


def _read_optional_csv(path: Path) -> list[dict[str, str]]:
    """讀取非 CsvStore 管理的可選 CSV；缺檔視為沒有引用。"""
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return [dict(row) for row in csv.DictReader(file)]


def _selection_path(row: Mapping[str, Any]) -> str:
    """相容目前與歷史 take_selection 路徑欄位。"""
    return str(
        row.get("selected_take_path", "")
        or row.get("selected_path", "")
        or row.get("output_path", "")
    ).strip()


def character_ids_for_audio_paths(
    root_dir: Path,
    paths: Iterable[str | Path],
    store: CsvStore,
) -> tuple[str, ...]:
    """從候選／成品資料夾推回角色，供掃描快取做最小範圍失效。"""
    try:
        known = character_ids_from_store(store)
    except (CsvValidationError, OSError, csv.Error):
        known = []
    by_safe_name: dict[str, list[str]] = {}
    for character_id in known:
        by_safe_name.setdefault(safe_filename_part(character_id).casefold(), []).append(character_id)

    found: list[str] = []
    for value in paths:
        normalized = normalized_project_path(root_dir, str(value))
        parts = Path(normalized).parts
        if len(parts) < 3 or parts[0] != "out":
            continue
        if parts[1] not in {"voice_design_candidates", "production", "final"}:
            continue
        directory_name = parts[2]
        matches = by_safe_name.get(directory_name.casefold()) or [directory_name]
        for character_id in matches:
            if character_id and character_id not in found:
                found.append(character_id)
    return tuple(found)


class AudioTrashService:
    """讓單檔與批次端點共用同一套不可繞過的音訊回收守門。"""

    def __init__(
        self,
        *,
        store: CsvStore,
        guard: PathSecurity,
        trash: TrashManager,
        scanner: AudioScanner,
        manager: JobManager,
        batch_store: ProductionBatchStore | None = None,
    ) -> None:
        self.store = store
        self.root_dir = Path(store.root_dir).resolve()
        self.guard = guard
        self.trash = trash
        self.scanner = scanner
        self.manager = manager
        self.batch_store = batch_store or ProductionBatchStore(self.root_dir)

    @staticmethod
    def validate_batch_payload(payload: Mapping[str, Any]) -> list[str]:
        """驗證批次 paths 外型；個別路徑安全問題留給 partial-result 守門。"""
        raw_paths = payload.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths:
            raise AudioTrashRequestError("paths 必須是非空字串陣列")
        if len(raw_paths) > MAX_BATCH_AUDIO_PATHS:
            raise AudioTrashRequestError(
                f"單次最多處理 {MAX_BATCH_AUDIO_PATHS} 個音檔"
            )
        if not all(isinstance(path, str) for path in raw_paths):
            raise AudioTrashRequestError("paths 必須是字串陣列")
        return list(raw_paths)

    def _dependency_indexes(self) -> tuple[dict[str, list[str]], set[str]]:
        """一次讀取正式參考與 take_selection，避免逐檔重複掃 CSV。"""
        try:
            profiles = self.store.read("voice_profiles")
            selections = _read_optional_csv(self.root_dir / "data" / "take_selection.csv")
        except (CsvValidationError, OSError, csv.Error, UnicodeError) as error:
            raise AudioTrashOperationError(f"無法檢查音檔引用：{error}") from error

        try:
            profile_paths: dict[str, list[str]] = {}
            for row in profiles:
                path = str(row.get("ref_audio_path") or "").strip()
                character = str(row.get("character_id") or "").strip()
                if not path or not character:
                    continue
                key = normalized_project_path(self.root_dir, path)
                profile_paths.setdefault(key, []).append(character)
            selected_paths = {
                normalized_project_path(self.root_dir, path)
                for row in selections
                if (path := _selection_path(row))
            }
        except (OSError, RuntimeError, ValueError) as error:
            raise AudioTrashOperationError(f"無法正規化音檔引用：{error}") from error
        return profile_paths, selected_paths

    def _active_replacement_paths(self) -> set[str]:
        """保護尚未關閉的 replacement 舊快照與已成功新 take。"""
        try:
            batches = self.batch_store.list(statuses=set(OPEN_BATCH_STATES))
        except (ProductionBatchStateError, OSError, UnicodeError) as error:
            raise AudioTrashOperationError(
                f"無法確認進行中的 take 取代交易：{error}"
            ) from error
        protected: set[str] = set()
        try:
            for batch in batches:
                if str(batch.get("mode") or "") != "replace":
                    continue
                for item in batch.get("old_active_files") or []:
                    if isinstance(item, Mapping) and str(item.get("path") or "").strip():
                        protected.add(
                            normalized_project_path(self.root_dir, str(item.get("path")))
                        )
                for path in batch.get("successful_new_paths") or []:
                    if str(path or "").strip():
                        protected.add(normalized_project_path(self.root_dir, str(path)))
                for item in batch.get("takes") or []:
                    if not isinstance(item, Mapping):
                        continue
                    path = str(item.get("output_path") or "").strip()
                    if path:
                        protected.add(normalized_project_path(self.root_dir, path))
        except (OSError, RuntimeError, ValueError) as error:
            raise AudioTrashOperationError(
                f"無法正規化進行中的 take 取代路徑：{error}"
            ) from error
        return protected

    def _contains_symlink(self, raw_path: str) -> bool:
        """檢查來源本身與 root 以下任一既有父層，拒絕符號連結音訊。"""
        source = Path(raw_path)
        candidate = source if source.is_absolute() else self.root_dir / source
        try:
            absolute = candidate.absolute()
            relative = absolute.relative_to(self.root_dir)
        except (OSError, RuntimeError, ValueError):
            return False
        current = self.root_dir
        for part in relative.parts:
            current = current / part
            try:
                if current.is_symlink():
                    return True
            except OSError:
                return True
        return False

    @staticmethod
    def _skip(path: str, reason: str, message: str, **extra: Any) -> dict[str, Any]:
        """建立前端可顯示、測試可穩定斷言的略過結果。"""
        return {"path": path, "reason": reason, "message": message, **extra}

    def _validate_one(
        self,
        raw_path: str,
        *,
        require_relative: bool,
        allow_selected: bool,
        profile_paths: Mapping[str, list[str]],
        selected_paths: set[str],
        active_replacement_paths: set[str],
    ) -> ValidatedAudio | dict[str, Any]:
        """依固定順序驗證單一路徑，回傳合法項目或略過理由。"""
        raw = str(raw_path or "").strip()
        normalized = raw.replace("\\", "/")
        if not normalized:
            return self._skip(raw, "empty_path", "路徑不可為空")
        source = Path(normalized)
        windows_source = PureWindowsPath(raw)
        if require_relative and (
            source.is_absolute() or windows_source.is_absolute() or bool(windows_source.drive)
        ):
            return self._skip(raw, "absolute_path", "批次回收只接受專案相對路徑")
        if ".." in source.parts:
            return self._skip(raw, "unsafe_path", "路徑不得包含目錄穿越")
        if self._contains_symlink(normalized):
            return self._skip(raw, "symlink", "符號連結音檔不可移入回收站")

        try:
            audio_path = self.guard.resolve_trash_source(normalized, must_exist=False)
        except UnsafePathError as error:
            reason = "already_trash" if str(error).startswith("回收站內") else "unsafe_path"
            return self._skip(raw, reason, str(error))
        if audio_path.suffix.casefold() not in AUDIO_SUFFIXES:
            return self._skip(raw, "unsupported_extension", "只允許回收支援的音訊格式")
        if not audio_path.exists():
            return self._skip(raw, "missing", "音訊檔案不存在")
        try:
            mode = audio_path.stat().st_mode
        except OSError as error:
            return self._skip(raw, "unreadable", f"無法讀取音訊檔案狀態：{error}")
        if not stat.S_ISREG(mode):
            return self._skip(raw, "not_regular_file", "來源不是一般檔案")

        relative = audio_path.relative_to(self.root_dir).as_posix()
        key = normalized_project_path(self.root_dir, str(audio_path))
        profile_characters = tuple(dict.fromkeys(profile_paths.get(key, [])))
        if profile_characters:
            characters = "、".join(profile_characters)
            return self._skip(
                relative,
                "profile_reference",
                f"此檔為角色 {characters} 的正式音色參考，請先更換正式音色",
                characters=list(profile_characters),
            )
        if key in selected_paths and not allow_selected:
            return self._skip(
                relative,
                "take_selected",
                "此檔已列入 take_selection，批次操作不會略過確認直接回收",
            )
        if key in active_replacement_paths:
            return self._skip(
                relative,
                "active_replacement",
                "此檔正由尚未關閉的 take 取代交易使用",
            )
        character_ids = character_ids_for_audio_paths(
            self.root_dir,
            [relative],
            self.store,
        )
        return ValidatedAudio(
            path=audio_path,
            relative_path=relative,
            character_ids=character_ids,
            in_take_selection=key in selected_paths,
        )

    def _partition(
        self,
        raw_paths: Sequence[str],
        *,
        require_relative: bool,
        allow_selected: bool,
    ) -> tuple[list[ValidatedAudio], list[dict[str, Any]]]:
        """建立一次性安全索引，並把合法與略過項目分流。"""
        profile_paths, selected_paths = self._dependency_indexes()
        active_paths = self._active_replacement_paths()
        valid: list[ValidatedAudio] = []
        skipped: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw_path in raw_paths:
            item = self._validate_one(
                raw_path,
                require_relative=require_relative,
                allow_selected=allow_selected,
                profile_paths=profile_paths,
                selected_paths=selected_paths,
                active_replacement_paths=active_paths,
            )
            if isinstance(item, dict):
                skipped.append(item)
                continue
            key = item.relative_path.casefold()
            if key in seen:
                skipped.append(
                    self._skip(item.relative_path, "duplicate", "同一路徑在本次請求中重複")
                )
                continue
            seen.add(key)
            valid.append(item)
        return valid, skipped

    def _invalidate(self, items: Sequence[ValidatedAudio], *, action: str) -> bool:
        """只清除實際搬動角色的音訊掃描快取；克隆暫存不需全域清除。"""
        character_ids = tuple(
            dict.fromkeys(
                character_id
                for item in items
                for character_id in item.character_ids
                if character_id
            )
        )
        if not character_ids:
            return True
        result = invalidate_character_caches(
            self.scanner,
            self.manager,
            failure_log=f"{action}後清除掃描快取失敗",
            character_ids=character_ids,
        )
        return result.invalidated

    def trash_single(self, raw_path: str, *, confirm_selected: bool) -> dict[str, Any]:
        """維持既有單檔確認語意，但與批次共用所有安全索引與守門。"""
        valid, skipped = self._partition(
            [raw_path],
            require_relative=False,
            allow_selected=confirm_selected,
        )
        if not valid:
            return {"batch_id": "", "moved": [], "skipped": skipped, "cache_invalidated": False}
        item = valid[0]
        try:
            manifest = self.trash.move_file_to_daily_batch(item.path)
        except (TrashError, UnsafePathError, OSError) as error:
            raise AudioTrashOperationError(f"移至回收站失敗：{error}") from error
        return {
            "batch_id": str(manifest["batch_id"]),
            "moved": [item.relative_path],
            "skipped": skipped,
            "in_take_selection": item.in_take_selection,
            "cache_invalidated": self._invalidate([item], action="單檔回收"),
        }

    def trash_batch(self, raw_paths: Sequence[str]) -> dict[str, Any]:
        """把所有合法項目一次移入獨立 batch；違規項目只回報、不拖累合法項。"""
        valid, skipped = self._partition(
            raw_paths,
            require_relative=True,
            allow_selected=False,
        )
        if not valid:
            return {"batch_id": "", "moved": [], "skipped": skipped, "cache_invalidated": False}
        character_ids = tuple(
            dict.fromkeys(
                character_id
                for item in valid
                for character_id in item.character_ids
                if character_id
            )
        )
        try:
            manifest = self.trash.move_to_trash(
                [item.path for item in valid],
                action_type="files",
                safe_name="audio_batch",
                trigger="webui_audio_batch",
                metadata={
                    "kind": "audio_batch",
                    "requested_count": len(raw_paths),
                    "character_ids": list(character_ids),
                },
            )
        except (TrashError, UnsafePathError, OSError) as error:
            raise AudioTrashOperationError(f"批次移至回收站失敗：{error}") from error
        return {
            "batch_id": str(manifest["batch_id"]),
            "moved": [item.relative_path for item in valid],
            "skipped": skipped,
            "cache_invalidated": self._invalidate(valid, action="批次回收"),
        }
