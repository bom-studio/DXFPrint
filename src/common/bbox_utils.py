"""Geometry helpers for bbox and rectangle detection."""

from __future__ import annotations

import math
from typing import Optional

from src.common.models import BBox


def points_bbox(points: list[tuple[float, float]]) -> Optional[BBox]:
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return BBox(min(xs), min(ys), max(xs), max(ys))


def is_axis_aligned_rectangle(
    points: list[tuple[float, float]],
    angle_tolerance: float = 2.0,
    min_edge_length: float = 10.0,
) -> Optional[BBox]:
    """Return bbox if *points* form a closed axis-aligned rectangle."""
    if len(points) < 4:
        return None

    # Remove duplicate closing point
    pts = list(points)
    if len(pts) >= 2 and _dist(pts[0], pts[-1]) < 1e-6:
        pts = pts[:-1]

    if len(pts) != 4:
        return None

    # Check all edges are axis-aligned
    edges: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for i in range(4):
        p1 = pts[i]
        p2 = pts[(i + 1) % 4]
        dx = abs(p2[0] - p1[0])
        dy = abs(p2[1] - p1[1])
        if dx < 1e-9 and dy < 1e-9:
            return None
        if dx > 1e-9 and dy > 1e-9:
            return None  # not axis-aligned
        length = math.hypot(dx, dy)
        if length < min_edge_length:
            return None
        edges.append((p1, p2))

    bbox = points_bbox(pts)
    if bbox is None or bbox.width < min_edge_length or bbox.height < min_edge_length:
        return None
    return bbox


def _dist(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])


def find_rectangle_from_lines(
    lines: list[tuple[tuple[float, float], tuple[float, float]]],
    tolerance: float = 2.0,
    min_edge_length: float = 10.0,
) -> Optional[BBox]:
    """Find axis-aligned rectangle formed by 4 LINE segments."""
    if len(lines) < 4:
        return None

    h_lines: list[tuple[float, float, float]] = []  # y, x_start, x_end
    v_lines: list[tuple[float, float, float]] = []  # x, y_start, y_end

    for (x1, y1), (x2, y2) in lines:
        if abs(y1 - y2) <= tolerance:
            y = (y1 + y2) / 2
            h_lines.append((y, min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) <= tolerance:
            x = (x1 + x2) / 2
            v_lines.append((x, min(y1, y2), max(y1, y2)))

    if len(h_lines) < 2 or len(v_lines) < 2:
        return None

    # Cluster horizontal lines by y
    h_clusters = _cluster_by_value(h_lines, key=0, tolerance=tolerance)
    v_clusters = _cluster_by_value(v_lines, key=0, tolerance=tolerance)

    if len(h_clusters) < 2 or len(v_clusters) < 2:
        return None

    # Take outermost clusters
    h_ys = sorted([sum(c[0] for c in cl) / len(cl) for cl in h_clusters])
    v_xs = sorted([sum(c[0] for c in cl) / len(cl) for cl in v_clusters])

    y1, y2 = h_ys[0], h_ys[-1]
    x1, x2 = v_xs[0], v_xs[-1]

    if x2 - x1 < min_edge_length or y2 - y1 < min_edge_length:
        return None

    return BBox(x1, y1, x2, y2)


def _cluster_by_value(
    items: list[tuple[float, float, float]],
    key: int,
    tolerance: float,
) -> list[list[tuple[float, float, float]]]:
    if not items:
        return []
    sorted_items = sorted(items, key=lambda t: t[key])
    clusters: list[list[tuple[float, float, float]]] = [[sorted_items[0]]]
    for item in sorted_items[1:]:
        if abs(item[key] - clusters[-1][0][key]) <= tolerance:
            clusters[-1].append(item)
        else:
            clusters.append([item])
    return clusters
