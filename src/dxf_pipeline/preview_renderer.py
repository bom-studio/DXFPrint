"""Matplotlib-based DXF preview rendering."""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Arc as MplArc
from matplotlib.patches import Circle as MplCircle
from matplotlib.patches import Rectangle

from src.common.file_utils import ensure_dir
from src.common.models import BBox, DetectionResult, LoadedDXF, SheetCandidate, SheetStatus

logger = logging.getLogger("dxf_pdf_splitter")

DEFAULT_DPI = 150
FIG_SIZE = (16, 12)


def render_full_dxf_preview(loaded_dxf: LoadedDXF, output_path: Path) -> Path:
    """Render entire DXF to a PNG preview image."""
    output_path = Path(output_path)
    ensure_dir(output_path.parent)

    if loaded_dxf.document is None:
        raise RuntimeError("LoadedDXF has no document for rendering")

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=DEFAULT_DPI)
    ax.set_aspect("equal")
    ax.axis("off")

    msp = loaded_dxf.document.modelspace()
    rendered = 0
    for entity in msp:
        if _draw_entity(ax, entity):
            rendered += 1

    _set_axes_limits(ax, loaded_dxf.overall_bbox)
    fig.tight_layout(pad=0)
    fig.savefig(output_path, bbox_inches="tight", pad_inches=0.05, facecolor="white")
    plt.close(fig)

    logger.info("[preview] Saved full preview: %s (%d entities drawn)", output_path, rendered)
    loaded_dxf.preview_path = output_path
    return output_path


def render_detection_debug_preview(
    loaded_dxf: LoadedDXF,
    detection: DetectionResult,
    output_path: Path,
) -> Path:
    """Render DXF with frame detection overlays."""
    output_path = Path(output_path)
    ensure_dir(output_path.parent)

    if loaded_dxf.document is None:
        raise RuntimeError("LoadedDXF has no document for rendering")

    fig, ax = plt.subplots(figsize=FIG_SIZE, dpi=DEFAULT_DPI)
    ax.set_aspect("equal")
    ax.axis("off")

    msp = loaded_dxf.document.modelspace()
    for entity in msp:
        _draw_entity(ax, entity, color="#333333", linewidth=0.3)

    selected_num = 0
    for sheet in detection.sheets:
        if sheet.status == SheetStatus.SELECTED and sheet.is_final:
            selected_num += 1
            _draw_sheet_overlay(ax, sheet, selected_num, is_selected=True)
        else:
            _draw_sheet_overlay(ax, sheet, 0, is_selected=False)

    _set_axes_limits(ax, loaded_dxf.overall_bbox)
    fig.tight_layout(pad=0)
    fig.savefig(output_path, bbox_inches="tight", pad_inches=0.05, facecolor="white")
    plt.close(fig)

    logger.info("[preview] Saved detection debug preview: %s", output_path)
    return output_path


def _set_axes_limits(ax: Any, overall_bbox: Optional[BBox]) -> None:
    if overall_bbox is None:
        ax.autoscale()
        return
    margin_x = overall_bbox.width * 0.02 or 1.0
    margin_y = overall_bbox.height * 0.02 or 1.0
    ax.set_xlim(overall_bbox.x1 - margin_x, overall_bbox.x2 + margin_x)
    ax.set_ylim(overall_bbox.y1 - margin_y, overall_bbox.y2 + margin_y)


def _draw_entity(
    ax: Any,
    entity: Any,
    color: str = "black",
    linewidth: float = 0.5,
) -> bool:
    dxftype = entity.dxftype()
    try:
        if dxftype == "LINE":
            s, e = entity.dxf.start, entity.dxf.end
            ax.plot([s.x, e.x], [s.y, e.y], color=color, linewidth=linewidth)
            return True
        if dxftype == "LWPOLYLINE":
            pts = list(entity.get_points(format="xy"))
            if not pts:
                return False
            xs, ys = zip(*pts)
            closed = entity.closed
            if closed and len(pts) > 1:
                xs = list(xs) + [xs[0]]
                ys = list(ys) + [ys[0]]
            ax.plot(xs, ys, color=color, linewidth=linewidth)
            return True
        if dxftype == "POLYLINE":
            verts = list(entity.vertices)
            if not verts:
                return False
            xs = [v.dxf.location.x for v in verts]
            ys = [v.dxf.location.y for v in verts]
            if entity.is_closed and len(verts) > 1:
                xs.append(xs[0])
                ys.append(ys[0])
            ax.plot(xs, ys, color=color, linewidth=linewidth)
            return True
        if dxftype == "CIRCLE":
            c = entity.dxf.center
            circ = MplCircle(
                (c.x, c.y),
                entity.dxf.radius,
                fill=False,
                edgecolor=color,
                linewidth=linewidth,
            )
            ax.add_patch(circ)
            return True
        if dxftype == "ARC":
            c = entity.dxf.center
            r = entity.dxf.radius
            arc = MplArc(
                (c.x, c.y),
                2 * r,
                2 * r,
                angle=0,
                theta1=entity.dxf.start_angle,
                theta2=entity.dxf.end_angle,
                edgecolor=color,
                linewidth=linewidth,
                fill=False,
            )
            ax.add_patch(arc)
            return True
        if dxftype == "ELLIPSE":
            _draw_ellipse(ax, entity, color, linewidth)
            return True
        if dxftype in ("TEXT", "MTEXT"):
            insert = entity.dxf.insert
            ax.plot(insert.x, insert.y, "x", color=color, markersize=2)
            return True
        if dxftype == "INSERT":
            ins = entity.dxf.insert
            ax.plot(ins.x, ins.y, "+", color=color, markersize=3)
            return True
    except Exception as exc:
        logger.debug("Draw failed for %s: %s", dxftype, exc)
    return False


def _draw_ellipse(ax: Any, entity: Any, color: str, linewidth: float) -> None:
    try:
        from ezdxf.math import ConstructionEllipse

        ellipse = ConstructionEllipse(entity)
        pts = [ellipse.point(a) for a in range(0, 360, 5)]
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        ax.plot(xs, ys, color=color, linewidth=linewidth)
    except Exception:
        c = entity.dxf.center
        ax.plot(c.x, c.y, ".", color=color, markersize=2)


def _draw_sheet_overlay(
    ax: Any,
    sheet: SheetCandidate,
    number: int,
    is_selected: bool,
) -> None:
    bb = sheet.bbox
    w = bb.width
    h = bb.height

    if is_selected:
        color = "#00AA00"
        lw = 2.0
        rect = Rectangle(
            (bb.x1, bb.y1),
            w,
            h,
            linewidth=lw,
            edgecolor=color,
            facecolor="none",
        )
        ax.add_patch(rect)
        cx, cy = bb.center
        fontsize = max(8, min(w, h) * 0.05)
        ax.text(
            cx,
            cy,
            str(number),
            ha="center",
            va="center",
            fontsize=fontsize,
            fontweight="bold",
            color=color,
            bbox=dict(boxstyle="circle", facecolor="white", alpha=0.7, edgecolor=color),
        )
    else:
        color = "#CC4444"
        lw = 1.0
        rect = Rectangle(
            (bb.x1, bb.y1),
            w,
            h,
            linewidth=lw,
            edgecolor=color,
            facecolor="none",
            linestyle="--",
        )
        ax.add_patch(rect)
        reason = sheet.removed_reason or sheet.debug_reason or "removed"
        if len(reason) > 40:
            reason = reason[:37] + "..."
        ax.text(
            bb.x1,
            bb.y2,
            reason,
            ha="left",
            va="bottom",
            fontsize=6,
            color=color,
            alpha=0.8,
        )
