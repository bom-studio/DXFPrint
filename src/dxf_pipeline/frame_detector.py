"""DXF coordinate-based frame (title block border) detection."""

from __future__ import annotations

import logging
from typing import Any, Optional

from src.common.bbox_utils import find_rectangle_from_lines, is_axis_aligned_rectangle
from src.common.models import BBox, DetectionOptions, SheetCandidate, SheetStatus

logger = logging.getLogger("dxf_pdf_splitter")


def detect_frame_candidates(
    entities: list[Any],
    options: DetectionOptions,
    doc: Any = None,
) -> list[SheetCandidate]:
    """Find rectangular frame candidates from DXF entities."""
    candidates: list[SheetCandidate] = []
    seen_keys: set[tuple[float, float, float, float]] = set()
    next_id = 1

    for entity in entities:
        dxftype = entity.dxftype()
        result: Optional[tuple[BBox, str, list[str]]] = None

        if dxftype == "LWPOLYLINE":
            result = _from_lwpolyline(entity, options)
        elif dxftype == "POLYLINE":
            result = _from_polyline(entity, options)
        elif dxftype == "LINE":
            pass  # handled in batch below
        elif dxftype == "INSERT" and doc is not None:
            result = _from_insert(entity, doc, options)

        if result is not None:
            bbox, reason, handles = result
            key = _bbox_key(bbox)
            if key not in seen_keys:
                seen_keys.add(key)
                candidates.append(
                    SheetCandidate(
                        id=next_id,
                        bbox=bbox,
                        status=SheetStatus.SELECTED,
                        score=1.0,
                        debug_reason=reason,
                        source_handles=handles,
                    )
                )
                next_id += 1

    # LINE combination detection: group lines by layer for efficiency
    line_groups = _group_lines_by_layer(entities)
    for layer, lines in line_groups.items():
        if len(lines) < 4:
            continue
        rect = find_rectangle_from_lines(
            lines,
            tolerance=options.sibling_alignment_tolerance,
            min_edge_length=options.min_rect_edge_length,
        )
        if rect is not None:
            key = _bbox_key(rect)
            if key not in seen_keys:
                seen_keys.add(key)
                candidates.append(
                    SheetCandidate(
                        id=next_id,
                        bbox=rect,
                        status=SheetStatus.SELECTED,
                        score=0.9,
                        debug_reason=f"LINE-rect layer={layer}",
                        source_handles=[],
                    )
                )
                next_id += 1

    logger.info("[detect] Raw frame candidates: %d", len(candidates))
    return candidates


def _from_lwpolyline(entity: Any, options: DetectionOptions) -> Optional[tuple[BBox, str, list[str]]]:
    if not entity.closed:
        return None
    points = [(p[0], p[1]) for p in entity.get_points(format="xy")]
    bbox = is_axis_aligned_rectangle(
        points,
        angle_tolerance=options.rect_angle_tolerance,
        min_edge_length=options.min_rect_edge_length,
    )
    if bbox is None:
        return None
    handle = str(getattr(entity.dxf, "handle", ""))
    layer = str(getattr(entity.dxf, "layer", "0"))
    return bbox, f"LWPOLYLINE-rect layer={layer}", [handle]


def _from_polyline(entity: Any, options: DetectionOptions) -> Optional[tuple[BBox, str, list[str]]]:
    if not entity.is_closed:
        return None
    points = [(v.dxf.location.x, v.dxf.location.y) for v in entity.vertices]
    bbox = is_axis_aligned_rectangle(
        points,
        angle_tolerance=options.rect_angle_tolerance,
        min_edge_length=options.min_rect_edge_length,
    )
    if bbox is None:
        return None
    handle = str(getattr(entity.dxf, "handle", ""))
    layer = str(getattr(entity.dxf, "layer", "0"))
    return bbox, f"POLYLINE-rect layer={layer}", [handle]


def _from_insert(entity: Any, doc: Any, options: DetectionOptions) -> Optional[tuple[BBox, str, list[str]]]:
    block_name = entity.dxf.name
    if block_name not in doc.blocks:
        return None

    block = doc.blocks.get(block_name)
    if block is None:
        return None

    inner_candidates: list[tuple[BBox, str, list[str]]] = []
    for child in block:
        child_type = child.dxftype()
        if child_type == "LWPOLYLINE":
            r = _from_lwpolyline(child, options)
        elif child_type == "POLYLINE":
            r = _from_polyline(child, options)
        else:
            r = None
        if r is not None:
            bbox, reason, handles = r
            transformed = _transform_insert_bbox(bbox, entity)
            inner_candidates.append(
                (transformed, f"INSERT/{block_name}: {reason}", handles)
            )

    if not inner_candidates:
        return None

    # Return largest inner rectangle as frame candidate
    best = max(inner_candidates, key=lambda t: t[0].area)
    return best


def _transform_insert_bbox(bbox: BBox, insert: Any) -> BBox:
    try:
        import numpy as np

        m = insert.matrix44()
        corners = np.array(
            [
                [bbox.x1, bbox.y1, 0, 1],
                [bbox.x2, bbox.y1, 0, 1],
                [bbox.x2, bbox.y2, 0, 1],
                [bbox.x1, bbox.y2, 0, 1],
            ]
        )
        transformed = (m @ corners.T).T
        xs = transformed[:, 0]
        ys = transformed[:, 1]
        return BBox(float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
    except Exception:
        ins = insert.dxf.insert
        sx = getattr(insert.dxf, "xscale", 1) or 1
        sy = getattr(insert.dxf, "yscale", 1) or 1
        return BBox(
            ins.x + bbox.x1 * sx,
            ins.y + bbox.y1 * sy,
            ins.x + bbox.x2 * sx,
            ins.y + bbox.y2 * sy,
        )


def _group_lines_by_layer(
    entities: list[Any],
) -> dict[str, list[tuple[tuple[float, float], tuple[float, float]]]]:
    groups: dict[str, list[tuple[tuple[float, float], tuple[float, float]]]] = {}
    for entity in entities:
        if entity.dxftype() != "LINE":
            continue
        layer = str(getattr(entity.dxf, "layer", "0"))
        s = entity.dxf.start
        e = entity.dxf.end
        groups.setdefault(layer, []).append(((s.x, s.y), (e.x, e.y)))
    return groups


def _bbox_key(bbox: BBox, precision: int = 2) -> tuple[float, float, float, float]:
    return (
        round(bbox.x1, precision),
        round(bbox.y1, precision),
        round(bbox.x2, precision),
        round(bbox.y2, precision),
    )
