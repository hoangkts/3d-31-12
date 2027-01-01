import os
import sys
import math
import json
import random
import bpy
import bmesh
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import materials_lib

ROOT_DIR = os.path.dirname(SCRIPT_DIR)
OSM_PATH = os.path.join(ROOT_DIR, "data", "sqs105_osm.json")
SPEC_PATH = os.path.join(ROOT_DIR, "data", "floorplan_spec.json")
OUT_GLB = os.path.join(ROOT_DIR, "web", "public", "models", "brasilia_city.glb")


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def box_uv(bm, scale=0.12):
    uv_layer = bm.loops.layers.uv.get("UVMap") or bm.loops.layers.uv.new("UVMap")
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


def finalize(bm, name, mat, col, uv_scale=0.12, smooth=False, do_uv=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if do_uv:
        box_uv(bm, uv_scale)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    return obj


def add_box(bm, x0, y0, z0, x1, y1, z1):
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    if sx < 1e-4 or sy < 1e-4 or sz < 1e-4:
        return
    m = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=m)


def add_cyl(bm, cx, cy, z0, z1, r1, r2=None, segs=12):
    if r2 is None:
        r2 = r1
    m = Matrix.Translation((cx, cy, (z0 + z1) * 0.5))
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r1, radius2=r2, depth=(z1 - z0), matrix=m)


def add_extruded_poly(bm, pts, z0, z1):
    if len(pts) < 3:
        return
    # Remove duplicate closing point if present
    clean = list(pts)
    if len(clean) > 3 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) < 0.05:
        clean = clean[:-1]
    if len(clean) < 3:
        return
    bot = [bm.verts.new((x, y, z0)) for (x, y) in clean]
    top = [bm.verts.new((x, y, z1)) for (x, y) in clean]
    try:
        bm.faces.new(list(reversed(bot)))
        bm.faces.new(top)
    except ValueError:
        pass
    n = len(clean)
    for i in range(n):
        j = (i + 1) % n
        try:
            bm.faces.new([bot[i], bot[j], top[j], top[i]])
        except ValueError:
            pass


def add_road_strip(bm, pts, width, z):
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        if L < 0.2:
            continue
        nx, ny = -dy / L * width * 0.5, dx / L * width * 0.5
        v0 = bm.verts.new((x0 + nx, y0 + ny, z))
        v1 = bm.verts.new((x1 + nx, y1 + ny, z))
        v2 = bm.verts.new((x1 - nx, y1 - ny, z))
        v3 = bm.verts.new((x0 - nx, y0 - ny, z))
        bm.faces.new([v0, v1, v2, v3])


