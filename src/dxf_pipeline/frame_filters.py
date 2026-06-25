"""Filter frame candidates to keep real sheet borders."""

from __future__ import annotations

import logging
from copy import deepcopy

from src.common.models import BBox, DetectionOptions, DXFEntityInfo, SheetCandidate, SheetStatus
from src.dxf_pipeline.frame_size import (
    compute_candidate_medians,
    evaluate_frame_size_rules,
    is_exempt_from_area_ratio,
    passes_large_frame_size_rules,
)
from src.dxf_pipeline.frame_cluster import filter_outlier_clusters
from src.dxf_pipeline.frame_layer_policy import validate_sheet_candidate
from src.dxf_pipeline.frame_normalize import (
    enforce_final_sheet_requirements,
    log_detection_summary,
    normalize_final_selected_sheets,
)
from src.dxf_pipeline.small_frame import (
    evaluate_small_frame,
    is_rect_frame_candidate,
    is_small_by_large_rules,
)

logger = logging.getLogger("dxf_pdf_splitter")


def filter_frame_candidates(
    candidates: list[SheetCandidate],
    overall_bbox: BBox | None,
    options: DetectionOptions,
    entity_infos: list[DXFEntityInfo] | None = None,
) -> list[SheetCandidate]:
    """Apply size, wrapper, IoU, and containment filters while preserving siblings."""
    if not candidates:
        return []

    working = [deepcopy(c) for c in candidates]
    overall_area = overall_bbox.area if overall_bbox else 0.0
    entities = entity_infos or []
    medians = compute_candidate_medians(working)

    working = _filter_non_sheet_candidates(working, options)
    working = _filter_too_small(working, overall_area, options, medians)
    pending_small = _collect_pending_small_frames(working, overall_area, options, medians)
    working = _filter_wrapper_boxes(working, overall_area, options)
    if options.detect_small_frames and pending_small:
        working = _promote_small_frames(
            working, pending_small, overall_area, overall_bbox, entities, options, medians
        )
    working = _filter_iou_duplicates(working, options)
    working = _filter_containment(working, options)
    working = _resolve_selected_overlaps(working, overall_area, options)
    working = filter_outlier_clusters(working, options)
    working = enforce_final_sheet_requirements(working, options)
    working = normalize_final_selected_sheets(working, overall_area, options)

    selected = [c for c in working if c.status == SheetStatus.SELECTED and c.is_final]
    removed = [c for c in working if c.status == SheetStatus.REMOVED]
    logger.info(
        "[filter] Final selected: %d, Removed: %d",
        len(selected),
        len(removed),
    )
    return working


def _mark_removed(sheet: SheetCandidate, reason: str) -> None:
    sheet.status = SheetStatus.REMOVED
    sheet.is_final = False
    sheet.removed_reason = reason


def _filter_non_sheet_candidates(
    candidates: list[SheetCandidate],
    options: DetectionOptions,
) -> list[SheetCandidate]:
    """Remove blocklisted layers and sub-minimum part rectangles."""
    for candidate in candidates:
        if candidate.status == SheetStatus.REMOVED:
            continue
        keep, reason = validate_sheet_candidate(candidate, options)
        if not keep and reason:
            _mark_removed(candidate, reason)
            logger.debug("[filter] %s", reason)
    return candidates


def _filter_too_small(
    candidates: list[SheetCandidate],
    overall_area: float,
    options: DetectionOptions,
    medians,
) -> list[SheetCandidate]:
    for c in candidates:
        if c.status == SheetStatus.REMOVED:
            continue

        keep, reason = evaluate_frame_size_rules(c, overall_area, medians, options)
        if keep:
            continue

        if options.detect_small_frames and is_rect_frame_candidate(c):
            continue

        if reason:
            _mark_removed(c, reason)
        else:
            _mark_removed(c, "removed_too_small")

    return candidates


def _collect_pending_small_frames(
    candidates: list[SheetCandidate],
    overall_area: float,
    options: DetectionOptions,
    medians,
) -> list[SheetCandidate]:
    if not options.detect_small_frames:
        return []
    pending: list[SheetCandidate] = []
    for c in candidates:
        if c.status == SheetStatus.REMOVED:
            continue
        if not is_rect_frame_candidate(c):
            continue
        if passes_large_frame_size_rules(c, overall_area, options, medians):
            continue
        pending.append(c)
    return pending


