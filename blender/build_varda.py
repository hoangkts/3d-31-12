import os
import sys
import math
import json
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import materials_lib

ROOT_DIR = os.path.dirname(SCRIPT_DIR)
SPEC_PATH = os.path.join(ROOT_DIR, "data", "floorplan_spec.json")


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_or_make_col(name):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def box_uv(bm, scale=1.0):
    """Assign clean real-world box-projected UV0 ('UVMap') to all faces of bmesh."""
    uv_layer = bm.loops.layers.uv.get("UVMap")
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * scale, co.y * scale)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y * scale, co.z * scale)
            else:
                loop[uv_layer].uv = (co.x * scale, co.z * scale)


def planar_uv_quad(bm, u_axis, v_axis, origin, w, h):
    uv_layer = bm.loops.layers.uv.get("UVMap")
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for loop in f.loops:
            d = loop.vert.co - origin
            loop[uv_layer].uv = (d.dot(u_axis) / max(1e-4, w), d.dot(v_axis) / max(1e-4, h))


def _finalize_obj(bm, name, mat, col, uv_scale=1.0, smooth=False, do_uv=True, location=(0, 0, 0)):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if do_uv:
        box_uv(bm, scale=uv_scale)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    if mat is not None:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    col.objects.link(obj)
    return obj


def add_box(bm, x0, y0, z0, x1, y1, z1, bevel=0.0):
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    if sx < 1e-4 or sy < 1e-4 or sz < 1e-4:
        return
    m = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    if bevel > 0.0:
        verts = res["verts"]
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)


def add_cyl(bm, cx, cy, z0, z1, r_bot, r_top=None, segs=24):
    if r_top is None:
        r_top = r_bot
    h = z1 - z0
    m = Matrix.Translation((cx, cy, (z0 + z1) * 0.5))
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r_bot, radius2=r_top, depth=h, matrix=m)


def add_sphere(bm, cx, cy, cz, rx, ry=None, rz=None, segs=16, rings=10):
    if ry is None:
        ry = rx
    if rz is None:
        rz = rx
    m = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((rx, ry, rz, 1.0))
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=1.0, matrix=m)


