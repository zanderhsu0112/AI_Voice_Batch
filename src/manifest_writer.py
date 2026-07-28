"""提供生成階段 manifest、preview log 與 errors.csv 的共用追加骨架。"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


def append_csv_row(
    path: Path,
    fieldnames: list[str],
    row: dict[str, Any],
) -> None:
    """以 UTF-8 BOM 追加一列，既有檔案一律沿用原表頭欄序。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    should_write_header = not path.exists()
    if not should_write_header:
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            existing_header = next(csv.reader(file), None)
        if existing_header:
            fieldnames = existing_header

    with path.open("a", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )
        if should_write_header:
            writer.writeheader()
        writer.writerow(
            {
                fieldname: row.get(fieldname, "")
                for fieldname in fieldnames
            }
        )
