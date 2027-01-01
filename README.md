# Apartamento Varda — 3D Interactive Walkthrough (D5 Render Quality)

Interactive, real-scale 3D walkthrough of **Apartamento Varda** (Esquadra Arquitetos, 2025) — a renovation of a 1961 Hélio Uchôa modernist apartment at **SQS 105, Asa Sul, Brasília**, built with **Blender 5.2 LTS** (Cycles baked GI + AO + interior IBL) and **Three.js + Vite**.

## Live Demo

- **Web 3D Walkthrough (GitHub Pages):** https://hoangkts.github.io/3d-31-12/
- **GitHub Repository:** https://github.com/hoangkts/3d-31-12

> Khuyến nghị mở trên trình duyệt desktop có WebGL. Lần tải đầu khoảng ~45 MB (mô hình GLB + bộ lightmap/IBL bake sẵn).

## Tổng quan / Overview

- **Diện tích & tỷ lệ thực / Real Scale:** Traced from the ArchDaily `0–2 m` scale bar (`13.84 × 11.79 m`, `131.46 m²` net vs `131 m²` listed), located on the 3rd floor (`+9.2 m`).
- **Hướng & bối cảnh thực / True Orientation & City View:** NE `44.6°` ribbon window / SW `224.6°` ceramic cobogó facade, surrounded by real **OSM + GDF/SEDUH** 3D buildings and trees around SQS 105, Brasília.
- **Chất lượng ánh sáng D5 / D5-Style Rendering:**
  - Cycles-baked 2048px/1024px GI lightmaps (`Day`, `Dusk`, `Night`), crevice AO maps, and 360° equirectangular interior IBL.
  - `AgXToneMapping`, `MeshPhysicalMaterial` (clearcoat/sheen), tangent-space normal maps, `UnrealBloomPass`, and color grading post-process.
  - Live toggle between **Ultra (D5)** and **Fast** mode.

## Preview

![Walkthrough HUD Preview](renders/d5/hud_preview.png)

![D5 Renders vs Listing Photos](renders/d5/d5_vs_photos.png)

![Day, Dusk, and Night Moods](renders/d5/d5_moods.png)

## Điều khiển / Controls

| Phím / Thao tác | Chức năng |
| --- | --- |
| Click màn hình | Bật xoay góc nhìn chuột (Pointer Lock) |
| `WASD` | Di chuyển (có va chạm tường & cửa) |
| `Shift` | Đi nhanh (sprint) |
| `E` / Click vào cửa | Mở / đóng cửa tương tác |
| `M` | Đóng / mở đồng bộ 4 tấm cửa Muxarabi |
| `1–7` | Chuyển nhanh tới 7 góc chụp thực tế (ArchDaily) |
| `Esc` | Nhả con trỏ chuột |
| **Day / Dusk / Night** | Chuyển thời điểm ánh sáng trong ngày |
| **Ultra (D5) / Fast** | Chuyển chế độ chất lượng hậu kỳ D5 |
| **Compare Photo** | Bật lớp phủ so sánh trực tiếp với ảnh gốc |

### Điện thoại / Mobile Touch Controls

| Thao tác | Chức năng |
| --- | --- |
| Joystick trái | Di chuyển 360° (tiến/lùi/trái/phải, có va chạm tường & cửa) |
| Joystick phải | Xoay góc nhìn mượt (trái/phải/lên/xuống) — dùng đồng thời 2 tay |
| Chụm 2 ngón (pinch) | Phóng to / thu nhỏ (zoom FOV) |
| Chạm trực tiếp vào cửa | Đóng / mở cửa tương tác |
| Nút `☰` | Mở menu nhanh (`Ultra (D5)`, `Compare Photo`, `Muxarabi`, `Minimap`, `Fullscreen`) |

## Chạy cục bộ / Local Development

```bash
cd web
npm install
npm run dev
```

Build bản production:

```bash
cd web
npm run build
```

## Cấu trúc dự án / Project Structure

- `blender/` — Python scripts (`materials_lib.py`, `build_varda.py`, `build_city.py`, `bake_and_export.py`), textures, and `.blend` scenes.
- `data/` — Traced floor plan spec (`floorplan_spec.json`) and Brasília SQS 105 OSM/GDF dataset (`sqs105_osm.json`).
- `refs/` — Reference photos and architectural plans.
- `renders/` — Draft, final, and D5 verification renders & side-by-side comparisons.
- `scripts/` — Helper utilities (including `hdr_to_png.py`).
- `web/` — Three.js + Vite interactive walkthrough application and baked public assets (`models/`, `lightmaps/`, `refs/`).

## Credits

- Original Architecture: **Esquadra Arquitetos** (2025) — 1961 building by Hélio Uchôa, SQS 105, Brasília.
- Reference Listing & Photos: ArchDaily (*Varda Apartment*, © Joana França).
