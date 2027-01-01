import os
import math

TEX_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "textures")
os.makedirs(TEX_DIR, exist_ok=True)


def _tileable_noise(size, octaves=4, base_freq=4, seed=42):
    """Generate smooth tileable fractal value noise in [0, 1]."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    for o in range(octaves):
        freq = min(size, base_freq * (2 ** o))
        grid = rng.random((freq, freq), dtype=np.float32)
        pad = 2
        g_pad = np.pad(grid, pad, mode="wrap")
        im_p = Image.fromarray((g_pad * 255).astype(np.uint8))
        target = int(size * (freq + 2 * pad) / freq)
        im_up = im_p.resize((target, target), Image.Resampling.BICUBIC)
        arr_up = np.array(im_up, dtype=np.float32) / 255.0
        off = int(size * pad / freq)
        crop = arr_up[off:off + size, off:off + size]
        if crop.shape != (size, size):
            crop = np.array(
                Image.fromarray((crop * 255).astype(np.uint8)).resize((size, size), Image.Resampling.BILINEAR),
                dtype=np.float32,
            ) / 255.0
        acc += crop * amp
        norm += amp
        amp *= 0.5
    acc /= max(1e-6, norm)
    return (acc - acc.min()) / max(1e-6, (acc.max() - acc.min()))


def _save_rgb(arr, name):
    import numpy as np
    from PIL import Image
    path = os.path.join(TEX_DIR, name)
    u8 = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(u8).save(path, optimize=True)
    return path


def _save_gray(arr, name):
    import numpy as np
    from PIL import Image
    path = os.path.join(TEX_DIR, name)
    u8 = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(u8).save(path, optimize=True)
    return path


def _save_normal_from_height(h, name, strength=2.0):
    """Convert grayscale heightmap [0..1] into true OpenGL tangent-space normal PNG (flat = 128,128,255)."""
    import numpy as np
    # Tileable Sobel gradient
    hp_x = np.roll(h, -1, axis=1)
    hm_x = np.roll(h, 1, axis=1)
    hp_y = np.roll(h, -1, axis=0)
    hm_y = np.roll(h, 1, axis=0)
    dx = (hp_x - hm_x) * 0.5 * strength
    dy = (hp_y - hm_y) * 0.5 * strength
    nx = -dx
    ny = dy  # OpenGL +Y up
    nz = np.ones_like(h, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nrgb = np.stack([(nx * inv_len) * 0.5 + 0.5,
                     (ny * inv_len) * 0.5 + 0.5,
                     (nz * inv_len) * 0.5 + 0.5], axis=-1)
    return _save_rgb(nrgb, name)


def generate_all_textures(force=False):
    marker = os.path.join(TEX_DIR, "_v4_photo_done")
    if os.path.exists(marker) and not force:
        return
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    rng = np.random.default_rng(1961)
    S = 1024

    # 1. Basketweave Taco Parquet (2048x2048 — honey-amber Brazilian ipê/cumaru, realistic satin sheen!)
    SP = 1024
    n_blk = 4
    slats = 5
    bw = SP // n_blk
    sw = bw / slats
    img = np.zeros((SP, SP, 3), dtype=np.float32)
    hmap = np.full((SP, SP), 0.72, dtype=np.float32)
    rough = np.full((SP, SP), 0.30, dtype=np.float32)
    fine_noise = _tileable_noise(SP, octaves=4, base_freq=10, seed=101)
    grain_x = _tileable_noise(SP, octaves=3, base_freq=18, seed=102)
    base_col = np.array([0.68, 0.43, 0.21], dtype=np.float32)
    for by in range(n_blk):
        for bx in range(n_blk):
            horiz = ((bx + by) % 2) == 0
            y0, y1 = by * bw, (by + 1) * bw
            x0, x1 = bx * bw, (bx + 1) * bw
            for s in range(slats):
                s0 = int(round(s * sw))
                s1 = int(round((s + 1) * sw))
                tint = rng.uniform(0.80, 1.18)
                red_shift = rng.uniform(-0.03, 0.04)
                col = np.clip(base_col * tint + np.array([red_shift, red_shift * 0.4, -red_shift * 0.2]), 0.22, 0.88)
                plank_r = rng.uniform(0.18, 0.30)
                if horiz:
                    ys, ye, xs, xe = y0 + s0, y0 + s1, x0, x1
                    ly = np.linspace(0, 1, ye - ys)[:, None]
                    g = 0.5 + 0.5 * np.sin((ly * rng.uniform(16, 28) + grain_x[ys:ye, xs:xe] * 2.0 + rng.uniform(0, 6)) * math.pi)
                else:
                    ys, ye, xs, xe = y0, y1, x0 + s0, x0 + s1
                    lx = np.linspace(0, 1, xe - xs)[None, :]
                    g = 0.5 + 0.5 * np.sin((lx * rng.uniform(16, 28) + grain_x[ys:ye, xs:xe] * 2.0 + rng.uniform(0, 6)) * math.pi)
                shade = 0.90 + 0.14 * g + (fine_noise[ys:ye, xs:xe] - 0.5) * 0.06
                img[ys:ye, xs:xe] = col[None, None, :] * shade[:, :, None]
                hmap[ys:ye, xs:xe] = 0.68 + 0.10 * g + (fine_noise[ys:ye, xs:xe] - 0.5) * 0.03
                rough[ys:ye, xs:xe] = np.clip(plank_r + (0.5 - g) * 0.06, 0.18, 0.48)
                # Subtle micro-bevel seams
                img[ys:min(ye, ys + 2), xs:xe] *= 0.48
                img[ys:ye, xs:min(xe, xs + 2)] *= 0.48
                hmap[ys:min(ye, ys + 2), xs:xe] = 0.16
                hmap[ys:ye, xs:min(xe, xs + 2)] = 0.16
                rough[ys:min(ye, ys + 2), xs:xe] = 0.78
                rough[ys:ye, xs:min(xe, xs + 2)] = 0.78
            img[y0:y0 + 3, x0:x1] *= 0.60
            img[y0:y1, x0:x0 + 3] *= 0.60
            hmap[y0:y0 + 3, x0:x1] = 0.10
            hmap[y0:y1, x0:x0 + 3] = 0.10
    _save_rgb(img, "taco_parquet.png")
    _save_normal_from_height(hmap, "taco_parquet_normal.png", strength=3.2)
    _save_gray(rough, "taco_parquet_rough.png")

    # 2. Large-Format Greige Porcelain (satin cement-look tile)
    n1 = _tileable_noise(S, octaves=4, base_freq=4, seed=201)
    n2 = _tileable_noise(S, octaves=3, base_freq=14, seed=202)
    porc = np.zeros((S, S, 3), dtype=np.float32)
    base_p = np.array([0.84, 0.82, 0.79], dtype=np.float32)
    v = 0.96 + 0.06 * n1 + 0.02 * (n2 - 0.5)
    porc[:] = base_p[None, None, :] * v[:, :, None]
    ph = 0.78 + 0.04 * n2
    pr = 0.14 + 0.06 * n1
    porc[:4, :] *= 0.72; porc[:, :4] *= 0.72; porc[-2:, :] *= 0.78; porc[:, -2:] *= 0.78
    ph[:4, :] = 0.20; ph[:, :4] = 0.20
    pr[:4, :] = 0.78; pr[:, :4] = 0.78
    _save_rgb(porc, "porcelain_kitchen.png")
    _save_normal_from_height(ph, "porcelain_kitchen_normal.png", strength=2.6)
    _save_gray(pr, "porcelain_kitchen_rough.png")

    # 3. Custom Brasília Sage Hydraulic Tiles
    ht = Image.new("RGB", (S, S), (86, 114, 82))
    hb = Image.new("L", (S, S), 190)
    db = ImageDraw.Draw(hb)
    ts = S // 4
    cream = (232, 226, 212)
    arr_h = np.array(ht, dtype=np.float32) / 255.0
    hn1 = _tileable_noise(S, octaves=4, base_freq=6, seed=301)
    hn2 = _tileable_noise(S, octaves=3, base_freq=16, seed=302)
    for ty in range(4):
        for tx in range(4):
            y0, y1 = ty * ts, (ty + 1) * ts
            x0, x1 = tx * ts, (tx + 1) * ts
            tint = rng.uniform(0.88, 1.12)
            col = np.array([0.33, 0.45, 0.31]) * tint
            mottle = 0.88 + 0.18 * hn1[y0:y1, x0:x1] + 0.06 * (hn2[y0:y1, x0:x1] - 0.5)
            arr_h[y0:y1, x0:x1] = col[None, None, :] * mottle[:, :, None]
    ht = Image.fromarray(np.clip(arr_h * 255, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(ht)
    lw = 10
    for ty in range(4):
        for tx in range(4):
            x0, y0 = tx * ts, ty * ts
            pat = (tx * 3 + ty * 5) % 4
            if pat == 0:
                d.line([(x0 + ts * 0.5, y0), (x0 + ts * 0.5, y0 + ts)], fill=cream, width=lw)
                d.ellipse([x0 + ts * 0.14, y0 + ts * 0.18, x0 + ts * 0.50, y0 + ts * 0.54], outline=cream, width=lw)
            elif pat == 1:
                d.arc([x0 + ts * 0.15, y0 + ts * 0.15, x0 + ts * 0.85, y0 + ts * 0.85], 180, 360, fill=cream, width=lw)
                d.line([(x0 + ts * 0.15, y0 + ts * 0.5), (x0 + ts * 0.15, y0 + ts)], fill=cream, width=lw)
                d.line([(x0 + ts * 0.85, y0 + ts * 0.5), (x0 + ts * 0.85, y0 + ts * 0.82)], fill=cream, width=lw)
                d.ellipse([x0 + ts * 0.62, y0 + ts * 0.62, x0 + ts * 0.92, y0 + ts * 0.92], outline=cream, width=lw - 1)
            elif pat == 2:
                d.line([(x0, y0 + ts * 0.5), (x0 + ts * 0.65, y0 + ts * 0.5)], fill=cream, width=lw)
                d.arc([x0 + ts * 0.45, y0 + ts * 0.5, x0 + ts * 0.85, y0 + ts * 0.9], 270, 90, fill=cream, width=lw)
                d.line([(x0 + ts * 0.65, y0 + ts * 0.9), (x0 + ts, y0 + ts * 0.9)], fill=cream, width=lw)
                d.line([(x0 + ts * 0.5, y0), (x0 + ts * 0.5, y0 + ts * 0.5)], fill=cream, width=lw)
            else:
                d.line([(x0 + ts * 0.5, y0), (x0 + ts * 0.5, y0 + ts * 0.35)], fill=cream, width=lw)
                d.arc([x0 + ts * 0.5, y0 + ts * 0.15, x0 + ts * 0.9, y0 + ts * 0.55], 90, 270, fill=cream, width=lw)
                d.line([(x0 + ts * 0.7, y0 + ts * 0.55), (x0 + ts * 0.7, y0 + ts)], fill=cream, width=lw)
                d.arc([x0 + ts * 0.1, y0 + ts * 0.35, x0 + ts * 0.5, y0 + ts * 0.75], 270, 90, fill=cream, width=lw)
    for i in range(4):
        d.line([(i * ts, 0), (i * ts, S)], fill=(65, 80, 62), width=4)
        d.line([(0, i * ts), (S, i * ts)], fill=(65, 80, 62), width=4)
        db.line([(i * ts, 0), (i * ts, S)], fill=60, width=4)
        db.line([(0, i * ts), (S, i * ts)], fill=60, width=4)
    ht = ht.filter(ImageFilter.GaussianBlur(radius=0.5))
    ht.save(os.path.join(TEX_DIR, "hydraulic_brasilia.png"), optimize=True)
    _save_normal_from_height(np.array(hb, dtype=np.float32) / 255.0, "hydraulic_brasilia_normal.png", strength=3.0)
    _save_gray(0.36 + 0.12 * hn1, "hydraulic_brasilia_rough.png")

    # 4. Raw 1961 Exposed Concrete (silky dusty warm grey — ZERO sharp camo specks!)
    cn1 = _tileable_noise(S, octaves=4, base_freq=4, seed=401)
    cn2 = _tileable_noise(S, octaves=3, base_freq=14, seed=402)
    cn3 = _tileable_noise(S, octaves=2, base_freq=36, seed=403)
    c_base = np.array([0.73, 0.71, 0.67], dtype=np.float32)
    mottle = 0.92 + 0.15 * (cn1 - 0.5) + 0.07 * (cn2 - 0.5) + 0.03 * (cn3 - 0.5)
    conc = np.clip(c_base[None, None, :] * mottle[:, :, None], 0.0, 1.0)
    ch = 0.55 + 0.12 * (cn2 - 0.5) + 0.06 * (cn3 - 0.5)
    cr = 0.74 + 0.10 * cn1
    for bi in range(12):
        bx_ = int(round(bi * S / 12.0))
        conc[:, bx_:min(S, bx_ + 2)] *= 0.95
        ch[:, bx_:min(S, bx_ + 2)] -= 0.08
    _save_rgb(conc, "concrete_raw.png")
    _save_normal_from_height(ch, "concrete_raw_normal.png", strength=1.4)
    _save_gray(cr, "concrete_raw_rough.png")

    # 5. Vertical Board-Formed Fluted Concrete (crisp tangent-space vertical grooves)
    def make_fluted(base_rgb, fname, nname, rname, n_boards=14, groove_mult=0.68, seed=500):
        fn1 = _tileable_noise(S, octaves=3, base_freq=6, seed=seed)
        fn2 = _tileable_noise(S, octaves=2, base_freq=22, seed=seed + 1)
        out = np.zeros((S, S, 3), dtype=np.float32)
        fh = np.full((S, S), 0.76, dtype=np.float32)
        fr = np.full((S, S), 0.72, dtype=np.float32)
        bw_f = S / n_boards
        for i in range(n_boards):
            x0 = int(round(i * bw_f))
            x1 = int(round((i + 1) * bw_f))
            btint = rng.uniform(0.95, 1.05)
            col = np.array(base_rgb, dtype=np.float32) * btint
            strip_n = 0.96 + 0.06 * (fn1[:, x0:x1] - 0.5) + 0.03 * (fn2[:, x0:x1] - 0.5)
            out[:, x0:x1] = col[None, None, :] * strip_n[:, :, None]
            fh[:, x0:x1] = 0.75 + 0.06 * (fn2[:, x0:x1] - 0.5)
            fr[:, x0:x1] = 0.68 + 0.10 * fn1[:, x0:x1]
            # Crisp V-groove bevel between boards
            g0, g1 = x0, min(S, x0 + 5)
            out[:, g0:g1] *= groove_mult
            fh[:, g0:g1] = 0.18
            fr[:, g0:g1] = 0.88
            out[:, min(S - 1, g1):min(S, g1 + 2)] *= 1.03
        out[S // 2:S // 2 + 2, :] *= 0.88
        fh[S // 2:S // 2 + 2, :] = 0.35
        _save_rgb(out, fname)
        _save_normal_from_height(fh, nname, strength=3.4)
        _save_gray(fr, rname)

    make_fluted([0.82, 0.81, 0.78], "concrete_fluted_light.png", "concrete_fluted_light_normal.png", "concrete_fluted_light_rough.png", n_boards=14, groove_mult=0.72, seed=501)
    make_fluted([0.63, 0.61, 0.57], "concrete_fluted_dark.png", "concrete_fluted_dark_normal.png", "concrete_fluted_dark_rough.png", n_boards=14, groove_mult=0.66, seed=511)

    # 6. Warm Brazilian Freijó Oak (calm straight fine-grain vertical veneer — ZERO zebra waviness!)
    wn1 = _tileable_noise(S, octaves=3, base_freq=4, seed=601)
    wn2 = _tileable_noise(S, octaves=2, base_freq=18, seed=602)
    xs_lin = np.linspace(0, 1, S, dtype=np.float32)[None, :]
    ys_lin = np.linspace(0, 1, S, dtype=np.float32)[:, None]
    # Straight fine vertical wood fibers with very subtle organic drift
    fine_x = _tileable_noise(S, octaves=3, base_freq=32, seed=603)
    rings = 0.5 + 0.5 * np.sin((xs_lin * 22.0 + wn1 * 0.22 + np.sin(ys_lin * 6.283) * 0.025) * math.pi)
    fibers = np.mean(fine_x, axis=0, keepdims=True)
    grain = 0.45 * rings + 0.35 * fibers + 0.20 * wn2
    w_light = np.array([0.81, 0.64, 0.42], dtype=np.float32)
    w_dark = np.array([0.68, 0.51, 0.30], dtype=np.float32)
    wood = np.clip(w_dark[None, None, :] + (w_light - w_dark)[None, None, :] * grain[:, :, None], 0.0, 1.0)
    wood *= (0.97 + 0.05 * wn1[:, :, None])
    wh = 0.52 + 0.08 * grain
    wr = 0.32 + 0.09 * (1.0 - grain)
    _save_rgb(wood, "wood_freijo.png")
    _save_normal_from_height(wh, "wood_freijo_normal.png", strength=0.8)
    _save_gray(wr, "wood_freijo_rough.png")

    # 7. White Veined Paraná Quartzite / Marble (honed luminous sheen)
    mn1 = _tileable_noise(S, octaves=5, base_freq=4, seed=701)
    mn2 = _tileable_noise(S, octaves=4, base_freq=10, seed=702)
    diag = (xs_lin * 1.3 + ys_lin * 0.82) * math.pi * 2.0
    vein = np.abs(np.sin(diag + mn1 * 4.0 + mn2 * 1.2))
    vein_soft = np.clip((0.18 - vein) / 0.18, 0, 1) ** 1.4
    vein2 = np.clip((0.08 - np.abs(np.sin(diag * 2.2 - mn1 * 4.6))) / 0.08, 0, 1) ** 1.8
    m_base = np.array([0.92, 0.90, 0.87], dtype=np.float32)
    m_vein = np.array([0.66, 0.64, 0.61], dtype=np.float32)
    m_gold = np.array([0.80, 0.72, 0.63], dtype=np.float32)
    marb = m_base[None, None, :] * (0.96 + 0.05 * mn2[:, :, None])
    marb = marb * (1.0 - 0.50 * vein_soft[:, :, None]) + m_vein[None, None, :] * (0.50 * vein_soft[:, :, None])
    marb = marb * (1.0 - 0.35 * vein2[:, :, None]) + m_gold[None, None, :] * (0.35 * vein2[:, :, None])
    mr = 0.14 + 0.08 * vein_soft
    _save_rgb(marb, "marble_parana.png")
    _save_gray(mr, "marble_parana_rough.png")

    # 8. Honed Grey Terrazzo Sill
    tn = _tileable_noise(S, octaves=3, base_freq=8, seed=801)
    terr = np.full((S, S, 3), [0.85, 0.83, 0.80], dtype=np.float32)
    terr *= (0.95 + 0.06 * tn[:, :, None])
    t_im = Image.fromarray(np.clip(terr * 255, 0, 255).astype(np.uint8))
    td = ImageDraw.Draw(t_im)
    chip_cols = [(148, 142, 134), (172, 166, 156), (218, 214, 206), (118, 112, 106), (165, 148, 132)]
    for _ in range(3800):
        cx, cy = int(rng.integers(0, S)), int(rng.integers(0, S))
        r = int(rng.integers(1, 5))
        td.ellipse([cx - r, cy - r, cx + r, cy + r], fill=chip_cols[int(rng.integers(0, len(chip_cols)))])
    t_im.save(os.path.join(TEX_DIR, "terrazzo_sill.png"), optimize=True)

    # 9. Terracotta Red Ceramic Cobogó (clean matte clay normal — ZERO speckles!)
    cn_t = _tileable_noise(S, octaves=3, base_freq=6, seed=901)
    cn_t2 = _tileable_noise(S, octaves=2, base_freq=28, seed=902)
    t_base = np.array([0.74, 0.33, 0.20], dtype=np.float32)
    t_var = 0.90 + 0.16 * cn_t + 0.06 * (cn_t2 - 0.5)
    terra = t_base[None, None, :] * t_var[:, :, None]
    _save_rgb(terra, "cobogo_terracotta.png")
    _save_normal_from_height(0.50 + 0.15 * cn_t2, "cobogo_terracotta_normal.png", strength=1.5)

    # 10. Bouclé Rust Fabric — FINE 2mm MICRO-LOOP WEAVE (ZERO leopard camo blotches!)
    yy_b, xx_b = np.mgrid[0:S, 0:S].astype(np.float32)
    weave_b = (0.5 + 0.5 * np.sin(xx_b * 1.45)) * (0.5 + 0.5 * np.sin(yy_b * 1.45))
    micro_b = rng.normal(0.0, 0.04, (S, S)).astype(np.float32)
    # Smooth subtle pile sheen variation
    pile_b = _tileable_noise(S, octaves=2, base_freq=16, seed=1001)
    b_base = np.array([0.66, 0.27, 0.13], dtype=np.float32)
    boucle = np.clip(b_base[None, None, :] * (0.93 + 0.10 * weave_b[:, :, None] + 0.06 * (pile_b[:, :, None] - 0.5) + micro_b[:, :, None]), 0.05, 1.0)
    bh_map = 0.5 + 0.28 * weave_b + micro_b * 0.6
    _save_rgb(boucle, "fabric_boucle_rust.png")
    _save_normal_from_height(bh_map, "fabric_boucle_normal.png", strength=2.2)

    # 11. Oatmeal Linen Fabric (fine natural cross weave)
    micro_l = rng.normal(0.0, 0.02, (S, S)).astype(np.float32)
    weave_l = 0.5 + 0.25 * np.sin(xx_b * 1.8) + 0.25 * np.sin(yy_b * 1.8)
    l_base = np.array([0.87, 0.85, 0.81], dtype=np.float32)
    linen = np.clip(l_base[None, None, :] * (0.95 + 0.06 * weave_l[:, :, None] + micro_l[:, :, None]), 0.1, 1.0)
    _save_rgb(linen, "fabric_linen_oat.png")
    _save_normal_from_height(0.5 + 0.18 * weave_l, "fabric_linen_normal.png", strength=1.5)

    # 12. Cognac Saddle Leather
    ltn = _tileable_noise(S // 2, octaves=3, base_freq=8, seed=1201)
    lt_base = np.array([0.64, 0.37, 0.18], dtype=np.float32)
    leather = lt_base[None, None, :] * (0.90 + 0.18 * ltn[:, :, None])
    _save_rgb(leather, "leather_cognac.png")
    _save_normal_from_height(0.5 + 0.08 * ltn, "leather_cognac_normal.png", strength=1.2)

    # 13. Woven Brazilian Rattan Cane (Palhinha) for Master Suite Headboard!
    RS = 512
    rt = Image.new("RGB", (RS, RS), (186, 154, 108))
    rd = ImageDraw.Draw(rt)
    step = 32
    for ry in range(0, RS, step):
        for rx in range(0, RS, step):
            # Subtle octagonal hole shadow
            rd.ellipse([rx + 8, ry + 8, rx + step - 8, ry + step - 8], fill=(92, 68, 42))
            rd.line([(rx, ry + step // 2), (rx + RS, ry + step // 2)], fill=(208, 178, 128), width=4)
            rd.line([(rx + step // 2, 0), (rx + step // 2, RS)], fill=(198, 166, 118), width=4)
            rd.line([(rx, ry), (rx + step, ry + step)], fill=(182, 148, 100), width=3)
            rd.line([(rx + step, ry), (rx, ry + step)], fill=(176, 142, 94), width=3)
    rt.save(os.path.join(TEX_DIR, "rattan_cane.png"), optimize=True)

    # 14. Photographic Tropical Broadleaf Branch Cluster (1024x1024 RGBA — crisp pointed leaves + woody twigs!)
    FS = 1024
    fol = Image.new("RGBA", (FS, FS), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fol)
    # Dark woody branching twigs fanning from center bottom
    branches = [
        ((512, 920), (512, 180), 10),
        ((512, 740), (200, 420), 7),
        ((512, 710), (820, 390), 7),
        ((512, 520), (240, 220), 6),
        ((512, 500), (790, 230), 6),
        ((320, 520), (140, 580), 5),
        ((700, 500), (880, 560), 5),
    ]
    for p0, p1, bw_ in branches:
        fd.line([p0, p1], fill=(82, 64, 44, 255), width=bw_)
    # 230 airy sunlit botanical leaves leaving ~45% dappled sky gaps!
    leaf_palette = [
        (108, 148, 54), (128, 166, 62), (148, 184, 72),
        (168, 198, 84), (192, 210, 96), (92, 130, 48),
    ]
    for _ in range(230):
        # Bias toward crown ellipse with natural airy gaps
        ang_c = rng.uniform(0, 2 * math.pi)
        rad_c = (rng.random() ** 0.62) * 430
        lx = 512 + math.cos(ang_c) * rad_c
        ly = 490 + math.sin(ang_c) * rad_c * 0.90
        lang = rng.uniform(0, 2 * math.pi)
        ll = rng.uniform(38, 84)
        lw_ = ll * rng.uniform(0.30, 0.42)
        ca, sa = math.cos(lang), math.sin(lang)
        # Curved pointed elliptical leaf polygon
        pts = []
        for k in range(10):
            t = k / 10.0 * 2.0 * math.pi
            px_l = math.cos(t) * ll * 0.55
            py_l = math.sin(t) * lw_ * (1.0 - 0.35 * max(0.0, math.cos(t)))
            pts.append((lx + ca * px_l - sa * py_l, ly + sa * px_l + ca * py_l))
        # Brighter sunlit leaves higher up / outer edge
        height_bias = 1.0 - np.clip(ly / FS, 0.0, 1.0)
        idx = int(np.clip(height_bias * 4.5 + rng.uniform(-1.2, 1.6), 0, len(leaf_palette) - 1))
        gc = leaf_palette[idx]
        fd.polygon(pts, fill=(gc[0], gc[1], gc[2], 255))
        # Subtle pale midrib vein
        vein_c = (min(255, gc[0] + 24), min(255, gc[1] + 28), min(255, gc[2] + 12), 255)
        fd.line([(lx - ca * ll * 0.45, ly - sa * ll * 0.45), (lx + ca * ll * 0.48, ly + sa * ll * 0.48)], fill=vein_c, width=2)
    fol.save(os.path.join(TEX_DIR, "foliage_branch_alpha.png"), optimize=True)

    # 15. Realistic Radiating Washingtonia Fan Palm Frond (1024x1024 RGBA)
    pf = Image.new("RGBA", (FS, FS), (0, 0, 0, 0))
    pfd = ImageDraw.Draw(pf)
    cx_p, cy_p = 512, 820
    # Petiole stalk
    pfd.line([(512, 1020), (cx_p, cy_p)], fill=(122, 118, 68, 255), width=18)
    for i in range(42):
        ang = math.radians(-132 + i * (264.0 / 41.0))
        flen = rng.uniform(520, 680) * (0.72 + 0.28 * math.cos(math.radians(ang * 0.55 if abs(ang) < 1 else 0)))
        flen = min(720, flen)
        dx, dy = math.sin(ang), -math.cos(ang)
        nx, ny = math.cos(ang), math.sin(ang)
        w0 = 19
        gc = (int(rng.integers(110, 172)), int(rng.integers(148, 198)), int(rng.integers(62, 94)), 255)
        pts = [
            (cx_p - nx * w0, cy_p - ny * w0),
            (cx_p + dx * flen * 0.65 - nx * 13, cy_p + dy * flen * 0.65 - ny * 13),
            (cx_p + dx * flen, cy_p + dy * flen),
            (cx_p + dx * flen * 0.65 + nx * 13, cy_p + dy * flen * 0.65 + ny * 13),
            (cx_p + nx * w0, cy_p + ny * w0),
        ]
        pfd.polygon(pts, fill=gc)
        pfd.line([(cx_p, cy_p), (cx_p + dx * flen * 0.92, cy_p + dy * flen * 0.92)], fill=(min(255, gc[0] + 22), min(255, gc[1] + 26), gc[2], 255), width=2)
    pf.save(os.path.join(TEX_DIR, "palm_frond_alpha.png"), optimize=True)

    # 16. Cross-Hatched Fibrous Washingtonia Palm Bark (512x512)
    pb = Image.new("RGB", (512, 512), (108, 86, 62))
    pbd = ImageDraw.Draw(pb)
    for y in range(0, 512, 24):
        for x in range(0, 512, 32):
            off = 16 if (y // 24) % 2 else 0
            c = (int(rng.integers(88, 128)), int(rng.integers(68, 98)), int(rng.integers(46, 70)))
            pbd.polygon([(x + off, y), (x + off + 16, y + 12), (x + off, y + 24), (x + off - 16, y + 12)], fill=c, outline=(62, 48, 34))
    pb.save(os.path.join(TEX_DIR, "palm_bark.png"), optimize=True)

    # 17. Fallback crisp art textures ONLY if not already replaced by image-generator!
    if not os.path.exists(os.path.join(TEX_DIR, "poster_neworder.png")):
        pw, ph = 512, 680
        poster = Image.new("RGB", (pw, ph), (242, 240, 234))
        pd = ImageDraw.Draw(poster)
        pd.rectangle([28, 28, pw - 28, ph - 28], outline=(28, 28, 28), width=4)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Georgia Bold.ttf", 72)
        except Exception:
            font = ImageFont.load_default()
        for idx, line in enumerate(["NEW", "PET", "ORDER", "SHOP", "BOYS"]):
            bbox = pd.textbbox((0, 0), line, font=font)
            pd.text(((pw - (bbox[2] - bbox[0])) / 2, 120 + idx * 88), line, fill=(24, 24, 24), font=font)
        poster.save(os.path.join(TEX_DIR, "poster_neworder.png"), optimize=True)

    with open(marker, "w") as f:
        f.write("ok\n")


def _load_image(filename, colorspace="sRGB"):
    import bpy
    path = os.path.join(TEX_DIR, filename)
    if filename in bpy.data.images:
        img = bpy.data.images[filename]
    else:
        img = bpy.data.images.load(path, check_existing=True)
        img.name = filename
    img.colorspace_settings.name = colorspace
    try:
        img.pack()
    except Exception:
        pass
    return img


def make_mat(name, base_color=(0.8, 0.8, 0.8, 1.0), roughness=0.5, metallic=0.0,
             spec=0.5, tex=None, normal_tex=None, normal_strength=0.65,
             rough_tex=None, emission_color=None, emission_strength=0.0, emission_tex=None,
             alpha=1.0, transmission=0.0, uv_scale=(1.0, 1.0), alpha_tex=None,
             double_sided=False):
    import bpy
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    if "Transmission Weight" in bsdf.inputs and transmission > 0:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    if emission_color is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    mapping = None
    if tex or normal_tex or rough_tex or emission_tex or alpha_tex:
        uv_node = nt.nodes.new("ShaderNodeUVMap")
        uv_node.uv_map = "UVMap"
        uv_node.location = (-780, 0)
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.location = (-560, 0)
        mapping.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
        nt.links.new(uv_node.outputs["UV"], mapping.inputs["Vector"])

    if tex:
        img_node = nt.nodes.new("ShaderNodeTexImage")
        img_node.image = _load_image(tex, "sRGB")
        img_node.location = (-280, 220)
        nt.links.new(mapping.outputs["Vector"], img_node.inputs["Vector"])
        nt.links.new(img_node.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha_tex == "SELF":
            nt.links.new(img_node.outputs["Alpha"], bsdf.inputs["Alpha"])

    if rough_tex:
        r_img = nt.nodes.new("ShaderNodeTexImage")
        r_img.image = _load_image(rough_tex, "Non-Color")
        r_img.location = (-280, -40)
        nt.links.new(mapping.outputs["Vector"], r_img.inputs["Vector"])
        nt.links.new(r_img.outputs["Color"], bsdf.inputs["Roughness"])

    # TRUE TANGENT-SPACE NORMAL MAP (ZERO ShaderNodeBump — glTF exports cleanly!)
    if normal_tex:
        n_img = nt.nodes.new("ShaderNodeTexImage")
        n_img.image = _load_image(normal_tex, "Non-Color")
        n_img.location = (-280, -300)
        nt.links.new(mapping.outputs["Vector"], n_img.inputs["Vector"])
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.space = "TANGENT"
        nmap.inputs["Strength"].default_value = normal_strength
        nmap.location = (0, -280)
        nt.links.new(n_img.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emission_tex:
        e_img = nt.nodes.new("ShaderNodeTexImage")
        e_img.image = _load_image(emission_tex, "sRGB")
        e_img.location = (-280, -520)
        nt.links.new(mapping.outputs["Vector"], e_img.inputs["Vector"])
        nt.links.new(e_img.outputs["Color"], bsdf.inputs["Base Color"])
        if "Emission Color" in bsdf.inputs:
            nt.links.new(e_img.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emission_strength

    if alpha < 1.0 or transmission > 0 or alpha_tex:
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    if double_sided:
        mat.use_backface_culling = False
    return mat


def get_material_palette():
    generate_all_textures(force=False)
    m = {}
    m["taco_parquet"] = make_mat("taco_parquet", roughness=0.30, tex="taco_parquet.png", normal_tex="taco_parquet_normal.png", normal_strength=0.45, rough_tex="taco_parquet_rough.png")
    m["porcelain_kitchen"] = make_mat("porcelain_kitchen", roughness=0.24, tex="porcelain_kitchen.png", normal_tex="porcelain_kitchen_normal.png", normal_strength=0.30, rough_tex="porcelain_kitchen_rough.png")
    m["hydraulic_brasilia"] = make_mat("hydraulic_brasilia", roughness=0.38, tex="hydraulic_brasilia.png", normal_tex="hydraulic_brasilia_normal.png", normal_strength=0.40, rough_tex="hydraulic_brasilia_rough.png")
    m["concrete_raw"] = make_mat("concrete_raw", roughness=0.82, tex="concrete_raw.png", normal_tex="concrete_raw_normal.png", normal_strength=0.30, rough_tex="concrete_raw_rough.png")
    m["concrete_fluted_light"] = make_mat("concrete_fluted_light", roughness=0.72, tex="concrete_fluted_light.png", normal_tex="concrete_fluted_light_normal.png", normal_strength=0.65, rough_tex="concrete_fluted_light_rough.png")
    m["concrete_fluted_dark"] = make_mat("concrete_fluted_dark", roughness=0.74, tex="concrete_fluted_dark.png", normal_tex="concrete_fluted_dark_normal.png", normal_strength=0.65, rough_tex="concrete_fluted_dark_rough.png")
    m["wood_freijo"] = make_mat("wood_freijo", roughness=0.38, tex="wood_freijo.png", normal_tex="wood_freijo_normal.png", normal_strength=0.25, rough_tex="wood_freijo_rough.png")
    m["wood_walnut"] = make_mat("wood_walnut", base_color=(0.24, 0.14, 0.08, 1.0), roughness=0.38)
    m["rattan_cane"] = make_mat("rattan_cane", roughness=0.78, tex="rattan_cane.png")
    m["marble_parana"] = make_mat("marble_parana", roughness=0.16, tex="marble_parana.png", rough_tex="marble_parana_rough.png")
    m["terrazzo_sill"] = make_mat("terrazzo_sill", roughness=0.34, tex="terrazzo_sill.png")
    m["cobogo_terracotta"] = make_mat("cobogo_terracotta", roughness=0.72, tex="cobogo_terracotta.png", normal_tex="cobogo_terracotta_normal.png", normal_strength=0.32)
    m["terracotta_plaster"] = make_mat("terracotta_plaster", base_color=(0.76, 0.32, 0.16, 1.0), roughness=0.80)
    m["plaster_white"] = make_mat("plaster_white", base_color=(0.94, 0.925, 0.895, 1.0), roughness=0.86)
    m["plaster_ceiling"] = make_mat("plaster_ceiling", base_color=(0.96, 0.948, 0.925, 1.0), roughness=0.88)
    m["lacquer_white"] = make_mat("lacquer_white", base_color=(0.93, 0.915, 0.885, 1.0), roughness=0.28)
    m["window_alum"] = make_mat("window_alum", base_color=(0.90, 0.89, 0.86, 1.0), roughness=0.28, metallic=0.22)
    m["glass_clear"] = make_mat("glass_clear", base_color=(0.86, 0.92, 0.94, 1.0), roughness=0.04, alpha=0.12)
    m["glass_shower"] = make_mat("glass_shower", base_color=(0.82, 0.92, 0.89, 1.0), roughness=0.04, alpha=0.14)
    m["mirror"] = make_mat("mirror", base_color=(0.92, 0.93, 0.94, 1.0), roughness=0.02, metallic=1.0)
    m["steel_brushed"] = make_mat("steel_brushed", base_color=(0.78, 0.80, 0.82, 1.0), roughness=0.22, metallic=0.92)
    m["steel_dark"] = make_mat("steel_dark", base_color=(0.28, 0.29, 0.31, 1.0), roughness=0.30, metallic=0.85)
    m["metal_black"] = make_mat("metal_black", base_color=(0.08, 0.08, 0.09, 1.0), roughness=0.38, metallic=0.65)
    m["fabric_boucle_rust"] = make_mat("fabric_boucle_rust", roughness=0.90, tex="fabric_boucle_rust.png", normal_tex="fabric_boucle_normal.png", normal_strength=0.45)
    m["fabric_linen_oat"] = make_mat("fabric_linen_oat", roughness=0.90, tex="fabric_linen_oat.png", normal_tex="fabric_linen_normal.png", normal_strength=0.32)
    m["fabric_cushion_grey"] = make_mat("fabric_cushion_grey", base_color=(0.48, 0.48, 0.46, 1.0), roughness=0.90)
    m["fabric_cushion_sand"] = make_mat("fabric_cushion_sand", base_color=(0.76, 0.69, 0.58, 1.0), roughness=0.88)
    m["fabric_rug_cream"] = make_mat("fabric_rug_cream", base_color=(0.83, 0.80, 0.74, 1.0), roughness=0.94)
    m["fabric_burgundy"] = make_mat("fabric_burgundy", base_color=(0.38, 0.11, 0.11, 1.0), roughness=0.86)
    m["leather_cognac"] = make_mat("leather_cognac", roughness=0.36, tex="leather_cognac.png", normal_tex="leather_cognac_normal.png", normal_strength=0.25)
    m["lamp_blue"] = make_mat("lamp_blue", base_color=(0.28, 0.45, 0.62, 1.0), roughness=0.32, metallic=0.25)
    m["ceramic_terracotta"] = make_mat("ceramic_terracotta", base_color=(0.56, 0.24, 0.15, 1.0), roughness=0.64)
    m["ceramic_cream"] = make_mat("ceramic_cream", base_color=(0.86, 0.82, 0.75, 1.0), roughness=0.42)
    m["ceramic_ochre"] = make_mat("ceramic_ochre", base_color=(0.74, 0.58, 0.22, 1.0), roughness=0.46)
    m["ceramic_white"] = make_mat("ceramic_white", base_color=(0.92, 0.91, 0.88, 1.0), roughness=0.16)
    m["plant_green"] = make_mat("plant_green", base_color=(0.14, 0.30, 0.09, 1.0), roughness=0.42, double_sided=True)
    m["plant_light"] = make_mat("plant_light", base_color=(0.26, 0.46, 0.14, 1.0), roughness=0.40, double_sided=True)
    m["fruit_apple"] = make_mat("fruit_apple", base_color=(0.68, 0.18, 0.12, 1.0), roughness=0.34)
    m["fruit_lime"] = make_mat("fruit_lime", base_color=(0.34, 0.56, 0.14, 1.0), roughness=0.36)
    m["film_projection"] = make_mat("film_projection", roughness=0.80, emission_tex="varda_film_projection.png", emission_strength=1.35)
    m["poster_neworder"] = make_mat("poster_neworder", roughness=0.60, tex="poster_neworder.png")
    m["art_brasilia"] = make_mat("art_brasilia", roughness=0.60, tex="art_brasilia_sketch.png")
    m["art_bar_gallery1"] = make_mat("art_bar_gallery1", roughness=0.55, tex="art_bar_gallery1.png")
    m["art_bar_gallery2"] = make_mat("art_bar_gallery2", roughness=0.55, tex="art_bar_gallery2.png")
    m["bulb_warm"] = make_mat("bulb_warm", base_color=(1.0, 0.92, 0.78, 1.0), emission_color=(1.0, 0.86, 0.65, 1.0), emission_strength=4.5, roughness=0.2)
    m["led_kitchen"] = make_mat("led_kitchen", base_color=(1.0, 0.92, 0.80, 1.0), emission_color=(1.0, 0.84, 0.60, 1.0), emission_strength=5.5, roughness=0.2)
    m["book_red"] = make_mat("book_red", base_color=(0.62, 0.14, 0.12, 1.0), roughness=0.65)
    m["book_yellow"] = make_mat("book_yellow", base_color=(0.82, 0.64, 0.14, 1.0), roughness=0.60)
    m["book_blue"] = make_mat("book_blue", base_color=(0.14, 0.26, 0.48, 1.0), roughness=0.65)
    m["book_teal"] = make_mat("book_teal", base_color=(0.16, 0.40, 0.40, 1.0), roughness=0.65)
    m["book_cream"] = make_mat("book_cream", base_color=(0.86, 0.82, 0.74, 1.0), roughness=0.65)
    m["book_black"] = make_mat("book_black", base_color=(0.12, 0.12, 0.13, 1.0), roughness=0.58)
    m["bottle_amber"] = make_mat("bottle_amber", base_color=(0.56, 0.28, 0.08, 1.0), roughness=0.08, alpha=0.80)
    m["bottle_green"] = make_mat("bottle_green", base_color=(0.12, 0.36, 0.16, 1.0), roughness=0.08, alpha=0.80)
    m["bottle_blue"] = make_mat("bottle_blue", base_color=(0.12, 0.26, 0.58, 1.0), roughness=0.08, alpha=0.80)
    m["glass_crystal"] = make_mat("glass_crystal", base_color=(0.94, 0.96, 0.98, 1.0), roughness=0.03, alpha=0.26)
    return m


if __name__ == "__main__":
    generate_all_textures(force=True)
    print("Generated _v4_photo textures:", sorted(os.listdir(TEX_DIR)))
