"""Unit-style checks for selected-frame overlap resolution."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import ezdxf

from src.common.models import BBox, DetectionOptions, SheetCandidate, SheetStatus
from src.dxf_pipeline.frame_filters import filter_frame_candidates


def test_overlap_resolution() -> None:
    options = DetectionOptions()
    overall = BBox(0, 0, 500, 200)

    # Partial overlap (not full containment) — overlap filter should resolve
    frame_a = SheetCandidate(
        id=1,
        bbox=BBox(0, 0, 200, 150),
        score=1.0,
        debug_reason="LWPOLYLINE-rect layer=FRAME",
    )
    frame_b = SheetCandidate(
        id=2,
        bbox=BBox(100, 50, 300, 200),
        score=0.8,
        debug_reason="LINE-rect layer=0",
    )
    # Siblings side by side - should both stay selected
    left = SheetCandidate(
        id=3,
        bbox=BBox(0, 0, 200, 150),
        score=1.0,
        debug_reason="LWPOLYLINE-rect layer=FRAME",
    )
    right = SheetCandidate(
        id=4,
        bbox=BBox(210, 0, 410, 150),
        score=1.0,
        debug_reason="LWPOLYLINE-rect layer=FRAME",
    )

    result = filter_frame_candidates([frame_a, frame_b], overall, options)
    selected = [c for c in result if c.status == SheetStatus.SELECTED]
    removed = [c for c in result if c.status == SheetStatus.REMOVED]
    assert len(selected) == 1, f"expected 1 selected, got {len(selected)}"
    assert selected[0].id == 1
    assert any("removed_by_selected_overlap_with_sheet_1" in r.debug_reason for r in removed)

    result2 = filter_frame_candidates([left, right], overall, options)
    selected2 = [c for c in result2 if c.status == SheetStatus.SELECTED]
    assert len(selected2) == 2, f"expected 2 sibling frames, got {len(selected2)}"

    print("overlap resolution tests passed")


def create_overlapping_dxf(path: Path) -> None:
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (200, 0), (200, 150), (0, 150)], close=True, dxfattribs={"layer": "FRAME"})
    msp.add_lwpolyline([(20, 20), (180, 20), (180, 130), (20, 130)], close=True, dxfattribs={"layer": "0"})
    msp.add_lwpolyline([(210, 0), (410, 0), (410, 150), (210, 150)], close=True, dxfattribs={"layer": "FRAME"})
    doc.saveas(str(path))


if __name__ == "__main__":
    test_overlap_resolution()
    out = Path(__file__).resolve().parent.parent / "samples" / "test_overlap.dxf"
    out.parent.mkdir(parents=True, exist_ok=True)
    create_overlapping_dxf(out)
    print(f"Created {out}")
