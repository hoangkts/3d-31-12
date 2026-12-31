import os
import sys
import time
import math
import json
import struct
import bpy
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)
BLEND_PATH = os.path.join(SCRIPT_DIR, "varda_unit.blend")
OUT_GLB = os.path.join(ROOT_DIR, "web", "public", "models", "varda_unit.glb")
OUT_LM_DIR = os.path.join(ROOT_DIR, "web", "public", "lightmaps")
os.makedirs(OUT_LM_DIR, exist_ok=True)


def setup_cycles_metal(samples=96):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    used = []
    for d in prefs.devices:
        d.use = (d.type == "METAL")
        if d.use:
            used.append(d.name)
    print(f"Cycles METAL devices enabled: {used}")
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.sample_clamp_indirect = 7.0


def build_uv2_atlas(objs, atlas_name, res, pack_margin=0.003):
    t0 = time.time()
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        mesh = obj.data
        if "UVMap" not in mesh.uv_layers:
            mesh.uv_layers.new(name="UVMap")
        if "UVLightmap" not in mesh.uv_layers:
            uv2 = mesh.uv_layers.new(name="UVLightmap")
        else:
            uv2 = mesh.uv_layers["UVLightmap"]
        mesh.uv_layers.active = uv2
        mesh.uv_layers["UVMap"].active_render = True
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(
        angle_limit=math.radians(66),
        island_margin=pack_margin,
        area_weight=0.0,
        correct_aspect=True,
        scale_to_bounds=False,
    )
    bpy.ops.uv.pack_islands(margin=pack_margin, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    print(f"Packed UV2 '{atlas_name}' ({len(objs)} objs, {res}px) in {time.time() - t0:.1f}s")


def clear_lights():
    for obj in list(bpy.data.objects):
        if obj.type == "LIGHT":
            bpy.data.objects.remove(obj, do_unlink=True)


def add_sun(name, direction_to_sky, color, energy, angle_deg=1.2):
    ldata = bpy.data.lights.new(name=name, type="SUN")
    ldata.color = color
    ldata.energy = energy
    ldata.angle = math.radians(angle_deg)
    lobj = bpy.data.objects.new(name, ldata)
    bpy.context.scene.collection.objects.link(lobj)
    q = Vector((0, 0, 1)).rotation_difference(Vector(direction_to_sky).normalized())
    lobj.rotation_euler = q.to_euler()
    return lobj


def add_area(name, loc, target, sx, sy, color, energy):
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.shape = "RECTANGLE"
    ldata.size = sx
    ldata.size_y = sy
    ldata.color = color
    ldata.energy = energy
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = loc
    d = (Vector(target) - Vector(loc)).normalized()
    lobj.rotation_euler = Vector((0, 0, -1)).rotation_difference(d).to_euler()
    bpy.context.scene.collection.objects.link(lobj)
    return lobj


def add_spot(name, loc, target, color, energy, spot_deg=66, blend=0.65, radius=0.05):
    ldata = bpy.data.lights.new(name=name, type="SPOT")
    ldata.color = color
    ldata.energy = energy
    ldata.spot_size = math.radians(spot_deg)
    ldata.spot_blend = blend
    ldata.shadow_soft_size = radius
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = loc
    d = (Vector(target) - Vector(loc)).normalized()
    lobj.rotation_euler = Vector((0, 0, -1)).rotation_difference(d).to_euler()
    bpy.context.scene.collection.objects.link(lobj)
    return lobj


def add_point(name, loc, color, energy, radius=0.08):
    ldata = bpy.data.lights.new(name=name, type="POINT")
    ldata.color = color
    ldata.energy = energy
    ldata.shadow_soft_size = radius
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = loc
    bpy.context.scene.collection.objects.link(lobj)
    return lobj


def setup_world_color(rgb, strength):
    scene = bpy.context.scene
    if not scene.world:
        scene.world = bpy.data.worlds.new("World")
    w = scene.world
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bg.inputs["Strength"].default_value = strength
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def setup_world_nishita(elev_deg=34, rot_deg=220, strength=0.60):
    scene = bpy.context.scene
    if not scene.world:
        scene.world = bpy.data.worlds.new("World")
    w = scene.world
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength
    sky = nt.nodes.new("ShaderNodeTexSky")
    try:
        sky.sky_type = "NISHITA"
    except Exception:
        sky.sky_type = "PREETHAM"
    if hasattr(sky, "sun_disc"):
        sky.sun_disc = False  # we place our own crisp Sun_NE for exact Brasília angle!
    if hasattr(sky, "sun_elevation"):
        sky.sun_elevation = math.radians(elev_deg)
    if hasattr(sky, "sun_rotation"):
        sky.sun_rotation = math.radians(rot_deg)
    if hasattr(sky, "air_density"):
        sky.air_density = 1.25
    if hasattr(sky, "dust_density"):
        sky.dust_density = 1.15
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _add_architectural_practicals(scale=1.0):
    warm = (1.0, 0.76, 0.48)
    warm_soft = (1.0, 0.82, 0.58)
    # Authentic architectural track spotlights (tight warm scalloped pools on walls, bar & parquet!)
    for (sx, sy, tx, ty, en) in [
        (4.8, 1.40, 3.65, 2.55, 85),    # Living art wall graze
        (6.8, 1.40, 6.75, 1.65, 95),    # Column & sofa accent
        (8.8, 1.40, 8.85, 2.35, 105),   # Swivel chairs & coffee table
        (5.5, 4.45, 5.85, 5.10, 85),    # Floating bar gallery art
        (8.0, 4.45, 8.05, 5.10, 95),    # Concrete bar glassware
        (10.0, 4.45, 10.6, 5.40, 75),   # Entry transition
        (11.6, 1.80, 12.6, 1.85, 80),   # Office desk 1
        (12.8, 1.80, 12.8, 2.85, 70),   # Office bookshelves
        (2.4, 10.75, 2.9, 9.75, 75),    # Suite reading corner
        (4.6, 10.75, 4.7, 9.05, 85),    # Suite bed crown
        (10.2, 10.40, 10.4, 9.8, 65),   # Laundry cobogó wash
    ]:
        add_spot(f"Spot_{sx:.1f}_{sy:.1f}", (sx, sy, 2.60), (tx, ty, 0.75), warm, en * scale, spot_deg=68, blend=0.65, radius=0.05)

    # Focal Dining table pendant pool + warm under-cabinet Kitchen LED strip
    add_spot("Spot_Dining", (9.45, 7.35, 2.86), (9.45, 7.35, 0.75), warm, 140.0 * scale, spot_deg=72, blend=0.70, radius=0.14)
    add_area("LED_KitchenUnderCab", (7.10, 7.25, 1.50), (7.38, 7.25, 0.88), 0.14, 3.3, warm, 48.0 * scale)
    # Bedside sconces & iconic powder-blue reading lamp
    add_point("Sconce_S", (6.16, 7.88, 1.18), warm, 26.0 * scale, 0.08)
    add_point("Sconce_N", (6.16, 10.22, 1.18), warm, 26.0 * scale, 0.08)
    add_point("BlueLamp", (2.78, 9.92, 1.42), warm, 38.0 * scale, 0.09)
    # Intimate Hall, Guest Room & Bathrooms
    add_spot("Spot_Guest", (1.8, 2.6, 2.60), (1.8, 2.6, 0.3), warm_soft, 65.0 * scale, spot_deg=80, blend=0.70)
    add_spot("Spot_Hall", (3.4, 6.2, 2.60), (3.4, 6.2, 0.3), warm, 45.0 * scale, spot_deg=80, blend=0.70)
    add_area("BathSocial_Mirror", (5.4, 6.6, 2.52), (5.4, 6.3, 0.2), 1.3, 1.6, warm_soft, 72.0 * scale)
    add_area("BathSuite_Mirror", (1.3, 6.5, 2.52), (1.3, 6.5, 0.2), 1.3, 1.6, warm_soft, 68.0 * scale)
    # Cool-white subtle cinema projector bounce on living wall
    add_area("Projector_Glow", (3.92, 3.10, 1.72), (6.5, 3.10, 0.9), 1.8, 1.0, (0.78, 0.86, 1.0), 26.0 * scale)


def setup_lighting_mood(mood):
    clear_lights()
    if mood == "day":
        # Real physical Nishita sky + crisp NE morning sunbeam + controlled soft bounce (NO flood washout!)
        setup_world_nishita(elev_deg=34, rot_deg=220, strength=0.62)
        add_sun("Sun_NE", (0.28, -0.78, 0.56), (1.0, 0.95, 0.86), energy=4.8, angle_deg=1.2)
        add_area("Portal_NE_Living", (7.0, -0.55, 1.55), (7.0, 5.2, 1.25), 7.6, 2.00, (0.94, 0.97, 1.0), energy=85.0)
        add_area("Portal_NE_Office", (12.1, -0.55, 1.55), (12.1, 3.2, 1.25), 3.0, 2.00, (0.94, 0.97, 1.0), energy=36.0)
        add_area("Portal_NE_Guest", (1.8, -0.55, 1.55), (1.8, 4.0, 1.25), 3.0, 2.00, (0.94, 0.97, 1.0), energy=32.0)
        # Warm terracotta courtyard bounce through rear SW cobogós (creates subtle natural warm/cool cross-light!)
        add_area("Portal_SW_Master", (3.5, 12.9, 1.55), (3.5, 8.0, 1.15), 6.6, 1.95, (1.0, 0.86, 0.72), energy=95.0)
        add_area("Portal_SW_Kitchen", (10.8, 12.9, 1.60), (9.4, 6.8, 1.05), 3.8, 1.85, (1.0, 0.86, 0.70), energy=80.0)
        add_area("Portal_SW_Laundry", (7.9, 12.4, 1.75), (7.9, 9.2, 1.15), 1.8, 1.35, (0.96, 0.95, 0.92), energy=32.0)
        # Subtle under-cabinet LED accent + deep windowless room fills ONLY (zero Fill_KitchenCore!)
        add_area("LED_KitchenDay", (7.10, 7.25, 1.50), (7.38, 7.25, 0.88), 0.14, 3.3, (1.0, 0.88, 0.70), energy=18.0)
        add_area("Fill_BathSocial", (5.4, 6.4, 2.52), (5.4, 6.3, 0.2), 1.5, 1.7, (1.0, 0.97, 0.92), energy=48.0)
        add_area("Fill_BathSuite", (1.3, 6.5, 2.52), (1.3, 6.5, 0.2), 1.5, 1.7, (1.0, 0.97, 0.92), energy=42.0)
        add_area("Fill_Hall", (3.4, 6.2, 2.52), (3.4, 6.2, 0.2), 1.3, 1.7, (1.0, 0.97, 0.92), energy=26.0)

    elif mood == "dusk":
        setup_world_color((0.12, 0.14, 0.34), 0.38)
        # Fiery low Brasília sunset blasting straight through the SW rear red ceramic cobogós!
        add_sun("Sun_SW_Dusk", (-0.18, 0.96, 0.16), (1.0, 0.48, 0.16), energy=9.5, angle_deg=1.4)
        add_area("Portal_NE_Dusk", (7.0, -0.55, 1.55), (7.0, 4.5, 1.15), 8.2, 2.00, (0.34, 0.44, 0.82), energy=42.0)
        add_area("Portal_SW_Dusk", (6.5, 12.9, 1.55), (6.5, 7.5, 1.10), 11.5, 1.95, (1.0, 0.48, 0.18), energy=95.0)
        _add_architectural_practicals(scale=0.68)

    elif mood == "night":
        # TRUE MOODY D5 NIGHT INTERIOR — deep indigo night sky + warm directional 2700K track spotlights!
        setup_world_color((0.015, 0.02, 0.05), 0.06)
        _add_architectural_practicals(scale=1.05)


def bake_pass(objs, img_name, out_hdr, res, samples, bake_margin, bake_type="DIFFUSE"):
    t0 = time.time()
    bpy.context.scene.cycles.samples = samples
    if img_name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[img_name])
    img = bpy.data.images.new(img_name, width=res, height=res, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"

    touched_mats = set()
    temp_nodes = []
    ao_saved_links = []
    for obj in objs:
        for slot in obj.material_slots:
            if slot.material and slot.material not in touched_mats:
                touched_mats.add(slot.material)
                nt = slot.material.node_tree
                if not nt:
                    continue
                node = nt.nodes.new("ShaderNodeTexImage")
                node.name = "__BAKE_TARGET__"
                node.image = img
                for n in nt.nodes:
                    n.select = False
                node.select = True
                nt.nodes.active = node
                temp_nodes.append((nt, node))

                if bake_type == "AO_CUSTOM":
                    out_n = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
                    if out_n and out_n.inputs["Surface"].is_linked:
                        orig_sock = out_n.inputs["Surface"].links[0].from_socket
                        ao_n = nt.nodes.new("ShaderNodeAmbientOcclusion")
                        ao_n.samples = 12
                        ao_n.inputs["Distance"].default_value = 0.55
                        emit_n = nt.nodes.new("ShaderNodeEmission")
                        nt.links.new(ao_n.outputs["AO"], emit_n.inputs["Color"])
                        nt.links.new(emit_n.outputs["Emission"], out_n.inputs["Surface"])
                        ao_saved_links.append((nt, out_n, orig_sock, ao_n, emit_n))

    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.data.uv_layers.active = obj.data.uv_layers["UVLightmap"]
        obj.data.uv_layers["UVMap"].active_render = True
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]

    scene = bpy.context.scene
    scene.render.bake.margin = bake_margin
    scene.render.bake.use_clear = True
    if bake_type == "AO_CUSTOM":
        bpy.ops.object.bake(type="EMIT", use_clear=True, margin=bake_margin)
    else:
        scene.render.bake.use_pass_direct = True
        scene.render.bake.use_pass_indirect = True
        scene.render.bake.use_pass_color = False
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, use_clear=True, margin=bake_margin)

    img.filepath_raw = out_hdr
    img.file_format = "HDR"
    img.save()

    # Restore AO override links & remove temp bake nodes
    for (nt, out_n, orig_sock, ao_n, emit_n) in ao_saved_links:
        nt.links.new(orig_sock, out_n.inputs["Surface"])
        nt.nodes.remove(ao_n)
        nt.nodes.remove(emit_n)
    for (nt, node) in temp_nodes:
        nt.nodes.remove(node)
    bpy.data.images.remove(img)
    print(f"Baked {os.path.basename(out_hdr)} ({res}px, {samples}spp, {bake_type}) in {time.time() - t0:.1f}s")


