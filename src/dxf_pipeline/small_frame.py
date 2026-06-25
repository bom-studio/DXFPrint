"""Small sheet frame detection helpers."""

from __future__ import annotations

from dataclasses import dataclass

from src.common.models import BBox, DetectionOptions, DXFEntityInfo, SheetCandidate
from src.dxf_pipeline.frame_layer_policy import validate_sheet_candidate
from src.dxf_pipeline.frame_size import (
    is_exempt_from_area_ratio,
    passes_large_frame_size_rules,
)

_CONTENT_ENTITY_TYPES = frozenset({
    "LINE",
    "LWPOLYLINE",
    "POLYLINE",
    "ARC",
    "CIRCLE",
    "TEXT",
    "MTEXT",
    "ELLIPSE",
})

_FRAME_LAYER_NAMES = frozenset({
    "FRAME",
    "BORDER",
    "BOX",
    "C-BOX",
    "SHEET",
    "FORM",
    "FORMAT",
    "TITLEBLOCK",
    "BORDER_FRAME",
    "C-FRAM",
})

_RECT_FRAME_MARKERS = ("LWPOLYLINE-rect", "POLYLINE-rect", "LINE-rect")


@dataclass
class SmallFrameEvaluation:
    keep: bool
    reason: str = ""
    score_bonus: float = 0.0


def extract_layer_name(debug_reason: str) -> str:
    lower = debug_reason.lower()
    if "layer=" not in lower:
        return ""
    return debug_reason.split("layer=")[-1].split()[0].strip().upper()


def is_rect_frame_candidate(candidate: SheetCandidate) -> bool:
    return any(marker in candidate.debug_reason for marker in _RECT_FRAME_MARKERS)


def has_frame_like_layer(candidate: SheetCandidate) -> bool:
    layer = extract_layer_name(candidate.debug_reason)
    if not layer:
        return False
    if layer in _FRAME_LAYER_NAMES:
        return True
    if "FRAME" in layer or "BORDER" in layer or "BOX" in layer or "SHEET" in layer:
        return True
    if layer == "FORMAT" or "FORMAT" in layer:
        return True
    return layer.startswith("C-")


def is_valid_aspect_ratio(bbox: BBox, max_ratio: float) -> bool:
    if bbox.width <= 0 or bbox.height <= 0:
        return False
    ratio = max(bbox.width / bbox.height, bbox.height / bbox.width)
    return ratio <= max_ratio


def count_content_entities(
    bbox: BBox,
    entity_infos: list[DXFEntityInfo],
) -> int:
    count = 0
    for info in entity_infos:
        if info.dxftype not in _CONTENT_ENTITY_TYPES:
            continue
        if info.bbox is None:
            continue
        cx, cy = info.bbox.center
        if bbox.x1 <= cx <= bbox.x2 and bbox.y1 <= cy <= bbox.y2:
            count += 1
    return count


def row_align_tolerance(overall_bbox: BBox | None, options: DetectionOptions) -> float:
    if options.small_frame_row_align_tolerance is not None:
        return options.small_frame_row_align_tolerance
    if overall_bbox and overall_bbox.height > 0:
        return max(
            overall_bbox.height * options.small_frame_row_align_tolerance_ratio,
            options.small_frame_row_align_tolerance_abs,
        )
    return options.small_frame_row_align_tolerance_abs


def horizontal_gap_tolerance(overall_bbox: BBox | None, options: DetectionOptions) -> float:
    base = options.sibling_gap_tolerance
    if overall_bbox and overall_bbox.width > 0:
        return max(
            base,
            overall_bbox.width * options.small_frame_row_align_tolerance_ratio,
            options.small_frame_row_align_tolerance_abs,
        )
    return max(base, options.small_frame_row_align_tolerance_abs)


def is_horizontally_adjacent(
    a: BBox,
    b: BBox,
    gap_tolerance: float,
) -> bool:
    gap_lr = min(abs(a.x2 - b.x1), abs(b.x2 - a.x1))
    return gap_lr <= gap_tolerance


