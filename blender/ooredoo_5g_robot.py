"""
Ooredoo 5G mascot robot - procedural Blender build.

Usage
-----
In Blender (4.2+ / 5.x):  Scripting tab -> Open this file -> Run Script.
  Re-running replaces the "Ooredoo5G_Robot" collection and leaves the rest of your scene alone.

Headless (builds a clean scene, saves a .blend and renders a preview with Cycles):
  blender -b -P ooredoo_5g_robot.py -- --blend out.blend --render preview.png [--samples 96] [--res 50]

Everything is real geometry with Principled materials (no image textures), so the
file is light and every part can be re-posed or re-shaded.
"""

import math
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector

COLL_NAME = "Ooredoo5G_Robot"
rad = math.radians


# --------------------------------------------------------------------------- args
def get_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"blend": None, "render": None, "samples": 96, "res": 100}
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        if k in out and i + 1 < len(argv):
            out[k] = argv[i + 1]
            i += 2
        else:
            i += 1
    out["samples"] = int(out["samples"])
    out["res"] = int(out["res"])
    return out


# --------------------------------------------------------------------------- scene
def reset_collection():
    old = bpy.data.collections.get(COLL_NAME)
    if old:
        for c in [old] + list(old.children_recursive):
            for o in list(c.objects):
                bpy.data.objects.remove(o, do_unlink=True)
        for c in list(old.children_recursive):
            bpy.data.collections.remove(c)
        bpy.data.collections.remove(old)
    root = bpy.data.collections.new(COLL_NAME)
    bpy.context.scene.collection.children.link(root)
    subs = {}
    for name in ("Head", "Body", "Arms", "FX", "Rig", "Stage"):
        c = bpy.data.collections.new(f"Robot_{name}")
        root.children.link(c)
        subs[name] = c
    return subs


def clear_default_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)


# --------------------------------------------------------------------------- materials
def principled(name, color=(0.8, 0.8, 0.8), metallic=0.0, rough=0.5, coat=0.0,
               coat_rough=0.03, emission=None, estr=0.0, transmission=0.0, ior=1.45,
               alpha=1.0, spec_tint=None):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    b = m.node_tree.nodes.get("Principled BSDF")

    def s(key, val):
        if key in b.inputs:
            b.inputs[key].default_value = val

    s("Base Color", (*color, 1))
    s("Metallic", metallic)
    s("Roughness", rough)
    s("Coat Weight", coat)
    s("Coat Roughness", coat_rough)
    s("Transmission Weight", transmission)
    s("IOR", ior)
    s("Alpha", alpha)
    if spec_tint:
        s("Specular Tint", (*spec_tint, 1))
    if emission:
        s("Emission Color", (*emission, 1))
        s("Emission Strength", estr)
    m.diffuse_color = (*(emission or color), 1)
    if transmission > 0 or alpha < 1:
        for attr, val in (("surface_render_method", "BLENDED"), ("use_transparency_overlap", True)):
            if hasattr(m, attr):
                setattr(m, attr, val)
    return m


