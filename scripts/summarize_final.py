import json
from pathlib import Path

d = json.loads(Path("output/detection_result.json").read_text(encoding="utf-8"))
final = [s for s in d["sheets"] if s.get("is_final")]
print("final count:", len(final))
for s in sorted(final, key=lambda x: x["id"]):
    b = s["bbox"]
    layer = s["debug_reason"].split("layer=")[-1] if "layer=" in s["debug_reason"] else "?"
    print(f"id={s['id']} w={b['width']:.0f} h={b['height']:.0f} x={b['x1']:.0f} {layer[:30]}")
