"""Test absolute frame size exemption from area_ratio filter."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import ezdxf

from src.common.models import BBox, DetectionOptions, SheetCandidate, SheetStatus
from src.dxf_pipeline.frame_filters import filter_frame_candidates
from src.dxf_pipeline.frame_size import evaluate_frame_size_rules, compute_candidate_medians


def test_absolute_frame_exemption() -> None:
    overall_area = 500_000_000.0  # huge overall like real DXF
    options = DetectionOptions()

    # 8400 x 5940 frame — tiny area ratio but large absolute size
    frame = SheetCandidate(
        id=1,
        bbox=BBox(100000, 0, 108400, 5940),
        debug_reason="LWPOLYLINE-rect layer=FORMAT",
    )
    large = SheetCandidate(
        id=2,
        bbox=BBox(0, 0, 90000, 5940),
        debug_reason="LWPOLYLINE-rect layer=FRAME",
    )
    candidates = [large, frame]
    medians = compute_candidate_medians(candidates)

    keep, reason = evaluate_frame_size_rules(frame, overall_area, medians, options)
    assert keep, f"8400x5940 frame should be kept, got removed: {reason}"

    filtered = filter_frame_candidates(candidates, BBox(0, 0, 200000, 100000), options)
    selected = [c for c in filtered if c.status == SheetStatus.SELECTED]
    assert any(c.bbox.width > 8000 for c in selected), "large absolute frame should stay selected"
    print("absolute frame exemption test passed")


def create_format_frame_dxf(path: Path) -> None:
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    # Inflate overall bbox
    msp.add_lwpolyline(
        [(-50000, -50000), (200000, -50000), (200000, 50000), (-50000, 50000)],
        close=True,
        dxfattribs={"layer": "BORDER"},
    )
    msp.add_lwpolyline(
        [(0, 0), (90000, 0), (90000, 5940), (0, 5940)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    msp.add_lwpolyline(
        [(92000, 0), (100400, 0), (100400, 5940), (92000, 5940)],
        close=True,
        dxfattribs={"layer": "FORMAT"},
    )
    for i in range(10):
        msp.add_line((100 + i * 100, 100), (100 + i * 100, 5800), dxfattribs={"layer": "0"})
    doc.saveas(str(path))


if __name__ == "__main__":
    test_absolute_frame_exemption()
    out = _ROOT / "samples" / "test_absolute_frame.dxf"
    create_format_frame_dxf(out)
    print(f"Created {out}")