def flame_material():
    m = bpy.data.materials.get("Robot_Flame") or bpy.data.materials.new("Robot_Flame")
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (900, 0)
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-900, 0)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-700, 0)
    noise = N.new("ShaderNodeTexNoise"); noise.location = (-700, -250)
    noise.inputs["Scale"].default_value = 4.0
    noise.inputs["Detail"].default_value = 6.0
    mix = N.new("ShaderNodeMath"); mix.location = (-450, 0)
    mix.operation = "MULTIPLY_ADD"
    mix.inputs[1].default_value = 0.35
    color_ramp = N.new("ShaderNodeValToRGB"); color_ramp.location = (-200, 120)
    cr = color_ramp.color_ramp
    cr.elements[0].position, cr.elements[0].color = 0.0, (0.9, 0.08, 0.01, 1)
    cr.elements[1].position, cr.elements[1].color = 0.75, (1.0, 0.45, 0.05, 1)
    e = cr.elements.new(0.4); e.color = (1.0, 0.18, 0.01, 1)
    alpha_ramp = N.new("ShaderNodeValToRGB"); alpha_ramp.location = (-200, -150)
    ar = alpha_ramp.color_ramp
    ar.elements[0].position, ar.elements[0].color = 0.05, (0, 0, 0, 1)
    ar.elements[1].position, ar.elements[1].color = 0.55, (1, 1, 1, 1)
    emit = N.new("ShaderNodeEmission"); emit.location = (300, 100)
    emit.inputs["Strength"].default_value = 2.5
    transp = N.new("ShaderNodeBsdfTransparent"); transp.location = (300, -100)
    mixs = N.new("ShaderNodeMixShader"); mixs.location = (600, 0)
    L.new(tc.outputs["Generated"], sep.inputs[0])
    L.new(tc.outputs["Generated"], noise.inputs["Vector"])
    # z + noise*0.35  (flickering tongues)
    L.new(noise.outputs["Fac"], mix.inputs[0])
    L.new(sep.outputs["Z"], mix.inputs[2])
    L.new(mix.outputs[0], color_ramp.inputs[0])
    L.new(mix.outputs[0], alpha_ramp.inputs[0])
    L.new(color_ramp.outputs["Color"], emit.inputs["Color"])
    L.new(alpha_ramp.outputs["Color"], mixs.inputs[0])
    L.new(transp.outputs[0], mixs.inputs[1])
    L.new(emit.outputs[0], mixs.inputs[2])
    L.new(mixs.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (1, 0.4, 0.05, 1)
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    # drive the noise W/offset with time for flicker in the animation
    noise.noise_dimensions = "4D"
    fc = noise.inputs["W"].driver_add("default_value")
    fc.driver.expression = "frame/6"
    return m


def build_materials():
    return {
        "red": principled("Robot_RedPaint", (0.42, 0.006, 0.014), metallic=0.55, rough=0.28,
                          coat=1.0, coat_rough=0.04),
        "red_dark": principled("Robot_RedDark", (0.12, 0.003, 0.006), metallic=0.7, rough=0.32,
                               coat=0.6, coat_rough=0.08),
        "red_bright": principled("Robot_RedBright", (0.75, 0.02, 0.03), metallic=0.2, rough=0.25,
                                 coat=1.0),
        "metal": principled("Robot_DarkMetal", (0.03, 0.03, 0.035), metallic=1.0, rough=0.3),
        "visor": principled("Robot_Visor", (0.004, 0.007, 0.016), metallic=0.3, rough=0.04,
                            coat=1.0, coat_rough=0.0),
        "glass": principled("Robot_Glass", (0.9, 0.95, 1.0), rough=0.0, transmission=1.0,
                            ior=1.2, alpha=0.25),
        "led": principled("Robot_LED", (0, 0, 0), emission=(0.92, 0.95, 1.0), estr=5.0),
        "white_glow": principled("Robot_WhiteGlow", (0, 0, 0), emission=(1, 0.97, 0.95), estr=12.0),
        "white": principled("Robot_WhitePlastic", (0.85, 0.85, 0.85), rough=0.3, coat=0.5,
                            emission=(1, 1, 1), estr=0.6),
        "ring_glow": principled("Robot_RingGlow", (0.3, 0.02, 0.03), rough=0.1,
                                emission=(1.0, 0.08, 0.1), estr=3.0, alpha=0.85),
        "ring_core": principled("Robot_RingCore", (0, 0, 0), emission=(1.0, 0.3, 0.3), estr=5.0),
        "orb_core": principled("Robot_OrbCore", (0.9, 0.9, 0.92), rough=0.25,
                               emission=(1, 1, 1), estr=1.5),
        "flame": flame_material(),
    }


# --------------------------------------------------------------------------- mesh helpers
def to_object(name, bm, coll, mat=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1),
              smooth=True, sharp_angle=None):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
        if sharp_angle is not None and hasattr(me, "set_sharp_from_angle"):
            me.set_sharp_from_angle(angle=rad(sharp_angle))
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    ob.location, ob.rotation_euler, ob.scale = loc, rot, scale
    if mat:
        me.materials.append(mat)
    return ob


def bm_sphere(r, seg=64, rings=32):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=r)
    return bm


def bm_cone(r1, r2, depth, seg=48, cap=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=cap, segments=seg, radius1=r1, radius2=r2, depth=depth)
    return bm


def bm_cylinder(r, depth, seg=48):
    return bm_cone(r, r, depth, seg)


