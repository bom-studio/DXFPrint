import ezdxf

src = ezdxf.readfile("samples/test.dxf")
exp = ezdxf.readfile("output_dxf_export/extracted/test_sheet_22.dxf")

for label, doc in [("src", src), ("exp", exp)]:
    for block in doc.blocks:
        if block.name.startswith("*"):
            continue
        for c in block:
            if c.dxftype() == "TEXT" and str(c.dxf.text).strip() in "TCISW":
                print(
                    label,
                    "block",
                    block.name,
                    "text",
                    c.dxf.text,
                    "style",
                    c.dxf.style,
                    "layer",
                    c.dxf.layer,
                )

print("src styles:", [s.dxf.name for s in src.styles])
print("exp styles:", [s.dxf.name for s in exp.styles])

# Check if style font exists
for label, doc in [("src", src), ("exp", exp)]:
    for name in ["Standard", "ROMANS", "SIMPLEX", "HT"]:
        try:
            s = doc.styles.get(name)
            print(label, name, "font", s.dxf.font)
        except Exception:
            pass
