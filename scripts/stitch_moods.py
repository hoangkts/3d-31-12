import os
import sys
from PIL import Image, ImageDraw

ROOT = "/Volumes/Hoangnt/DEV/3Dapartment"
render_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "renders", "final")
out_name = sys.argv[2] if len(sys.argv) > 2 else "moods_day_dusk_night.png"

shots = [
    (0, "Bar & Kitchen (01/02)"),
    (1, "Master Cobogó (08)"),
    (4, "Living & Cinema Wall (01)"),
]
moods = [("day", "DAY"), ("dusk", "DUSK"), ("night", "NIGHT")]

CW, CH = 520, 346
HDR, PAD = 32, 10
W = len(moods) * (CW + PAD) + PAD
H = len(shots) * (CH + HDR + PAD) + PAD

sheet = Image.new("RGB", (W, H), (18, 16, 14))
draw = ImageDraw.Draw(sheet)

for r, (sid, sname) in enumerate(shots):
    y0 = PAD + r * (CH + HDR + PAD)
    for c, (mkey, mlabel) in enumerate(moods):
        x0 = PAD + c * (CW + PAD)
        draw.rectangle([x0, y0, x0 + CW, y0 + HDR - 2], fill=(40, 36, 32))
        draw.text((x0 + 10, y0 + 9), f"{sname}  ·  {mlabel}", fill=(244, 239, 230))
        fname = f"shot{sid}.png" if mkey == "day" else f"shot{sid}_{mkey}.png"
        fpath = os.path.join(render_dir, fname)
        if os.path.exists(fpath):
            im = Image.open(fpath).convert("RGB").resize((CW, CH), Image.Resampling.LANCZOS)
            sheet.paste(im, (x0, y0 + HDR))

out_path = os.path.join(render_dir, out_name)
sheet.save(out_path, optimize=True)
print(f"SAVED MOOD GRID: {out_path} ({sheet.size[0]}x{sheet.size[1]})")
