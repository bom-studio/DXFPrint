import ezdxf

src = ezdxf.readfile("samples/test.dxf")

markers = []
for block in src.blocks:
    if block.name.startswith("*"):
        continue
    texts = []
    for e in block:
        if e.dxftype() in ("TEXT", "ATTRIB", "ATTDEF"):
            t = getattr(e.dxf, "text", "") or getattr(e.dxf, "tag", "")
            texts.append((e.dxftype(), str(t)))
    singles = [t for dt, t in texts if len(t.strip()) == 1 and t.strip() in "TCISW"]
    if singles:
        markers.append((block.name, singles))

print("blocks with T/C/S/I/W:", len(markers))
for name, singles in markers[:20]:
    print(" ", name, singles)

print("\nINSERT instances with marker blocks:")
count = 0
for e in src.modelspace():
    if e.dxftype() != "INSERT":
        continue
    block = src.blocks.get(e.dxf.name)
    if block is None:
        continue
    has_marker = False
    for c in block:
        if c.dxftype() in ("TEXT", "ATTRIB", "ATTDEF"):
            t = str(getattr(c.dxf, "text", "") or "")
            if len(t.strip()) == 1 and t.strip() in "TCISW":
                has_marker = True
                break
    if has_marker:
        count += 1
        print(
            f"  handle={e.dxf.handle} block={e.dxf.name} "
            f"attribs={len(e.attribs)} attribs_follow={e.attribs_follow}"
        )
        for a in e.attribs:
            print(f"    ATTRIB tag={a.dxf.tag} text={a.dxf.text!r}")
        if count >= 10:
            break

marker_block_names = {
    "A$C62A47621", "A$418054192188", "A$41807359021",
    "A$412942629171", "A$417857393706", "A$418028669546",
}
print("\nMarker INSERT in source:")
for e in src.modelspace():
    if e.dxftype() == "INSERT" and e.dxf.name in marker_block_names:
        print(f"  {e.dxf.handle} {e.dxf.name} insert=({e.dxf.insert.x:.1f},{e.dxf.insert.y:.1f})")

print("\nSheet 22 exported marker blocks:")
exp = ezdxf.readfile("output_dxf_export/extracted/test_sheet_22.dxf")
for e in exp.modelspace():
    if e.dxftype() == "INSERT" and e.dxf.name in marker_block_names:
        block = exp.blocks.get(e.dxf.name)
        texts = []
        if block:
            for c in block:
                if c.dxftype() in ("TEXT", "ATTRIB", "ATTDEF"):
                    texts.append((c.dxftype(), str(getattr(c.dxf, "text", "") or "")))
        print(f"  {e.dxf.name} attribs={len(e.attribs)} block_entities={texts}")

print("\nSource block A$418054192188 entities:")
block = src.blocks.get("A$418054192188")
if block:
    for c in block:
        print(f"  {c.dxftype()} text={getattr(c.dxf,'text',None)!r} tag={getattr(c.dxf,'tag',None)!r}")