def add_tree_broadleaf(bm_trunk, bm_canopy, cx, cy, z_ground, height, canopy_r, rng):
    """Build a lush mature Brasília mangueira/ipê tree with branching limbs + 26 layered botanical branch cards."""
    trunk_h = height * 0.42
    add_cyl(bm_trunk, cx, cy, z_ground, z_ground + trunk_h, 0.34, 0.22, segs=10)
    for b in range(6):
        ang = b * (2 * math.pi / 6) + rng.uniform(-0.28, 0.28)
        blen = canopy_r * rng.uniform(0.50, 0.85)
        bx_ = cx + math.cos(ang) * blen
        by_ = cy + math.sin(ang) * blen
        bz_ = z_ground + trunk_h + height * rng.uniform(0.18, 0.38)
        v0 = Vector((cx, cy, z_ground + trunk_h * 0.80))
        v1 = Vector((bx_, by_, bz_))
        mid = (v0 + v1) * 0.5
        d = v1 - v0
        q = Vector((0, 0, 1)).rotation_difference(d.normalized())
        m = Matrix.Translation(mid) @ q.to_matrix().to_4x4()
        bmesh.ops.create_cone(bm_trunk, cap_ends=True, segments=6, radius1=0.14, radius2=0.06, depth=d.length, matrix=m)
    uv_layer = bm_canopy.loops.layers.uv.get("UVMap") or bm_canopy.loops.layers.uv.new("UVMap")
    # 26 angled overlapping multi-twig botanical branch cards forming a full natural sunlit crown
    for i in range(26):
        ang = rng.uniform(0, 2 * math.pi)
        rr = (rng.random() ** 0.6) * canopy_r * 0.78
        ox = cx + math.cos(ang) * rr
        oy = cy + math.sin(ang) * rr
        oz = z_ground + height * rng.uniform(0.46, 0.98)
        sz = canopy_r * rng.uniform(0.58, 0.92)
        rot_z = rng.uniform(0, math.pi * 2)
        rot_x = rng.uniform(-0.95, 0.95)
        rot_y = rng.uniform(-0.75, 0.75)
        m = (Matrix.Translation((ox, oy, oz))
             @ Matrix.Rotation(rot_z, 4, "Z")
             @ Matrix.Rotation(rot_x, 4, "X")
             @ Matrix.Rotation(rot_y, 4, "Y"))
        p0 = m @ Vector((-sz, -sz, 0))
        p1 = m @ Vector((sz, -sz, 0))
        p2 = m @ Vector((sz, sz, 0))
        p3 = m @ Vector((-sz, sz, 0))
        f = bm_canopy.faces.new([bm_canopy.verts.new(p0), bm_canopy.verts.new(p1), bm_canopy.verts.new(p2), bm_canopy.verts.new(p3)])
        for loop, uv in zip(f.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            loop[uv_layer].uv = uv


def add_fan_palm(bm_trunk, bm_frond, cx, cy, z_ground, height):
    """Build tall iconic Washingtonia fan palm with textured bark + 18 gracefully arching radiating fan fronds."""
    add_cyl(bm_trunk, cx, cy, z_ground, z_ground + height, 0.26, 0.17, segs=12)
    # Natural dried straw skirt clustered closely below crown
    for i in range(14):
        ang = i * (2 * math.pi / 14)
        m = (Matrix.Translation((cx, cy, z_ground + height - 0.55 - (i % 3) * 0.22))
             @ Matrix.Rotation(ang, 4, "Z")
             @ Matrix.Rotation(math.radians(74), 4, "X"))
        bm_trunk.faces.new([
            bm_trunk.verts.new(m @ Vector((-0.24, 0.05, 0))),
            bm_trunk.verts.new(m @ Vector((0.24, 0.05, 0))),
            bm_trunk.verts.new(m @ Vector((0.12, 1.05, -0.2))),
            bm_trunk.verts.new(m @ Vector((-0.12, 1.05, -0.2))),
        ])
    # 18 gracefully arching curved alpha-cutout radiating fan fronds
    uv_layer = bm_frond.loops.layers.uv.get("UVMap") or bm_frond.loops.layers.uv.new("UVMap")
    for i in range(18):
        ang = i * (2 * math.pi / 18)
        tier = i % 3
        pitch = math.radians(22 + tier * 24)
        flen = 2.85 + (tier == 1) * 0.35
        fw = 1.95
        m = (Matrix.Translation((cx, cy, z_ground + height + 0.15 - tier * 0.12))
             @ Matrix.Rotation(ang, 4, "Z")
             @ Matrix.Rotation(pitch, 4, "X"))
        # 2-segment arched frond card for realistic droop
        v0 = bm_frond.verts.new(m @ Vector((-fw * 0.45, 0.0, 0.0)))
        v1 = bm_frond.verts.new(m @ Vector((fw * 0.45, 0.0, 0.0)))
        v2 = bm_frond.verts.new(m @ Vector((fw * 0.52, flen * 0.55, 0.18)))
        v3 = bm_frond.verts.new(m @ Vector((-fw * 0.52, flen * 0.55, 0.18)))
        v4 = bm_frond.verts.new(m @ Vector((fw * 0.48, flen, -0.45)))
        v5 = bm_frond.verts.new(m @ Vector((-fw * 0.48, flen, -0.45)))
        f1 = bm_frond.faces.new([v0, v1, v2, v3])
        for loop, uv in zip(f1.loops, [(0, 0), (1, 0), (1, 0.5), (0, 0.5)]):
            loop[uv_layer].uv = uv
        f2 = bm_frond.faces.new([v3, v2, v4, v5])
        for loop, uv in zip(f2.loops, [(0, 0.5), (1, 0.5), (1, 1), (0, 1)]):
            loop[uv_layer].uv = uv


def build_city():
    clear_scene()
    with open(SPEC_PATH) as f:
        spec = json.load(f)
    with open(OSM_PATH) as f:
        osm = json.load(f)

    col = bpy.data.collections.new("City")
    bpy.context.scene.collection.children.link(col)

    anchor = spec["meta"]["osm_anchor"]
    lat0, lon0 = anchor["origin_lat"], anchor["origin_lon"]
    wing_end_x = anchor["wing_end_x_m"]
    bearing = math.radians(anchor["slab_bearing_deg"])
    ca, sa = math.cos(-bearing), math.sin(-bearing)
    R = 6371000.0
    ZG = -spec["meta"]["floor_elevation_above_ground_m"]  # -9.20m

    def to_local(lat, lon):
        x = math.radians(lon - lon0) * R * math.cos(math.radians(lat0))
        y = math.radians(lat - lat0) * R
        rx = x * ca - y * sa
        ry = x * sa + y * ca
        # Exact rigid 180-deg rotation: unit SE corner -> (0,0), SW rear cobogos -> +Y, NE park -> -Y
        return (wing_end_x - rx, -ry)

    # Materials (luminous sunlit Brasília exterior!)
    m_ground = materials_lib.make_mat("city_ground", base_color=(0.44, 0.48, 0.32, 1.0), roughness=0.94)
    m_park = materials_lib.make_mat("city_park", base_color=(0.36, 0.52, 0.24, 1.0), roughness=0.90)
    m_road = materials_lib.make_mat("city_road", base_color=(0.42, 0.42, 0.43, 1.0), roughness=0.86)
    m_facade_front = materials_lib.make_mat("city_facade_front", roughness=0.72, tex="neighbor_front_facade.png")
    m_facade_cobogo = materials_lib.make_mat("city_facade_cobogo", roughness=0.76, tex="neighbor_cobogo_facade.png")
    m_roof = materials_lib.make_mat("city_roof_conc", base_color=(0.68, 0.66, 0.62, 1.0), roughness=0.86)
    m_roof_terra = materials_lib.make_mat("city_roof_terra", base_color=(0.82, 0.48, 0.30, 1.0), roughness=0.80)
    m_pilotis = materials_lib.make_mat("city_pilotis", base_color=(0.84, 0.82, 0.78, 1.0), roughness=0.80)
    m_comm = materials_lib.make_mat("city_comm", base_color=(0.80, 0.77, 0.72, 1.0), roughness=0.78)
    m_bark = materials_lib.make_mat("city_bark", roughness=0.92, tex="palm_bark.png", double_sided=True)
    m_foliage = materials_lib.make_mat("city_foliage", roughness=0.72, tex="foliage_branch_alpha.png", alpha_tex="SELF", double_sided=True)
    m_palm = materials_lib.make_mat("city_palm", roughness=0.62, tex="palm_frond_alpha.png", alpha_tex="SELF", double_sided=True)
    m_car = materials_lib.make_mat("city_car", base_color=(0.78, 0.79, 0.80, 1.0), roughness=0.35, metallic=0.35)

    # 1. Ground plane, OSM parks, OSM roads
    bm_g = bmesh.new()
    add_box(bm_g, -520, -520, ZG - 0.5, 520, 520, ZG)
    finalize(bm_g, "City_Ground", m_ground, col, uv_scale=0.02)

    bm_park = bmesh.new()
    bm_road = bmesh.new()
    bm_res = bmesh.new()
    bm_comm = bmesh.new()
    bm_terra_annex = bmesh.new()
    bm_pil = bmesh.new()
    bm_cobogo_face = bmesh.new()
    bm_roofs = bmesh.new()

    skip_id = anchor["osm_id"]
    b_count = 0
    for e in osm.get("elements", []):
        t = e.get("tags", {})
        g = e.get("geometry", [])
        if not g:
            continue
        pts = [to_local(p["lat"], p["lon"]) for p in g]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        if math.hypot(cx, cy) > 460:
            continue

        if t.get("leisure") == "park":
            add_extruded_poly(bm_park, pts, ZG, ZG + 0.08)
        elif "highway" in t:
            hw = t["highway"]
            w = 10.0 if hw in ("primary", "trunk", "secondary") else (6.5 if hw == "residential" else 4.2)
            add_road_strip(bm_road, pts, w, ZG + 0.05)
        elif "building" in t:
            if e["id"] == skip_id:
                continue
            h_raw = t.get("height")
            lv_raw = t.get("building:levels")
            h = None
            if h_raw:
                try:
                    h = float(str(h_raw).replace("m", "").strip())
                except Exception:
                    h = None
            if h is None and lv_raw:
                try:
                    h = float(lv_raw) * 3.05 + 1.5
                except Exception:
                    h = None
            if h is None:
                h = 6.2 if t.get("building") == "commercial" else 21.0
            if h <= 4.5:
                # Courtyard annexes (terracotta roofs just like 01_photo_13.jpg!)
                add_extruded_poly(bm_comm, pts, ZG, ZG + h - 0.15)
                add_extruded_poly(bm_terra_annex, pts, ZG + h - 0.15, ZG + h + 0.10)
            elif h > 14.0:
                # Brasília modernist residential slab on pilotis
                add_extruded_poly(bm_res, pts, ZG + 3.2, ZG + h)
                add_extruded_poly(bm_roofs, pts, ZG + h, ZG + h + 0.35)
                # Pilotis columns at corners/edges
                for p in pts[::max(1, len(pts) // 8)]:
                    add_cyl(bm_pil, p[0], p[1], ZG, ZG + 3.2, 0.38, 0.38, segs=8)
            else:
                add_extruded_poly(bm_comm, pts, ZG, ZG + h)
                add_extruded_poly(bm_roofs, pts, ZG + h, ZG + h + 0.25)
            b_count += 1

    # 2. Host Block (SQS 105 Bloco C NE wing) surrounding our unit + pilotis below + 3 upper floors above!
    # Rest of wing adjacent to our unit (X=13.84..65.94, Y=0.0..11.64)
    add_box(bm_res, 13.84, 0.0, ZG + 3.2, 65.94, 11.64, ZG + 21.8)
    add_box(bm_roofs, 13.84, -0.15, ZG + 21.8, 66.05, 11.80, ZG + 22.3)
    # Below our unit (X=0..13.84, pilotis ZG..ZG+3.2 + 2 lower floors ZG+3.2..-0.10)
    add_box(bm_res, 0.0, 0.0, ZG + 3.2, 13.84, 11.64, -0.12)
    # Above our unit (3 upper residential floors + roof parapet)
    add_box(bm_res, 0.0, 0.0, 3.12, 13.84, 11.64, ZG + 21.8)
    add_box(bm_roofs, -0.15, -0.15, ZG + 21.8, 13.84, 11.80, ZG + 22.3)
    # Pilotis stilts along the entire host wing
    for px in range(1, 66, 6):
        add_cyl(bm_pil, px, 1.2, ZG, ZG + 3.2, 0.35, 0.35, segs=12)
        add_cyl(bm_pil, px, 10.4, ZG, ZG + 3.2, 0.35, 0.35, segs=12)
    # Subtle window sill reveals projecting slightly outside our own front/rear edges
    add_box(bm_pil, -0.05, -0.18, -0.18, 13.88, 0.0, 0.02)
    add_box(bm_pil, -0.05, -0.18, 2.95, 13.88, 0.0, 3.16)
    add_box(bm_pil, -0.05, 11.78, -0.18, 13.88, 11.96, 0.02)
    add_box(bm_pil, -0.05, 11.78, 2.95, 13.88, 11.96, 3.16)

    # 3. Directly Facing Parallel Twin SW Wing of Bloco C (with real 6-story terracotta cobogó texture!)
    # From OSM data: bx = 0.14..65.55, by = 42.18..54.36 (30.5m across the courtyard!)
    # Wait: make sure it faces our rear cobogó at by=42.18 AND add terracotta annex roof in courtyard!
    add_box(bm_res, 0.14, 42.40, ZG + 3.2, 65.55, 54.36, ZG + 21.8)
    add_box(bm_roofs, 0.0, 42.10, ZG + 21.8, 65.70, 54.55, ZG + 22.3)
    for px in range(2, 66, 6):
        add_cyl(bm_pil, px, 43.2, ZG, ZG + 3.2, 0.35, 0.35, segs=10)
        add_cyl(bm_pil, px, 53.0, ZG, ZG + 3.2, 0.35, 0.35, segs=10)
    # Detailed facing cobogó facade panel on Y = 42.18 (UV mapped 6 floors tall × 65m wide!)
    v0 = bm_cobogo_face.verts.new((0.14, 42.18, ZG + 3.2))
    v1 = bm_cobogo_face.verts.new((65.55, 42.18, ZG + 3.2))
    v2 = bm_cobogo_face.verts.new((65.55, 42.18, ZG + 21.8))
    v3 = bm_cobogo_face.verts.new((0.14, 42.18, ZG + 21.8))
    f_cb = bm_cobogo_face.faces.new([v0, v1, v2, v3])
    uv_cb = bm_cobogo_face.loops.layers.uv.get("UVMap") or bm_cobogo_face.loops.layers.uv.new("UVMap")
    for loop, uv in zip(f_cb.loops, [(0, 0), (4.0, 0), (4.0, 1.0), (0, 1.0)]):
        loop[uv_cb].uv = uv
    # Also model the connecting SW block wing behind it (Bloco C extension)
    add_box(bm_res, -104.6, 42.13, ZG + 3.2, -29.5, 54.32, ZG + 23.78)
    add_box(bm_roofs, -104.6, 42.0, ZG + 23.78, -29.5, 54.5, ZG + 24.2)

    # Low courtyard terracotta-roofed annex directly visible through rear cobogó cutout (matches 01_photo_13.jpg!)
    add_box(bm_comm, -1.5, 19.5, ZG, 14.5, 34.0, ZG + 3.35)
    add_box(bm_terra_annex, -1.7, 19.3, ZG + 3.35, 14.7, 34.2, ZG + 3.55)

    # Tiny parked cars on rear service lane (adds real depth cues in 01_photo_13.jpg)
    bm_car = bmesh.new()
    for (cx_c, cy_c) in [(3.5, 37.5), (9.2, 37.5), (16.0, 37.5)]:
        add_box(bm_car, cx_c - 0.9, cy_c - 2.1, ZG + 0.15, cx_c + 0.9, cy_c + 2.1, ZG + 1.45)

    # 4. Mature Brasília Superquadra Trees & Signature Washingtonia Fan Palm!
    rng = random.Random(105)
    bm_trunk = bmesh.new()
    bm_canopy = bmesh.new()
    bm_frond = bmesh.new()
    # Lush canopy line right outside NE front ribbon windows (by = -6.5..-16m, crown reaching Z = +0.5..+4.2m!)
    front_trees = [
        (-2.5, -8.5, 13.5, 5.4),
        (3.8, -9.8, 14.0, 5.8),
        (8.8, -10.5, 13.6, 5.6),
        (13.2, -11.5, 14.2, 5.6),
        (18.5, -11.8, 14.5, 5.8),
        (26.5, -13.5, 13.5, 5.4),
        (1.5, -19.5, 15.0, 6.4),
        (11.5, -21.0, 14.8, 6.2),
        (22.0, -23.0, 15.2, 6.0),
        (-9.0, -14.0, 13.5, 5.2),
        (8.0, -38.0, 15.5, 6.6),
        (-4.0, -44.0, 14.5, 5.8),
        (22.0, -46.0, 16.0, 6.5),
    ]
    for (tx, ty, th, tr) in front_trees:
        add_tree_broadleaf(bm_trunk, bm_canopy, tx, ty, ZG, th, tr, rng)

    # Signature tall Washingtonia Fan Palm clearly visible in right corner window of Shot 2 (02_photo_9.jpg!)
    add_fan_palm(bm_trunk, bm_frond, 13.8, -3.8, ZG, 10.8)

    # Courtyard trees flanking the twin SW cobogó block (leaves Shot 0 & Shot 1 cutouts clear!)
    rear_trees = [
        (-4.5, 22.0, 13.0, 4.8),
        (-1.8, 26.5, 13.0, 4.4),
        (15.2, 25.5, 13.4, 4.6),
        (18.5, 28.0, 14.2, 5.5),
        (-11.0, 32.0, 13.2, 5.0),
    ]
    for (tx, ty, th, tr) in rear_trees:
        add_tree_broadleaf(bm_trunk, bm_canopy, tx, ty, ZG, th, tr, rng)

    # Finalize meshes
    finalize(bm_park, "City_Parks", m_park, col, uv_scale=0.05)
    finalize(bm_road, "City_Roads", m_road, col, uv_scale=0.05)
    finalize(bm_res, "City_Residential_Blocks", m_facade_front, col, uv_scale=0.065)
    finalize(bm_comm, "City_Commercial_Annex", m_comm, col, uv_scale=0.10)
    finalize(bm_terra_annex, "City_Terracotta_Roofs", m_roof_terra, col, uv_scale=0.15)
    finalize(bm_pil, "City_Pilotis", m_pilotis, col, uv_scale=0.15)
    finalize(bm_cobogo_face, "City_Facing_Cobogo", m_facade_cobogo, col, do_uv=False)
    finalize(bm_roofs, "City_Roofs", m_roof, col, uv_scale=0.08)
    finalize(bm_car, "City_Cars", m_car, col, uv_scale=0.2)
    finalize(bm_trunk, "City_TreeTrunks", m_bark, col, uv_scale=0.35)
    finalize(bm_canopy, "City_TreeCanopies", m_foliage, col, do_uv=False)
    finalize(bm_frond, "City_PalmFronds", m_palm, col, do_uv=False)

    # Export brasilia_city.glb directly
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB,
        export_format="GLB",
        use_selection=False,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_lights=False,
    )
    size_mb = os.path.getsize(OUT_GLB) / (1024 * 1024)
    print(f"EXPORTED {OUT_GLB} ({size_mb:.2f} MB), OSM buildings extruded={b_count}")


if __name__ == "__main__":
    build_city()