def add_oriented_box(bm, p0, p1, thickness, z0, z1, bevel=0.0):
    """Create a wall/box running from 2D point p0=(x0,y0) to p1=(x1,y1) centered on the line."""
    v0 = Vector((p0[0], p0[1], 0.0))
    v1 = Vector((p1[0], p1[1], 0.0))
    d = v1 - v0
    L = d.length
    if L < 1e-4:
        return
    ang = math.atan2(d.y, d.x)
    mid = (v0 + v1) * 0.5
    m = Matrix.Translation((mid.x, mid.y, (z0 + z1) * 0.5)) @ Matrix.Rotation(ang, 4, "Z") @ Matrix.Diagonal((L, thickness, z1 - z0, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    if bevel > 0.0:
        edges = list({e for v in res["verts"] for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)


def add_rotated_box(bm, cx, cy, z0, z1, sx, sy, yaw_deg=0.0, bevel=0.0):
    m = (Matrix.Translation((cx, cy, (z0 + z1) * 0.5))
         @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
         @ Matrix.Diagonal((sx, sy, z1 - z0, 1.0)))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    if bevel > 0.0:
        edges = list({e for v in res["verts"] for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)


def add_poly_slab(bm, pts_2d, z0, z1):
    """Extrude a 2D polygon cleanly from z0 to z1."""
    bot = [bm.verts.new((x, y, z0)) for (x, y) in pts_2d]
    top = [bm.verts.new((x, y, z1)) for (x, y) in pts_2d]
    bm.faces.new(list(reversed(bot)))
    bm.faces.new(top)
    n = len(pts_2d)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([bot[i], bot[j], top[j], top[i]])


def add_lathe(bm, cx, cy, z0, rz_pts, segs=28, cap_bottom=True):
    """Smooth revolved profile from list of (radius, z_offset) tuples."""
    rings = []
    for (r, zz) in rz_pts:
        ring = []
        for s in range(segs):
            a = (s / segs) * math.pi * 2.0
            ring.append(bm.verts.new((cx + math.cos(a) * r, cy + math.sin(a) * r, z0 + zz)))
        rings.append(ring)
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segs):
            s2 = (s + 1) % segs
            bm.faces.new([r0[s], r0[s2], r1[s2], r1[s]])
    if cap_bottom and len(rings) > 0:
        bm.faces.new(list(reversed(rings[0])))


def add_tube_path(bm, pts, r=0.008, segs=8):
    """Create a smooth connected curved tube along a 3D polyline."""
    if len(pts) < 2:
        return
    rings = []
    for i, p in enumerate(pts):
        p = Vector(p)
        if i == 0:
            t = (Vector(pts[1]) - p).normalized()
        elif i == len(pts) - 1:
            t = (p - Vector(pts[-2])).normalized()
        else:
            t = (Vector(pts[i + 1]) - Vector(pts[i - 1])).normalized()
        up = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
        u = t.cross(up).normalized()
        v = t.cross(u).normalized()
        ring = []
        for s in range(segs):
            a = (s / segs) * math.pi * 2.0
            ring.append(bm.verts.new(p + (u * math.cos(a) + v * math.sin(a)) * r))
        rings.append(ring)
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segs):
            s2 = (s + 1) % segs
            bm.faces.new([r0[s], r0[s2], r1[s2], r1[s]])


def add_heart_leaf(bm, pos, forward, up_dir, length=0.10, width=0.075):
    """Sculpted curved folded heart-shaped botanical leaf (pothos/philodendron)."""
    f = Vector(forward).normalized()
    u = Vector(up_dir).normalized()
    r = f.cross(u).normalized()
    u = r.cross(f).normalized()
    p = Vector(pos)
    # Center spine (slightly arched down) + curved left/right lobes
    c0 = bm.verts.new(p)
    c1 = bm.verts.new(p + f * (length * 0.48) + u * (length * 0.12))
    c2 = bm.verts.new(p + f * length - u * (length * 0.14))
    l1 = bm.verts.new(p + f * (length * 0.25) - r * (width * 0.56) + u * (length * 0.18))
    r1 = bm.verts.new(p + f * (length * 0.25) + r * (width * 0.56) + u * (length * 0.18))
    l2 = bm.verts.new(p + f * (length * 0.68) - r * (width * 0.36) + u * (length * 0.04))
    r2 = bm.verts.new(p + f * (length * 0.68) + r * (width * 0.36) + u * (length * 0.04))
    bm.faces.new([c0, l1, c1])
    bm.faces.new([c0, c1, r1])
    bm.faces.new([l1, l2, c2, c1])
    bm.faces.new([c1, c2, r2, r1])


def add_monstera_leaf(bm, pos, yaw_rad, pitch_rad, size=0.28):
    """Sculpted curved lobed monstera leaf with graceful downward tip arch."""
    m = (Matrix.Translation(pos)
         @ Matrix.Rotation(yaw_rad, 4, "Z")
         @ Matrix.Rotation(pitch_rad, 4, "X"))
    # 5 arched spine points + wide notched lateral lobes
    p0 = bm.verts.new(m @ Vector((0, 0, 0)))
    p1 = bm.verts.new(m @ Vector((0, size * 0.38, size * 0.06)))
    p2 = bm.verts.new(m @ Vector((0, size * 0.72, size * 0.02)))
    p3 = bm.verts.new(m @ Vector((0, size * 1.02, -size * 0.12)))
    l1 = bm.verts.new(m @ Vector((-size * 0.36, size * 0.22, size * 0.11)))
    l2 = bm.verts.new(m @ Vector((-size * 0.44, size * 0.54, size * 0.08)))
    l3 = bm.verts.new(m @ Vector((-size * 0.24, size * 0.84, -size * 0.02)))
    r1 = bm.verts.new(m @ Vector((size * 0.36, size * 0.22, size * 0.11)))
    r2 = bm.verts.new(m @ Vector((size * 0.44, size * 0.54, size * 0.08)))
    r3 = bm.verts.new(m @ Vector((size * 0.24, size * 0.84, -size * 0.02)))
    bm.faces.new([p0, l1, p1]); bm.faces.new([p0, p1, r1])
    bm.faces.new([l1, l2, p2, p1]); bm.faces.new([p1, p2, r2, r1])
    bm.faces.new([l2, l3, p3, p2]); bm.faces.new([p2, p3, r3, r2])


def add_pothos_plant(bm_pot, bm_stem, bm_leaf, cx, cy, z0, trail_vec=(0, -1), n_stems=4, length=0.66):
    """Smooth stoneware bowl planter with curving drooping vine tendrils + heart-shaped leaves."""
    add_lathe(bm_pot, cx, cy, z0, [(0.11, 0.0), (0.155, 0.045), (0.175, 0.11), (0.165, 0.15), (0.14, 0.15), (0.14, 0.11)], segs=24)
    tx, ty = trail_vec
    tlen = max(1e-4, math.hypot(tx, ty))
    tx, ty = tx / tlen, ty / tlen
    nx, ny = -ty, tx
    for s in range(n_stems):
        lat = (s - (n_stems - 1) * 0.5) * 0.095
        pts = []
        n_seg = 9
        for k in range(n_seg):
            u = k / (n_seg - 1)
            out = 0.06 + u * 0.22 + math.sin(u * 3.8 + s) * 0.04
            zz = z0 + 0.14 + math.sin(u * 1.4) * 0.04 - (u ** 1.35) * (length + (s % 2) * 0.16)
            pts.append((cx + tx * out + nx * (lat + math.sin(u * 5.0 + s) * 0.03),
                        cy + ty * out + ny * (lat + math.cos(u * 4.5 + s) * 0.03),
                        zz))
        add_tube_path(bm_stem, pts, r=0.0045, segs=6)
        for k in range(1, n_seg):
            p = pts[k]
            yaw = math.atan2(ty, tx) + math.sin(k * 1.7 + s * 2.1) * 0.85
            add_heart_leaf(bm_leaf, p, (math.cos(yaw), math.sin(yaw), -0.45), (0, 0, 1), length=0.095, width=0.072)


def add_monstera_vase(bm_vase, bm_stem, bm_leaf, cx, cy, z0, scale=1.0, pot=False):
    if pot:
        add_lathe(bm_vase, cx, cy, z0, [(0.11 * scale, 0.0), (0.145 * scale, 0.08 * scale), (0.155 * scale, 0.26 * scale), (0.142 * scale, 0.28 * scale), (0.13 * scale, 0.28 * scale)], segs=24)
        base_z = z0 + 0.22 * scale
    else:
        add_lathe(bm_vase, cx, cy, z0, [(0.055 * scale, 0.0), (0.068 * scale, 0.14 * scale), (0.058 * scale, 0.21 * scale), (0.053 * scale, 0.21 * scale)], segs=22)
        base_z = z0 + 0.14 * scale
    n_l = 6 if pot else 3
    for i in range(n_l):
        yaw = i * (2 * math.pi / n_l) + 0.35
        reach = (0.18 + (i % 2) * 0.09) * scale
        h_top = (0.28 + (i % 3) * 0.11) * scale
        ex = cx + math.cos(yaw) * reach
        ey = cy + math.sin(yaw) * reach
        ez = base_z + h_top
        add_tube_path(bm_stem, [(cx, cy, base_z - 0.06 * scale), (cx + math.cos(yaw) * reach * 0.45, cy + math.sin(yaw) * reach * 0.45, base_z + h_top * 0.72), (ex, ey, ez)], r=0.008 * scale, segs=6)
        add_monstera_leaf(bm_leaf, (ex, ey, ez), yaw - math.pi * 0.5, math.radians(-28 + (i % 3) * 14), size=(0.28 if pot else 0.24) * scale)


def add_gypsophila_vase(bm_vase, bm_stem, bm_flower, cx, cy, z0):
    """Smooth fluted ivory ceramic bottle vase + delicate airy cloud of baby's breath florets."""
    add_lathe(bm_vase, cx, cy, z0, [(0.065, 0.0), (0.088, 0.06), (0.082, 0.14), (0.036, 0.20), (0.034, 0.24), (0.030, 0.24)], segs=28)
    for s in range(14):
        ang = s * (2 * math.pi / 14) + (s % 3) * 0.18
        spread = 0.04 + (s % 4) * 0.028
        h = 0.18 + (s % 5) * 0.042
        mx = cx + math.cos(ang) * spread * 0.45
        my = cy + math.sin(ang) * spread * 0.45
        tx = cx + math.cos(ang) * spread
        ty = cy + math.sin(ang) * spread
        add_tube_path(bm_stem, [(cx, cy, z0 + 0.20), (mx, my, z0 + 0.24 + h * 0.55), (tx, ty, z0 + 0.24 + h)], r=0.0022, segs=4)
        # Delicate tiny floret cluster (6-8mm blooms!)
        for f in range(8):
            fa = f * 0.78 + s
            fr = 0.012 + (f % 3) * 0.012
            fz = (f % 3 - 1) * 0.014
            add_sphere(bm_flower, tx + math.cos(fa) * fr, ty + math.sin(fa) * fr, z0 + 0.24 + h + fz, 0.008, 0.008, 0.007, segs=6, rings=5)


def build_cobogo_screen(bm_terra, bm_frame, bm_glass, x_start, x_end, y_front, depth, z_start, z_end, cutouts):
    """Build 3D hollow running-bond red ceramic cobogó blocks with white-framed square window cutouts."""
    bw = 0.29
    bh = 0.145
    wt = 0.019
    y0, y1 = y_front, y_front + depth

    def in_cutout(cx, cz):
        for (cx0, cx1, cz0, cz1) in cutouts:
            if cx >= cx0 and cx <= cx1 and cz >= cz0 and cz <= cz1:
                return True
        return False

    # Build white frame + glass for each square cutout
    fw = 0.045
    for (cx0, cx1, cz0, cz1) in cutouts:
        add_box(bm_frame, cx0, y0 - 0.02, cz0, cx1, y1 + 0.02, cz0 + fw)
        add_box(bm_frame, cx0, y0 - 0.02, cz1 - fw, cx1, y1 + 0.02, cz1)
        add_box(bm_frame, cx0, y0 - 0.02, cz0 + fw, cx0 + fw, y1 + 0.02, cz1 - fw)
        add_box(bm_frame, cx1 - fw, y0 - 0.02, cz0 + fw, cx1, y1 + 0.02, cz1 - fw)
        ym = (y0 + y1) * 0.5
        add_box(bm_glass, cx0 + fw, ym - 0.005, cz0 + fw, cx1 - fw, ym + 0.005, cz1 - fw)

    # Running-bond rows
    z = z_start
    row = 0
    while z + bh <= z_end + 0.02:
        zt = min(z + bh, z_end)
        off = (bw * 0.5) if (row % 2 == 1) else 0.0
        x = x_start - off
        while x < x_end:
            xa = max(x, x_start)
            xb = min(x + bw, x_end)
            if xb - xa > 0.04:
                # Clip against cutouts on X/Z by testing cell center
                cx, cz = (xa + xb) * 0.5, (z + zt) * 0.5
                if not in_cutout(cx, cz):
                    # Check partial overlap with cutout bounds
                    skip = False
                    for (cx0, cx1, cz0, cz1) in cutouts:
                        if xa < cx1 - 0.005 and xb > cx0 + 0.005 and z < cz1 - 0.005 and zt > cz0 + 0.005:
                            # Trim X if edge sticks into cutout
                            if xa < cx0 < xb:
                                xb = cx0
                            elif xa < cx1 < xb:
                                xa = cx1
                            else:
                                skip = True
                    if not skip and xb - xa > 0.04:
                        # 4 hollow sides of the block (horizontal top/bot mortar bars + 2 vertical walls)
                        add_box(bm_terra, xa, y0, z, xb, y1, z + wt)
                        add_box(bm_terra, xa, y0, zt - wt, xb, y1, zt)
                        add_box(bm_terra, xa, y0, z + wt, xa + wt, y1, zt - wt)
                        add_box(bm_terra, xb - wt, y0, z + wt, xb, y1, zt - wt)
            x += bw
        z += bh
        row += 1


def build_ribbon_window(bm_alum, bm_glass, x0, x1, y_line, z_bot, z_transom, z_top, bay_width=1.25):
    """Modernist Brasília aluminum ribbon window with tilting clerestory upper band."""
    fd = 0.08
    fw = 0.045
    y0, y1 = y_line - fd * 0.5, y_line + fd * 0.5
    # Perimeter frame + transom
    add_box(bm_alum, x0, y0, z_bot, x1, y1, z_bot + fw)
    add_box(bm_alum, x0, y0, z_transom - fw * 0.6, x1, y1, z_transom + fw * 0.6)
    add_box(bm_alum, x0, y0, z_top - fw, x1, y1, z_top)
    n_bays = max(1, int(round((x1 - x0) / bay_width)))
    bw = (x1 - x0) / n_bays
    for i in range(n_bays + 1):
        xm = x0 + i * bw
        add_box(bm_alum, xm - fw * 0.45, y0, z_bot, xm + fw * 0.45, y1, z_top)
    # Subtle glass panes
    add_box(bm_glass, x0 + fw, y_line - 0.005, z_bot + fw, x1 - fw, y_line + 0.005, z_top - fw)
    # Clerestory inner sash frames
    for i in range(n_bays):
        xa = x0 + i * bw + fw * 0.5
        xb = x0 + (i + 1) * bw - fw * 0.5
        add_box(bm_alum, xa, y0 + 0.015, z_transom + 0.03, xb, y1 - 0.015, z_transom + 0.06)
        add_box(bm_alum, xa, y0 + 0.015, z_top - 0.06, xb, y1 - 0.015, z_top - 0.03)
        # Small black-metal latch handle on transom
        if i % 2 == 0:
            xm = (xa + xb) * 0.5
            add_box(bm_alum, xm - 0.03, y1, z_transom + 0.02, xm + 0.03, y1 + 0.04, z_transom + 0.06)


def slanted_x(y):
    """Return center X of the slanted east wall at given Y."""
    x0, y0 = 11.67, 3.63
    x1, y1 = 12.98, 11.79
    t = (y - y0) / (y1 - y0)
    return x0 + t * (x1 - x0)


def build_sliding_acoustic_window(bm_alum, bm_glass, x0, x1, y_line, z_bot, z_top, stiles=()):
    """Clean sliding glass acoustic window with NO horizontal mid-transom bar (matches 01_photo_13.jpg!)."""
    fd = 0.07
    fw = 0.036
    y0, y1 = y_line - fd * 0.5, y_line + fd * 0.5
    add_box(bm_alum, x0, y0, z_bot, x1, y1, z_bot + fw)
    add_box(bm_alum, x0, y0, z_top - fw, x1, y1, z_top)
    add_box(bm_alum, x0, y0, z_bot, x0 + fw, y1, z_top)
    add_box(bm_alum, x1 - fw, y0, z_bot, x1, y1, z_top)
    for sx in stiles:
        add_box(bm_alum, sx - fw * 0.45, y0, z_bot, sx + fw * 0.45, y1, z_top)
    add_box(bm_glass, x0 + fw, y_line - 0.005, z_bot + fw, x1 - fw, y_line + 0.005, z_top - fw)


def build_apartment():
    clear_scene()
    with open(SPEC_PATH) as f:
        spec = json.load(f)

    mats = materials_lib.get_material_palette()
    col_shell_main = get_or_make_col("ShellMain")
    col_shell_detail = get_or_make_col("ShellDetail")
    col_furn_main = get_or_make_col("FurnMain")
    col_furn_props = get_or_make_col("FurnProps")
    col_glass = get_or_make_col("Glass")
    col_emis = get_or_make_col("Emissive")
    col_doors = get_or_make_col("Doors")

    # =========================================================
    # 1. FLOORS (flush at Z = 0.00)
    # =========================================================
    bm_parq = bmesh.new()
    # Living 01, Office 04, Hall 05, Guest 07, Suite 08
    add_poly_slab(bm_parq, [(0.22, 0.14), (13.70, 0.14), (13.70, 3.55), (11.62, 3.55), (11.88, 5.20), (3.42, 5.20), (3.42, 5.36), (0.22, 5.36)], -0.10, 0.0)
    add_box(bm_parq, 2.42, 5.18, -0.10, 4.44, 7.52, 0.0)  # Hall 05
    add_box(bm_parq, 0.20, 7.42, -0.10, 6.72, 11.45, 0.0)  # Suite 08
    _finalize_obj(bm_parq, "Shell_Floor_Parquet", mats["taco_parquet"], col_shell_main, uv_scale=1.25)

    bm_porc = bmesh.new()
    # Kitchen 02 + Laundry 03 (exact polygon up to slanted wall)
    add_poly_slab(bm_porc, [(6.86, 5.18), (11.88, 5.18), (12.90, 11.48), (6.86, 11.48)], -0.10, 0.0)
    _finalize_obj(bm_porc, "Shell_Floor_Porcelain", mats["porcelain_kitchen"], col_shell_main, uv_scale=0.83)

    bm_hyd = bmesh.new()
    add_box(bm_hyd, 4.40, 5.28, -0.10, 6.44, 7.38, 0.0)  # Bath 06
    add_box(bm_hyd, 0.20, 5.34, -0.10, 2.40, 7.76, 0.0)  # Bath 09
    _finalize_obj(bm_hyd, "Shell_Floor_Hydraulic", mats["hydraulic_brasilia"], col_shell_main, uv_scale=1.25)

    # =========================================================
    # 2. WALLS & PARTITIONS (White Plaster + Concrete + Terracotta)
    # =========================================================
    bm_wall = bmesh.new()
    bm_base = bmesh.new()
    bm_conc = bmesh.new()
    bm_fluted_dark = bmesh.new()
    bm_terra_plaster = bmesh.new()
    bm_cobogo = bmesh.new()
    bm_alum = bmesh.new()
    bm_glass = bmesh.new()
    bm_terrazzo = bmesh.new()
    bm_ceil = bmesh.new()

    H = 2.72
    H_C = 2.95

    # --- Exterior West Gable (X = 0.00..0.28 / 0.21) ---
    add_box(bm_wall, 0.00, 0.00, 0.0, 0.28, 5.25, H)
    # Bathroom 09 west wall with frosted window opening (Y=6.05..7.15, Z=1.48..2.28)
    add_box(bm_wall, 0.00, 5.25, 0.0, 0.21, 6.05, H)
    add_box(bm_wall, 0.00, 7.15, 0.0, 0.21, 11.79, H)
    add_box(bm_wall, 0.00, 6.05, 0.0, 0.21, 7.15, 1.48)
    add_box(bm_wall, 0.00, 6.05, 2.28, 0.21, 7.15, H)
    add_box(bm_alum, 0.04, 6.05, 1.48, 0.14, 7.15, 1.53)
    add_box(bm_alum, 0.04, 6.05, 2.23, 0.14, 7.15, 2.28)
    add_box(bm_alum, 0.04, 6.05, 1.48, 0.14, 6.10, 2.28)
    add_box(bm_alum, 0.04, 7.10, 1.48, 0.14, 7.15, 2.28)
    add_box(bm_glass, 0.08, 6.10, 1.53, 0.10, 7.10, 2.23)

    # --- Exterior Front Facade (Y = 0.00..0.18, NE Ribbon Windows) ---
    add_box(bm_wall, 0.00, 0.00, 0.0, 13.84, 0.18, 0.62)  # continuous apron
    add_box(bm_wall, 0.00, 0.00, 2.48, 13.84, 0.18, H)  # continuous spandrel lintel
    # Structural vertical piers separating windows
    add_box(bm_wall, 0.00, 0.00, 0.62, 0.30, 0.18, 2.48)
    add_box(bm_wall, 3.32, 0.00, 0.62, 3.48, 0.18, 2.48)
    add_box(bm_wall, 13.68, 0.00, 0.62, 13.84, 0.18, 2.48)
    # Ribbon windows (Guest 07, Living 01 + Office 04 continuous)
    build_ribbon_window(bm_alum, bm_glass, 0.30, 3.32, 0.10, 0.62, 1.98, 2.48, bay_width=1.00)
    build_ribbon_window(bm_alum, bm_glass, 3.48, 13.68, 0.10, 0.62, 1.98, 2.48, bay_width=1.28)
    # Blind pelmet box above front ribbon windows
    add_box(bm_alum, 0.30, 0.18, 2.44, 3.32, 0.28, 2.60)
    add_box(bm_alum, 3.48, 0.18, 2.44, 13.68, 0.28, 2.60)
    # Granite/terrazzo narrow sill lip along front windows
    add_box(bm_terrazzo, 0.28, 0.02, 0.60, 3.32, 0.22, 0.64)
    add_box(bm_terrazzo, 3.48, 0.02, 0.60, 13.68, 0.22, 0.64)

    # --- Office East Gable & North Wall ---
    add_box(bm_wall, 13.68, 0.00, 0.0, 13.84, 3.63, H)
    add_box(bm_wall, 10.65, 3.48, 0.0, 13.84, 3.63, H)
    # Small return nib for muxarabi door track stop
    add_box(bm_wall, 10.65, 3.42, 0.0, 10.78, 3.63, H)

    # --- Slanted East Party / Stairwell Wall: (11.67, 3.63) -> (12.98, 11.79) ---
    # Segment A: corner to Main Entrance Door (Y=3.63..3.76)
    p_s0 = (slanted_x(3.55), 3.55)
    p_d1a = (slanted_x(3.74), 3.74)
    p_d1b = (slanted_x(4.60), 4.60)
    p_d2a = (slanted_x(10.62), 10.62)
    p_d2b = (slanted_x(11.40), 11.40)
    p_s1 = (slanted_x(11.79), 11.79)
    add_oriented_box(bm_wall, p_s0, p_d1a, 0.18, 0.0, H_C)
    add_oriented_box(bm_wall, p_d1a, p_d1b, 0.18, 2.18, H_C)  # lintel above Main Entry
    add_oriented_box(bm_wall, p_d1b, p_d2a, 0.18, 0.0, H_C)
    add_oriented_box(bm_wall, p_d2a, p_d2b, 0.18, 2.15, H_C)  # lintel above Service Entry
    add_oriented_box(bm_wall, p_d2b, p_s1, 0.18, 0.0, H_C)
    # Fill tiny corner triangle between office north wall and slanted wall
    add_box(bm_wall, 11.55, 3.48, 0.0, 11.82, 3.68, H)

    # --- Rear Cobogó Facade (Y = 11.42..11.79, SW) ---
    # Master Suite 08 bay (X = 0.21..6.66)
    add_box(bm_wall, 0.00, 11.42, 0.0, 6.66, 11.79, 0.58)  # apron below window seat
    add_box(bm_wall, 0.00, 11.42, 2.48, 6.66, 11.79, H)  # lintel
    # Terracotta plastered side reveals of deep cobogó niche
    add_box(bm_terra_plaster, 0.20, 11.42, 0.58, 0.28, 11.79, 2.48)
    add_box(bm_terra_plaster, 6.56, 11.42, 0.58, 6.68, 11.79, 2.48)
    add_box(bm_terra_plaster, 0.20, 11.42, 2.44, 6.68, 11.79, 2.50)
    # 3D hollow red ceramic cobogó screen with 2 white-framed clear square window cutouts
    build_cobogo_screen(
        bm_cobogo, bm_alum, bm_glass,
        x_start=0.28, x_end=6.56, y_front=11.62, depth=0.16, z_start=0.60, z_end=2.45,
        cutouts=[(4.22, 5.14, 0.88, 1.80), (1.30, 2.15, 0.88, 1.80)]
    )
    # Inner white aluminum sliding acoustic glass windows (perimeter only — NO mid mullions!) + blind pelmet
    build_sliding_acoustic_window(bm_alum, bm_glass, 0.21, 6.66, 11.44, 0.58, 2.46, stiles=())
    add_box(bm_alum, 0.21, 11.28, 2.44, 6.66, 11.42, 2.60)

    # Central structural concrete wall pier between Master Suite 08 & Kitchen/Laundry 02/03
    add_box(bm_wall, 6.66, 5.18, 0.0, 6.92, 11.79, H_C)
    # Laundry left bay (X = 6.92..8.88)
    add_box(bm_wall, 6.92, 11.42, 0.0, 8.88, 11.79, 1.08)
    add_box(bm_wall, 6.92, 11.42, 2.48, 8.88, 11.79, H_C)
    build_ribbon_window(bm_alum, bm_glass, 6.92, 8.88, 11.46, 1.08, 2.42, 2.48, bay_width=0.98)
    # Concrete pier between laundry window & cobogó bay
    add_box(bm_wall, 8.88, 11.40, 0.0, 9.10, 11.79, H_C)

    # Kitchen/Laundry right cobogó bay (X = 9.10..12.88) — open view from dining table!
    add_box(bm_wall, 9.10, 11.42, 0.0, 12.92, 11.79, 0.72)  # low apron
    add_box(bm_wall, 9.10, 11.42, 2.48, 12.92, 11.79, H_C)
    add_box(bm_terrazzo, 9.10, 11.38, 0.72, 12.82, 11.64, 0.76)  # honed sill cap
    # Orange-terracotta plaster reveal matching 00_photo_15.jpg & 16_photo_18.jpg
    add_box(bm_terra_plaster, 9.08, 11.42, 0.72, 9.16, 11.79, 2.48)
    add_box(bm_terra_plaster, 12.68, 11.42, 0.72, 12.88, 11.79, 2.48)
    add_box(bm_terra_plaster, 9.08, 11.42, 2.44, 12.88, 11.79, 2.50)
    build_cobogo_screen(
        bm_cobogo, bm_alum, bm_glass,
        x_start=9.16, x_end=12.68, y_front=11.62, depth=0.16, z_start=0.74, z_end=2.45,
        cutouts=[(10.35, 11.28, 0.90, 1.82)]
    )
    # Sliding acoustic track at rear laundry bay
    add_box(bm_alum, 9.10, 11.42, 2.42, 12.75, 11.50, 2.52)

    # --- Interior Partitions ---
    # Guest 07 / Living 01 wall (solid white cinema projection wall on Living side!)
    add_box(bm_wall, 3.32, 0.18, 0.0, 3.48, 5.36, H)
    # Guest 07 / Bath 09 wall + Door_GuestRoom lintel (X=2.52..3.32, Y=5.25)
    add_box(bm_wall, 0.21, 5.18, 0.0, 2.52, 5.36, H)
    add_box(bm_wall, 2.52, 5.18, 2.15, 3.32, 5.36, H)
    # Bath 09 east wall
    add_box(bm_wall, 2.33, 5.36, 0.0, 2.50, 7.72, H)
    # Bath 09 north wall with sliding pocket door opening X=1.15..1.85
    add_box(bm_wall, 0.21, 7.72, 0.0, 1.15, 7.86, H)
    add_box(bm_wall, 1.85, 7.72, 0.0, 2.50, 7.86, H)
    add_box(bm_wall, 1.15, 7.72, 2.15, 1.85, 7.86, H)
    # Master Suite 08 south wall + Door_MasterSuite lintel (X=2.52..3.28)
    add_box(bm_wall, 2.52, 7.36, 2.15, 3.28, 7.50, H)
    add_box(bm_wall, 3.28, 7.36, 0.0, 6.66, 7.50, H)
    # Social Bathroom 06 enclosure (X=4.35..6.66, Y=5.18..7.36)
    add_box(bm_wall, 4.35, 5.18, 0.0, 6.66, 5.32, H)  # south wall (facing Living!)
    add_box(bm_wall, 6.38, 5.32, 0.0, 6.66, 7.36, H)  # east wet-shaft wall
    # West wall of Bath 06 with Door_BathSocial opening Y=6.08..6.76
    add_box(bm_wall, 4.35, 5.32, 0.0, 4.47, 6.08, H)
    add_box(bm_wall, 4.35, 6.76, 0.0, 4.47, 7.36, H)
    add_box(bm_wall, 4.35, 6.08, 2.15, 4.47, 6.76, H)
    # Short white wall nib left of Kitchen bar/drop-beam (offset Y=5.22..5.36 to prevent z-fight with drop-beam!)
    add_box(bm_wall, 6.66, 5.22, 0.0, 7.05, 5.36, H)

    # Kitchen / Laundry vertical fluted dark-concrete divider wall (matches 00_photo_15.jpg & 15_photo_17.jpg)
    add_box(bm_fluted_dark, 6.92, 9.15, 0.0, 9.15, 9.31, 2.45)
    # Kitchen wall behind fridge/tall unit? No, tall white cabinetry stands directly along slanted east wall!
    # Right side of kitchen cabinetry back panel (fluted dark concrete wrap at corner matching 15_photo_17.jpg)
    add_box(bm_fluted_dark, 6.92, 9.08, 0.0, 9.15, 9.15, 2.95)
    # Laundry sliding glass track header
    add_box(bm_alum, 7.62, 9.30, 2.40, 7.68, 11.42, 2.46)
    add_box(bm_alum, 7.62, 9.30, 0.00, 7.68, 11.42, 0.02)

    # White baseboards (8cm high along interior plaster walls)
    add_box(bm_base, 3.48, 0.18, 0.0, 3.50, 5.18, 0.08)
    add_box(bm_base, 4.35, 5.16, 0.0, 6.66, 5.18, 0.08)
    add_box(bm_base, 0.28, 0.18, 0.0, 0.30, 5.18, 0.08)
    add_box(bm_base, 3.30, 0.18, 0.0, 3.32, 5.18, 0.08)
    add_box(bm_base, 0.21, 7.50, 0.0, 0.23, 11.42, 0.08)
    add_box(bm_base, 6.64, 7.50, 0.0, 6.66, 11.42, 0.08)
    add_box(bm_base, 3.28, 7.50, 0.0, 6.66, 7.52, 0.08)
    add_box(bm_base, 10.78, 3.46, 0.0, 13.68, 3.48, 0.08)

    # --- Exposed 1961 Raw Concrete Structure ---
    # Cylindrical column in Living Room 01 (center 6.70, 1.45, radius 0.24)
    add_cyl(bm_conc, 6.70, 1.45, 0.0, H, 0.24, 0.24, segs=32)
    # Exposed concrete ceiling slab over Kitchen 02 & Laundry 03 (Z = 2.95)
    add_poly_slab(bm_conc, [(6.66, 5.18), (11.95, 5.18), (13.02, 11.79), (6.66, 11.79)], H_C, H_C + 0.18)
    # Signature deep cantilevered concrete drop-beam above the floating concrete bar! (matches 00_photo_15.jpg & 14_photo_16.jpg)
    add_box(bm_conc, 6.66, 5.14, 2.12, 9.10, 5.56, H_C)
    # Longitudinal beam along X=6.66..7.02 (between Suite & Kitchen)
    add_box(bm_conc, 6.66, 5.18, 2.48, 7.02, 11.50, H_C)
    # Transverse beam over Kitchen/Laundry divider
    add_box(bm_conc, 6.92, 9.10, 2.45, 12.65, 9.42, H_C)
    # Rear transverse beam inside Laundry cobogó edge
    add_box(bm_conc, 6.92, 11.16, 2.50, 12.88, 11.46, H_C)

    # --- Smooth White Plaster Ceilings (Z = 2.72) ---
    # Living 01 + Office 04
    add_poly_slab(bm_ceil, [(3.32, 0.0), (13.84, 0.0), (13.84, 3.63), (11.88, 3.63), (11.95, 5.18), (3.32, 5.18)], H, H + 0.16)
    # Guest 07 + Bath 09 + Hall 05 + Bath 06 + Suite 08
    add_box(bm_ceil, 0.0, 0.0, H, 3.40, 5.36, H + 0.16)
    add_box(bm_ceil, 0.0, 5.36, H, 6.72, 11.79, H + 0.16)
    # Bulkhead closure between Living plaster ceiling (2.72) and Kitchen concrete slab (2.95)
    add_box(bm_wall, 9.10, 5.12, H, 11.95, 5.20, H_C)
    add_box(bm_wall, 6.66, 5.12, H, 6.72, 5.20, H_C)

    # Track lighting rails & spotlights (white matte aluminum)
    bm_bulb = bmesh.new()
    tracks = [
        ((3.80, 1.40), (9.90, 1.40), H - 0.02, 5),
        ((3.80, 4.45), (10.50, 4.45), H - 0.02, 4),
        ((10.95, 1.80), (13.20, 1.80), H - 0.02, 2),
        ((1.20, 10.75), (6.00, 10.75), H - 0.02, 3),
        ((9.50, 10.40), (12.10, 10.40), H_C - 0.02, 2),
    ]
    for (p0, p1, tz, n_spots) in tracks:
        add_oriented_box(bm_alum, p0, p1, 0.035, tz - 0.025, tz)
        for i in range(n_spots):
            t = (i + 0.5) / n_spots
            sx = p0[0] + t * (p1[0] - p0[0])
            sy = p0[1] + t * (p1[1] - p0[1])
            add_cyl(bm_alum, sx, sy, tz - 0.11, tz - 0.025, 0.028, 0.028, segs=12)
            add_cyl(bm_bulb, sx, sy, tz - 0.115, tz - 0.105, 0.020, 0.020, segs=12)

    _finalize_obj(bm_wall, "Shell_Walls_Plaster", mats["plaster_white"], col_shell_main, uv_scale=0.4)
    _finalize_obj(bm_base, "Shell_Baseboards", mats["lacquer_white"], col_shell_main, uv_scale=0.5)
    _finalize_obj(bm_ceil, "Shell_Ceilings", mats["plaster_ceiling"], col_shell_main, uv_scale=0.35)
    _finalize_obj(bm_conc, "Shell_Concrete_Raw", mats["concrete_raw"], col_shell_main, uv_scale=0.55)
    _finalize_obj(bm_fluted_dark, "Shell_Concrete_Fluted_Dark", mats["concrete_fluted_dark"], col_shell_main, uv_scale=0.8)
    _finalize_obj(bm_terra_plaster, "Shell_Terracotta_Reveals", mats["terracotta_plaster"], col_shell_main, uv_scale=0.6)
    _finalize_obj(bm_cobogo, "Shell_Cobogos", mats["cobogo_terracotta"], col_shell_detail, uv_scale=2.2)
    _finalize_obj(bm_alum, "Shell_WindowFrames_Tracks", mats["window_alum"], col_shell_detail, uv_scale=1.0)
    _finalize_obj(bm_terrazzo, "Shell_Sills_Terrazzo", mats["terrazzo_sill"], col_shell_main, uv_scale=1.1)
    _finalize_obj(bm_glass, "Glass_Windows", mats["glass_clear"], col_glass, uv_scale=1.0)
    _finalize_obj(bm_bulb, "Emissive_TrackBulbs", mats["bulb_warm"], col_emis, uv_scale=1.0)

    # =========================================================
    # 3. BUILT-IN MILLWORK & STYLISH FURNITURE (Furn_*)
    # =========================================================
    bm_oak = bmesh.new()
    bm_terr_furn = bmesh.new()
    bm_walnut = bmesh.new()
    bm_lacq = bmesh.new()
    bm_marb = bmesh.new()
    bm_fluted_light = bmesh.new()
    bm_steel = bmesh.new()
    bm_steel_dk = bmesh.new()
    bm_black = bmesh.new()
    bm_rust = bmesh.new()
    bm_oat = bmesh.new()
    bm_grey = bmesh.new()
    bm_sand = bmesh.new()
    bm_rug = bmesh.new()
    bm_burg = bmesh.new()
    bm_cognac = bmesh.new()
    bm_blue = bmesh.new()
    bm_terr_c = bmesh.new()
    bm_cream_c = bmesh.new()
    bm_ochre_c = bmesh.new()
    bm_white_c = bmesh.new()
    bm_plant = bmesh.new()
    bm_plant_l = bmesh.new()
    bm_mirror = bmesh.new()
    bm_shower = bmesh.new()
    bm_crystal = bmesh.new()
    bm_bot_a = bmesh.new()
    bm_bot_g = bmesh.new()
    bm_bot_b = bmesh.new()
    bm_apple = bmesh.new()
    bm_lime = bmesh.new()
    bm_books = [bmesh.new() for _ in range(6)]
    book_mats = [mats["book_red"], mats["book_yellow"], mats["book_blue"], mats["book_teal"], mats["book_cream"], mats["book_black"]]

    # --- ROOM 01: SALA DE ESTAR ---
    # Low continuous white bookshelf under NE ribbon windows with recessed colorful book alcove! (02, 03)
    add_box(bm_lacq, 3.48, 0.18, 0.0, 10.50, 0.56, 0.14)    # lower cabinet base
    add_box(bm_lacq, 3.48, 0.18, 0.14, 10.50, 0.24, 0.54)   # back panel behind books
    add_box(bm_lacq, 3.48, 0.18, 0.14, 6.20, 0.56, 0.54)    # closed cabinet left of chairs
    add_box(bm_lacq, 10.18, 0.18, 0.14, 10.50, 0.56, 0.54)  # end cheek right
    # Subtle vertical divider panels inside open book alcove
    for dx in [7.25, 8.28, 9.25]:
        add_box(bm_lacq, dx, 0.24, 0.14, dx + 0.025, 0.55, 0.54)
    # Recessed shelf bay with terrazzo top slab
    add_box(bm_terr_furn, 3.48, 0.16, 0.54, 13.68, 0.60, 0.60, bevel=0.006)
    # Books packed tightly inside the open alcove (X=6.24..10.14, visible in Shot 2 & 3!)
    bx = 6.24
    rng_i = 0
    while bx < 10.12:
        bw_ = 0.026 + (rng_i % 3) * 0.012
        bh_ = 0.26 + (rng_i % 5) * 0.024
        if abs(bx - 7.25) < 0.04 or abs(bx - 8.28) < 0.04 or abs(bx - 9.25) < 0.04:
            bx += 0.05
            continue
        add_box(bm_books[rng_i % 6], bx, 0.26, 0.14, bx + bw_, 0.545, 0.14 + bh_)
        bx += bw_ + 0.004
        rng_i += 1
    # Smooth artisanal lathe-turned ceramic vases on terrazzo ledge (02_photo_9.jpg & 03_photo_2.jpg!)
    vases = [
        (9.55, 0.36, bm_terr_c, [(0.055, 0.0), (0.092, 0.09), (0.088, 0.16), (0.042, 0.22), (0.050, 0.26)]),
        (9.78, 0.42, bm_terr_c, [(0.048, 0.0), (0.078, 0.08), (0.072, 0.15), (0.038, 0.19), (0.044, 0.22)]),
        (9.92, 0.28, bm_cream_c, [(0.062, 0.0), (0.086, 0.10), (0.075, 0.20), (0.042, 0.27), (0.048, 0.31)]),
        (10.08, 0.38, bm_terr_c, [(0.052, 0.0), (0.084, 0.09), (0.078, 0.16), (0.040, 0.21), (0.046, 0.25)]),
        (10.22, 0.29, bm_white_c, [(0.058, 0.0), (0.085, 0.12), (0.082, 0.22), (0.034, 0.27), (0.036, 0.33)]),
        (10.38, 0.40, bm_ochre_c, [(0.058, 0.0), (0.060, 0.42), (0.056, 0.44)]),
        (9.25, 0.36, bm_terr_c, [(0.044, 0.0), (0.068, 0.07), (0.062, 0.13), (0.032, 0.16), (0.038, 0.19)]),
    ]
    for (vx, vy, vb, profile) in vases:
        add_lathe(vb, vx, vy, 0.60, profile, segs=28)

    # Lush sculpted Monstera deliciosa plant near column/window (X=4.75, Y=0.46)
    add_monstera_vase(bm_cream_c, bm_plant, bm_plant_l, 4.75, 0.46, 0.60, scale=1.0, pot=True)

    # Floating vertical fluted light-concrete bar/credenza (Y=4.78..5.19 — clears Bath 06 south wall!)
    add_box(bm_lacq, 5.10, 4.82, 0.0, 6.55, 5.17, 0.24)  # white recessed plinth
    add_box(bm_fluted_light, 5.10, 4.78, 0.24, 9.10, 5.19, 0.92, bevel=0.006)
    add_box(bm_lacq, 5.13, 4.80, 0.90, 9.07, 5.17, 0.935)  # glossy stone top tray
    # 2 Thin-Framed Gallery Paintings on Living wall LEFT of bar (clean bare wall above bar in Shot #1!)
    bm_ba1 = bmesh.new()
    bm_ba1.faces.new([bm_ba1.verts.new((4.52, 5.14, 0.95)), bm_ba1.verts.new((4.98, 5.14, 0.95)),
                      bm_ba1.verts.new((4.98, 5.14, 1.54)), bm_ba1.verts.new((4.52, 5.14, 1.54))])
    planar_uv_quad(bm_ba1, Vector((1, 0, 0)), Vector((0, 0, 1)), Vector((4.52, 5.14, 0.95)), 0.46, 0.59)
    _finalize_obj(bm_ba1, "Furn_BarArt_2", mats["art_bar_gallery2"], col_furn_main, do_uv=False)
    add_box(bm_black, 4.50, 5.145, 0.935, 5.00, 5.175, 1.56)

    bm_ba2 = bmesh.new()
    bm_ba2.faces.new([bm_ba2.verts.new((5.06, 5.14, 0.95)), bm_ba2.verts.new((5.60, 5.14, 0.95)),
                      bm_ba2.verts.new((5.60, 5.14, 1.72)), bm_ba2.verts.new((5.06, 5.14, 1.72))])
    planar_uv_quad(bm_ba2, Vector((1, 0, 0)), Vector((0, 0, 1)), Vector((5.06, 5.14, 0.95)), 0.54, 0.77)
    _finalize_obj(bm_ba2, "Furn_BarArt_1", mats["art_bar_gallery1"], col_furn_main, do_uv=False)
    add_box(bm_black, 5.04, 5.145, 0.935, 5.62, 5.175, 1.74)

    # Bar bottles & crystal glassware on top of concrete bar (centered along Y=4.96..5.08!)
    for (bx_, by_, bh_, bb) in [(5.46, 5.01, 0.30, bm_bot_a), (5.58, 5.05, 0.26, bm_bot_g), (5.70, 5.00, 0.33, bm_bot_b),
                                 (5.84, 5.06, 0.28, bm_bot_a), (5.98, 5.01, 0.31, bm_bot_g), (6.12, 5.05, 0.27, bm_bot_b),
                                 (6.28, 5.02, 0.32, bm_steel), (6.44, 5.00, 0.29, bm_bot_a), (6.58, 5.03, 0.26, bm_bot_g)]:
        add_lathe(bb, bx_, by_, 0.935, [(0.041, 0.0), (0.042, bh_ * 0.62), (0.017, bh_ * 0.78), (0.016, bh_)], segs=16)
        if bb is not bm_steel:
            add_cyl(bm_cream_c, bx_, by_, 0.935 + 0.07, 0.935 + 0.16, 0.0432, 0.0432, segs=16)
    # Smooth lathe wine glasses & tumblers cluster (X=7.6..8.7)
    for gx in [7.72, 7.86, 8.00, 8.14, 8.28, 8.42, 8.56]:
        add_lathe(bm_crystal, gx, 4.94, 0.935, [(0.036, 0.0), (0.036, 0.005), (0.005, 0.012), (0.005, 0.11), (0.038, 0.145), (0.043, 0.195), (0.038, 0.22)], segs=16, cap_bottom=True)
    for tx in [7.80, 7.92, 8.04, 8.16]:
        add_lathe(bm_crystal, tx, 5.06, 0.935, [(0.031, 0.0), (0.035, 0.09)], segs=14)
    # Sculpted Monstera vase on far left of bar
    add_monstera_vase(bm_crystal, bm_plant, bm_plant_l, 5.30, 4.97, 0.935, scale=0.84, pot=False)

    # Living Area Rug
    add_box(bm_rug, 4.35, 1.65, 0.0, 7.35, 4.35, 0.012)

    # Modular Double-Sided Oatmeal Linen Sofa (X=5.15..7.45, Y=2.35..3.85)
    add_box(bm_black, 5.22, 2.42, 0.0, 7.38, 3.78, 0.05)  # recessed base
    add_box(bm_oat, 5.15, 2.35, 0.05, 7.45, 3.85, 0.40, bevel=0.04)  # deep seat cushion
    add_box(bm_oat, 5.95, 2.38, 0.40, 6.45, 3.82, 0.72, bevel=0.04)  # central spine backrest
    # Throw cushions
    cushions = [
        (6.48, 2.68, 0.40, 0.78, 0.14, 0.42, bm_oat, 12),
        (6.48, 3.12, 0.40, 0.78, 0.14, 0.42, bm_grey, -5),
        (6.48, 3.55, 0.40, 0.78, 0.14, 0.42, bm_sand, 8),
        (5.90, 2.75, 0.40, 0.78, 0.14, 0.40, bm_grey, 180),
        (5.90, 3.45, 0.40, 0.78, 0.14, 0.40, bm_sand, 175),
    ]
    for (cx, cy, z0, z1, sx, sy, cbm, yaw) in cushions:
        add_rotated_box(cbm, cx, cy, z0, z1, sx, sy, yaw_deg=yaw, bevel=0.03)

    # 2 Iconic Smooth Sculptural Terracotta-Rust Bouclé Swivel Tub Armchairs! (ZERO bumpy spheres!)
    def build_swivel_chair(cx, cy, yaw_deg):
        add_cyl(bm_black, cx, cy, 0.0, 0.04, 0.27, 0.29, segs=28)
        rad0 = math.radians(yaw_deg)
        # Smooth contoured rounded tub backrest/armrest shell (parametric ring loft!)
        n_u = 22  # angular steps around rear arc (-125° to +125° relative to backrest center)
        n_v = 10  # vertical/radial cross-section around thickened curved shell
        arc_half = math.radians(122)
        rings = []
        for iu in range(n_u):
            u = iu / (n_u - 1)  # 0..1 from left arm tip around back to right arm tip
            ang_rel = (u * 2.0 - 1.0) * arc_half
            a = rad0 + ang_rel
            # Smooth height taper from back crest (0.75m) down to graceful front armrests (0.54m)
            taper = math.cos(ang_rel * 0.55) ** 1.35
            z_top = 0.52 + 0.24 * taper
            z_bot = 0.045
            r_mid = 0.335 + 0.025 * taper
            thick = 0.115
            ring_verts = []
            for iv in range(n_v):
                phi = (iv / n_v) * math.pi * 2.0
                # Cross-section ellipse from z_bot..z_top with bulbous outer barrel curve
                z_frac = 0.5 - 0.5 * math.cos(phi)  # 0..1..0
                out_sign = math.sin(phi)            # +1 outer, -1 inner
                bulge = math.sin(z_frac * math.pi)
                rr = r_mid + out_sign * thick * (0.48 + 0.42 * bulge)
                zz = z_bot + z_frac * (z_top - z_bot)
                # Pinch thickness cleanly at front arm tips
                end_pinch = 0.55 + 0.45 * math.sin(u * math.pi) ** 0.45
                rr = r_mid + (rr - r_mid) * end_pinch
                ring_verts.append(bm_rust.verts.new((cx + math.cos(a) * rr, cy + math.sin(a) * rr, zz)))
            rings.append(ring_verts)
        for iu in range(n_u - 1):
            r0, r1 = rings[iu], rings[iu + 1]
            for iv in range(n_v):
                iv2 = (iv + 1) % n_v
                bm_rust.faces.new([r0[iv], r1[iv], r1[iv2], r0[iv2]])
        # Cap both front armrest ends cleanly
        bm_rust.faces.new(list(reversed(rings[0])))
        bm_rust.faces.new(rings[-1])
        # Smooth plump lower barrel base + domed circular seat cushion
        add_cyl(bm_rust, cx, cy, 0.045, 0.33, 0.38, 0.40, segs=32)
        add_sphere(bm_rust, cx, cy, 0.34, 0.33, 0.33, 0.095, segs=28, rings=12)

    build_swivel_chair(8.18, 1.50, yaw_deg=260)   # facing inward toward coffee table & sofa
    build_swivel_chair(9.45, 1.50, yaw_deg=285)   # right chair near muxarabi

    # Round Freijó Oak Drum Coffee Table (Ø 0.88, H=0.36 at 8.82, 2.75)
    add_cyl(bm_oak, 8.82, 2.75, 0.0, 0.36, 0.44, 0.44, segs=32)
    add_cyl(bm_oak, 8.82, 2.75, 0.34, 0.37, 0.44, 0.44, segs=32)
    # Carved wooden bowl + Agnès Varda art book + glass vase with monstera leaf
    add_cyl(bm_walnut, 8.95, 2.65, 0.37, 0.46, 0.09, 0.16, segs=18)
    add_rotated_box(bm_books[0], 8.65, 2.70, 0.37, 0.405, 0.28, 0.22, yaw_deg=18)
    add_rotated_box(bm_books[1], 8.66, 2.71, 0.405, 0.435, 0.25, 0.20, yaw_deg=12)
    # Sculpted curved Monstera vase on coffee table
    add_monstera_vase(bm_crystal, bm_plant, bm_plant_l, 8.80, 2.95, 0.37, scale=0.80, pot=False)

    # 2 White Tulip-Base Nested Side Tables near column/sofa (matches 09_photo_5.jpg)
    for (tx, ty, th, tr) in [(7.55, 2.15, 0.50, 0.18), (7.68, 2.38, 0.58, 0.17)]:
        add_cyl(bm_lacq, tx, ty, 0.0, 0.06, 0.11, 0.04, segs=18)
        add_cyl(bm_steel, tx, ty, 0.06, th - 0.015, 0.012, 0.012, segs=12)
        add_cyl(bm_lacq, tx, ty, th - 0.015, th, tr, tr, segs=24)

    # White Perforated Media Console (X=3.50..3.92, Y=1.95..4.10, H=0.56) + Turntable
    add_box(bm_lacq, 3.50, 1.95, 0.08, 3.92, 4.10, 0.56, bevel=0.006)
    add_box(bm_black, 3.56, 2.02, 0.0, 3.86, 4.02, 0.08)
    add_box(bm_walnut, 3.58, 2.15, 0.56, 3.88, 2.60, 0.64)  # turntable
    add_cyl(bm_black, 3.73, 2.37, 0.64, 0.655, 0.14, 0.14, segs=20)
    add_box(bm_steel, 3.58, 2.75, 0.56, 3.86, 3.25, 0.65)  # amp
    add_box(bm_walnut, 3.58, 3.40, 0.56, 3.86, 3.88, 0.68)  # vintage receiver

    # Burgundy Wood Reading Chair (X=4.55, Y=1.40, visible behind column in 09_photo_5.jpg)
    add_rotated_box(bm_burg, 4.55, 1.40, 0.36, 0.44, 0.60, 0.58, 35, bevel=0.02)
    add_rotated_box(bm_burg, 4.35, 1.24, 0.42, 0.88, 0.12, 0.56, 35, bevel=0.02)
    add_rotated_box(bm_oak, 4.55, 1.40, 0.0, 0.36, 0.06, 0.06, 0)
    for (lx, ly) in [(4.30, 1.15), (4.80, 1.15), (4.30, 1.65), (4.80, 1.65)]:
        add_cyl(bm_oak, lx, ly, 0.0, 0.56, 0.02, 0.02, segs=10)

    # Living Wall Art: Glowing Monochrome Agnès Varda Film Projection + Framed "NEW ORDER / PET SHOP BOYS" Poster
    bm_film = bmesh.new()
    v1 = bm_film.verts.new((3.492, 2.15, 1.18))
    v2 = bm_film.verts.new((3.492, 4.05, 1.18))
    v3 = bm_film.verts.new((3.492, 4.05, 2.25))
    v4 = bm_film.verts.new((3.492, 2.15, 2.25))
    bm_film.faces.new([v1, v2, v3, v4])
    planar_uv_quad(bm_film, Vector((0, 1, 0)), Vector((0, 0, 1)), Vector((3.492, 2.15, 1.18)), 1.90, 1.07)
    _finalize_obj(bm_film, "Emissive_FilmProjection", mats["film_projection"], col_emis, do_uv=False)

    bm_poster = bmesh.new()
    p1 = bm_poster.verts.new((3.494, 4.25, 1.28))
    p2 = bm_poster.verts.new((3.494, 4.72, 1.28))
    p3 = bm_poster.verts.new((3.494, 4.72, 1.90))
    p4 = bm_poster.verts.new((3.494, 4.25, 1.90))
    bm_poster.faces.new([p1, p2, p3, p4])
    planar_uv_quad(bm_poster, Vector((0, 1, 0)), Vector((0, 0, 1)), Vector((3.494, 4.25, 1.28)), 0.47, 0.62)
    _finalize_obj(bm_poster, "Furn_Poster_NewOrder", mats["poster_neworder"], col_furn_main, do_uv=False)
    add_box(bm_black, 3.48, 4.23, 1.26, 3.493, 4.74, 1.92)

    # --- ROOM 02: COZINHA ---
    # Left Freijó Oak Base Cabinets (X=6.92..7.56, Y=5.42..9.12, H=0.90)
    add_box(bm_oak, 6.92, 6.08, 0.08, 7.56, 9.12, 0.87)  # oak base (leaves slot Y=5.44..6.06 for dishwasher!)
    add_box(bm_steel, 6.96, 5.45, 0.0, 7.56, 6.05, 0.84)  # stainless dishwasher
    add_box(bm_black, 7.55, 5.62, 0.70, 7.575, 5.88, 0.76)  # dishwasher display panel
    # Marble Countertop & Backsplash (Z=0.87..0.90, backsplash Z=0.90..1.52)
    add_box(bm_marb, 6.92, 5.42, 0.87, 7.59, 9.15, 0.905, bevel=0.004)
    add_box(bm_marb, 6.92, 5.42, 0.90, 6.945, 9.15, 1.54)
    # Crisp wide recessed pill handles + vertical door seams on lower freijó cabinet fronts (15_photo_17.jpg)
    for hy in [6.35, 6.92, 7.50, 8.10, 8.75]:
        add_box(bm_walnut, 7.552, hy - 0.08, 0.722, 7.566, hy + 0.08, 0.758, bevel=0.006)
    for sy in [6.08, 6.64, 7.22, 7.80, 8.42, 8.95]:
        add_box(bm_walnut, 7.558, sy - 0.003, 0.08, 7.566, sy + 0.003, 0.87)
    # Detailed Stainless Espresso Machine (Y=5.74) + 2 white espresso cups on saucers
    add_box(bm_steel, 7.10, 5.58, 0.905, 7.36, 5.88, 1.24, bevel=0.008)      # brushed steel body
    add_box(bm_steel, 7.36, 5.58, 0.905, 7.45, 5.88, 0.945, bevel=0.004)     # protruding drip tray
    add_box(bm_black, 7.36, 5.61, 0.945, 7.445, 5.85, 0.955)                 # drip grate
    add_box(bm_steel, 7.36, 5.64, 1.12, 7.41, 5.82, 1.18)                    # brew group overhang
    add_cyl(bm_black, 7.42, 5.73, 1.07, 1.12, 0.032, 0.032, segs=12)         # portafilter basket
    add_oriented_box(bm_black, (7.42, 5.73), (7.52, 5.76), 0.018, 1.07, 1.09)# portafilter handle
    add_cyl(bm_white_c, 7.365, 5.73, 1.16, 1.16, 0.025, 0.025, segs=12)      # gauge rim placeholder
    add_cyl(bm_steel_dk, 7.22, 5.73, 1.24, 1.35, 0.075, 0.082, segs=16)      # bean hopper
    add_cyl(bm_white_c, 7.24, 5.48, 0.905, 0.95, 0.028, 0.034, segs=14)      # espresso cup 1
    add_cyl(bm_white_c, 7.24, 5.48, 0.905, 0.913, 0.052, 0.052, segs=14)     # saucer 1
    add_cyl(bm_white_c, 7.36, 5.49, 0.905, 0.95, 0.028, 0.034, segs=14)      # espresso cup 2
    add_cyl(bm_white_c, 7.36, 5.49, 0.905, 0.913, 0.052, 0.052, segs=14)     # saucer 2
    # Sink + Smooth Curved Tubular Gooseneck Faucet (Y=6.88)
    add_box(bm_steel, 7.06, 6.60, 0.89, 7.44, 7.18, 0.91)
    f_pts = [(7.04, 6.88, 0.905), (7.04, 6.88, 1.16), (7.06, 6.88, 1.24), (7.12, 6.88, 1.28),
             (7.20, 6.88, 1.27), (7.26, 6.88, 1.21), (7.27, 6.88, 1.11)]
    add_tube_path(bm_steel, f_pts, r=0.013, segs=10)
    # Recessed warm under-cabinet Kitchen LED strip!
    bm_kled = bmesh.new()
    add_box(bm_kled, 6.96, 5.46, 1.508, 7.02, 9.04, 1.52)
    _finalize_obj(bm_kled, "Emissive_KitchenLED", mats["led_kitchen"], col_emis, uv_scale=1.0)
    # Induction Cooktop & Built-in Oven (Y=8.25)
    add_box(bm_black, 7.02, 7.95, 0.905, 7.48, 8.55, 0.918)
    add_box(bm_black, 7.54, 7.98, 0.22, 7.575, 8.56, 0.80)
    add_box(bm_steel, 7.56, 7.98, 0.68, 7.585, 8.56, 0.80)
    # Upper Freijó Oak Cabinets (X=6.92..7.30, Y=5.42..9.08, Z=1.52..2.22)
    add_box(bm_oak, 6.92, 5.42, 1.52, 7.30, 9.08, 2.22, bevel=0.004)
    # Crisp vertical cabinet door seams
    for sy in [5.95, 6.48, 7.01, 7.54, 8.07, 8.60]:
        add_box(bm_walnut, 7.295, sy - 0.004, 1.52, 7.306, sy + 0.004, 2.22)
    # Subtle white plaster frieze strip above upper freijó cabinets (15_photo_17.jpg!)
    add_box(bm_lacq, 6.92, 5.42, 2.22, 6.96, 9.08, 2.75)

    # Tall White Cabinetry Wall — ORTHOGONAL FRONT at X_FRONT = 11.18, backing flush into slanted east wall!
    # Matches 00_photo_15.jpg right side AND 18_plan (slanted wall stays exposed in foyer Y=3.55..5.22 & laundry Y=10.48..11.79!)
    X_FRONT = 11.18
    def east_cab_ortho(ya, yb, z0, z1, target_bm, x_front=X_FRONT):
        xa_back = slanted_x(ya) - 0.08
        xb_back = slanted_x(yb) - 0.08
        add_poly_slab(target_bm, [(x_front, ya), (xa_back, ya), (xb_back, yb), (x_front, yb)], z0, z1)

    def add_circ_pull_x(x_pos, y_pos, z_pos):
        m_p = Matrix.Translation((x_pos, y_pos, z_pos)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y")
        bmesh.ops.create_cone(bm_grey, cap_ends=True, segments=16, radius1=0.022, radius2=0.022, depth=0.012, matrix=m_p)

    # Entry niche (Y=5.22..6.16): shoe shelf + 2 drawers + open display recess + upper 2-door cabinet
    east_cab_ortho(5.22, 6.16, 0.30, 0.90, bm_lacq)     # 2 drawers
    east_cab_ortho(5.22, 6.16, 0.90, 1.76, bm_lacq, x_front=11.62) # recessed back wall of display niche
    east_cab_ortho(5.22, 5.25, 0.0, 2.46, bm_lacq)      # south cheek panel
    east_cab_ortho(5.22, 6.16, 1.76, 2.46, bm_lacq)     # upper 2-door cabinet
    add_box(bm_lacq, X_FRONT, 5.22, 0.0, 11.68, 6.16, 0.04)  # lower shoe shelf base
    add_box(bm_grey, X_FRONT - 0.005, 5.24, 0.598, X_FRONT + 0.005, 6.14, 0.604)  # drawer split seam
    add_box(bm_grey, X_FRONT - 0.005, 5.688, 1.76, X_FRONT + 0.005, 5.694, 2.46)  # upper door split seam
    add_circ_pull_x(X_FRONT - 0.004, 5.69, 0.45)
    add_circ_pull_x(X_FRONT - 0.004, 5.69, 0.75)
    add_circ_pull_x(X_FRONT - 0.004, 5.56, 1.88)
    add_circ_pull_x(X_FRONT - 0.004, 5.82, 1.88)
    # Sculptural wooden bird + fluted ceramic vase with gypsophila inside open display niche
    add_lathe(bm_cream_c, 11.42, 5.48, 0.90, [(0.055, 0.0), (0.072, 0.09), (0.064, 0.17), (0.032, 0.23), (0.030, 0.27)], segs=20)
    add_cyl(bm_walnut, 11.42, 5.86, 0.90, 0.98, 0.035, 0.025, segs=12)
    add_rotated_box(bm_oak, 11.42, 5.86, 0.98, 1.06, 0.15, 0.04, yaw_deg=25)

    # Tall white pantry doors 1 (Y=6.16..7.06)
    east_cab_ortho(6.16, 7.06, 0.0, 2.46, bm_lacq)
    add_box(bm_grey, X_FRONT - 0.005, 6.158, 0.02, X_FRONT + 0.005, 6.164, 2.44)
    add_box(bm_grey, X_FRONT - 0.005, 6.608, 0.02, X_FRONT + 0.005, 6.614, 2.44)
    add_circ_pull_x(X_FRONT - 0.004, 6.49, 1.06)
    add_circ_pull_x(X_FRONT - 0.004, 6.73, 1.06)

    # Appliance column (Y=7.06..7.90): Wine cooler + Microwave + Split AC!
    east_cab_ortho(7.06, 7.90, 0.0, 2.46, bm_lacq, x_front=11.68)  # back enclosure
    east_cab_ortho(7.06, 7.12, 0.0, 2.46, bm_lacq)  # south frame stile
    east_cab_ortho(7.84, 7.90, 0.0, 2.46, bm_lacq)  # north frame stile
    east_cab_ortho(7.06, 7.90, 0.88, 1.32, bm_lacq) # divider above wine cooler
    east_cab_ortho(7.06, 7.90, 1.78, 2.04, bm_lacq) # divider above microwave
    east_cab_ortho(7.06, 7.90, 2.36, 2.46, bm_lacq) # header above AC
    # Stainless-framed glass wine cooler (Z=0.06..0.88)
    add_box(bm_black, 11.24, 7.14, 0.08, 11.66, 7.82, 0.86)
    for wz in [0.24, 0.40, 0.56, 0.72]:
        add_box(bm_steel, 11.22, 7.18, wz, 11.60, 7.78, wz + 0.012)
    add_box(bm_steel, 11.19, 7.13, 0.06, 11.23, 7.83, 0.09)
    add_box(bm_steel, 11.19, 7.13, 0.85, 11.23, 7.83, 0.88)
    add_box(bm_crystal, 11.20, 7.15, 0.09, 11.22, 7.81, 0.85)
    # Recessed dark microwave (Z=1.32..1.78)
    add_box(bm_black, 11.22, 7.14, 1.34, 11.66, 7.82, 1.76)
    # Recessed split AC unit (Z=2.04..2.36)
    add_box(bm_white_c, 11.34, 7.14, 2.06, 11.64, 7.82, 2.34, bevel=0.01)

    # Tall white pantry doors 2 (Y=7.90..8.72)
    east_cab_ortho(7.90, 8.72, 0.0, 2.46, bm_lacq)
    add_box(bm_grey, X_FRONT - 0.005, 7.898, 0.02, X_FRONT + 0.005, 7.904, 2.44)
    add_box(bm_grey, X_FRONT - 0.005, 8.308, 0.02, X_FRONT + 0.005, 8.314, 2.44)
    add_circ_pull_x(X_FRONT - 0.004, 8.19, 1.06)
    add_circ_pull_x(X_FRONT - 0.004, 8.43, 1.06)

    # Stainless refrigerator recess (Y=8.72..9.56)
    add_box(bm_steel, 11.15, 8.74, 0.0, 11.82, 9.54, 1.90, bevel=0.008)
    add_box(bm_black, 11.142, 8.74, 0.78, 11.156, 9.54, 0.80)  # fridge/freezer split
    add_box(bm_steel_dk, 11.12, 8.80, 0.90, 11.145, 8.825, 1.50)  # vertical handle
    east_cab_ortho(8.72, 9.56, 1.90, 2.46, bm_lacq)

    # Laundry tall broom pantry (Y=9.56..10.48 — deeper into slanted wedge!)
    east_cab_ortho(9.56, 10.48, 0.0, 2.46, bm_lacq)
    add_box(bm_grey, X_FRONT - 0.005, 9.558, 0.02, X_FRONT + 0.005, 9.564, 2.44)
    add_box(bm_grey, X_FRONT - 0.005, 10.018, 0.02, X_FRONT + 0.005, 10.024, 2.44)
    add_circ_pull_x(X_FRONT - 0.004, 9.90, 1.06)
    add_circ_pull_x(X_FRONT - 0.004, 10.14, 1.06)

    # Oval White Marble Dining Table (center 9.45, 7.35, 1.18m x 2.04m, H=0.75)
    add_cyl(bm_lacq, 9.45, 7.35, 0.0, 0.72, 0.30, 0.15, segs=28)  # tapered conical pedestal
    m_ov = Matrix.Translation((9.45, 7.35, 0.735)) @ Matrix.Diagonal((0.59, 1.02, 0.03, 1.0))
    bmesh.ops.create_cone(bm_marb, cap_ends=True, cap_tris=False, segments=40, radius1=1.0, radius2=1.0, depth=1.0, matrix=m_ov)
    # Smooth sculpted carved wooden fruit bowl + 6 colorful apples/limes (15_photo_17.jpg)
    add_lathe(bm_oak, 9.45, 7.35, 0.75, [(0.11, 0.0), (0.18, 0.03), (0.24, 0.085), (0.25, 0.11), (0.232, 0.11), (0.165, 0.042), (0.09, 0.02)], segs=32)
    for (fx, fy, fbm) in [(9.36, 7.31, bm_apple), (9.52, 7.38, bm_apple), (9.43, 7.45, bm_lime),
                          (9.50, 7.25, bm_lime), (9.39, 7.39, bm_apple), (9.46, 7.34, bm_lime)]:
        add_sphere(fbm, fx, fy, 0.86, 0.044, 0.044, 0.039, segs=12, rings=8)

    # 6 Cognac Leather + Black Steel Dining Chairs
    def build_dining_chair(cx, cy, yaw_deg):
        rad = math.radians(yaw_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        # Seat cushion (facing +X in local coords before yaw)
        add_rotated_box(bm_cognac, cx, cy, 0.43, 0.475, 0.44, 0.45, yaw_deg, bevel=0.012)
        # Backrest tilted slightly
        bx_ = cx - ca * 0.20
        by_ = cy - sa * 0.20
        add_rotated_box(bm_cognac, bx_, by_, 0.62, 0.84, 0.055, 0.44, yaw_deg, bevel=0.01)
        # Thin black steel legs & side frame
        for lx_l, ly_l in [(-0.20, -0.20), (-0.20, 0.20), (0.20, -0.20), (0.20, 0.20)]:
            px = cx + ca * lx_l - sa * ly_l
            py = cy + sa * lx_l + ca * ly_l
            top_z = 0.84 if lx_l < 0 else 0.44
            add_cyl(bm_black, px, py, 0.0, top_z, 0.011, 0.011, segs=8)

    dining_chairs = [
        (8.62, 6.82, 0), (8.62, 7.88, 0),
        (10.28, 6.82, 180), (10.28, 7.88, 180),
        (9.45, 6.08, 90), (9.45, 8.62, -90),
    ]
    for (cx, cy, yaw) in dining_chairs:
        build_dining_chair(cx, cy, yaw)

    # --- ROOM 03: ÁREA DE SERVIÇO ---
    add_box(bm_oak, 6.92, 9.36, 0.10, 7.54, 10.68, 0.88)
    add_box(bm_marb, 6.92, 9.34, 0.88, 7.56, 10.70, 0.91)
    add_box(bm_marb, 6.92, 9.34, 0.91, 6.95, 11.40, 1.54)
    add_box(bm_oak, 6.92, 9.34, 1.52, 7.28, 11.20, 2.18)
    # Dark-grey front-load washing machine (matches 16_photo_18.jpg)
    add_box(bm_steel_dk, 6.96, 10.72, 0.0, 7.56, 11.34, 0.86, bevel=0.01)
    add_cyl(bm_black, 7.57, 11.03, 0.44, 0.44, 0.01, 0.01, segs=8)
    # Rotated drum door facing +X
    m_dr = Matrix.Translation((7.565, 11.03, 0.42)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y")
    bmesh.ops.create_cone(bm_black, cap_ends=True, segments=24, radius1=0.22, radius2=0.22, depth=0.04, matrix=m_dr)
    # Lush sculpted trailing green pothos vine cascading down right cobogó reveal (16_photo_18.jpg!)
    add_pothos_plant(bm_cream_c, bm_plant, bm_plant_l, 11.55, 11.48, 2.28, trail_vec=(0, -1), n_stems=3, length=1.35)

    # --- ROOM 04: ESCRITÓRIO ---
    # 3 floating freijó bookshelves on north wall (Y=3.45, X=11.05..13.55)
    for sz in [1.32, 1.66, 2.00]:
        add_box(bm_oak, 11.05, 3.22, sz, 13.55, 3.48, sz + 0.032)
        for bi in range(8):
            bx_ = 11.15 + bi * 0.28
            add_box(bm_books[(bi + int(sz * 10)) % 6], bx_, 3.28, sz + 0.032, bx_ + 0.045, 3.46, sz + 0.22)
    # Split AC on east wall of office
    add_box(bm_white_c, 13.42, 2.65, 2.15, 13.68, 3.38, 2.42, bevel=0.01)
    # Twin white minimalist desks + monitors + ergonomic chairs
    add_box(bm_lacq, 11.82, 1.55, 0.72, 13.52, 2.25, 0.75)
    add_box(bm_black, 11.86, 1.59, 0.0, 11.90, 1.63, 0.72)
    add_box(bm_black, 11.86, 2.17, 0.0, 11.90, 2.21, 0.72)
    add_box(bm_black, 13.44, 1.59, 0.0, 13.48, 1.63, 0.72)
    add_box(bm_black, 13.44, 2.17, 0.0, 13.48, 2.21, 0.72)
    add_box(bm_black, 12.20, 1.85, 0.75, 12.78, 1.89, 1.12)  # monitor 1
    add_box(bm_black, 12.92, 1.85, 0.75, 13.42, 1.89, 1.09)  # monitor 2
    for (ocx, ocy, oyaw) in [(12.50, 2.62, -90), (12.50, 1.18, 90)]:
        add_cyl(bm_black, ocx, ocy, 0.0, 0.42, 0.04, 0.03, segs=10)
        add_rotated_box(bm_grey, ocx, ocy, 0.42, 0.48, 0.48, 0.46, oyaw, bevel=0.015)
        add_rotated_box(bm_grey, ocx, ocy + (0.20 if oyaw < 0 else -0.20), 0.50, 0.96, 0.05, 0.44, oyaw, bevel=0.015)

    # --- ROOM 06: BANHEIRO SOCIAL (matches 17_photo_11.jpg!) ---
    # Marble wall cladding on all bathroom walls
    add_box(bm_marb, 4.47, 5.32, 0.0, 6.38, 5.34, 2.40)   # south shower back
    add_box(bm_marb, 6.36, 5.32, 0.0, 6.38, 7.36, 2.40)   # east back wall (toilet & towel rail)
    add_box(bm_marb, 4.47, 7.34, 0.0, 6.38, 7.36, 2.40)   # north vanity wall
    add_box(bm_marb, 4.47, 5.32, 0.0, 4.49, 6.08, 2.40)   # west shower return
    # Floating Freijó Vanity (north wall, X=4.52..5.95, Y=6.88..7.34, Z=0.28..0.86)
    add_box(bm_oak, 4.52, 6.88, 0.28, 5.95, 7.34, 0.84)
    add_box(bm_marb, 4.52, 6.86, 0.84, 5.95, 7.34, 0.875)
    # Recessed circular pulls (clearly visible on vanity front)
    for px in [4.75, 5.20, 5.65]:
        add_cyl(bm_walnut, px, 6.872, 0.62, 0.66, 0.028, 0.028, segs=14)
        add_cyl(bm_walnut, px, 6.872, 0.40, 0.44, 0.028, 0.028, segs=14)
    # Chrome faucet
    add_cyl(bm_steel, 5.15, 7.22, 0.875, 1.02, 0.018, 0.018, segs=12)
    add_box(bm_steel, 5.13, 7.06, 0.99, 5.17, 7.22, 1.02)
    # Mirror cabinet on north wall (Z=1.18..2.22)
    add_box(bm_lacq, 4.52, 7.20, 1.18, 6.30, 7.34, 2.22)
    add_box(bm_mirror, 4.52, 7.19, 1.18, 6.30, 7.20, 2.22)
    # White toilet (X=5.72..6.35, Y=6.32..6.72)
    add_box(bm_white_c, 6.14, 6.34, 0.40, 6.36, 6.70, 0.78, bevel=0.02)
    add_cyl(bm_white_c, 5.94, 6.52, 0.0, 0.42, 0.17, 0.20, segs=18)
    # Bright brushed chrome heated towel rail on east wall (X=6.32, Y=5.82..6.28, Z=1.10..1.72)
    add_cyl(bm_steel, 6.31, 5.84, 1.08, 1.74, 0.014, 0.014, segs=12)
    add_cyl(bm_steel, 6.31, 6.28, 1.08, 1.74, 0.014, 0.014, segs=12)
    for tz in [1.14, 1.24, 1.34, 1.44, 1.54, 1.64]:
        add_oriented_box(bm_steel, (6.31, 5.84), (6.31, 6.28), 0.018, tz, tz + 0.018)
    # Ultra-clear frameless glass shower screen + chrome wall clips & top bar (Y=5.95)
    add_box(bm_shower, 4.48, 5.96, 0.0, 5.90, 5.972, 2.15)
    add_box(bm_steel, 4.48, 5.95, 2.13, 5.90, 5.982, 2.16)
    add_box(bm_steel, 4.48, 5.945, 0.42, 4.55, 5.985, 0.47)
    add_box(bm_steel, 4.48, 5.945, 1.65, 4.55, 5.985, 1.70)
    add_cyl(bm_steel, 6.30, 5.62, 2.08, 2.10, 0.015, 0.015, segs=10)
    add_cyl(bm_steel, 6.14, 5.62, 2.06, 2.10, 0.08, 0.08, segs=16)

    # --- ROOM 09: BANHEIRO DA SUÍTE ---
    add_box(bm_marb, 0.21, 5.36, 0.0, 2.33, 5.38, 2.40)
    add_box(bm_marb, 2.31, 5.36, 0.0, 2.33, 7.72, 2.40)
    add_box(bm_oak, 1.85, 6.25, 0.28, 2.31, 7.62, 0.84)
    add_box(bm_marb, 1.83, 6.25, 0.84, 2.31, 7.62, 0.875)
    add_box(bm_mirror, 2.18, 6.25, 1.18, 2.20, 7.62, 2.22)
    add_cyl(bm_white_c, 1.92, 5.75, 0.0, 0.42, 0.17, 0.20, segs=18)
    add_box(bm_shower, 0.92, 5.38, 0.0, 0.935, 7.65, 2.15)

    # --- ROOM 07: QUARTO DE HÓSPEDES ---
    add_box(bm_lacq, 0.28, 4.55, 0.0, 2.35, 5.18, 2.66)  # built-in wardrobe
    add_box(bm_rug, 0.55, 1.15, 0.0, 2.65, 3.85, 0.012)
    add_box(bm_oat, 0.30, 1.45, 0.06, 1.32, 3.45, 0.46, bevel=0.03)  # daybed
    add_box(bm_oat, 0.30, 1.45, 0.46, 0.78, 3.45, 0.76, bevel=0.03)
    add_cyl(bm_oak, 0.82, 1.05, 0.0, 0.48, 0.22, 0.22, segs=18)
    add_box(bm_oak, 2.74, 0.82, 0.72, 3.30, 2.55, 0.75)  # desk
    add_rotated_box(bm_grey, 2.40, 1.65, 0.42, 0.48, 0.44, 0.44, 0, bevel=0.015)

    # --- ROOM 08: SUÍTE MASTER (matches 01_photo_13.jpg, 04_photo_14.jpg, 13_photo_12.jpg!) ---
    # Continuous 6.45m white window-seat storage cabinet along entire cobogó wall!
    add_box(bm_lacq, 0.21, 10.90, 0.06, 6.66, 11.44, 0.54)
    add_box(bm_black, 0.21, 10.96, 0.0, 6.66, 11.42, 0.06)
    add_box(bm_terr_furn, 0.21, 10.86, 0.54, 6.66, 11.44, 0.58, bevel=0.005)
    # Recessed circular finger-pulls + crisp vertical cabinet door seams (matches 01_photo_13.jpg!)
    for cx_p in [0.75, 1.55, 2.35, 3.15, 3.95, 4.75, 5.55, 6.15]:
        m_cp = Matrix.Translation((cx_p, 10.896, 0.445)) @ Matrix.Rotation(math.pi * 0.5, 4, "X")
        bmesh.ops.create_cone(bm_grey, cap_ends=True, segments=16, radius1=0.024, radius2=0.024, depth=0.012, matrix=m_cp)
    for sx_p in [1.15, 1.95, 2.75, 3.55, 4.35, 5.15, 5.85]:
        add_box(bm_grey, sx_p - 0.003, 10.893, 0.06, sx_p + 0.003, 10.903, 0.54)
    # Sculpted hanging pothos plant on window bench (left of Shot 1 — ZERO rectangular boxes!)
    add_pothos_plant(bm_cream_c, bm_plant, bm_plant_l, 3.42, 11.06, 0.58, trail_vec=(0, -1), n_stems=4, length=0.66)
    # Smooth fluted ivory ceramic bottle vase + airy cloud of delicate baby's breath florets (right of Shot 1!)
    add_gypsophila_vase(bm_white_c, bm_plant, bm_cream_c, 5.78, 11.10, 0.58)

    # Cream wool area rug under bed
    add_box(bm_rug, 3.65, 7.65, 0.0, 6.55, 10.55, 0.012)
    # Queen Oak + Woven Rattan Cane (Palhinha) Headboard Bed (head against X=6.64, centered Y=9.05)
    add_box(bm_oak, 4.55, 8.20, 0.14, 6.62, 9.90, 0.34, bevel=0.015)
    add_box(bm_oak, 6.56, 8.18, 0.0, 6.64, 9.92, 1.15, bevel=0.01)
    bm_rattan = bmesh.new()
    add_box(bm_rattan, 6.550, 8.32, 0.62, 6.562, 9.78, 1.04)
    _finalize_obj(bm_rattan, "Furn_Bed_Rattan", mats["rattan_cane"], col_furn_main, uv_scale=4.5)
    add_box(bm_oat, 4.58, 8.23, 0.34, 6.55, 9.87, 0.62, bevel=0.04)  # mattress
    # Knit beige throw blanket over foot of bed
    add_box(bm_sand, 4.56, 8.21, 0.34, 5.25, 9.89, 0.64, bevel=0.03)
    # Pillows
    for py in [8.64, 9.46]:
        add_box(bm_cream_c, 6.12, py - 0.34, 0.62, 6.52, py + 0.34, 0.84, bevel=0.04)
    add_box(bm_sand, 5.95, 8.85, 0.62, 6.20, 9.25, 0.80, bevel=0.03)

    # 2 Dark Walnut + Black Steel Nightstands (Y=7.78, Y=10.32)
    for ny in [7.78, 10.32]:
        add_box(bm_walnut, 6.10, ny - 0.25, 0.30, 6.60, ny + 0.25, 0.56, bevel=0.008)
        for lx_n, ly_n in [(6.14, ny - 0.21), (6.14, ny + 0.21), (6.56, ny - 0.21), (6.56, ny + 0.21)]:
            add_cyl(bm_black, lx_n, ly_n, 0.0, 0.30, 0.010, 0.010, segs=8)
    # Yellow art book stack on north nightstand (visible in 01_photo_13.jpg!)
    add_box(bm_books[1], 6.18, 10.16, 0.56, 6.46, 10.42, 0.61)
    # 2 White Articulated Wall Sconces
    for sy in [7.88, 10.22]:
        add_box(bm_white_c, 6.60, sy - 0.02, 1.15, 6.64, sy + 0.02, 1.24)
        add_oriented_box(bm_white_c, (6.60, sy), (6.30, sy), 0.015, 1.20, 1.22)
        add_cyl(bm_white_c, 6.28, sy, 1.16, 1.24, 0.045, 0.035, segs=12)

    # Framed Brasília Architectural Sketch above bed
    bm_art = bmesh.new()
    a1 = bm_art.verts.new((6.632, 9.48, 1.48))
    a2 = bm_art.verts.new((6.632, 8.62, 1.48))
    a3 = bm_art.verts.new((6.632, 8.62, 2.08))
    a4 = bm_art.verts.new((6.632, 9.48, 2.08))
    bm_art.faces.new([a1, a2, a3, a4])
    planar_uv_quad(bm_art, Vector((0, -1, 0)), Vector((0, 0, 1)), Vector((6.632, 9.48, 1.48)), 0.86, 0.60)
    _finalize_obj(bm_art, "Furn_Art_Brasilia", mats["art_brasilia"], col_furn_main, do_uv=False)
    add_box(bm_black, 6.634, 8.60, 1.46, 6.645, 9.50, 2.10)

    # Full-Height Freijó Closet Divider Wall & Walk-In Closet Door (matches 13_photo_12.jpg!)
    add_box(bm_oak, 1.98, 7.86, 0.0, 2.48, 10.18, 2.52, bevel=0.004)
    # Closet wardrobe back wall & door facing Suite
    add_box(bm_oak, 0.21, 10.18, 0.0, 1.05, 10.88, 2.45)  # walk-in closet interior cabinet
    # Reading Corner Cognac-Leather Lounge Chair + Turned-Wood Side Table + Powder-Blue Articulated Floor Lamp!
    add_rotated_box(bm_cognac, 3.05, 9.72, 0.34, 0.44, 0.68, 0.68, 225, bevel=0.025)
    add_rotated_box(bm_cognac, 2.86, 9.91, 0.44, 0.84, 0.14, 0.66, 225, bevel=0.025)
    add_cyl(bm_oak, 3.05, 9.72, 0.0, 0.34, 0.025, 0.025, segs=10)
    # Turned side table
    add_cyl(bm_walnut, 2.55, 10.10, 0.0, 0.16, 0.12, 0.04, segs=16)
    add_cyl(bm_steel, 2.55, 10.10, 0.16, 0.56, 0.012, 0.012, segs=10)
    add_cyl(bm_walnut, 2.55, 10.10, 0.56, 0.585, 0.18, 0.18, segs=20)
    # Powder-blue articulated floor lamp (signature accent from 13_photo_12.jpg!)
    add_cyl(bm_blue, 2.38, 9.48, 0.0, 0.03, 0.17, 0.17, segs=20)
    add_cyl(bm_blue, 2.38, 9.48, 0.03, 1.38, 0.012, 0.012, segs=10)
    add_oriented_box(bm_blue, (2.38, 9.48), (2.78, 9.92), 0.018, 1.38, 1.62)
    add_cyl(bm_blue, 2.78, 9.92, 1.48, 1.66, 0.14, 0.06, segs=18)

    # Finalize hero furniture (FurnMain -> Atlas C 2048px) vs small props (FurnProps -> dynamic!)
    _finalize_obj(bm_oak, "Furn_Wood_Freijo", mats["wood_freijo"], col_furn_main, uv_scale=0.9)
    _finalize_obj(bm_terr_furn, "Furn_Terrazzo_Tops", mats["terrazzo_sill"], col_furn_main, uv_scale=1.1)
    _finalize_obj(bm_walnut, "Furn_Wood_Walnut", mats["wood_walnut"], col_furn_main, uv_scale=1.0)
    _finalize_obj(bm_lacq, "Furn_Lacquer_White", mats["lacquer_white"], col_furn_main, uv_scale=0.6)
    _finalize_obj(bm_marb, "Furn_Marble_Parana", mats["marble_parana"], col_furn_main, uv_scale=0.65)
    _finalize_obj(bm_fluted_light, "Furn_Bar_FlutedConcrete", mats["concrete_fluted_light"], col_furn_main, uv_scale=0.95)
    _finalize_obj(bm_rust, "Furn_Chairs_BoucleRust", mats["fabric_boucle_rust"], col_furn_main, uv_scale=2.0, smooth=True)
    _finalize_obj(bm_oat, "Furn_Fabric_OatLinen", mats["fabric_linen_oat"], col_furn_main, uv_scale=1.6, smooth=True)
    _finalize_obj(bm_grey, "Furn_Fabric_Grey", mats["fabric_cushion_grey"], col_furn_main, uv_scale=2.0, smooth=True)
    _finalize_obj(bm_sand, "Furn_Fabric_Sand", mats["fabric_cushion_sand"], col_furn_main, uv_scale=2.0, smooth=True)
    _finalize_obj(bm_rug, "Furn_Rugs_Cream", mats["fabric_rug_cream"], col_furn_main, uv_scale=1.0)
    _finalize_obj(bm_burg, "Furn_Fabric_Burgundy", mats["fabric_burgundy"], col_furn_main, uv_scale=2.0, smooth=True)
    _finalize_obj(bm_cognac, "Furn_Leather_Cognac", mats["leather_cognac"], col_furn_main, uv_scale=1.8, smooth=True)

    # Small metallic/decorative props (FurnProps — NOT lightmapped so hero surfaces get 100% of 2048px atlas!)
    _finalize_obj(bm_steel, "Furn_Steel_Brushed", mats["steel_brushed"], col_furn_props, uv_scale=1.0)
    _finalize_obj(bm_steel_dk, "Furn_Steel_Dark", mats["steel_dark"], col_furn_props, uv_scale=1.0)
    _finalize_obj(bm_black, "Furn_Metal_Black", mats["metal_black"], col_furn_props, uv_scale=1.0)
    _finalize_obj(bm_blue, "Furn_Lamp_PowderBlue", mats["lamp_blue"], col_furn_props, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_terr_c, "Furn_Ceramics_Terracotta", mats["ceramic_terracotta"], col_furn_props, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_cream_c, "Furn_Ceramics_Cream", mats["ceramic_cream"], col_furn_props, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_ochre_c, "Furn_Ceramics_Ochre", mats["ceramic_ochre"], col_furn_props, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_white_c, "Furn_Ceramics_White", mats["ceramic_white"], col_furn_props, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_plant, "Furn_Plants_Dark", mats["plant_green"], col_furn_props, uv_scale=2.0, smooth=True)
    _finalize_obj(bm_plant_l, "Furn_Plants_Light", mats["plant_light"], col_furn_props, uv_scale=2.0, smooth=True)
    _finalize_obj(bm_apple, "Furn_Fruit_Apple", mats["fruit_apple"], col_furn_props, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_lime, "Furn_Fruit_Lime", mats["fruit_lime"], col_furn_props, uv_scale=1.0, smooth=True)
    for i, bmb in enumerate(bm_books):
        _finalize_obj(bmb, f"Furn_Books_{i}", book_mats[i], col_furn_props, uv_scale=1.0)
    _finalize_obj(bm_mirror, "Glass_Mirrors", mats["mirror"], col_glass, uv_scale=1.0)
    _finalize_obj(bm_shower, "Glass_ShowerScreens", mats["glass_shower"], col_glass, uv_scale=1.0)
    _finalize_obj(bm_crystal, "Glass_Crystalware", mats["glass_crystal"], col_glass, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_bot_a, "Glass_Bottles_Amber", mats["bottle_amber"], col_glass, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_bot_g, "Glass_Bottles_Green", mats["bottle_green"], col_glass, uv_scale=1.0, smooth=True)
    _finalize_obj(bm_bot_b, "Glass_Bottles_Blue", mats["bottle_blue"], col_glass, uv_scale=1.0, smooth=True)

    # =========================================================
    # 4. INTERACTIVE DOORS (Doors collection — pivot at local origin!)
    # =========================================================
    for dspec in spec["doors"]:
        name = dspec["name"]
        dtype = dspec["type"]
        w, h, t = dspec["width"], dspec["height"], dspec["thickness"]
        bm_d = bmesh.new()
        if dtype == "pivot":
            # Oak Muxarabi lattice screen door centered on hinge X=0 (Wait: pivot hinge in middle or edge?
            # Edge hinge at X=0 -> panel extends from X=0 to X=+w along local +X!)
            frame_w = 0.042
            add_box(bm_d, 0.0, -t * 0.5, 0.0, frame_w, t * 0.5, h)
            add_box(bm_d, w - frame_w, -t * 0.5, 0.0, w, t * 0.5, h)
            add_box(bm_d, 0.0, -t * 0.5, 0.0, w, t * 0.5, frame_w)
            add_box(bm_d, 0.0, -t * 0.5, h - frame_w, w, t * 0.5, h)
            # Crisp airier oak lattice grid (spacing ~0.072m, slat 0.013m — matches 02_photo_9.jpg!)
            step = 0.072
            slat = 0.013
            sx = frame_w + step
            while sx < w - frame_w - 0.02:
                add_box(bm_d, sx - slat * 0.5, -t * 0.40, frame_w, sx + slat * 0.5, t * 0.40, h - frame_w)
                sx += step
            sz = frame_w + step
            while sz < h - frame_w - 0.02:
                add_box(bm_d, frame_w, -t * 0.25, sz - slat * 0.5, w - frame_w, t * 0.25, sz + slat * 0.5)
                sz += step
            obj = _finalize_obj(bm_d, name, mats["wood_freijo"], col_doors, uv_scale=1.2, location=tuple(dspec["hinge"]))
            yaw = dspec["open_yaw_deg"] if dspec.get("default_open") else dspec["closed_yaw_deg"]
            obj.rotation_euler = (0.0, 0.0, math.radians(yaw))
        elif dtype == "swing":
            add_box(bm_d, 0.0, -t * 0.5, 0.005, w, t * 0.5, h, bevel=0.003)
            # Minimalist stainless lever handle near edge
            add_cyl(bm_d, w - 0.08, -t * 0.5 - 0.03, 1.02, 1.04, 0.015, 0.015, segs=8)
            add_cyl(bm_d, w - 0.08, t * 0.5 + 0.03, 1.02, 1.04, 0.015, 0.015, segs=8)
            dmat = mats["wood_freijo"] if "Entry" in name or "Master" in name else mats["lacquer_white"]
            obj = _finalize_obj(bm_d, name, dmat, col_doors, uv_scale=1.0, location=tuple(dspec["hinge"]))
            yaw = dspec["open_yaw_deg"] if dspec.get("default_open") else dspec["closed_yaw_deg"]
            obj.rotation_euler = (0.0, 0.0, math.radians(yaw))
        elif dtype == "slide":
            if name == "Door_Laundry_Slide":
                # Aluminum frame + clear glass sliding door along Y axis
                add_box(bm_d, -t * 0.5, 0.0, 0.0, t * 0.5, w, h)
                dmat = mats["glass_clear"]
            else:
                add_box(bm_d, 0.0, -t * 0.5, 0.005, w, t * 0.5, h)
                dmat = mats["lacquer_white"]
            ox, oy, oz = dspec["origin"]
            sv = dspec["slide_vec"]
            if dspec.get("default_open"):
                ox, oy, oz = ox + sv[0], oy + sv[1], oz + sv[2]
            obj = _finalize_obj(bm_d, name, dmat, col_doors, uv_scale=1.0, location=(ox, oy, oz))

    blend_path = os.path.join(SCRIPT_DIR, "varda_unit.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print(f"SAVED {blend_path}: shell_main={len(col_shell_main.objects)}, shell_detail={len(col_shell_detail.objects)}, furn_main={len(col_furn_main.objects)}, furn_props={len(col_furn_props.objects)}, glass={len(col_glass.objects)}, doors={len(col_doors.objects)}")


if __name__ == "__main__":
    build_apartment()
