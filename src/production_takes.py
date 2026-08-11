"""集中正式台詞 active take、歷史高水位與下一個永久編號的判定。"""

from __future__ import annotations

import csv
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from pipeline_common import build_production_filename, safe_filename_part


_TAKE_SUFFIX = re.compile(r"^(?P<prefix>.+)_take(?P<take>\d+)$", re.IGNORECASE)
_OPEN_RESERVATION_STATES = {
    "queued",
    "running",
    "replacing",
    "replacement_incomplete",
    "append_incomplete",
}
_MANIFEST_CACHE_LOCK = threading.Lock()
_MANIFEST_CACHE: dict[str, tuple[tuple[int, int], dict[str, int]]] = {}


@dataclass(frozen=True)
class ActiveProductionTake:
    """一個目前仍位於 active production root 的可辨識 take。"""

    line_id: str
    character_id: str
    take_number: int
    path: Path


@dataclass(frozen=True)
class ProductionLineTakePlan:
    """單句台詞的目標、active 數量、歷史高水位與待生成編號。"""

    line_id: str
    character_id: str
    target_count: int
    active_takes: tuple[ActiveProductionTake, ...]
    missing_count: int
    historical_max_take: int
    next_take_number: int
    planned_take_numbers: tuple[int, ...]

    @property
    def active_count(self) -> int:
        """回傳目前有效且 take 編號不重複的成品數。"""
        return len(self.active_takes)

    @property
    def active_take_numbers(self) -> tuple[int, ...]:
        """依數字排序回傳目前有效的 take 編號。"""
        return tuple(item.take_number for item in self.active_takes)

    @property
    def active_paths(self) -> tuple[Path, ...]:
        """依 take 編號排序回傳目前有效音檔路徑。"""
        return tuple(item.path for item in self.active_takes)