def _promote_small_frames(
    candidates: list[SheetCandidate],
    pending_small: list[SheetCandidate],
    overall_area: float,
    overall_bbox: BBox | None,
    entity_infos: list[DXFEntityInfo],
    options: DetectionOptions,
    medians,
) -> list[SheetCandidate]:
    reference_frames = [
        c
        for c in candidates
        if c.status == SheetStatus.SELECTED
        and not is_small_by_large_rules(c, overall_area, options, medians)
    ]

    kept_small: list[SheetCandidate] = []

    for c in pending_small:
        if c.status == SheetStatus.REMOVED:
            continue
        refs = reference_frames + kept_small
        result = evaluate_small_frame(
            c, refs, entity_infos, overall_bbox, overall_area, options
        )
        if result.keep:
            c.score += result.score_bonus
            c.debug_reason = result.reason
            kept_small.append(c)
            logger.info(
                "[filter] Small frame kept id=%d: %s",
                c.id,
                result.reason,
            )
        else:
            _mark_removed(c, result.reason)

    return candidates


def _filter_wrapper_boxes(
    candidates: list[SheetCandidate],
    overall_area: float,
    options: DetectionOptions,
) -> list[SheetCandidate]:
    for c in candidates:
        if c.status == SheetStatus.REMOVED:
            continue
        if overall_area <= 0:
            continue
        ratio = c.bbox.area / overall_area
        if ratio >= options.max_frame_area_ratio:
            _mark_removed(c, f"wrapper_box (area_ratio={ratio:.4f})")
    return candidates


def _filter_iou_duplicates(
    candidates: list[SheetCandidate],
    options: DetectionOptions,
) -> list[SheetCandidate]:
    active = [c for c in candidates if c.status == SheetStatus.SELECTED]
    active.sort(key=lambda c: c.bbox.area, reverse=True)

    kept: list[SheetCandidate] = []
    for c in active:
        duplicate = False
        for k in kept:
            if c.bbox.iou(k.bbox) >= options.iou_threshold:
                _mark_removed(c, f"iou_duplicate with id={k.id}")
                duplicate = True
                break
        if not duplicate:
            kept.append(c)
    return candidates


def _filter_containment(
    candidates: list[SheetCandidate],
    options: DetectionOptions,
) -> list[SheetCandidate]:
    active = [c for c in candidates if c.status == SheetStatus.SELECTED]
    active.sort(key=lambda c: c.bbox.area, reverse=True)

    for i, outer in enumerate(active):
        if outer.status == SheetStatus.REMOVED:
            continue
        for inner in active[i + 1 :]:
            if inner.status == SheetStatus.REMOVED:
                continue
            if not outer.bbox.contains(inner.bbox, options.containment_threshold):
                continue
            if _are_siblings(inner.bbox, outer.bbox, active, options):
                continue
            _mark_removed(inner, f"contained_by id={outer.id}")

    return candidates


def _are_siblings(
    a: BBox,
    b: BBox,
    all_active: list[SheetCandidate],
    options: DetectionOptions,
) -> bool:
    """True if *a* and *b* are side-by-side sibling frames, not nested."""
    tol = options.sibling_alignment_tolerance
    gap = options.sibling_gap_tolerance
    ratio = options.sibling_size_similarity_ratio

    # Check horizontal siblings (left-right)
    if abs(a.y1 - b.y1) <= tol and abs(a.y2 - b.y2) <= tol:
        width_sim = min(a.width, b.width) / max(a.width, b.width) if max(a.width, b.width) > 0 else 0
        height_sim = min(a.height, b.height) / max(a.height, b.height) if max(a.height, b.height) > 0 else 0
        if width_sim >= ratio and height_sim >= ratio:
            gap_lr = min(abs(a.x2 - b.x1), abs(b.x2 - a.x1))
            if gap_lr <= gap and a.iou(b) < 0.01:
                return True

    # Check vertical siblings (top-bottom)
    if abs(a.x1 - b.x1) <= tol and abs(a.x2 - b.x2) <= tol:
        width_sim = min(a.width, b.width) / max(a.width, b.width) if max(a.width, b.width) > 0 else 0
        height_sim = min(a.height, b.height) / max(a.height, b.height) if max(a.height, b.height) > 0 else 0
        if width_sim >= ratio and height_sim >= ratio:
            gap_tb = min(abs(a.y2 - b.y1), abs(b.y2 - a.y1))
            if gap_tb <= gap and a.iou(b) < 0.01:
                return True

    return False


