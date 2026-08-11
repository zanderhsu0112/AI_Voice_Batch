"""完成 Production replacement 的舊 take snapshot 驗證與單一回收站交易。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from production_batches import ProductionBatchStateError, ProductionBatchStore
from webui.security import PathSecurity, UnsafePathError
from webui.trash import TrashError, TrashManager, sha256_file


class ProductionReplacementError(RuntimeError):
    """代表 replacement 尚未安全完成，舊 snapshot 不得視為已取代。"""


def _relative_path(root_dir: Path, value: str) -> str:
    """把 batch 內路徑正規化成專案相對 POSIX 路徑。"""
    candidate = Path(str(value or ""))
    resolved = candidate if candidate.is_absolute() else root_dir / candidate
    try:
        return resolved.resolve(strict=False).relative_to(root_dir).as_posix()
    except ValueError as error:
        raise ProductionReplacementError("replacement snapshot 路徑超出專案") from error


def _old_snapshot(batch: Mapping[str, Any]) -> list[dict[str, Any]]:
    """讀取含 path/hash/size 的精確舊檔快照，拒絕 legacy 或重複資料。"""
    raw_files = batch.get("old_active_files")
    if not isinstance(raw_files, list) or not raw_files:
        raise ProductionReplacementError("replacement 缺少 old active snapshot")
    snapshot: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_files:
        if not isinstance(raw, Mapping):
            raise ProductionReplacementError("replacement old snapshot 結構無效")
        item = dict(raw)
        path = str(item.get("path") or "").replace("\\", "/")
        digest = str(item.get("sha256") or "").strip().casefold()
        try:
            size = int(item.get("size"))
        except (TypeError, ValueError) as error:
            raise ProductionReplacementError("replacement old snapshot size 無效") from error
        if not path or len(digest) != 64 or size < 0 or path.casefold() in seen:
            raise ProductionReplacementError("replacement old snapshot 缺欄或重複")
        seen.add(path.casefold())
        snapshot.append({**item, "path": path, "sha256": digest, "size": size})
    return snapshot


def _matching_trash_batch(
    manager: TrashManager,
    batch_id: str,
    expected_paths: set[str],
) -> str:
    """在 state 寫入中斷後，依 trash metadata 找回已完整完成的同一交易。"""
    if not manager.trash_root.is_dir():
        return ""
    for directory in manager.trash_root.iterdir():
        if not directory.is_dir() or directory.is_symlink():
            continue
        manifest_path = directory / "trash_manifest.json"
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            continue
        metadata = payload.get("metadata") if isinstance(payload, Mapping) else None
        if not isinstance(metadata, Mapping) or metadata.get("production_batch_id") != batch_id:
            continue
        entries = payload.get("files")
        if not isinstance(entries, list):
            continue
        actual_paths = {
            str(entry.get("source_relative_path") or "").replace("\\", "/").casefold()
            for entry in entries
            if isinstance(entry, Mapping) and entry.get("status") == "trashed"
        }
        if actual_paths != expected_paths:
            continue
        if all(
            (manager.trash_root / str(entry.get("trash_relative_path") or "")).is_file()
            for entry in entries
            if isinstance(entry, Mapping)
        ):
            return directory.name
    return ""


def _validate_successful_new_files(
    root_dir: Path,
    guard: PathSecurity,
    batch: Mapping[str, Any],
) -> set[str]:
    """確認 requested_count 個新 take 均成功且仍是 production root 內的一般檔案。"""
    takes = batch.get("takes")
    requested = int(batch.get("requested_count") or 0)
    if not isinstance(takes, list) or requested < 1:
        raise ProductionReplacementError("replacement takes 結構無效")
    successful = [item for item in takes if isinstance(item, Mapping) and item.get("status") == "success"]
    if len(successful) != requested:
        raise ProductionReplacementError("新 replacement 尚未完整成功")
    paths: set[str] = set()
    for item in successful:
        raw_path = str(item.get("output_path") or "")
        try:
            path = guard.resolve_audio(raw_path)
        except UnsafePathError as error:
            raise ProductionReplacementError(f"新 take 路徑無效：{error}") from error
        relative = _relative_path(root_dir, raw_path)
        if (
            path.is_symlink()
            or not path.is_file()
            or not relative.casefold().startswith("out/production/")
            or relative.casefold() in paths
        ):
            raise ProductionReplacementError("新 replacement take 缺失、重複或不是一般 production 檔案")
        paths.add(relative.casefold())
    return paths


def finalize_replacement(
    root_dir: Path,
    batch_id: str,
    *,
    trash_manager: TrashManager | None = None,
    batch_store: ProductionBatchStore | None = None,
) -> dict[str, Any]:
    """驗證完整新批次後，把按下取代當下的舊 snapshot 一次移入同一 trash batch。"""
    root = Path(root_dir).resolve()
    store = batch_store or ProductionBatchStore(root)
    manager = trash_manager or TrashManager(root)
    guard = PathSecurity(root)
    batch = store.get(batch_id)
    if batch.get("mode") != "replace":
        raise ProductionReplacementError("指定 batch 不是 replacement")
    if batch.get("status") == "replaced":
        return batch
    if batch.get("status") != "replacing":
        raise ProductionReplacementError("replacement 尚未進入舊檔回收階段")

    snapshot = _old_snapshot(batch)
    expected_paths = {str(item["path"]).casefold() for item in snapshot}
    recovered_batch = _matching_trash_batch(manager, batch_id, expected_paths)
    if recovered_batch:
        return store.mark_replaced(batch_id, recovered_batch)

    try:
        successful_paths = _validate_successful_new_files(root, guard, batch)
        source_paths: list[Path] = []
        for item in snapshot:
            raw_path = str(item["path"])
            try:
                path = guard.resolve_trash_source(raw_path)
            except UnsafePathError as error:
                raise ProductionReplacementError(f"舊 take snapshot 已變更：{error}") from error
            relative = _relative_path(root, raw_path)
            if relative.casefold() in successful_paths:
                raise ProductionReplacementError("舊 snapshot 與新 take 路徑重疊")
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_size != int(item["size"])
                or sha256_file(path).casefold() != str(item["sha256"])
            ):
                raise ProductionReplacementError(f"舊 take snapshot 已變更：{relative}")
            source_paths.append(path)

        manifest = manager.move_to_trash(
            source_paths,
            action_type="files",
            safe_name=f"replace_{batch.get('line_id') or 'line'}",
            trigger="production_replace",
            metadata={
                "production_batch_id": batch_id,
                "line_id": str(batch.get("line_id") or ""),
                "character_id": str(batch.get("character_id") or ""),
                "kind": "production_replacement",
            },
        )
        return store.mark_replaced(batch_id, str(manifest["batch_id"]))
    except (OSError, TrashError, UnsafePathError, ProductionReplacementError, ProductionBatchStateError) as error:
        # 若檔案交易已成功、只在 state 寫入時中斷，依 metadata 對帳後可安全收斂。
        recovered_batch = _matching_trash_batch(manager, batch_id, expected_paths)
        if recovered_batch:
            return store.mark_replaced(batch_id, recovered_batch)
        states = manager.file_states([str(item["path"]) for item in snapshot])
        recovery_paths = [
            path
            for path, state in states.items()
            if state != "available"
        ]
        try:
            store.mark_replacement_incomplete(
                batch_id,
                str(error),
                recovery_paths=recovery_paths,
            )
        except ProductionBatchStateError:
            pass
        raise ProductionReplacementError(str(error)) from error
