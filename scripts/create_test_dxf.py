"""Create a minimal test DXF with two side-by-side frames."""

from pathlib import Path

import ezdxf


def create_test_dxf(path: Path) -> None:
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()

    # Frame A: left sheet (0,0) to (200,150)
    msp.add_lwpolyline(
        [(0, 0), (200, 0), (200, 150), (0, 150)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    # Inner content for frame A
    msp.add_line((10, 10), (190, 10), dxfattribs={"layer": "0"})
    msp.add_line((10, 10), (10, 140), dxfattribs={"layer": "0"})
    msp.add_text("Sheet A", dxfattribs={"insert": (50, 75), "height": 5})

    # Frame B: right sheet (210,0) to (410,150) - sibling
    msp.add_lwpolyline(
        [(210, 0), (410, 0), (410, 150), (210, 150)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    msp.add_line((220, 10), (400, 10), dxfattribs={"layer": "0"})
    msp.add_text("Sheet B", dxfattribs={"insert": (260, 75), "height": 5})

    # Small title box inside frame A (should be filtered)
    msp.add_lwpolyline(
        [(10, 10), (80, 10), (80, 30), (10, 30)],
        close=True,
        dxfattribs={"layer": "TITLE"},
    )

    # Outer wrapper (should be filtered)
    msp.add_lwpolyline(
        [(-5, -5), (415, -5), (415, 155), (-5, 155)],
        close=True,
        dxfattribs={"layer": "BORDER"},
    )

    doc.saveas(str(path))
    print(f"Created test DXF: {path}")


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "samples" / "test_two_frames.dxf"
    out.parent.mkdir(parents=True, exist_ok=True)
    create_test_dxf(out)
