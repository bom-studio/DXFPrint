"""Tests for layer blocklist and sheet absolute size filtering."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.common.models import BBox, DetectionOptions, SheetCandidate, SheetStatus
from src.dxf_pipeline.frame_filters import filter_frame_candidates
from src.dxf_pipeline.frame_layer_policy import validate_sheet_candidate


def test_strut_blocked() -> None:
    options = DetectionOptions()
    c = SheetCandidate(
        id=1,
        bbox=BBox(2600000, 0, 2600900, 300),
        debug_reason="LWPOLYLINE-rect layer=STRUT",
    )
    keep, reason = validate_sheet_candidate(c, options)
    assert not keep
    assert "removed_by_layer_blocklist_STRUT" in reason
    assert "width=900" in reason
    print("STRUT blocklist test passed:", reason)


def test_small_absolute_removed() -> None:
    options = DetectionOptions()
    c = SheetCandidate(
        id=1,
        bbox=BBox(0, 0, 900, 300),
        debug_reason="LWPOLYLINE-rect layer=0",
    )
    keep, reason = validate_sheet_candidate(c, options)
    assert not keep
    assert "removed_too_small_absolute" in reason
    print("small absolute test passed:", reason)


def test_large_format_kept() -> None:
    options = DetectionOptions()
    c = SheetCandidate(
        id=1,
        bbox=BBox(92000, 0, 100400, 5940),
        debug_reason="LWPOLYLINE-rect layer=FORMAT",
    )
    keep, _ = validate_sheet_candidate(c, options)
    assert keep
    print("large FORMAT test passed")


def test_filter_pipeline() -> None:
    options = DetectionOptions()
    overall = BBox(-400000, 0, 1000000, 10000)
    candidates = [
        SheetCandidate(1, BBox(0, 0, 90000, 5940), debug_reason="LWPOLYLINE-rect layer=FRAME"),
        SheetCandidate(2, BBox(92000, 0, 100400, 5940), debug_reason="LWPOLYLINE-rect layer=FORMAT"),
        SheetCandidate(3, BBox(2600000, 0, 2600900, 300), debug_reason="LWPOLYLINE-rect layer=STRUT"),
        SheetCandidate(4, BBox(100, 100, 1000, 400), debug_reason="LWPOLYLINE-rect layer=STRUT"),
    ]
    result = filter_frame_candidates(candidates, overall, options)
    final = [c for c in result if c.status == SheetStatus.SELECTED and c.is_final]
    assert len(final) == 2, f"expected 2 sheets, got {len(final)}"
    assert all("STRUT" not in c.debug_reason for c in final)
    print(f"pipeline test passed: {len(final)} final sheets")


if __name__ == "__main__":
    test_strut_blocked()
    test_small_absolute_removed()
    test_large_format_kept()
    test_filter_pipeline()
