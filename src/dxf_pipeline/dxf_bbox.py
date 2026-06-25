"""Bounding-box calculation for DXF entities."""

from __future__ import annotations

import logging
import math
from typing import Any, Optional

from src.common.bbox_utils import points_bbox
from src.common.models import BBox

logger = logging.getLogger("dxf_pdf_splitter")

SUPPORTED_TYPES = {
    "LINE",
    "LWPOLYLINE",
    "POLYLINE",
    "CIRCLE",
    "ARC",
    "ELLIPSE",
    "TEXT",
    "MTEXT",
    "INSERT",
}


def entity_bbox(entity: Any, doc: Any = None) -> Optional[BBox]:
    """Compute axis-aligned bbox for a single DXF entity."""
    dxftype = entity.dxftype()
    try:
        if dxftype == "LINE":
            return _line_bbox(entity)
        if dxftype == "LWPOLYLINE":
            return _lwpolyline_bbox(entity)
        if dxftype == "POLYLINE":
            return _polyline_bbox(entity)
        if dxftype == "CIRCLE":
            return _circle_bbox(entity)
        if dxftype == "ARC":
            return _arc_bbox(entity)
        if dxftype == "ELLIPSE":
            return _ellipse_bbox(entity)
        if dxftype == "TEXT":
            return _text_bbox(entity)
        if dxftype == "MTEXT":
            return _mtext_bbox(entity)
        if dxftype == "INSERT":
            return _insert_bbox(entity, doc)
        logger.debug("Unsupported entity type for bbox: %s", dxftype)
        return None
    except Exception as exc:
        logger.warning(
            "BBox failed for %s handle=%s: %s",
            dxftype,
            getattr(entity.dxf, "handle", "?"),
            exc,
        )
        return None


def _line_bbox(entity: Any) -> BBox:
    s = entity.dxf.start
    e = entity.dxf.end
    return BBox(s.x, s.y, e.x, e.y)


def _lwpolyline_bbox(entity: Any) -> Optional[BBox]:
    points = [(p[0], p[1]) for p in entity.get_points(format="xy")]
    return points_bbox(points)


def _polyline_bbox(entity: Any) -> Optional[BBox]:
    points = [(v.dxf.location.x, v.dxf.location.y) for v in entity.vertices]
    return points_bbox(points)


def _circle_bbox(entity: Any) -> BBox:
    c = entity.dxf.center
    r = entity.dxf.radius
    return BBox(c.x - r, c.y - r, c.x + r, c.y + r)


def _arc_bbox(entity: Any) -> BBox:
    try:
        from ezdxf.math import arc_angle_span_rad

        center = entity.dxf.center
        radius = entity.dxf.radius
        start_angle = math.radians(entity.dxf.start_angle)
        end_angle = math.radians(entity.dxf.end_angle)
        span = arc_angle_span_rad(start_angle, end_angle)

        angles = [start_angle, end_angle]
        for candidate in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
            if _angle_in_arc(candidate, start_angle, span):
                angles.append(candidate)

        xs = [center.x + radius * math.cos(a) for a in angles]
        ys = [center.y + radius * math.sin(a) for a in angles]
        return BBox(min(xs), min(ys), max(xs), max(ys))
    except Exception:
        return _circle_bbox(entity)


def _angle_in_arc(angle: float, start: float, span: float) -> bool:
    a = angle % (2 * math.pi)
    s = start % (2 * math.pi)
    e = (s + span) % (2 * math.pi)
    if span >= 2 * math.pi - 1e-9:
        return True
    if s <= e:
        return s <= a <= e
    return a >= s or a <= e


def _ellipse_bbox(entity: Any) -> BBox:
    try:
        from ezdxf.math import ConstructionEllipse

        ellipse = ConstructionEllipse(entity)
        points = [ellipse.point(a) for a in range(0, 360, 15)]
        xs = [p.x for p in points]
        ys = [p.y for p in points]
        return BBox(min(xs), min(ys), max(xs), max(ys))
    except Exception:
        c = entity.dxf.center
        major = entity.dxf.major_axis
        ratio = entity.dxf.ratio
        r_major = math.hypot(major.x, major.y)
        r_minor = r_major * ratio
        r = max(r_major, r_minor)
        return BBox(c.x - r, c.y - r, c.x + r, c.y + r)


def _text_bbox(entity: Any) -> Optional[BBox]:
    try:
        from ezdxf import bbox as ezdxf_bbox

        ext = ezdxf_bbox.extents([entity])
        if ext.has_data:
            return BBox(ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y)
    except Exception:
        pass
    insert = entity.dxf.insert
    height = getattr(entity.dxf, "height", 2.5)
    text_len = len(getattr(entity.dxf, "text", "")) or 1
    return BBox(insert.x, insert.y, insert.x + text_len * height * 0.6, insert.y + height)


def _mtext_bbox(entity: Any) -> Optional[BBox]:
    try:
        from ezdxf import bbox as ezdxf_bbox

        ext = ezdxf_bbox.extents([entity])
        if ext.has_data:
            return BBox(ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y)
    except Exception:
        pass
    insert = entity.dxf.insert
    char_height = getattr(entity.dxf, "char_height", 2.5)
    width = getattr(entity.dxf, "width", 0) or char_height * 10
    return BBox(insert.x, insert.y, insert.x + width, insert.y + char_height * 3)


def _insert_bbox(entity: Any, doc: Any) -> Optional[BBox]:
    try:
        from ezdxf import bbox as ezdxf_bbox

        ext = ezdxf_bbox.extents([entity])
        if ext.has_data:
            return BBox(ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y)
    except Exception:
        pass

    if doc is None:
        return None

    block_name = entity.dxf.name
    if block_name not in doc.blocks:
        return None

    block = doc.blocks.get(block_name)
    if block is None:
        return None

    child_boxes: list[BBox] = []
    for child in block:
        child_bbox = entity_bbox(child, doc)
        if child_bbox:
            child_boxes.append(_transform_bbox(child_bbox, entity))

    return BBox.union_of(child_boxes)


def _transform_bbox(bbox: BBox, insert: Any) -> BBox:
    """Apply INSERT transform (scale, rotation, translation) to a bbox."""
    import numpy as np

    try:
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
