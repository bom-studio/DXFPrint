"""Frame layer allowlist/blocklist and sheet-size validation."""

from __future__ import annotations

from src.common.models import BBox, DetectionOptions, SheetCandidate

ALLOW_LAYER_KEYWORDS = frozenset({
    "FRAME",
    "BORDER",
    "BOX",
    "C-BOX",
    "SHEET",
    "FORM",
    "FORMAT",
    "0",
})

BLOCK_LAYER_KEYWORDS = frozenset({
    "STRUT",
    "REBAR",
    "BAR",
    "BOLT",
    "PART",
    "DETAIL_SYMBOL",
    "DIM",
    "TEXT",
    "HATCH",
    "LEADER",
})


def extract_layer_name(debug_reason: str) -> str:
    lower = debug_reason.lower()
    if "layer=" not in lower:
        return ""
    return debug_reason.split("layer=")[-1].split()[0].strip().upper()


def candidate_layer(candidate: SheetCandidate) -> str:
    return extract_layer_name(candidate.debug_reason)


def is_layer_blocked(layer: str) -> bool:
    if not layer:
        return False
    upper = layer.upper()
    for keyword in BLOCK_LAYER_KEYWORDS:
        if upper == keyword or keyword in upper:
            return True
    return False


def is_layer_allowed(layer: str) -> bool:
    if not layer:
        return False
    upper = layer.upper()
    if upper in ALLOW_LAYER_KEYWORDS:
        return True
    for keyword in ALLOW_LAYER_KEYWORDS:
        if keyword in upper:
            return True
    return False


def min_sheet_area(options: DetectionOptions) -> float:
    return options.min_absolute_frame_width * options.min_absolute_frame_height


def passes_sheet_absolute_requirements(bb: BBox, options: DetectionOptions) -> bool:
    return (
        bb.width >= options.min_absolute_frame_width
        and bb.height >= options.min_absolute_frame_height
        and bb.area >= min_sheet_area(options)
    )


def format_size_suffix(bb: BBox) -> str:
    return f"width={bb.width:.0f},height={bb.height:.0f}"


def removal_reason_blocklist(layer: str, bb: BBox) -> str:
    key = layer.upper() if layer else "UNKNOWN"
    return f"removed_by_layer_blocklist_{key}({format_size_suffix(bb)})"


def removal_reason_too_small_absolute(bb: BBox, options: DetectionOptions) -> str:
    return (
        f"removed_too_small_absolute("
        f"{format_size_suffix(bb)},"
        f"min=({options.min_absolute_frame_width:.0f},{options.min_absolute_frame_height:.0f}))"
    )


def validate_sheet_candidate(
    candidate: SheetCandidate,
    options: DetectionOptions,
) -> tuple[bool, str | None]:
    """Return (keep, removal_reason). Hard rules for real drawing sheets."""
    layer = candidate_layer(candidate)
    bb = candidate.bbox

    if is_layer_blocked(layer):
        return False, removal_reason_blocklist(layer, bb)

    if not passes_sheet_absolute_requirements(bb, options):
        return False, removal_reason_too_small_absolute(bb, options)

    return True, None
