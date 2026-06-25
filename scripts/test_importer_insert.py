import ezdxf
from ezdxf.addons.importer import Importer

src = ezdxf.readfile("samples/test.dxf")
tgt = ezdxf.new(dxfversion=src.dxfversion)
imp = Importer(src, tgt)

ins = None
for e in src.modelspace():
    if e.dxftype() == "INSERT" and e.dxf.name == "A$418054192188":
        ins = e
        break

print("source attribs", len(ins.attribs))
imp.import_entity(ins, tgt.modelspace())
imp.finalize()

for e in tgt.modelspace():
    if e.dxftype() == "INSERT":
        b = tgt.blocks.get(e.dxf.name)
        texts = [c.dxf.text for c in b if c.dxftype() == "TEXT"]
        attdefs = [(c.dxf.tag, c.dxf.text) for c in b if c.dxftype() == "ATTDEF"]
        print("block texts", texts)
        print("block attdefs", attdefs)
        print("insert attribs", len(e.attribs))