_FRAME_LAYER_NAMES = frozenset({
    "FRAME", "BORDER", "C-BOX", "BOX", "SHEET", "FORM", "FORMAT", "TITLEBLOCK", "BORDER_FRAME",
})


def _resolve_selected_overlaps(
    candidates: list[SheetCandidate],
    overall_area: float,
    options: DetectionOptions,
) -> list[SheetCandidate]:
    """Remove overlapping selected frames, keeping the higher-priority candidate."""
    changed = True
    while changed:
        changed = False
        active = [c for c in candidates if c.status == SheetStatus.SELECTED]
        for i in range(len(active)):
            for j in range(i + 1, len(active)):
                a, b = active[i], active[j]
                if a.status != SheetStatus.SELECTED or b.status != SheetStatus.SELECTED:
                    continue
                if not _has_meaningful_overlap(a.bbox, b.bbox, options):
                    continue
                winner, loser = _pick_overlap_winner(a, b, overall_area, options)
                _mark_removed(
                    loser,
                    f"removed_by_selected_overlap_with_sheet_{winner.id}",
                )
                changed = True
    return candidates


def _has_meaningful_overlap(a: BBox, b: BBox, options: DetectionOptions) -> bool:
    inter = a.intersection_area(b)
    if inter <= 0:
        return False

    tol = options.selected_overlap_tolerance
    iw, ih = a.intersection_size(b)
    if iw <= tol and ih <= tol:
        return False
    if inter <= tol * tol:
        return False

    iou = a.iou(b)
    if iou >= options.selected_overlap_iou_threshold:
        return True

    min_area = min(a.area, b.area)
    if min_area > 0 and inter / min_area >= options.selected_overlap_min_area_ratio:
        return True
    if a.area > 0 and inter / a.area >= options.selected_overlap_containment_ratio:
        return True
    if b.area > 0 and inter / b.area >= options.selected_overlap_containment_ratio:
        return True
    return False


def _extract_layer_name(debug_reason: str) -> str:
    lower = debug_reason.lower()
    if "layer=" not in lower:
        return ""
    return debug_reason.split("layer=")[-1].split()[0].strip().upper()


def _layer_priority(candidate: SheetCandidate) -> int:
    layer = _extract_layer_name(candidate.debug_reason)
    if layer in _FRAME_LAYER_NAMES:
        return 3
    if layer.startswith("C-") or "FRAME" in layer or "BORDER" in layer or "FORMAT" in layer:
        return 2
    return 0


def _polyline_priority(debug_reason: str) -> int:
    if "LWPOLYLINE-rect" in debug_reason:
        return 2
    if "POLYLINE-rect" in debug_reason:
        return 1
    if "LINE-rect" in debug_reason:
        return 0
    return 0


def _overlap_rank_key(
    candidate: SheetCandidate,
    overall_area: float,
    options: DetectionOptions,
) -> tuple:
    """Higher tuple values mean higher priority to keep as selected."""
    area_ratio = candidate.bbox.area / overall_area if overall_area > 0 else 0.0
    wrapper_penalty = 0.0
    if area_ratio >= options.max_frame_area_ratio * 0.8:
        wrapper_penalty = -area_ratio

    return (
        candidate.score,
        _layer_priority(candidate),
        _polyline_priority(candidate.debug_reason),
        wrapper_penalty,
        -candidate.bbox.area,
        -candidate.id,
    )


def _pick_overlap_winner(
    a: SheetCandidate,
    b: SheetCandidate,
    overall_area: float,
    options: DetectionOptions,
) -> tuple[SheetCandidate, SheetCandidate]:
    rank_a = _overlap_rank_key(a, overall_area, options)
    rank_b = _overlap_rank_key(b, overall_area, options)
    if rank_a > rank_b:
        return a, b
    if rank_b > rank_a:
        return b, a
    return (a, b) if a.id <= b.id else (b, a)
