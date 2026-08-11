from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_config import get_app_config
from pipeline_common import safe_filename_part
from production_batches import (
    OPEN_BATCH_STATES,
    ProductionBatchStateError,
    ProductionBatchStore,
)

from webui.character_rename import CharacterRenameError, CharacterRenamer
from webui.csv_store import CsvStore, CsvValidationError
from webui.jobs import JobManager
from webui.projects import ProjectStore, ProjectsError
from webui.scan import AudioScanner
from webui.security import AUDIO_SUFFIXES, UnsafePathError
from webui.services.audio_trash import character_ids_for_audio_paths
from webui.services.cache_invalidation import invalidate_character_caches
from webui.services.workspace_scope import (
    character_ids_from_store,
    normalized_project_path,
)
from webui.trash import TrashError, TrashManager


CHARACTER_DELETE_SCOPES = (
    "candidates",
    "production",
    "ref_and_profile",
    "script_rows",
    "design_rows",
)


@dataclass(frozen=True)
class LifecycleResult:
    """讓 service 回傳既有 HTTP 狀態與 JSON 內容，但不依賴 FastAPI。"""

    content: Any
    status_code: int = 200


def read_optional_csv(path: Path) -> list[dict[str, str]]:
    '''讀取可能不存在的輔助 CSV；空檔或缺檔視為沒有引用。'''
    if not path.is_file():
        return []
    with path.open('r', encoding='utf-8-sig', newline='') as file:
        return [dict(row) for row in csv.DictReader(file)]

def single_audio_dependencies(
    root_dir: Path,
    audio_path: Path,
    store: CsvStore,
) -> dict[str, Any]:
    '''檢查單檔是否為 profile 參考音檔或已列入 take_selection。'''
    target_key = normalized_project_path(root_dir, str(audio_path))
    profile_characters = [
        str(row.get('character_id') or '').strip()
        for row in store.read('voice_profiles')
        if normalized_project_path(root_dir, str(row.get('ref_audio_path') or '')) == target_key
    ]
    selection_rows = read_optional_csv(Path(root_dir) / 'data' / 'take_selection.csv')
    selected = any(
        normalized_project_path(
            root_dir,
            str(
                row.get('selected_take_path', '')
                or row.get('selected_path', '')
                or row.get('output_path', '')
            ),
        ) == target_key
        for row in selection_rows
    )
    return {'profile_characters': profile_characters, 'in_take_selection': selected}

def collect_character_delete_files(
    root_dir: Path,
    character_id: str,
    scopes: dict[str, bool],
    impact: dict[str, Any],
) -> list[Path]:
    '''依刪除範圍蒐集角色音檔；只列檔案，不在此函式搬移或刪除。'''
    root = Path(root_dir).resolve()
    safe_character = safe_filename_part(character_id)
    files: set[Path] = set()

    def add_audio_tree(directory: Path) -> None:
        '''加入資料夾內所有非 Comfy 暫存音訊。'''
        if not directory.exists() or not directory.is_dir():
            return
        for path in directory.rglob('*'):
            if (
                path.is_file()
                and path.suffix.lower() in AUDIO_SUFFIXES
                and '__comfy_tmp' not in path.name
            ):
                files.add(path.resolve())

    candidate_dirs = {
        root / 'out' / 'voice_design_candidates' / character_id,
        root / 'out' / 'voice_design_candidates' / safe_character,
    }
    if scopes.get('candidates'):
        for directory in candidate_dirs:
            add_audio_tree(directory)

    production_names: set[str] = set()
    if scopes.get('production'):
        production_dirs = {
            root / 'out' / 'production' / character_id,
            root / 'out' / 'production' / safe_character,
        }
        for directory in production_dirs:
            add_audio_tree(directory)
            if directory.exists():
                production_names.update(
                    path.name.casefold()
                    for path in directory.rglob('*.wav')
                    if path.is_file()
                )
        final_root = root / 'out' / 'final'
        for directory in {final_root / character_id, final_root / safe_character}:
            add_audio_tree(directory)
        if final_root.exists():
            for path in final_root.rglob('*.wav'):
                if path.is_file() and path.name.casefold() in production_names:
                    files.add(path.resolve())

    ref = impact.get('ref_audio') or {}
    if scopes.get('ref_and_profile') and ref.get('source') == 'upload':
        raw_path = str(ref.get('path') or '').strip()
        if raw_path:
            candidate = Path(raw_path)
            resolved = candidate if candidate.is_absolute() else root / candidate
            if resolved.is_file():
                files.add(resolved.resolve())
    return sorted(files, key=lambda path: path.as_posix().casefold())