def render_interior_hdri(mood):
    """Render true 360° equirectangular HDR environment map inside the Living/Kitchen heart."""
    t0 = time.time()
    scene = bpy.context.scene
    cam_data = bpy.data.cameras.new("HDRI_Cam")
    cam_data.type = "PANO"
    try:
        cam_data.panorama_type = "EQUIRECTANGULAR"
    except Exception:
        cam_data.cycles.panorama_type = "EQUIRECTANGULAR"
    cam_obj = bpy.data.objects.new("HDRI_Cam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = (7.8, 3.8, 1.45)
    cam_obj.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
    prev_cam = scene.camera
    scene.camera = cam_obj

    scene.render.resolution_x = 512
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    scene.cycles.samples = 24
    scene.render.image_settings.file_format = "HDR"
    scene.view_settings.view_transform = "Raw"
    out_hdr = os.path.join(OUT_LM_DIR, f"env_{mood}.hdr")
    scene.render.filepath = out_hdr
    bpy.ops.render.render(write_still=True)

    scene.camera = prev_cam
    bpy.data.objects.remove(cam_obj, do_unlink=True)
    bpy.data.cameras.remove(cam_data)
    print(f"Rendered {os.path.basename(out_hdr)} in {time.time() - t0:.1f}s")


def audit_glb(path):
    with open(path, "rb") as f:
        magic, version, length = struct.unpack("<III", f.read(12))
        chunk_len, chunk_type = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(chunk_len).decode("utf-8"))
    nodes = [n.get("name", "") for n in gltf.get("nodes", [])]
    doors = sorted([n for n in nodes if n.startswith("Door_")])
    uv1 = sum(1 for m in gltf.get("meshes", []) if any("TEXCOORD_1" in p.get("attributes", {}) for p in m.get("primitives", [])))
    nrm = sum(1 for m in gltf.get("materials", []) if "normalTexture" in m)
    size_mb = os.path.getsize(path) / (1024 * 1024)
    print(f"GLB AUDIT: {os.path.basename(path)} = {size_mb:.2f} MB | UV1 meshes: {uv1} | Materials w/ normalTexture: {nrm} | Doors: {len(doors)}")


