"""Shared DXF entity rendering for preview and PDF export."""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from src.common.models import BBox

logger = logging.getLogger("dxf_pdf_splitter")

CoordTransform = Callable[[float, float], tuple[float, float]]

_LINE_TYPES = frozenset({"LINE", "LWPOLYLINE", "POLYLINE"})
_CURVE_TYPES = frozenset({"CIRCLE", "ARC", "ELLIPSE"})
_TEXT_TYPES = frozenset({"TEXT", "MTEXT"})
_SHX_FONT_PATTERN = re.compile(r"\.sh[xp]$|simplex|gdt|romans|txt|monotxt", re.I)
_CJK_PATTERN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


@dataclass
class RenderContext:
    skip_text: bool = False
    text_scale: float = 0.25
    min_font_size: float = 1.0
    max_font_size: float = 12.0
    sheet_bbox: BBox | None = None
    clip_bbox: BBox | None = None


@dataclass
class RenderStats:
    assigned_total: int = 0
    rendered_lines: int = 0
    rendered_curves: int = 0
    rendered_other: int = 0
    skipped_text: int = 0
    skipped_out_of_bbox: int = 0
    skipped_unsupported: int = 0

    @property
    def rendered_total(self) -> int:
        return self.rendered_lines + self.rendered_curves + self.rendered_other


def identity_transform(x: float, y: float) -> tuple[float, float]:
    return x, y


def rotate_cw90_around(x: float, y: float, cx: float, cy: float) -> tuple[float, float]:
    """Rotate point clockwise 90° around (cx, cy)."""
    dx, dy = x - cx, y - cy
    return cx + dy, cy - dx


def transform_bbox(bbox: BBox, transform: CoordTransform) -> BBox:
    corners = [
        transform(bbox.x1, bbox.y1),
        transform(bbox.x2, bbox.y1),
        transform(bbox.x2, bbox.y2),
        transform(bbox.x1, bbox.y2),
    ]
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    return BBox(min(xs), min(ys), max(xs), max(ys))


def setup_sheet_clip(ax: Any, clip_bbox: BBox) -> Rectangle:
    """Clip all artists to the sheet bbox so nothing outside the frame is visible."""
    clip_patch = Rectangle(
        (clip_bbox.x1, clip_bbox.y1),
        clip_bbox.width,
        clip_bbox.height,
        transform=ax.transData,
        visible=False,
    )
    ax.add_patch(clip_patch)
    ax.set_clip_path(clip_patch)
    return clip_patch


def compute_text_font_size(
    entity_height: float,
    sheet_height: float,
    text_scale: float,
    min_font_size: float,
    max_font_size: float,
) -> float:
    """Map DXF text height (drawing units) to matplotlib fontsize (points)."""
    if sheet_height <= 0:
        sheet_height = 1.0
    relative = entity_height / sheet_height
    font_size = relative * 100.0 * text_scale
    return max(min_font_size, min(max_font_size, font_size))


def draw_entity(
    ax: Any,
    entity: Any,
    doc: Any = None,
    color: str = "black",
    linewidth: float = 0.5,
    transform: CoordTransform = identity_transform,
    extra_rotation_deg: float = 0.0,
    render_ctx: RenderContext | None = None,
    stats: RenderStats | None = None,
    clip_patch: Any = None,
) -> bool:
    dxftype = entity.dxftype()

    if render_ctx and render_ctx.clip_bbox:
        if not _entity_intersects_clip(entity, render_ctx.clip_bbox, transform):
            if stats:
                stats.skipped_out_of_bbox += 1
            return False

    if dxftype in _TEXT_TYPES:
        skip_reason = _text_skip_reason(entity, render_ctx)
        if skip_reason:
            if stats:
                if skip_reason == "text_disabled":
                    stats.skipped_text += 1
                else:
                    stats.skipped_unsupported += 1
            return False

    try:
        drawn = False
        if dxftype == "LINE":
            drawn = _draw_line(ax, entity, color, linewidth, transform, clip_patch)
        elif dxftype == "LWPOLYLINE":
            drawn = _draw_lwpolyline(ax, entity, color, linewidth, transform, clip_patch)
        elif dxftype == "POLYLINE":
            drawn = _draw_polyline(ax, entity, color, linewidth, transform, clip_patch)
        elif dxftype == "CIRCLE":
            drawn = _draw_circle(ax, entity, color, linewidth, transform, clip_patch)
        elif dxftype == "ARC":
            drawn = _draw_arc(ax, entity, color, linewidth, transform, extra_rotation_deg, clip_patch)
        elif dxftype == "ELLIPSE":
            drawn = _draw_ellipse(ax, entity, color, linewidth, transform, clip_patch)
        elif dxftype == "TEXT":
            drawn = _draw_text(
                ax, entity, color, transform, extra_rotation_deg, render_ctx, clip_patch
            )
        elif dxftype == "MTEXT":
            drawn = _draw_mtext(
                ax, entity, color, transform, extra_rotation_deg, render_ctx, clip_patch
            )
        elif dxftype == "INSERT" and doc is not None:
            drawn = _draw_insert(
                ax,
                entity,
                doc,
                color,
                linewidth,
                transform,
                extra_rotation_deg,
                render_ctx,
                stats,
                clip_patch,
            )

        if drawn and stats:
            if dxftype in _LINE_TYPES:
                stats.rendered_lines += 1
            elif dxftype in _CURVE_TYPES:
                stats.rendered_curves += 1
            elif dxftype in _TEXT_TYPES:
                stats.rendered_other += 1
        return drawn
    except Exception as exc:
        logger.debug("Draw failed for %s: %s", dxftype, exc)
    return False