class CharacterLifecycleService:
    """協調角色重新命名、影響預覽、回收與還原的完整交易。"""

    def __init__(
        self,
        *,
        store: CsvStore,
        scanner: AudioScanner,
        manager: JobManager,
        projects: ProjectStore,
        trash: TrashManager,
        comfy_input_dir: Path | None = None,
        batch_store: ProductionBatchStore | None = None,
    ) -> None:
        self.store = store
        self.scanner = scanner
        self.manager = manager
        self.projects = projects
        self.trash = trash
        self.comfy_input_dir = comfy_input_dir
        self.batch_store = batch_store or ProductionBatchStore(store.root_dir)

    def _projects_error(self, error: ProjectsError) -> LifecycleResult:
        """維持專案資料錯誤既有的狀態碼、內容與 errors.csv 紀律。"""
        if error.code == "projects_data_invalid" or error.status_code >= 500:
            self.manager.write_webui_error(f"專案工作樹操作失敗：{error}")
        return LifecycleResult(
            {
                "message": str(error),
                "code": error.code,
                "issues": error.issues,
                "backups": error.backups,
                "blocking": error.code == "projects_data_invalid",
            },
            error.status_code,
        )

    def labels(self) -> LifecycleResult:
        """回傳角色技術 ID 與顯示名稱對照。"""
        try:
            rows = self.store.read("character_labels")
        except FileNotFoundError:
            rows = []
        except CsvValidationError as error:
            return LifecycleResult(
                {"errors": [issue.as_dict() for issue in error.issues]},
                422,
            )
        return LifecycleResult(
            {
                "rows": rows,
                "labels": {
                    row["character_id"]: row["display_name"]
                    for row in rows
                },
            }
        )

    def rename(
        self,
        name: str,
        payload: dict[str, Any],
    ) -> LifecycleResult:
        """完整重新命名角色，並在成功後使掃描快取失效。"""
        character_id = str(name or "").strip()
        display_name = str(payload.get("display_name") or "").strip()
        dry_run = payload.get("dry_run", False)
        if not isinstance(dry_run, bool):
            return LifecycleResult({"message": "dry_run 必須是布林值"}, 422)
        if (
            self.manager.involves_character(character_id)
            or self.manager.involves_character(display_name)
        ):
            return LifecycleResult(
                {"message": "此角色有進行中或排隊的生成任務，請先等待或取消任務"},
                409,
            )
        try:
            result = CharacterRenamer(
                self.store.root_dir,
                self.store,
                self.projects,
                self.batch_store,
                self.trash,
            ).rename(
                character_id,
                display_name,
                dry_run=dry_run,
            )
        except CharacterRenameError as error:
            if error.status_code >= 500:
                self.manager.write_webui_error(str(error))
            return LifecycleResult(
                {"message": str(error), "code": error.code},
                error.status_code,
            )
        except CsvValidationError as error:
            return LifecycleResult(
                {"errors": [issue.as_dict() for issue in error.issues]},
                422,
            )
        except Exception as error:
            message = f"角色重新命名失敗：{error}"
            self.manager.write_webui_error(message)
            return LifecycleResult({"message": message}, 500)

        cache_invalidated = True
        if not dry_run:
            invalidation = invalidate_character_caches(
                self.scanner,
                self.manager,
                failure_log="角色重新命名後清除掃描快取失敗",
                character_ids=(
                    str(result.get("previous_character_id") or ""),
                    str(result.get("character_id") or ""),
                ),
            )
            cache_invalidated = invalidation.invalidated
            if invalidation.error is not None:
                result["warnings"].append(
                    f"掃描快取清除失敗：{invalidation.error}"
                )
        result["cache_invalidated"] = cache_invalidated
        return LifecycleResult(result)

    @staticmethod
    def _batch_impact(batches: list[dict[str, Any]]) -> dict[str, Any]:
        """縮成刪除預覽需要的安全摘要，不把完整 snapshot 暴露給前端。"""
        open_batches = [
            batch
            for batch in batches
            if str(batch.get("status") or "") in OPEN_BATCH_STATES
        ]
        return {
            "total_count": len(batches),
            "open_count": len(open_batches),
            "closed_count": len(batches) - len(open_batches),
            "blocking": bool(open_batches),
            "old_snapshot_count": sum(
                len(batch.get("old_active_files") or batch.get("old_active_paths") or [])
                for batch in batches
            ),
            "successful_new_count": sum(
                len(batch.get("successful_new_paths") or [])
                for batch in batches
            ),
            "items": [
                {
                    "batch_id": str(batch.get("batch_id") or ""),
                    "mode": str(batch.get("mode") or ""),
                    "status": str(batch.get("status") or ""),
                    "line_id": str(batch.get("line_id") or ""),
                }
                for batch in batches
            ],
        }

    def impact(self, name: str) -> LifecycleResult:
        """回傳角色刪除前影響預覽，並拒絕活動中的角色。"""
        if self.manager.involves_character(name):
            return LifecycleResult(
                {"message": "此角色有進行中或排隊的生成任務，請先等待或取消任務"},
                409,
            )
        configured_input = self.comfy_input_dir
        if configured_input is None:
            configured_input = Path(
                str(get_app_config().get("comfy.input_dir"))
            ).expanduser()
        try:
            character_batches = self.batch_store.list(character_id=name)
        except (ProductionBatchStateError, OSError, UnicodeError) as error:
            message = f"無法確認角色的 production batch 狀態：{error}"
            self.manager.write_webui_error(message)
            return LifecycleResult({"message": message}, 500)
        impact = self.scanner.character_impact(
            name,
            comfy_input_dir=configured_input,
        )
        impact["production_batches"] = self._batch_impact(character_batches)
        return LifecycleResult(impact)

    @staticmethod
    def _delete_scopes(
        payload: dict[str, Any] | None,
    ) -> LifecycleResult | dict[str, bool]:
        """驗證角色刪除範圍並套用既有的全選預設。"""
        raw_scopes = payload or {}
        invalid = [
            key
            for key in CHARACTER_DELETE_SCOPES
            if key in raw_scopes and not isinstance(raw_scopes[key], bool)
        ]
        if invalid:
            return LifecycleResult(
                {"message": f'刪除範圍必須是布林值：{", ".join(invalid)}'},
                422,
            )
        scopes = {
            key: bool(raw_scopes.get(key, True))
            for key in CHARACTER_DELETE_SCOPES
        }
        if not any(scopes.values()):
            return LifecycleResult({"message": "至少勾選一個刪除範圍"}, 422)
        return scopes

    def delete(
        self,
        name: str,
        payload: dict[str, Any] | None = None,
    ) -> LifecycleResult:
        """把角色音檔移入回收站，並以快照保護 CSV 與 membership。"""
        if self.manager.involves_character(name):
            return LifecycleResult(
                {"message": "此角色有進行中或排隊的生成任務，請先等待或取消任務"},
                409,
            )
        try:
            character_batches = self.batch_store.list(character_id=name)
        except (ProductionBatchStateError, OSError, UnicodeError) as error:
            message = f"無法確認角色的 production batch 狀態：{error}"
            self.manager.write_webui_error(message)
            return LifecycleResult({"message": message}, 500)
        batch_impact = self._batch_impact(character_batches)
        if batch_impact["blocking"]:
            return LifecycleResult(
                {
                    "code": "open_production_batch",
                    "message": "此角色仍有未關閉的台詞生成／取代批次；請先完成或取消批次，再刪除角色",
                    "production_batches": batch_impact,
                },
                409,
            )
        scopes_or_error = self._delete_scopes(payload)
        if isinstance(scopes_or_error, LifecycleResult):
            return scopes_or_error
        scopes = scopes_or_error

        try:
            projects_snapshot = self.projects.snapshot()
            original_project_id = self.projects.membership(
                projects_snapshot,
                name,
            )
        except ProjectsError as error:
            return self._projects_error(error)

        impact = self.scanner.character_impact(
            name,
            comfy_input_dir=self.comfy_input_dir,
        )
        current_count = (
            impact["candidates"]["count"]
            + impact["production"]["count"]
            + sum(impact["csv_rows"].values())
            + int(bool(impact["ref_audio"]["path"]))
        )
        if current_count == 0:
            return LifecycleResult({"message": f"找不到角色：{name}"}, 404)

        files = collect_character_delete_files(
            self.store.root_dir,
            name,
            scopes,
            impact,
        )
        snapshots: list[dict[str, Any]] = []
        detached_batches: list[dict[str, Any]] = []
        batches_detached = False
        membership_removed = False
        membership_attempted = False
        try:
            if scopes["design_rows"]:
                snapshots.extend(
                    self.store.delete_rows_by_key(
                        "voice_design",
                        "character_id",
                        name,
                        inherit_blank=True,
                    )
                )
                snapshots.extend(
                    self.store.delete_rows_by_key(
                        "voice_selection",
                        "character_id",
                        name,
                    )
                )
            if scopes["ref_and_profile"]:
                snapshots.extend(
                    self.store.delete_rows_by_key(
                        "voice_profiles",
                        "character_id",
                        name,
                    )
                )
            if scopes["script_rows"]:
                snapshots.extend(
                    self.store.delete_rows_by_key(
                        "script",
                        "character_id",
                        name,
                    )
                )
            if all(
                scopes[key]
                for key in ("design_rows", "ref_and_profile", "script_rows")
            ):
                try:
                    snapshots.extend(
                        self.store.delete_rows_by_key(
                            "character_labels",
                            "character_id",
                            name,
                        )
                    )
                except FileNotFoundError:
                    pass

            character_still_exists = any(
                character_id.casefold() == name.casefold()
                for character_id in character_ids_from_store(self.store)
            )
            if not character_still_exists:
                membership_attempted = True
                self.projects.remove_character(name)
                membership_removed = original_project_id is not None
                if character_batches:
                    detached_batches = self.batch_store.detach_character(name)
                    batches_detached = True

            manifest = self.trash.move_to_trash(
                files,
                action_type="character",
                safe_name=name,
                csv_rows=snapshots,
                metadata={
                    "character_id": name,
                    "scopes": scopes,
                    "project_id": original_project_id,
                    "production_batches": detached_batches,
                },
            )
        except Exception as error:
            rollback_errors: list[str] = []
            if batches_detached:
                try:
                    restored_batches = self.batch_store.restore_records(detached_batches)
                    if restored_batches["conflicts"]:
                        rollback_errors.append(
                            "production_batches.json: 批次 ID 衝突 "
                            + ", ".join(restored_batches["conflicts"])
                        )
                except Exception as rollback_error:
                    rollback_errors.append(f"production_batches.json: {rollback_error}")
            if membership_attempted:
                try:
                    self.projects.restore_snapshot(projects_snapshot)
                except Exception as rollback_error:
                    rollback_errors.append(f"projects.json: {rollback_error}")
            for table in reversed(
                list(dict.fromkeys(item["table"] for item in snapshots))
            ):
                try:
                    self.store.restore_rows(
                        table,
                        [
                            item
                            for item in snapshots
                            if item["table"] == table
                        ],
                    )
                except Exception as rollback_error:
                    rollback_errors.append(f"{table}: {rollback_error}")
            message = f"角色刪除失敗，已嘗試回復：{error}"
            if rollback_errors:
                message += f'；CSV 回復異常：{"；".join(rollback_errors)}'
            self.manager.write_webui_error(message)
            return LifecycleResult({"message": message}, 500)

        invalidation = invalidate_character_caches(
            self.scanner,
            self.manager,
            failure_log="角色刪除後清除掃描快取失敗",
            character_ids=(name,),
        )
        return LifecycleResult(
            {
                "batch_id": manifest["batch_id"],
                "character_id": name,
                "scopes": scopes,
                "moved_files": len(manifest["files"]),
                "removed_csv_rows": len(snapshots),
                "project_id": original_project_id,
                "membership_removed": membership_removed,
                "detached_production_batches": len(detached_batches),
                "cache_invalidated": invalidation.invalidated,
            }
        )

    @staticmethod
    def _restore_paths(
        payload: dict[str, Any] | None,
    ) -> LifecycleResult | list[str] | None:
        """驗證局部還原的來源路徑清單。"""
        if payload is None or "paths" not in payload:
            return None
        raw_paths = payload.get("paths")
        if not isinstance(raw_paths, list) or not all(
            isinstance(path, str) and path.strip()
            for path in raw_paths
        ):
            return LifecycleResult(
                {"message": "paths 必須是非空路徑字串陣列"},
                422,
            )
        return raw_paths

    def restore(
        self,
        batch_id: str,
        payload: dict[str, Any] | None = None,
    ) -> LifecycleResult:
        """不覆寫地還原回收 batch，並重建角色 membership。"""
        source_paths_or_error = self._restore_paths(payload)
        if isinstance(source_paths_or_error, LifecycleResult):
            return source_paths_or_error
        try:
            metadata = self.trash.batch_metadata(batch_id)
            archived_batches = metadata.get("production_batches") or []
            if not isinstance(archived_batches, list) or not all(
                isinstance(batch, dict) for batch in archived_batches
            ):
                raise TrashError("角色回收站的 production batch 快照結構無效")
            report = self.trash.restore_batch(
                batch_id,
                self.store,
                source_paths=source_paths_or_error,
            )
            membership_restored = False
            character_exists = bool(
                report.get("character_id")
                and any(
                    character_id.casefold()
                    == str(report["character_id"]).casefold()
                    for character_id in character_ids_from_store(self.store)
                )
            )
            if (
                report.get("action_type") == "character"
                and character_exists
            ):
                membership = self.projects.restore_character_membership(
                    str(report["character_id"]),
                    report.get("project_id"),
                )
                membership_restored = not membership.get("no_op", False)
                report["target_project_id"] = membership.get(
                    "target_project_id"
                )
            report["membership_restored"] = membership_restored
            if (
                source_paths_or_error is None
                and report.get("action_type") == "character"
                and archived_batches
            ):
                if character_exists:
                    try:
                        report["production_batches"] = self.batch_store.restore_records(
                            archived_batches
                        )
                    except (ProductionBatchStateError, OSError, UnicodeError) as error:
                        message = f"角色已還原，但 production batch 快照尚未接回：{error}"
                        self.manager.write_webui_error(message)
                        report["production_batches"] = {
                            "restored": [],
                            "already_present": [],
                            "conflicts": [],
                            "error": message,
                        }
                else:
                    report["production_batches"] = {
                        "restored": [],
                        "already_present": [],
                        "conflicts": [],
                        "deferred": True,
                    }
            restored_paths = [
                str(item.get("path") or "")
                for item in report.get("restored_files", [])
                if isinstance(item, dict) and str(item.get("path") or "")
            ]
            restored_characters = (
                (str(report.get("character_id") or ""),)
                if report.get("character_id")
                else character_ids_for_audio_paths(
                    self.store.root_dir,
                    restored_paths,
                    self.store,
                )
            )
            if restored_characters:
                invalidation = invalidate_character_caches(
                    self.scanner,
                    self.manager,
                    failure_log="回收站還原後清除掃描快取失敗",
                    character_ids=restored_characters,
                )
                report["cache_invalidated"] = invalidation.invalidated
            else:
                # 沒有音檔實際復原時，不可把局部操作升級為全域快取清除。
                report["cache_invalidated"] = True
            return LifecycleResult(report)
        except (
            TrashError,
            UnsafePathError,
            ProjectsError,
            ValueError,
            OSError,
        ) as error:
            message = f"還原回收站項目失敗：{error}"
            self.manager.write_webui_error(message)
            return LifecycleResult({"message": message}, 400)
