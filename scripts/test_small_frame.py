"""Create test DXF with large frames and a small detail frame on the right."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import ezdxf

from src.common.models import DetectionOptions
from src.dxf_pipeline.dxf_loader import load_dxf_document
from src.dxf_pipeline.frame_detector import detect_frame_candidates
from src.dxf_pipeline.frame_filters import filter_frame_candidates


def create_small_frame_row_dxf(path: Path) -> None:
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()

    # Outer wrapper inflates overall bbox so small frame area ratio is tiny
    msp.add_lwpolyline(
        [(-200, -200), (2200, -200), (2200, 800), (-200, 800)],
        close=True,
        dxfattribs={"layer": "BORDER"},
    )

    # Large frame left
    msp.add_lwpolyline(
        [(0, 0), (800, 0), (800, 600), (0, 600)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    for i in range(8):
        msp.add_line((20 + i * 30, 20), (20 + i * 30, 580), dxfattribs={"layer": "0"})
        msp.add_text(f"L{i}", dxfattribs={"insert": (30 + i * 30, 300), "height": 8})

    # Large frame center
    msp.add_lwpolyline(
        [(820, 0), (1620, 0), (1620, 600), (820, 600)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    for i in range(8):
        msp.add_line((840 + i * 30, 20), (840 + i * 30, 580), dxfattribs={"layer": "0"})

    # Small detail frame — width < min_width(50), area ratio < large threshold
    msp.add_lwpolyline(
        [(1685, 120), (1725, 120), (1725, 480), (1685, 480)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    for i in range(6):
        msp.add_line((1688 + i * 5, 140), (1688 + i * 5, 460), dxfattribs={"layer": "0"})
        msp.add_text(f"S{i}", dxfattribs={"insert": (1689 + i * 5, 300), "height": 5})

    doc.saveas(str(path))
    print(f"Created {path}")


def test_small_frame_detection() -> None:
    path = _ROOT / "samples" / "test_small_frame_row.dxf"
    path.parent.mkdir(parents=True, exist_ok=True)
    create_small_frame_row_dxf(path)

    loaded = load_dxf_document(path)
    entities = list(loaded.document.modelspace())

    options_off = DetectionOptions()
    raw = detect_frame_candidates(entities, options_off, loaded.document)
    filtered_off = filter_frame_candidates(
        raw, loaded.overall_bbox, options_off, loaded.entity_infos
    )
    selected_off = [s for s in filtered_off if s.status.value == "selected"]
    removed_off = [s for s in filtered_off if s.status.value == "removed"]

    options_on = DetectionOptions(
        detect_small_frames=True,
        small_frame_entity_count_threshold=3,
    )
    raw2 = detect_frame_candidates(entities, options_on, loaded.document)
    filtered_on = filter_frame_candidates(
        raw2, loaded.overall_bbox, options_on, loaded.entity_infos
    )
    selected_on = [s for s in filtered_on if s.status.value == "selected"]

    print(f"Without small frames: {len(selected_off)} selected, {len(removed_off)} removed")
    for s in removed_off:
        if "1650" in str(s.bbox.x1) or s.bbox.x1 > 1600:
            print(f"  removed small?: {s.debug_reason}")
    print(f"With small frames: {len(selected_on)} selected")
    for s in selected_on:
        print(f"  #{s.id}: {s.bbox.width:.0f}x{s.bbox.height:.0f} @ x={s.bbox.x1:.0f} - {s.debug_reason[:90]}")

    assert len(selected_on) >= 3, f"expected >=3 with small frames, got {len(selected_on)}"
    small_frames = [s for s in selected_on if s.bbox.x1 >= 1680]
    assert len(small_frames) == 1, f"small right frame should be selected, got {len(small_frames)}"
    assert len(selected_off) <= 2, f"without small frames, small detail should be removed, got {len(selected_off)}"
    assert "small_frame" in small_frames[0].debug_reason
    print("small frame row test passed")


if __name__ == "__main__":
    test_small_frame_detection()
