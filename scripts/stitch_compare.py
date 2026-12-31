import os
import sys
import json
from PIL import Image, ImageDraw

ROOT = "/Volumes/Hoangnt/DEV/3Dapartment"
render_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "renders", "draft")
out_name = sys.argv[2] if len(sys.argv) > 2 else "draft_vs_photos.png"

with open(os.path.join(ROOT, "data", "floorplan_spec.json")) as f:
    spec = json.load(f)

cams = spec["photo_cameras"]
CW, CH = 640, 426
HDR = 34
PAD = 12
W = CW * 2 + PAD * 3
H = len(cams) * (CH + HDR + PAD) + PAD

sheet = Image.new("RGB", (W, H), (24, 22, 20))
draw = ImageDraw.Draw(sheet)

for i, cam in enumerate(cams):
    y0 = PAD + i * (CH + HDR + PAD)
    draw.rectangle([PAD, y0, W - PAD, y0 + HDR - 2], fill=(42, 38, 34))
    draw.text((PAD + 12, y0 + 10), f"#{i+1} · {cam['name']} (Room {cam['room']})  —  LEFT: ArchDaily Photo © Joana França  |  RIGHT: Three.js 3D Render", fill=(244, 239, 230))

    ref_path = os.path.join(ROOT, "web", "public", cam["ref_file"])
    ren_path = os.path.join(render_dir, f"shot{i}.png")

    for col, p in enumerate((ref_path, ren_path)):
        x0 = PAD + col * (CW + PAD)
        if not os.path.exists(p):
            draw.rectangle([x0, y0 + HDR, x0 + CW, y0 + HDR + CH], fill=(80, 30, 30))
            draw.text((x0 + 20, y0 + HDR + 20), f"MISSING: {p}", fill=(255, 255, 255))
            continue
        im = Image.open(p).convert("RGB")
        # Fit nicely inside CW x CH preserving aspect ratio on dark matte
        im.thumbnail((CW, CH), Image.Resampling.LANCZOS)
        ox = x0 + (CW - im.width) // 2
        oy = y0 + HDR + (CH - im.height) // 2
        draw.rectangle([x0, y0 + HDR, x0 + CW, y0 + HDR + CH], fill=(14, 13, 12))
        sheet.paste(im, (ox, oy))

out_path = os.path.join(render_dir, out_name)
sheet.save(out_path, optimize=True)
print(f"SAVED COMPARISON SHEET: {out_path} ({sheet.size[0]}x{sheet.size[1]})")
