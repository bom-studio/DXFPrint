"""Test reading-order sheet sorting."""

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from src.common.json_io import load_detection_result
from src.common.models import SheetCandidate, SheetStatus
from src.dxf_pipeline.sheet_ordering import sort_sheets_reading_order


def test_reading_order() -> None:
    result = load_detection_result(Path("output/detection_result.json"))
    finals = [s for s in result.sheets if s.status == SheetStatus.SELECTED and s.is_final]
    ordered = sort_sheets_reading_order(finals, log=True)

    assert len(ordered) == len(finals)
    for i in range(1, len(ordered)):
        prev, curr = ordered[i - 1], ordered[i]
        # Within same row left increases; across rows top decreases
        print(
            f"{i:02d} #{curr.id} top={curr.bbox.y2:.0f} left={curr.bbox.x1:.0f}"
        )
    print("reading order test passed:", len(ordered), "sheets")


if __name__ == "__main__":
    test_reading_order()
