"""Test INSERT+ATTRIB copy in sheet exporter helpers."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

import ezdxf

from src.dxf_pipeline.dxf_sheet_exporter import (
    _collect_source_attribs,
    _copy_attribs_to_insert,
    _import_insert_with_attribs,
    SheetExportStats,
)
from ezdxf.addons.importer import Importer


def test_attrib_copy_roundtrip() -> None:
    src = ezdxf.new()
    blk = src.blocks.new("MARKER")
    blk.add_circle((0, 0), 1)
    blk.add_attdef(tag="TYPE", text="T", insert=(0, 0), dxfattribs={"height": 0.5})

    msp = src.modelspace()
    ins = msp.add_blockref("MARKER", insert=(10, 20))
    ins.add_attrib("TYPE", "T", insert=(0, 0), dxfattribs={"height": 0.5, "rotation": 0})

    attribs = _collect_source_attribs(ins, msp, src)
    assert len(attribs) == 1, f"expected 1 attrib, got {len(attribs)}"

    tgt = ezdxf.new()
    imp = Importer(src, tgt)
    stats = SheetExportStats()
    _import_insert_with_attribs(imp, ins, msp, tgt.modelspace(), stats, set())
    imp.finalize()

    out_ins = list(tgt.modelspace())[0]
    assert out_ins.dxftype() == "INSERT"
    assert len(out_ins.attribs) == 1, f"expected 1 copied attrib, got {len(out_ins.attribs)}"
    assert out_ins.attribs[0].dxf.text == "T"
    assert stats.ATTRIB_copied == 1
    print("attrib copy test passed")


if __name__ == "__main__":
    test_attrib_copy_roundtrip()
