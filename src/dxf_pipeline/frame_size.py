"""Frame size evaluation: absolute thresholds, median-relative, and area ratio."""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from src.common.models import BBox, DetectionOptions, SheetCandidate, SheetStatus

FRAME_LAYER_KEYWORDS = frozenset({
    "FRAME",
    "BORDER",
    "BOX",
    "C-BOX",
    "SHEET",
    "FORM",
    "FORMAT",
    "TITLEBLOCK",
    "BORDER_FRAME",
})


@dataclass
class CandidateSizeMedians:
    median_width: float
    median_height: float

    @property
    def width_threshold(self) -> float:
        return 0.0

    def relative_thresholds(self, ratio: float) -> tuple[float, float]:
        return self.median_width * ratio, self.median_height * ratio


def compute_candidate_medians(
    candidates: list[SheetCandidate],
) -> CandidateSizeMedians | None:
    active = [c for c in candidates if c.status != SheetStatus.REMOVED]
    if len(active) < 2:
        return None
    widths = sorted(c.bbox.width for c in active)
    heights = sorted(c.bbox.height for c in active)
    return CandidateSizeMedians(
        median_width=statistics.median(widths),
        median_height=statistics.median(heights),
    )


def passes_absolute_frame_threshold(bb: BBox, options: DetectionOptions) -> bool:
    return (
        bb.width >= options.min_absolute_frame_width
        and bb.height >= options.min_absolute_frame_height
    )


def passes_median_relative_threshold(
    bb: BBox,
    medians: CandidateSizeMedians | None,
    options: DetectionOptions,
) -> bool:
    if medians is None:
        return False
    ratio = options.min_relative_to_median_size_ratio
    min_w = medians.median_width * ratio
    min_h = medians.median_height * ratio
    if min_w <= 0 or min_h <= 0:
        return False
    return bb.width >= min_w and bb.height >= min_h


def is_exempt_from_area_ratio(
    bb: BBox,
    medians: CandidateSizeMedians | None,
    options: DetectionOptions,
) -> bool:
    """Large enough in absolute or median-relative terms to skip area-ratio filter."""
    return passes_absolute_frame_threshold(bb, options) or passes_median_relative_threshold(
        bb, medians, options
    )


def format_area_ratio_removal_reason(
    bb: BBox,
    ratio: float,
    options: DetectionOptions,
    medians: CandidateSizeMedians | None,
) -> str:
    med_w, med_h = (0.0, 0.0)
    if medians is not None:
        med_w, med_h = medians.relative_thresholds(options.min_relative_to_median_size_ratio)
    return (
        f"area_ratio_too_small("
        f"ratio={ratio:.6f}, "
        f"width={bb.width:.1f}, "
        f"height={bb.height:.1f}, "
        f"abs_threshold=({options.min_absolute_frame_width:.0f},{options.min_absolute_frame_height:.0f}), "
        f"median_threshold=({med_w:.1f},{med_h:.1f}))"
    )


def evaluate_frame_size_rules(
    candidate: SheetCandidate,
    overall_area: float,
    medians: CandidateSizeMedians | None,
    options: DetectionOptions,
) -> tuple[bool, str | None]:
    """
    Return (keep, removal_reason).
    Frames meeting absolute or median-relative size skip area-ratio rejection.
    """
    bb = candidate.bbox

    if is_exempt_from_area_ratio(bb, medians, options):
        return True, None

    basic_ok = bb.width >= options.min_width and bb.height >= options.min_height
    legacy_abs_ok = (
        bb.width >= options.min_absolute_width
        and bb.height >= options.min_absolute_height
    )

    if not basic_ok and not legacy_abs_ok:
        return False, f"removed_too_small ({bb.width:.1f}x{bb.height:.1f})"

    if overall_area > 0:
        ratio = bb.area / overall_area
        if ratio < options.effective_large_area_ratio:
            return False, format_area_ratio_removal_reason(bb, ratio, options, medians)

    return True, None


def passes_large_frame_size_rules(
    candidate: SheetCandidate,
    overall_area: float,
    options: DetectionOptions,
    medians: CandidateSizeMedians | None = None,
) -> bool:
    keep, _ = evaluate_frame_size_rules(candidate, overall_area, medians, options)
    return keep