def _apply_clip(artist: Any, clip_patch: Any) -> None:
    if clip_patch is not None:
        artist.set_clip_path(clip_patch)
    artist.set_clip_on(True)


def _draw_line(ax, entity, color, linewidth, transform, clip_patch) -> bool:
    s, e = entity.dxf.start, entity.dxf.end
    x1, y1 = transform(s.x, s.y)
    x2, y2 = transform(e.x, e.y)
    line, = ax.plot([x1, x2], [y1, y2], color=color, linewidth=linewidth, solid_capstyle="round")
    _apply_clip(line, clip_patch)
    return True


def _draw_lwpolyline(ax, entity, color, linewidth, transform, clip_patch) -> bool:
    pts = [transform(p[0], p[1]) for p in entity.get_points(format="xy")]
    if not pts:
        return False
    xs, ys = zip(*pts)
    if entity.closed and len(pts) > 1:
        xs = list(xs) + [xs[0]]
        ys = list(ys) + [ys[0]]
    line, = ax.plot(xs, ys, color=color, linewidth=linewidth)
    _apply_clip(line, clip_patch)
    return True


def _draw_polyline(ax, entity, color, linewidth, transform, clip_patch) -> bool:
    verts = list(entity.vertices)
    if not verts:
        return False
    pts = [transform(v.dxf.location.x, v.dxf.location.y) for v in verts]
    xs, ys = zip(*pts)
    if entity.is_closed and len(pts) > 1:
        xs = list(xs) + [xs[0]]
        ys = list(ys) + [ys[0]]
    line, = ax.plot(xs, ys, color=color, linewidth=linewidth)
    _apply_clip(line, clip_patch)
    return True


def _draw_circle(ax, entity, color, linewidth, transform, clip_patch) -> bool:
    c = entity.dxf.center
    r = entity.dxf.radius
    angles = range(0, 360, 5)
    pts = [
        transform(c.x + r * math.cos(math.radians(a)), c.y + r * math.sin(math.radians(a)))
        for a in angles
    ]
    xs, ys = zip(*pts)
    line, = ax.plot(xs, ys, color=color, linewidth=linewidth)
    _apply_clip(line, clip_patch)
    return True


def _draw_arc(ax, entity, color, linewidth, transform, extra_rotation_deg, clip_patch) -> bool:
    c = entity.dxf.center
    r = entity.dxf.radius
    start = entity.dxf.start_angle + extra_rotation_deg
    end = entity.dxf.end_angle + extra_rotation_deg
    span = end - start
    if span < 0:
        span += 360
    steps = max(12, int(span / 5))
    pts = []
    for i in range(steps + 1):
        a = math.radians(start + span * i / steps)
        pts.append(transform(c.x + r * math.cos(a), c.y + r * math.sin(a)))
    xs, ys = zip(*pts)
    line, = ax.plot(xs, ys, color=color, linewidth=linewidth)
    _apply_clip(line, clip_patch)
    return True


def _draw_ellipse(ax, entity, color, linewidth, transform, clip_patch) -> bool:
    try:
        from ezdxf.math import ConstructionEllipse

        ellipse = ConstructionEllipse(entity)
        pts = [transform(ellipse.point(a).x, ellipse.point(a).y) for a in range(0, 360, 5)]
        xs, ys = zip(*pts)
        line, = ax.plot(xs, ys, color=color, linewidth=linewidth)
        _apply_clip(line, clip_patch)
        return True
    except Exception:
        c = entity.dxf.center
        x, y = transform(c.x, c.y)
        marker = ax.plot(x, y, ".", color=color, markersize=1)[0]
        _apply_clip(marker, clip_patch)
        return True


def _text_skip_reason(entity: Any, render_ctx: RenderContext | None) -> str | None:
    if render_ctx is None:
        return None
    if render_ctx.skip_text:
        return "text_disabled"

    text = _entity_plain_text(entity)
    style = _entity_text_style(entity)

    if _is_shx_style(style):
        logger.warning("[pdf] skipping TEXT/MTEXT with unsupported SHX font style=%s", style)
        return "unsupported_font"

    if _CJK_PATTERN.search(text):
        logger.warning(
            "[pdf] skipping TEXT/MTEXT with unsupported CJK font (style=%s)",
            style or "unknown",
        )
        return "unsupported_font"

    return None


def _entity_plain_text(entity: Any) -> str:
    if entity.dxftype() == "MTEXT":
        try:
            return entity.plain_text() or ""
        except Exception:
            pass
    return getattr(entity.dxf, "text", "") or ""


