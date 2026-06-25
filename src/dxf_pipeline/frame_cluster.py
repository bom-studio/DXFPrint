"""Remove frame candidates far from the main drawing sheet cluster."""

from __future__ import annotations

import statistics

from src.common.models import DetectionOptions, SheetCandidate, SheetStatus
from src.dxf_pipeline.frame_layer_policy import (
    format_size_suffix,
    passes_sheet_absolute_requirements,
)


def filter_outlier_clusters(
    candidates: list[SheetCandidate],
    options: DetectionOptions,
) -> list[SheetCandidate]:
    active = [c for c in candidates if c.status == SheetStatus.SELECTED]
    if len(active) < 2:
        return candidates

    large = [c for c in active if passes_sheet_absolute_requirements(c.bbox, options)]
    if not large:
        large = sorted(active, key=lambda c: c.bbox.area, reverse=True)[
            : max(1, len(active) // 3)
        ]

    xs = [c.bbox.center[0] for c in large]
    ys = [c.bbox.center[1] for c in large]
    x1, x2 = min(xs), max(xs)
    y1, y2 = min(ys), max(ys)
    span = max(x2 - x1, y2 - y1, options.cluster_outlier_min_span)
    margin = span * options.cluster_outlier_margin_ratio
    main_cx = (x1 + x2) / 2
    main_cy = (y1 + y2) / 2

    large_areas = [c.bbox.area for c in large]
    median_large_area = statistics.median(large_areas) if large_areas else 0.0

    for candidate in active:
        bb = candidate.bbox
        cx, cy = bb.center

        if passes_sheet_absolute_requirements(bb, options):
            if median_large_area <= 0 or bb.area >= median_large_area * options.cluster_large_area_ratio:
                continue

        inside = (
            x1 - margin <= cx <= x2 + margin
            and y1 - margin <= cy <= y2 + margin
        )
        if inside:
            continue

        candidate.status = SheetStatus.REMOVED
        candidate.is_final = False
        candidate.removed_reason = (
            f"removed_outlier_cluster("
            f"center=({cx:.1f},{cy:.1f}),"
            f"main=({main_cx:.1f},{main_cy:.1f}),"
            f"{format_size_suffix(bb)})"
        )

    return candidates
