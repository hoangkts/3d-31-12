import os
import numpy as np
import bpy

LM_SCALE = 3.5
LM_DIR = "/Volumes/Hoangnt/DEV/3Dapartment/web/public/lightmaps"


def linear_to_srgb(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


def masked_bilateral_smooth(rgb, sigma_color=0.12, passes=2):
    out = rgb.copy()
    valid = (rgb.max(axis=2) > 0.002).astype(np.float32)
    offsets = [(-1, 0, 0.7), (1, 0, 0.7), (0, -1, 0.7), (0, 1, 0.7),
               (-1, -1, 0.45), (1, -1, 0.45), (-1, 1, 0.45), (1, 1, 0.45),
               (-2, 0, 0.35), (2, 0, 0.35), (0, -2, 0.35), (0, 2, 0.35)]
    inv2s2 = 1.0 / (2.0 * sigma_color * sigma_color)
    for _ in range(passes):
        acc = out.copy()
        wsum = np.ones((out.shape[0], out.shape[1], 1), dtype=np.float32)
        for dy, dx, ws in offsets:
            n_rgb = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
            n_val = np.roll(np.roll(valid, dy, axis=0), dx, axis=1)[:, :, None]
            diff = np.mean((n_rgb - out) ** 2, axis=2, keepdims=True)
            w = ws * n_val * np.exp(-diff * inv2s2)
            acc += n_rgb * w
            wsum += w
        out = np.where(valid[:, :, None] > 0.5, acc / wsum, out)
    return out


for fname in sorted(os.listdir(LM_DIR)):
    if not fname.endswith(".hdr"):
        continue
    hdr_path = os.path.join(LM_DIR, fname)
    png_path = os.path.join(LM_DIR, fname[:-4] + ".png")
    img = bpy.data.images.load(hdr_path, check_existing=False)
    w, h = img.size
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))

    if fname.startswith("env_"):
        # Soft-tonemapped equirectangular IBL PNG (compatible everywhere, zero RGBELoader errors!)
        rgb = np.clip(arr[:, :, :3], 0.0, 20.0)
        tm = rgb / (1.0 + rgb)
        out_data = linear_to_srgb(tm)
        p50 = float(np.median(out_data))
        tag = "ENV"
    elif fname.startswith("ao_"):
        # Pure linear [0..1] crevice AO grayscale
        rgb = np.clip(arr[:, :, :3], 0.0, 1.0)
        rgb_clean = masked_bilateral_smooth(rgb, sigma_color=0.14, passes=1)
        nz = rgb_clean.max(axis=2) > 0.01
        p50 = float(np.median(rgb_clean[nz])) if np.any(nz) else 0.0
        out_data = np.clip(rgb_clean, 0.0, 1.0)
        tag = "AO"
    else:
        rgb = np.clip(arr[:, :, :3] / LM_SCALE, 0.0, 6.0)
        rgb_clean = masked_bilateral_smooth(rgb, sigma_color=0.10, passes=2)
        nz = rgb_clean.max(axis=2) > 0.005
        p50 = float(np.median(rgb_clean[nz])) if np.any(nz) else 0.0
        p95 = float(np.percentile(rgb_clean[nz], 95)) if np.any(nz) else 0.0
        out_data = linear_to_srgb(rgb_clean)
        tag = f"LM p95={p95:.3f}"

    out_img = bpy.data.images.new("TMP_PNG", width=w, height=h, alpha=False, float_buffer=False)
    out_img.colorspace_settings.name = "Non-Color"
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = out_data
    out_img.pixels.foreach_set(rgba.ravel())
    out_img.filepath_raw = png_path
    out_img.file_format = "PNG"
    out_img.save()
    bpy.data.images.remove(out_img)
    bpy.data.images.remove(img)
    os.remove(hdr_path)
    print(f"CONVERTED {fname} -> {os.path.basename(png_path)} ({w}x{h}) [{tag}] median={p50:.3f}")