def _positive_take_number(value: Any) -> int | None:
    """把 CSV／JSON 的 take 值轉為正整數；無效證據直接略過。"""
    try:
        number = int(str(value or "").strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _line_id(row: Mapping[str, Any]) -> str:
    """取得台詞永久識別鍵；script.csv 已保證 line_id 唯一。"""
    return str(row.get("line_id") or "").strip()


def _line_prefix(row: Mapping[str, Any]) -> str:
    """建立與正式輸出檔名完全相同、但不含 take 的前綴。"""
    return "_".join(
        (
            safe_filename_part(str(row.get("line_id") or "")),
            safe_filename_part(str(row.get("character_id") or "")),
            safe_filename_part(str(row.get("emotion") or "")),
        )
    )


def _safe_regular_production_file(path: Path, production_root: Path) -> bool:
    """確認檔案是 production root 內的一般 WAV，並拒絕 symlink 逸出。"""
    try:
        resolved_root = production_root.resolve(strict=True)
        resolved = path.resolve(strict=True)
        return (
            path.suffix.casefold() == ".wav"
            and "__comfy_tmp" not in path.name
            and not path.is_symlink()
            and path.is_file()
            and resolved.is_relative_to(resolved_root)
        )
    except (OSError, RuntimeError):
        return False


def _collect_active_takes(
    root_dir: Path,
    script_rows: Sequence[Mapping[str, Any]],
) -> dict[str, tuple[ActiveProductionTake, ...]]:
    """單次掃描 active production root，依現行 script 檔名前綴分組。"""
    production_root = root_dir / "out" / "production"
    if not production_root.is_dir():
        return {}

    # 檔名清理後若意外碰撞，寧可不把檔案算 active，也不把 take 歸錯台詞。
    prefix_rows: dict[str, list[Mapping[str, Any]]] = {}
    for row in script_rows:
        if _line_id(row):
            prefix_rows.setdefault(_line_prefix(row), []).append(row)
    unique_prefixes = {
        prefix: rows[0]
        for prefix, rows in prefix_rows.items()
        if len(rows) == 1
    }

    by_line_and_take: dict[str, dict[int, ActiveProductionTake]] = {}
    for path in sorted(production_root.rglob("*.wav")):
        if not _safe_regular_production_file(path, production_root):
            continue
        match = _TAKE_SUFFIX.fullmatch(path.stem)
        if match is None:
            continue
        row = unique_prefixes.get(match.group("prefix"))
        take_number = _positive_take_number(match.group("take"))
        if row is None or take_number is None:
            continue
        line_id = _line_id(row)
        record = ActiveProductionTake(
            line_id=line_id,
            character_id=str(row.get("character_id") or "").strip(),
            take_number=take_number,
            path=path.resolve(),
        )
        # `take1.wav`／`take01.wav` 等 legacy 重複只算一個有效編號；
        # no-overwrite 新流程不會建立這種狀態。
        by_line_and_take.setdefault(line_id, {}).setdefault(take_number, record)

    return {
        line_id: tuple(records[number] for number in sorted(records))
        for line_id, records in by_line_and_take.items()
    }


def _manifest_fingerprint(path: Path) -> tuple[int, int]:
    """以大小與 mtime 判斷 append-only manifest 是否需要重建索引。"""
    if not path.is_file():
        return (0, 0)
    try:
        stat = path.stat()
    except OSError:
        return (0, 0)
    return (int(stat.st_size), int(stat.st_mtime_ns))


def _read_manifest_high_water(path: Path) -> dict[str, int]:
    """一次讀取 production manifest，快取每個 line_id 的成功最大 take。"""
    cache_key = os.path.normcase(str(path.resolve(strict=False)))
    fingerprint = _manifest_fingerprint(path)
    with _MANIFEST_CACHE_LOCK:
        cached = _MANIFEST_CACHE.get(cache_key)
        if cached is not None and cached[0] == fingerprint:
            return dict(cached[1])

    high_water: dict[str, int] = {}
    if path.is_file():
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as file:
                for row in csv.DictReader(file):
                    line_id = str(row.get("line_id") or "").strip()
                    take_number = _positive_take_number(row.get("take"))
                    status = str(row.get("status") or "").strip().casefold()
                    if (
                        not line_id
                        or take_number is None
                        or (
                            status
                            and "generated" not in status
                            and not status.startswith("skipped")
                        )
                    ):
                        continue
                    high_water[line_id] = max(high_water.get(line_id, 0), take_number)
        except (OSError, csv.Error, UnicodeError):
            # 讀不到的歷史來源不覆蓋 active／trash 證據；doctor 另行回報檔案問題。
            high_water = {}

    with _MANIFEST_CACHE_LOCK:
        _MANIFEST_CACHE[cache_key] = (fingerprint, dict(high_water))
    return high_water


def _trash_line_candidates(
    source_path: str,
    safe_line_ids: Sequence[tuple[str, str]],
) -> tuple[str, int] | None:
    """從 trash 原始 production 路徑解析 line 與 take，支援角色改名前的舊路徑。"""
    normalized = str(source_path or "").replace("\\", "/")
    if not normalized.casefold().startswith("out/production/"):
        return None
    name = Path(normalized).name
    if "__comfy_tmp" in name or Path(name).suffix.casefold() != ".wav":
        return None
    match = _TAKE_SUFFIX.fullmatch(Path(name).stem)
    take_number = _positive_take_number(match.group("take")) if match else None
    if match is None or take_number is None:
        return None
    prefix = match.group("prefix")
    matches = [
        line_id
        for safe_line_id, line_id in safe_line_ids
        if prefix == safe_line_id or prefix.startswith(f"{safe_line_id}_")
    ]
    if not matches:
        return None
    # 先依最長的安全 line_id 判斷；同長碰撞時拒絕錯誤歸屬。
    longest = max(len(safe_filename_part(line_id)) for line_id in matches)
    winners = [line_id for line_id in matches if len(safe_filename_part(line_id)) == longest]
    return (winners[0], take_number) if len(winners) == 1 else None


def _read_trash_high_water(
    root_dir: Path,
    script_rows: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    """從仍存在的 trash manifest 原始 production 路徑補足 legacy 歷史。"""
    trash_root = root_dir / "out" / "trash"
    if not trash_root.is_dir():
        return {}
    safe_line_ids = sorted(
        {
            (safe_filename_part(_line_id(row)), _line_id(row))
            for row in script_rows
            if _line_id(row)
        },
        key=lambda item: len(item[0]),
        reverse=True,
    )
    high_water: dict[str, int] = {}
    for manifest_path in sorted(trash_root.glob("*/trash_manifest.json")):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            continue
        for entry in payload.get("files", []) if isinstance(payload, dict) else []:
            if not isinstance(entry, Mapping):
                continue
            parsed = _trash_line_candidates(
                str(entry.get("source_relative_path") or ""),
                safe_line_ids,
            )
            if parsed is None:
                continue
            line_id, take_number = parsed
            high_water[line_id] = max(high_water.get(line_id, 0), take_number)
    return high_water


def _iter_batch_records(payload: Any) -> Iterable[Mapping[str, Any]]:
    """容錯展開 production_batches.json 的 list／dict 批次集合。"""
    if not isinstance(payload, Mapping):
        return ()
    batches = payload.get("batches", [])
    if isinstance(batches, Mapping):
        return tuple(item for item in batches.values() if isinstance(item, Mapping))
    if isinstance(batches, list):
        return tuple(item for item in batches if isinstance(item, Mapping))
    return ()


def _read_reservation_high_water(root_dir: Path) -> dict[str, int]:
    """把尚未關閉的 interactive batch reservation 納入下一號防撞。"""
    path = root_dir / "data" / "production_batches.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return {}
    high_water: dict[str, int] = {}
    for batch in _iter_batch_records(payload):
        status = str(batch.get("status") or "").strip().casefold()
        line_id = str(batch.get("line_id") or "").strip()
        if status not in _OPEN_RESERVATION_STATES or not line_id:
            continue
        for raw_number in batch.get("reserved_take_numbers", []) or []:
            take_number = _positive_take_number(raw_number)
            if take_number is not None:
                high_water[line_id] = max(high_water.get(line_id, 0), take_number)
    return high_water


class ProductionTakeIndex:
    """以單次 active 掃描與三種歷史來源，供 plan、CLI 與 batch 共用。"""

    def __init__(
        self,
        root_dir: Path,
        script_rows: Sequence[Mapping[str, Any]],
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.script_rows = tuple(dict(row) for row in script_rows)
        self.active_by_line = _collect_active_takes(self.root_dir, self.script_rows)
        self.manifest_high_water = _read_manifest_high_water(
            self.root_dir / "logs" / "production_manifest.csv"
        )
        self.trash_high_water = _read_trash_high_water(self.root_dir, self.script_rows)
        self.reservation_high_water = _read_reservation_high_water(self.root_dir)

    def historical_max(self, line_id: str) -> int:
        """合併 active、manifest、trash 與開放 reservation 的最大 take。"""
        active_max = max(
            (item.take_number for item in self.active_by_line.get(line_id, ())),
            default=0,
        )
        return max(
            active_max,
            self.manifest_high_water.get(line_id, 0),
            self.trash_high_water.get(line_id, 0),
            self.reservation_high_water.get(line_id, 0),
        )

    def line_plan(self, row: Mapping[str, Any]) -> ProductionLineTakePlan:
        """依 `take_count = 目前希望保有的有效數量` 建立單句補缺計畫。"""
        line_id = _line_id(row)
        character_id = str(row.get("character_id") or "").strip()
        try:
            target_count = max(0, int(str(row.get("take_count") or "0").strip()))
        except (TypeError, ValueError):
            target_count = 0
        active_takes = self.active_by_line.get(line_id, ())
        missing_count = max(0, target_count - len(active_takes))
        historical_max_take = self.historical_max(line_id)
        next_take_number = historical_max_take + 1
        return ProductionLineTakePlan(
            line_id=line_id,
            character_id=character_id,
            target_count=target_count,
            active_takes=active_takes,
            missing_count=missing_count,
            historical_max_take=historical_max_take,
            next_take_number=next_take_number,
            planned_take_numbers=tuple(
                range(next_take_number, next_take_number + missing_count)
            ),
        )

    def output_path(self, row: Mapping[str, Any], take_number: int) -> Path:
        """建立尚未生成 take 的預期輸出路徑，供 API 預覽與 CLI 共用。"""
        return (
            self.root_dir
            / "out"
            / "production"
            / safe_filename_part(str(row.get("character_id") or ""))
            / build_production_filename(dict(row), take_number)
        )


def clear_production_take_history_cache() -> None:
    """測試或 manifest 維護後明確清除 process 內的歷史索引。"""
    with _MANIFEST_CACHE_LOCK:
        _MANIFEST_CACHE.clear()