def bm_torus(R, r, seg=96, rseg=20):
    bm = bmesh.new()
    grid = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        ring = []
        for j in range(rseg):
            b = 2 * math.pi * j / rseg
            ring.append(bm.verts.new(((R + r * math.cos(b)) * math.cos(a),
                                      (R + r * math.cos(b)) * math.sin(a),
                                      r * math.sin(b))))
        grid.append(ring)
    for i in range(seg):
        for j in range(rseg):
            bm.faces.new((grid[i][j], grid[(i + 1) % seg][j],
                          grid[(i + 1) % seg][(j + 1) % rseg], grid[i][(j + 1) % rseg]))
    return bm


def bm_rounded_box(sx, sy, sz, bevel, segments=5, taper=(1.0, 1.0)):
    """Box of full size sx*sy*sz; bottom face scaled by taper (x, y); bevelled edges."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx; v.co.y *= sy; v.co.z *= sz
        if v.co.z < 0:
            v.co.x *= taper[0]; v.co.y *= taper[1]
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segments, profile=0.5,
                    affect="EDGES", clamp_overlap=True)
    return bm


def bm_sphere_cap(r, alpha, seg=96, rings=64):
    """Spherical cap of half-angle alpha, pointing to -Y. Returns (bm, rim_radius, rim_dist)."""
    bm = bm_sphere(r, seg, rings)
    zc = r * math.cos(alpha)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < zc - 1e-6], context="VERTS")
    zmin = min(v.co.z for v in bm.verts)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(rad(90), 3, "X"))
    return bm, math.sqrt(max(r * r - zmin * zmin, 0)), zmin


def text_obj(name, body, coll, mat, size, loc, rot=(rad(90), 0, 0), extrude=0.008, bold=True):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    if bold:
        cu.offset = 0.004  # fattens the default font a little
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    ob.location, ob.rotation_euler = loc, rot
    cu.materials.append(mat)
    return ob


def empty(name, coll, loc=(0, 0, 0), parent=None, size=0.3):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "PLAIN_AXES"
    e.empty_display_size = size
    coll.objects.link(e)
    e.location = loc
    if parent:
        parent_to(e, parent)
    return e


def world_loc(ob):
    """World matrix of the rest pose, ignoring rotation/scale (all pivots are built unrotated)."""
    m = Matrix.Translation(ob.location)
    if ob.parent:
        m = world_loc(ob.parent) @ ob.matrix_parent_inverse @ m
    return m


def parent_to(child, parent):
    child.parent = parent
    child.matrix_parent_inverse = world_loc(parent).inverted()


# --------------------------------------------------------------------------- parts
HEAD_C = Vector((0, 0, 1.9))
HEAD_R = 1.0


def led_face(coll, mat):
    """LED-matrix face (eyes + smile) as individual emissive cells on the visor sphere."""
    r = HEAD_R * 0.996
    pitch, half = 0.031, 0.0098

    def rrect(x, y, x0, x1, y0, y1, cr):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hx, hy = (x1 - x0) / 2 - cr, (y1 - y0) / 2 - cr
        dx, dy = max(abs(x - cx) - hx, 0), max(abs(y - cy) - hy, 0)
        return dx * dx + dy * dy <= cr * cr

    def ellipse(x, y, cx, cy, ax, ay):
        return ((x - cx) / ax) ** 2 + ((y - cy) / ay) ** 2 <= 1

    def lit(az, el):
        eye = rrect(abs(az), el, 0.17, 0.56, -0.02, 0.44, 0.09)
        smile = (el < -0.14 and ellipse(az, el, 0, -0.14, 0.62, 0.48)
                 and not ellipse(az, el, 0, -0.14, 0.55, 0.25))
        return eye or smile

    def p(az, el):
        return HEAD_C + r * Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el),
                                    math.sin(el)))

    bm = bmesh.new()
    n = int(0.75 / pitch)
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            az, el = i * pitch, j * pitch
            if not lit(az, el):
                continue
            vs = [bm.verts.new(p(az + dx, el + dy)) for dx, dy in
                  ((-half, -half), (half, -half), (half, half), (-half, half))]
            bm.faces.new(vs)
    ob = to_object("Head_LED_Face", bm, coll, mat, smooth=False)
    return ob


def build_head(c, M, rig):
    head = empty("Rig_Head", c["Rig"], HEAD_C - Vector((0, 0, 0.9)), parent=rig["torso"])
    head.scale = (1.17, 1.17, 1.17)  # big-head mascot proportions
    parts = []
    parts.append(to_object("Head_Shell", bm_sphere(HEAD_R * 0.97), c["Head"], M["red"], HEAD_C))
    alpha = rad(70)
    bm, rim_r, rim_d = bm_sphere_cap(HEAD_R * 0.99, alpha)
    parts.append(to_object("Head_Visor", bm, c["Head"], M["visor"], HEAD_C))
    parts.append(led_face(c["Head"], M["led"]))
    bm, _, _ = bm_sphere_cap(HEAD_R * 1.035, rad(72))
    parts.append(to_object("Head_Glass", bm, c["Head"], M["glass"], HEAD_C))
    parts.append(to_object("Head_Rim", bm_torus(rim_r * 1.03, 0.055, 128, 24), c["Head"], M["red"],
                           HEAD_C + Vector((0, -rim_d * 1.01, 0)), (rad(90), 0, 0)))
    parts.append(to_object("Head_RimGlow", bm_torus(rim_r * 1.03, 0.012, 128, 12), c["Head"],
                           M["ring_glow"], HEAD_C + Vector((0, -rim_d * 1.01 - 0.05, 0)),
                           (rad(90), 0, 0)))
    for s, tag in ((1, "L"), (-1, "R")):
        x = s * HEAD_R * 0.93
        parts.append(to_object(f"Head_Ear_{tag}", bm_cylinder(0.3, 0.16, 64), c["Head"], M["red"],
                               HEAD_C + Vector((x, 0.05, 0)), (0, rad(90), 0)))
        parts.append(to_object(f"Head_EarGrille_{tag}", bm_cylinder(0.21, 0.04, 64), c["Head"],
                               M["metal"], HEAD_C + Vector((x + s * 0.08, 0.05, 0)), (0, rad(90), 0)))
        parts.append(to_object(f"Head_EarRing_{tag}", bm_torus(0.23, 0.018, 64, 12), c["Head"],
                               M["white_glow"], HEAD_C + Vector((x + s * 0.09, 0.05, 0)),
                               (0, rad(90), 0)))
    # floating antenna orb (top right)
    d = Vector((0.62, -0.28, 0.73)).normalized()
    oc = HEAD_C + d * (HEAD_R + 0.2)
    parts.append(to_object("Head_Orb_Glass", bm_sphere(0.22), c["Head"], M["glass"], oc))
    parts.append(to_object("Head_Orb_Core", bm_sphere(0.13), c["Head"], M["orb_core"],
                           oc + Vector((0.02, -0.06, 0.02))))
    for o in parts:
        parent_to(o, head)
    return head


def build_body(c, M, rig):
    torso = rig["torso"]
    parts = []
    parts.append(to_object("Body_Torso", bm_rounded_box(1.7, 1.0, 1.35, 0.22, 6, (0.62, 0.85)),
                           c["Body"], M["red"], (0, 0, 0.2), sharp_angle=40))
    parts.append(to_object("Body_Neck", bm_cylinder(0.24, 0.32), c["Body"], M["metal"], (0, 0, 0.98)))
    parts.append(to_object("Body_NeckRing", bm_torus(0.27, 0.03, 64, 12), c["Body"], M["red_dark"],
                           (0, 0, 0.9)))
    # chest plate + logo panel
    parts.append(to_object("Body_ChestPlate", bm_rounded_box(1.06, 0.14, 1.0, 0.06, 5, (0.7, 1.0)),
                           c["Body"], M["red_dark"], (0, -0.47, 0.17), sharp_angle=40))
    parts.append(to_object("Body_ChestInset", bm_rounded_box(0.86, 0.08, 0.78, 0.05, 5, (0.66, 1.0)),
                           c["Body"], M["red"], (0, -0.52, 0.12), sharp_angle=40))
    parts.append(to_object("Body_LogoPanel", bm_rounded_box(0.9, 0.08, 0.24, 0.05, 5),
                           c["Body"], M["red_dark"], (0, -0.53, 0.66), sharp_angle=40))
    parts.append(text_obj("Body_Logo_Text", "ooredoo", c["Body"], M["white"], 0.21,
                          (0, -0.575, 0.665)))
    # 5G badge
    parts.append(to_object("Body_5G_Disc", bm_cylinder(0.13, 0.06, 64), c["Body"], M["red_bright"],
                           (0, -0.56, 0.3), (rad(90), 0, 0)))
    parts.append(to_object("Body_5G_Ring", bm_torus(0.155, 0.028, 64, 16), c["Body"], M["metal"],
                           (0, -0.575, 0.3), (rad(90), 0, 0)))
    for k in range(24):  # studs on the badge ring
        a = 2 * math.pi * k / 24
        parts.append(to_object(f"Body_5G_Stud_{k:02d}", bm_sphere(0.011, 12, 6), c["Body"],
                               M["white"], (0.155 * math.cos(a), -0.6, 0.3 + 0.155 * math.sin(a))))
    parts.append(text_obj("Body_5G_Text", "5G", c["Body"], M["white"], 0.15, (0, -0.595, 0.3)))
    # U-shaped light strip
    cu = bpy.data.curves.new("Body_LightStrip", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.028
    cu.bevel_resolution = 4
    sp = cu.splines.new("BEZIER")
    pts = [(-0.33, 0.5), (-0.3, 0.05), (-0.18, -0.08), (0.18, -0.08), (0.3, 0.05), (0.33, 0.5)]
    sp.bezier_points.add(len(pts) - 1)
    for bp, (x, z) in zip(sp.bezier_points, pts):
        bp.co = (x, -0.565, z)
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    strip = bpy.data.objects.new("Body_LightStrip", cu)
    c["Body"].objects.link(strip)
    cu.materials.append(M["white_glow"])
    parts.append(strip)
    # thruster nozzle
    parts.append(to_object("Body_Nozzle", bm_cone(0.16, 0.24, 0.22), c["Body"], M["metal"],
                           (0, 0, -0.55)))
    parts.append(to_object("Body_NozzleRing", bm_torus(0.2, 0.025, 64, 12), c["Body"],
                           M["ring_glow"], (0, 0, -0.64)))
    # shoulders
    for s, tag in ((1, "L"), (-1, "R")):
        parts.append(to_object(f"Body_Shoulder_{tag}", bm_sphere(0.3), c["Body"], M["red"],
                               (s * 0.98, 0, 0.55), scale=(1.05, 1, 0.95)))
        parts.append(to_object(f"Body_ShoulderCap_{tag}", bm_cylinder(0.17, 0.05, 48), c["Body"],
                               M["metal"], (s * 1.28, 0, 0.53), (0, rad(90), 0)))
        parts.append(to_object(f"Body_ShoulderRing_{tag}", bm_torus(0.18, 0.025, 64, 12),
                               c["Body"], M["white_glow"], (s * 1.29, 0, 0.53), (0, rad(90), 0)))
    for o in parts:
        parent_to(o, torso)


def build_arm(c, M, rig, s, tag):
    pivot = Vector((s * 1.5, -0.05, 0.0))
    arm = empty(f"Rig_Arm_{tag}", c["Rig"], pivot, parent=rig["torso"])
    arm.rotation_euler = (0, s * rad(-8), 0)
    parts = []

    def P(x, y, z):
        return pivot + Vector((x, y, z))

    # forearm shell: an egg that is wider at the top
    bm = bm_sphere(1.0, 64, 32)
    for v in bm.verts:
        f = 1.0 + 0.16 * v.co.z
        v.co.x *= 0.29 * f; v.co.y *= 0.3 * f; v.co.z *= 0.46
    parts.append(to_object(f"Arm_Forearm_{tag}", bm, c["Arms"], M["red"], P(0, 0, 0)))
    # brand "o" on the outside
    parts.append(to_object(f"Arm_LogoDisc_{tag}", bm_cylinder(0.12, 0.04), c["Arms"], M["red_dark"],
                           P(s * 0.27, 0, 0.06), (0, rad(90), 0)))
    parts.append(to_object(f"Arm_LogoO_{tag}", bm_torus(0.06, 0.022, 48, 12), c["Arms"],
                           M["white_glow"], P(s * 0.295, 0, 0.05), (0, rad(90), 0)))
    parts.append(to_object(f"Arm_LogoDot_{tag}", bm_sphere(0.022, 16, 8), c["Arms"],
                           M["white_glow"], P(s * 0.295, -0.07, 0.13)))
    # knob on the inside
    parts.append(to_object(f"Arm_KnobStem_{tag}", bm_cylinder(0.03, 0.14), c["Arms"], M["red_dark"],
                           P(-s * 0.3, 0, 0.08), (0, rad(90), 0)))
    parts.append(to_object(f"Arm_KnobCap_{tag}", bm_cylinder(0.055, 0.04), c["Arms"], M["red"],
                           P(-s * 0.37, 0, 0.08), (0, rad(90), 0)))
    # halo
    parts.append(to_object(f"Arm_Halo_{tag}", bm_torus(0.13, 0.018, 64, 12), c["Arms"],
                           M["white_glow"], P(s * 0.04, 0, 0.6), (rad(12), 0, 0)))
    n_arm_parts = len(parts)
    # wrist
    parts.append(to_object(f"Arm_Wrist_{tag}", bm_cylinder(0.13, 0.12), c["Arms"], M["metal"],
                           P(0, 0, -0.44)))
    parts.append(to_object(f"Arm_WristRing_{tag}", bm_torus(0.135, 0.02, 48, 10), c["Arms"],
                           M["red_dark"], P(0, 0, -0.5)))
    # palm (thin in x, palm faces the body)
    parts.append(to_object(f"Arm_Palm_{tag}", bm_rounded_box(0.13, 0.27, 0.22, 0.04, 4),
                           c["Arms"], M["red_dark"], P(0, 0, -0.62), sharp_angle=40))
    # fingers: 4 x 3 segments, curling toward the body
    seg_len, seg_w = 0.085, 0.058
    for fi, yoff in enumerate((-0.095, -0.032, 0.032, 0.095)):
        pos = Vector((0, yoff, -0.73))
        for k in range(3):
            a = rad(14 + 16 * k + 4 * fi)
            d = Vector((-s * math.sin(a), 0, -math.cos(a)))
            ctr = pos + d * (seg_len / 2)
            mat = M["red"] if k != 1 else M["red_dark"]
            parts.append(to_object(f"Arm_Finger{fi}_{k}_{tag}",
                                   bm_rounded_box(seg_w, seg_w, seg_len * 0.92, 0.012, 2),
                                   c["Arms"], mat, P(*ctr), (0, s * a, 0), sharp_angle=40))
            pos = pos + d * seg_len
    # thumb (front side)
    pos = Vector((-s * 0.02, -0.14, -0.62))
    for k in range(2):
        phi = rad(-35 - 20 * k)
        d = Vector((0, math.sin(phi), -math.cos(phi)))
        ctr = pos + d * (seg_len / 2)
        parts.append(to_object(f"Arm_Thumb_{k}_{tag}",
                               bm_rounded_box(seg_w, seg_w, seg_len * 0.92, 0.012, 2), c["Arms"],
                               M["red"] if k == 0 else M["red_dark"], P(*ctr), (phi, 0, 0),
                               sharp_angle=40))
        pos = pos + d * seg_len
    hand = empty(f"Rig_Hand_{tag}", c["Rig"], pivot + Vector((0, 0, -0.42)), parent=arm, size=0.15)
    hand.scale = (1.45, 1.45, 1.45)
    for o in parts[:n_arm_parts]:
        parent_to(o, arm)
    for o in parts[n_arm_parts:]:
        parent_to(o, hand)
    return arm


def build_fx(c, M, rig):
    parts = []
    parts.append(to_object("FX_Flame", bm_cone(0.0, 0.17, 0.95, 48), c["FX"], M["flame"],
                           (0, 0, -1.12), smooth=True))
    for o in parts:
        parent_to(o, rig["torso"])
    rings = []
    for i, (z, R) in enumerate(((-1.12, 0.66), (-1.42, 0.52), (-1.72, 0.4))):
        r_empty = empty(f"Rig_Ring_{i}", c["Rig"], (0, 0, z), parent=rig["root"], size=0.15)
        r_empty.rotation_euler = (rad(6), rad(-4 + 4 * i), 0)
        g = to_object(f"FX_Ring_{i}_Glow", bm_torus(R, 0.028, 128, 16), c["FX"], M["ring_glow"],
                      (0, 0, z))
        w = to_object(f"FX_Ring_{i}_Core", bm_torus(R, 0.012, 128, 10), c["FX"], M["ring_core"],
                      (0, 0, z))
        parent_to(g, r_empty)
        parent_to(w, r_empty)
        rings.append(r_empty)
    return rings


# --------------------------------------------------------------------------- stage
def build_stage(c, focus_z=0.6):
    scn = bpy.context.scene
    cam_data = bpy.data.cameras.new("Robot_Camera")
    cam_data.lens = 50
    cam = bpy.data.objects.new("Robot_Camera", cam_data)
    c["Stage"].objects.link(cam)
    cam.location = (0, -10.5, focus_z + 0.4)
    cam.rotation_euler = (rad(90) - math.atan2(0.4, 10.5), 0, 0)
    scn.camera = cam

    def area(name, loc, target, energy, color, size):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.color, ld.size = energy, color, size
        lo = bpy.data.objects.new(name, ld)
        c["Stage"].objects.link(lo)
        lo.location = loc
        d = Vector(target) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Light_Key", (-4.5, -6, 4.5), (0, 0, 1), 1400, (1.0, 0.93, 0.88), 4)
    area("Light_Fill", (5, -5, 0.5), (0, 0, 0.5), 500, (1.0, 0.55, 0.5), 5)
    area("Light_Rim_L", (-4.5, 4, 2.5), (0, 0, 1.2), 1800, (0.35, 0.55, 1.0), 3)
    area("Light_Rim_R", (4.5, 4, 2.5), (0, 0, 1.2), 1800, (0.35, 0.55, 1.0), 3)
    area("Light_Top", (0, 0.5, 6.5), (0, 0, 1.5), 700, (0.75, 0.85, 1.0), 3)
    area("Light_Under", (0, -3, -3.5), (0, 0, 0), 400, (1.0, 0.2, 0.15), 3)

    world = scn.world or bpy.data.worlds.new("World")
    scn.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.004, 0.005, 0.009, 1)
        bg.inputs[1].default_value = 1.0


# --------------------------------------------------------------------------- animation
def animate(rig, arms, rings, head, frames=120):
    scn = bpy.context.scene
    scn.frame_start, scn.frame_end = 1, frames
    scn.render.fps = 24
    tau = 2 * math.pi
    for f in range(1, frames + 2, 4):
        t = (f - 1) / frames
        rig["torso"].location.z = 0.08 * math.sin(tau * t)
        rig["torso"].keyframe_insert("location", index=2, frame=f)
        head.rotation_euler = (rad(3) * math.sin(tau * t + 1.0), 0, rad(6) * math.sin(tau * t))
        head.keyframe_insert("rotation_euler", frame=f)
        for i, (arm, s) in enumerate(arms):
            arm.location.z = 0.06 * math.sin(tau * t + 0.9 + i * 1.4)
            arm.keyframe_insert("location", index=2, frame=f)
        for i, rg in enumerate(rings):
            rg.rotation_euler.z = tau * t * (1 if i % 2 == 0 else -1)
            rg.keyframe_insert("rotation_euler", index=2, frame=f)
            s = 1 + 0.04 * math.sin(tau * t * 2 + i)
            rg.scale = (s, s, 1)
            rg.keyframe_insert("scale", frame=f)
    scn.frame_set(1)


# --------------------------------------------------------------------------- render
def setup_render(samples, res_pct):
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.samples = samples
    scn.cycles.use_denoising = True
    scn.cycles.device = "CPU"
    scn.render.resolution_x, scn.render.resolution_y = 1200, 1560
    scn.render.resolution_percentage = res_pct
    scn.render.film_transparent = False
    scn.view_settings.view_transform = "AgX"
    try:
        scn.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass


def main():
    args = get_args()
    headless = bpy.app.background
    if headless:
        clear_default_scene()
    c = reset_collection()
    M = build_materials()
    rig = {}
    rig["root"] = empty("Rig_Root", c["Rig"], (0, 0, 0), size=0.6)
    rig["torso"] = empty("Rig_Torso", c["Rig"], (0, 0, 0), parent=rig["root"], size=0.5)
    head = build_head(c, M, rig)
    build_body(c, M, rig)
    arms = [(build_arm(c, M, rig, 1, "L"), 1), (build_arm(c, M, rig, -1, "R"), -1)]
    rings = build_fx(c, M, rig)
    build_stage(c)
    animate(rig, arms, rings, head)
    setup_render(args["samples"], args["res"])
    if args["blend"]:
        bpy.ops.wm.save_as_mainfile(filepath=args["blend"])
    if args["render"]:
        bpy.context.scene.render.filepath = args["render"]
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
