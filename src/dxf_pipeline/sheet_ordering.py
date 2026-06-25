"""Spatial reading-order sorting for selected sheet frames."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from src.common.models import BBox, SheetCandidate

logger = logging.getLogger("dxf_pdf_splitter")


@dataclass
class _SheetSortKey:
    sheet: SheetCandidate
    left: float
    top: float
    center_y: float
    height: float


def sort_sheets_reading_order(
    sheets: list[SheetCandidate],
    *,
    row_tolerance_ratio: float = 0.3,
    log: bool = False,
) -> list[SheetCandidate]:
    """Sort sheets top-left to bottom-right: rows top→bottom, within row left→right."""
    if not sheets:
        return []

    items = [_sheet_sort_key(s) for s in sheets]
    row_tolerance = _compute_row_tolerance([i.height for i in items], row_tolerance_ratio)

    rows = _group_into_rows(items, row_tolerance)
    rows.sort(key=_row_sort_key)
    for row in rows:
        row.sort(key=lambda item: item.left)

    ordered = [item.sheet for row in rows for item in row]

    if log:
        _log_reading_order(ordered, rows)

    return ordered


def _sheet_sort_key(sheet: SheetCandidate) -> _SheetSortKey:
    bb = sheet.bbox
    return _SheetSortKey(
        sheet=sheet,
        left=bb.x1,
        top=bb.y2,
        center_y=(bb.y1 + bb.y2) / 2.0,
        height=bb.height,
    )


def _compute_row_tolerance(heights: list[float], ratio: float) -> float:
    positive = [h for h in heights if h > 0]
    if not positive:
        return 1000.0
    avg_height = sum(positive) / len(positive)
    min_height = min(positive)
    return max(avg_height * 0.25, min_height * ratio)


def _group_into_rows(items: list[_SheetSortKey], row_tolerance: float) -> list[list[_SheetSortKey]]:
    """Cluster sheets with similar top edge into the same row."""
    if not items:
        return []

    by_top = sorted(items, key=lambda i: (-i.top, i.left))
    rows: list[list[_SheetSortKey]] = []
    row_tops: list[float] = []

    for item in by_top:
        placed = False
        for idx, row in enumerate(rows):
            if abs(item.top - row_tops[idx]) <= row_tolerance:
                row.append(item)
                row_tops[idx] = sum(r.top for r in row) / len(row)
                placed = True
                break
        if not placed:
            rows.append([item])
            row_tops.append(item.top)

    return rows


def _row_sort_key(row: list[_SheetSortKey]) -> float:
    return -sum(item.top for item in row) / len(row)


def _log_reading_order(
    ordered: list[SheetCandidate],
    rows: list[list[_SheetSortKey]],
) -> None:
    logger.info("[order] Sorted selected sheets:")
    for export_no, sheet in enumerate(ordered, start=1):
        bb = sheet.bbox
        logger.info(
            "[order] %02d -> candidate #%d bbox=(%.1f, %.1f, %.1f, %.1f)",
            export_no,
            sheet.id,
            bb.x1,
            bb.y1,
            bb.x2,
            bb.y2,
        )

    for row_idx, row in enumerate(rows, start=1):
        ids = ", ".join(f"#{item.sheet.id}" for item in row)
        logger.info("[order] Row %d: %s", row_idx, ids)


def sheet_top_left(bbox: BBox) -> tuple[float, float]:
    """Return (left, top) for a sheet bbox in CAD coordinates."""
    return bbox.x1, bbox.y2
