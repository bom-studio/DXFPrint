"""Assign DXF entities to detected sheet bboxes."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

from src.common.models import BBox, DXFEntityInfo, SheetCandidate, SheetStatus

logger = logging.getLogger("dxf_pdf_splitter")


@dataclass
class AssignOptions:
    overlap_threshold: float = 0.1
    include_frame: bool = False
    strict_assign: bool = True


@dataclass
class SheetAssignment:
    sheet_id: int
    handles: list[str] = field(default_factory=list)


def assign_entities_to_sheets(
    entity_infos: list[DXFEntityInfo],
    sheets: list[SheetCandidate],
    options: AssignOptions | None = None,
) -> dict[int, list[str]]:
    """Return mapping sheet_id -> list of entity handles."""
    options = options or AssignOptions()
    selected = [
        s for s in sheets
        if s.status == SheetStatus.SELECTED and s.is_final
    ]
    if not selected:
        return {}

    assignments: dict[int, list[str]] = {s.id: [] for s in selected}
    frame_handles_by_sheet: dict[int, set[str]] = {s.id: set(s.source_handles) for s in selected}

    for info in entity_infos:
        if not info.handle:
            continue

        if not options.include_frame:
            if any(info.handle in fh for fh in frame_handles_by_sheet.values()):
                continue

        best_sheet_id = _pick_sheet_for_entity(info, selected, options)
        if best_sheet_id is not None:
            assignments[best_sheet_id].append(info.handle)

    if options.include_frame:
        for sheet in selected:
            for handle in sheet.source_handles:
                if handle and handle not in assignments[sheet.id]:
                    assignments[sheet.id].append(handle)

    for sheet in selected:
        sheet.assigned_entity_handles = list(assignments[sheet.id])

    for sheet in selected:
        logger.info(
            "[assign] Sheet %02d: %d entities assigned (strict=%s)",
            sheet.id,
            len(assignments[sheet.id]),
            options.strict_assign,
        )

    return assignments


def _pick_sheet_for_entity(
    info: DXFEntityInfo,
    sheets: list[SheetCandidate],
    options: AssignOptions,
) -> int | None:
    if options.strict_assign:
        return _pick_sheet_strict(info, sheets, options.overlap_threshold)

    scores: list[tuple[int, float]] = []
    for sheet in sheets:
        score = _entity_sheet_score(info, sheet.bbox, options.overlap_threshold)
        if score > 0:
            scores.append((sheet.id, score))

    if not scores:
        return None

    scores.sort(key=lambda t: t[1], reverse=True)
    return scores[0][0]


def _pick_sheet_strict(
    info: DXFEntityInfo,
    sheets: list[SheetCandidate],
    overlap_threshold: float,
) -> int | None:
    candidates: list[tuple[int, float, float]] = []

    for sheet in sheets:
        sheet_bbox = sheet.bbox
        if not _passes_strict_rules(info, sheet_bbox):
            continue

        entity_overlap = _entity_overlap_ratio(info, sheet_bbox)
        sheet_overlap = _sheet_overlap_ratio(info, sheet_bbox)
        if entity_overlap < overlap_threshold and sheet_overlap < overlap_threshold:
            continue

        distance = _distance_to_sheet_center(info, sheet_bbox)
        score = max(entity_overlap, sheet_overlap)
        candidates.append((sheet.id, score, distance))

    if not candidates:
        return None

    candidates.sort(key=lambda t: (t[1], -t[2]), reverse=True)
    return candidates[0][0]


def _passes_strict_rules(info: DXFEntityInfo, sheet_bbox: BBox) -> bool:
    if info.dxftype in ("TEXT", "MTEXT"):
        point = _entity_reference_point(info)
        if point is None:
            return False
        return sheet_bbox.contains_point(point[0], point[1])

    if info.bbox is None:
        return False

    cx, cy = info.bbox.center
    if not sheet_bbox.contains_point(cx, cy):
        return False

    if _entity_larger_than_sheet(info.bbox, sheet_bbox):
        return False

    return True


def _entity_larger_than_sheet(entity_bbox: BBox, sheet_bbox: BBox) -> bool:
    if entity_bbox.area > sheet_bbox.area:
        return True
    if entity_bbox.width > sheet_bbox.width * 1.02:
        return True
    if entity_bbox.height > sheet_bbox.height * 1.02:
        return True
    return False


def _entity_overlap_ratio(info: DXFEntityInfo, sheet_bbox: BBox) -> float:
    if info.bbox is None or info.bbox.area <= 0:
        point = _entity_reference_point(info)
        if point and sheet_bbox.contains_point(point[0], point[1]):
            return 1.0
        return 0.0

    inter = info.bbox.intersection_area(sheet_bbox)
    if inter <= 0:
        return 0.0
    return inter / info.bbox.area


def _sheet_overlap_ratio(info: DXFEntityInfo, sheet_bbox: BBox) -> float:
    if info.bbox is None or sheet_bbox.area <= 0:
        return 0.0
    inter = info.bbox.intersection_area(sheet_bbox)
    if inter <= 0:
        return 0.0
    return inter / sheet_bbox.area


def _distance_to_sheet_center(info: DXFEntityInfo, sheet_bbox: BBox) -> float:
    point = _entity_reference_point(info)
    if point is None:
        if info.bbox is None:
            return float("inf")
        point = info.bbox.center
    scx, scy = sheet_bbox.center
    return math.hypot(point[0] - scx, point[1] - scy)


def _entity_sheet_score(
    info: DXFEntityInfo,
    sheet_bbox: BBox,
    overlap_threshold: float,
) -> float:
    point = _entity_reference_point(info)
    if point is not None:
        px, py = point
        if sheet_bbox.contains_point(px, py):
            return 1.0

    if info.bbox is None:
        return 0.0

    inter = info.bbox.intersection_area(sheet_bbox)
    if inter <= 0:
        return 0.0

    entity_area = info.bbox.area
    if entity_area <= 0:
        cx, cy = info.bbox.center
        if sheet_bbox.contains_point(cx, cy):
            return 1.0
        return 0.0

    ratio = inter / entity_area
    if ratio >= overlap_threshold:
        return ratio
    return 0.0


def _entity_reference_point(info: DXFEntityInfo) -> tuple[float, float] | None:
    entity = info._entity
    if entity is not None and info.dxftype in ("TEXT", "MTEXT"):
        try:
            ins = entity.dxf.insert
            return float(ins.x), float(ins.y)
        except Exception:
            pass

    if info.bbox is not None:
        return info.bbox.center
    return None