def is_row_aligned_with_frame(
    candidate: SheetCandidate,
    reference: SheetCandidate,
    align_tolerance: float,
    gap_tolerance: float,
) -> bool:
    cb = candidate.bbox
    rb = reference.bbox
    c_cy = (cb.y1 + cb.y2) / 2
    r_cy = (rb.y1 + rb.y2) / 2
    y_match = (
        abs(cb.y1 - rb.y1) <= align_tolerance and abs(cb.y2 - rb.y2) <= align_tolerance
    ) or abs(c_cy - r_cy) <= align_tolerance
    return y_match and is_horizontally_adjacent(cb, rb, gap_tolerance)


def has_low_overlap_with_frames(
    candidate: SheetCandidate,
    frames: list[SheetCandidate],
    options: DetectionOptions,
) -> bool:
    if not frames:
        return True
    for other in frames:
        if other.id == candidate.id:
            continue
        inter = candidate.bbox.intersection_area(other.bbox)
        if inter <= 0:
            continue
        tol = options.selected_overlap_tolerance
        iw, ih = candidate.bbox.intersection_size(other.bbox)
        if iw <= tol and ih <= tol:
            continue
        iou = candidate.bbox.iou(other.bbox)
        if iou >= options.selected_overlap_iou_threshold:
            return False
        min_area = min(candidate.bbox.area, other.bbox.area)
        if min_area > 0 and inter / min_area >= options.selected_overlap_min_area_ratio:
            return False
    return True


def is_small_by_large_rules(
    candidate: SheetCandidate,
    overall_area: float,
    options: DetectionOptions,
    medians=None,
) -> bool:
    return not passes_large_frame_size_rules(candidate, overall_area, options, medians)


def evaluate_small_frame(
    candidate: SheetCandidate,
    reference_frames: list[SheetCandidate],
    entity_infos: list[DXFEntityInfo],
    overall_bbox: BBox | None,
    overall_area: float,
    options: DetectionOptions,
) -> SmallFrameEvaluation:
    bb = candidate.bbox

    keep, reason = validate_sheet_candidate(candidate, options)
    if not keep:
        return SmallFrameEvaluation(False, reason or "removed")

    if not is_rect_frame_candidate(candidate):
        return SmallFrameEvaluation(False, "removed_too_small_not_rect_frame")

    if bb.width < options.small_frame_min_width or bb.height < options.small_frame_min_height:
        return SmallFrameEvaluation(
            False,
            f"removed_too_small ({bb.width:.1f}x{bb.height:.1f})",
        )

    if not is_valid_aspect_ratio(bb, options.small_frame_max_aspect_ratio):
        return SmallFrameEvaluation(False, "removed_too_small_bad_aspect_ratio")

    if overall_area > 0 and not is_exempt_from_area_ratio(bb, None, options):
        ratio = bb.area / overall_area
        if ratio < options.min_frame_area_ratio_small:
            return SmallFrameEvaluation(
                False,
                f"removed_too_small_area_ratio ({ratio:.6f})",
            )

    layer_ok = has_frame_like_layer(candidate)
    content_count = count_content_entities(bb, entity_infos)
    has_content = content_count >= options.small_frame_entity_count_threshold

    if not has_low_overlap_with_frames(candidate, reference_frames, options):
        return SmallFrameEvaluation(False, "removed_by_overlap")

    align_tol = row_align_tolerance(overall_bbox, options)
    gap_tol = horizontal_gap_tolerance(overall_bbox, options)
    row_aligned = any(
        is_row_aligned_with_frame(candidate, ref, align_tol, gap_tol)
        for ref in reference_frames
        if ref.id != candidate.id
    )

    if not layer_ok and not has_content and not row_aligned:
        return SmallFrameEvaluation(False, "removed_too_small_not_aligned")

    reasons: list[str] = []
    score_bonus = 0.1

    if has_content:
        reasons.append(f"small_frame_kept_by_content_count={content_count}")
        score_bonus += 0.15
    if row_aligned:
        reasons.append("small_frame_kept_by_row_alignment")
        score_bonus += 0.2
    if layer_ok:
        reasons.append(f"small_frame_kept_layer={extract_layer_name(candidate.debug_reason)}")

    base = candidate.debug_reason
    extra = "; ".join(reasons)
    return SmallFrameEvaluation(
        keep=True,
        reason=f"{base}; {extra}" if extra else base,
        score_bonus=score_bonus,
    )