def _entity_text_style(entity: Any) -> str:
    return str(getattr(entity.dxf, "style", "") or "")


def _is_shx_style(style: str) -> bool:
    if not style:
        return False
    return bool(_SHX_FONT_PATTERN.search(style))


def _draw_text(
    ax,
    entity,
    color,
    transform,
    extra_rotation_deg,
    render_ctx: RenderContext | None,
    clip_patch,
) -> bool:
    insert = entity.dxf.insert
    x, y = transform(insert.x, insert.y)
    text = getattr(entity.dxf, "text", "") or ""
    height = float(getattr(entity.dxf, "height", 2.5) or 2.5)
    rotation = getattr(entity.dxf, "rotation", 0) + extra_rotation_deg
    font_size = _resolve_font_size(height, render_ctx)
    artist = ax.text(
        x,
        y,
        text,
        fontsize=font_size,
        color=color,
        rotation=rotation,
        va="bottom",
        ha="left",
    )
    _apply_clip(artist, clip_patch)
    return True


def _draw_mtext(
    ax,
    entity,
    color,
    transform,
    extra_rotation_deg,
    render_ctx: RenderContext | None,
    clip_patch,
) -> bool:
    insert = entity.dxf.insert
    x, y = transform(insert.x, insert.y)
    text = _entity_plain_text(entity)
    height = float(getattr(entity.dxf, "char_height", 2.5) or 2.5)
    rotation = getattr(entity.dxf, "rotation", 0) + extra_rotation_deg
    font_size = _resolve_font_size(height, render_ctx)
    artist = ax.text(
        x,
        y,
        text,
        fontsize=font_size,
        color=color,
        rotation=rotation,
        va="bottom",
        ha="left",
    )
    _apply_clip(artist, clip_patch)
    return True


def _resolve_font_size(entity_height: float, render_ctx: RenderContext | None) -> float:
    if render_ctx is None or render_ctx.sheet_bbox is None:
        return max(1.0, min(12.0, entity_height * 0.25))
    return compute_text_font_size(
        entity_height,
        render_ctx.sheet_bbox.height,
        render_ctx.text_scale,
        render_ctx.min_font_size,
        render_ctx.max_font_size,
    )


def _draw_insert(
    ax,
    entity,
    doc,
    color,
    linewidth,
    transform,
    extra_rotation_deg,
    render_ctx,
    stats,
    clip_patch,
) -> bool:
    block_name = entity.dxf.name
    if block_name not in doc.blocks:
        return False
    block = doc.blocks.get(block_name)
    if block is None:
        return False

    composed: CoordTransform = transform
    try:
        import numpy as np

        m = entity.matrix44()

        def insert_transform(x: float, y: float) -> tuple[float, float]:
            p = m @ np.array([x, y, 0, 1])
            return composed(float(p[0]), float(p[1]))

        inner_transform = insert_transform
    except Exception:
        ins = entity.dxf.insert
        sx = getattr(entity.dxf, "xscale", 1) or 1
        sy = getattr(entity.dxf, "yscale", 1) or 1

        def insert_transform(x: float, y: float) -> tuple[float, float]:
            return composed(ins.x + x * sx, ins.y + y * sy)

        inner_transform = insert_transform

    drawn = False
    for child in block:
        if draw_entity(
            ax,
            child,
            doc,
            color=color,
            linewidth=linewidth,
            transform=inner_transform,
            extra_rotation_deg=extra_rotation_deg,
            render_ctx=render_ctx,
            stats=stats,
            clip_patch=clip_patch,
        ):
            drawn = True
    return drawn


def _entity_intersects_clip(
    entity: Any,
    clip_bbox: BBox,
    transform: CoordTransform,
) -> bool:
    dxftype = entity.dxftype()
    if dxftype in _TEXT_TYPES:
        try:
            ins = entity.dxf.insert
            x, y = transform(ins.x, ins.y)
            return clip_bbox.contains_point(x, y)
        except Exception:
            return True

    if dxftype == "LINE":
        try:
            s, e = entity.dxf.start, entity.dxf.end
            p1 = transform(s.x, s.y)
            p2 = transform(e.x, e.y)
            seg = BBox(min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1]))
            return seg.intersection_area(clip_bbox) > 0
        except Exception:
            return True

    if dxftype in ("CIRCLE", "ARC"):
        try:
            c = entity.dxf.center
            cx, cy = transform(c.x, c.y)
            r = float(entity.dxf.radius)
            circle_box = BBox(cx - r, cy - r, cx + r, cy + r)
            return circle_box.intersection_area(clip_bbox) > 0
        except Exception:
            return True

    if dxftype == "INSERT":
        return True

    return True


def set_axes_for_bbox(ax: Any, bbox: BBox, margin: float = 0.0) -> None:
    ax.set_aspect("equal")
    ax.axis("off")
    mx = margin if margin > 0 else bbox.width * 0.01 or 1.0
    my = margin if margin > 0 else bbox.height * 0.01 or 1.0
    ax.set_xlim(bbox.x1 - mx, bbox.x2 + mx)
    ax.set_ylim(bbox.y1 - my, bbox.y2 + my)
