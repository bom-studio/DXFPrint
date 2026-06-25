"""Final selected sheet normalization after frame filtering."""

from __future__ import annotations

import logging

from src.common.models import DetectionOptions, SheetCandidate, SheetStatus
from src.dxf_pipeline.frame_layer_policy import validate_sheet_candidate

logger = logging.getLogger("dxf_pdf_splitter")

_FRAME_LAYER_NAMES = frozenset({
    "FRAME", "BORDER", "C-BOX", "BOX", "SHEET", "FORM", "FORMAT", "TITLEBLOCK", "BORDER_FRAME",
})


def enforce_final_sheet_requirements(
    candidates: list[SheetCandidate],
    options: DetectionOptions,
) -> list[SheetCandidate]:
    """Last-pass validation before normalize: only real sheet-sized frames remain selected."""
    for candidate in candidates:
        if candidate.status != SheetStatus.SELECTED:
            continue
        keep, reason = validate_sheet_candidate(candidate, options)
        if not keep and reason:
            candidate.status = SheetStatus.REMOVED
            candidate.is_final = False
            candidate.removed_reason = reason
            logger.debug("[filter] final reject: %s", reason)
    return candidates


def normalize_final_selected_sheets(
    candidates: list[SheetCandidate],
    overall_area: float,
    options: DetectionOptions,
) -> list[SheetCandidate]:
    """
    Keep only non-overlapping final frames as exportable selected sheets.

    All other candidates are marked removed with is_final=False.
    """
    pre_selected = [c for c in candidates if c.status == SheetStatus.SELECTED]

    ranked = sorted(
        pre_selected,
        key=lambda c: _overlap_rank_key(c, overall_area, options),
        reverse=True,
    )

    final_kept: list[SheetCandidate] = []
    for candidate in ranked:
        if any(
            _has_meaningful_overlap(candidate.bbox, kept.bbox, options)
            for kept in final_kept
        ):
            continue
        final_kept.append(candidate)

    final_set = {id(c) for c in final_kept}

    for sheet in candidates:
        if id(sheet) in final_set:
            sheet.status = SheetStatus.SELECTED
            sheet.is_final = True
            sheet.removed_reason = ""
        else:
            if sheet.status == SheetStatus.SELECTED:
                sheet.removed_reason = "demoted_by_normalize_final_overlap"
            elif not sheet.removed_reason:
                sheet.removed_reason = sheet.debug_reason or "removed_by_filter"
            sheet.status = SheetStatus.REMOVED
            sheet.is_final = False

    final_kept.sort(key=lambda s: (-s.bbox.y1, s.bbox.x1))
    for index, sheet in enumerate(final_kept, start=1):
        sheet.id = index

    return candidates


def log_detection_summary(raw_count: int, candidates: list[SheetCandidate]) -> None:
    removed = [c for c in candidates if c.status == SheetStatus.REMOVED]
    final = [c for c in candidates if c.status == SheetStatus.SELECTED and c.is_final]
    exportable = final

    logger.info("[detect] raw candidates: %d", raw_count)
    logger.info("[detect] removed candidates: %d", len(removed))
    logger.info("[detect] final selected sheets: %d", len(final))
    logger.info("[detect] green overlay boxes: %d", len(final))
    logger.info("[detect] exportable sheets: %d", len(exportable))

    if len(final) != len(exportable):
        logger.warning(
            "[detect] count mismatch: final=%d exportable=%d",
            len(final),
            len(exportable),
        )


def is_exportable_sheet(sheet: SheetCandidate) -> bool:
    return sheet.status == SheetStatus.SELECTED and sheet.is_final


def _has_meaningful_overlap(a, b, options: DetectionOptions) -> bool:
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