def run():
    bpy.ops.wm.open_mainfile(filepath=BLEND_PATH)
    setup_cycles_metal(96)

    shell_main = [o for o in bpy.data.collections["ShellMain"].objects if o.type == "MESH"]
    shell_detail = [o for o in bpy.data.collections["ShellDetail"].objects if o.type == "MESH"]
    furn_main = [o for o in bpy.data.collections["FurnMain"].objects if o.type == "MESH"]
    glass_objs = [o for o in bpy.data.collections["Glass"].objects if o.type == "MESH"]
    door_objs = [o for o in bpy.data.collections["Doors"].objects if o.type == "MESH"]

    for old_f in os.listdir(OUT_LM_DIR):
        if old_f.endswith(".hdr") or old_f.endswith(".png"):
            os.remove(os.path.join(OUT_LM_DIR, old_f))

    build_uv2_atlas(shell_main, "shell_main", 2048, pack_margin=0.003)
    build_uv2_atlas(shell_detail, "shell_detail", 1024, pack_margin=0.002)
    build_uv2_atlas(furn_main, "furn_main", 2048, pack_margin=0.003)

    # Bake 2048px Cycles Crevice Ambient Occlusion (0.55m contact distance!)
    for o in glass_objs + door_objs:
        o.hide_render = True
        o.visible_shadow = False
    bake_pass(shell_main, "AO_shell_main", os.path.join(OUT_LM_DIR, "ao_shell_main.hdr"), 2048, 32, 16, bake_type="AO_CUSTOM")
    bake_pass(furn_main, "AO_furn_main", os.path.join(OUT_LM_DIR, "ao_furn_main.hdr"), 2048, 32, 16, bake_type="AO_CUSTOM")

    # Bake Day / Dusk / Night physical GI lightmaps + render matching 360° Interior HDRIs
    for mood in ["day", "dusk", "night"]:
        setup_lighting_mood(mood)
        for o in glass_objs + door_objs:
            o.hide_render = True
            o.visible_shadow = False
        bake_pass(shell_main, f"{mood}_sm", os.path.join(OUT_LM_DIR, f"{mood}_shell_main.hdr"), 2048, 96, 16)
        bake_pass(shell_detail, f"{mood}_sd", os.path.join(OUT_LM_DIR, f"{mood}_shell_detail.hdr"), 1024, 48, 6)
        bake_pass(furn_main, f"{mood}_fm", os.path.join(OUT_LM_DIR, f"{mood}_furn_main.hdr"), 2048, 96, 16)

        # Render 360° interior HDRI with glass & doors visible!
        for o in glass_objs + door_objs:
            o.hide_render = False
            o.visible_shadow = True
        render_interior_hdri(mood)

    for o in shell_main + shell_detail + furn_main:
        if "UVMap" in o.data.uv_layers:
            o.data.uv_layers.active = o.data.uv_layers["UVMap"]
            o.data.uv_layers["UVMap"].active_render = True

    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(SCRIPT_DIR, "varda_unit_baked.blend"))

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
    audit_glb(OUT_GLB)


if __name__ == "__main__":
    run()
