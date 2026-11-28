"""
Ooredoo 5G mascot robot - procedural Blender build (v2, measured from the front reference render).

Usage
-----
In Blender (4.2+ / 5.x):  Scripting tab -> Open this file -> Run Script.
  Re-running replaces the "Ooredoo5G_Robot" collection and leaves the rest of your scene alone.

Headless (builds a clean scene, saves a .blend and renders a preview with Cycles):
  blender -b -P ooredoo_5g_robot.py -- --blend out.blend --render preview.png [--samples 128] [--res 100]
  Extra options:  --arms floating|connected   --view front|threequarter

Scale: 1 Blender unit = 376 px of the 1514x2000 front reference (chest centre = origin).
Everything is real geometry with Principled materials (no image textures).
"""

import math
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector

COLL_NAME = "Ooredoo5G_Robot"
rad = math.radians

# ----------------------------------------------------------------------------- key dimensions
HEAD_C = Vector((0, 0, 2.23))   # helmet centre
HEAD_R = 1.25                   # helmet radius
ORB_C = Vector((1.06, -0.25, 3.28))
ORB_R = 0.34
TORSO_N = 3.6                   # superellipse exponent of the torso cross-section
# (z, half-width, half-depth) rings of the torso loft, bottom -> top
TORSO_PROFILE = [
    (-0.86, 0.10, 0.08), (-0.84, 0.22, 0.17), (-0.80, 0.34, 0.26), (-0.72, 0.46, 0.34),
    (-0.58, 0.58, 0.41), (-0.42, 0.70, 0.46), (-0.20, 0.80, 0.50), (0.10, 0.86, 0.52),
    (0.40, 0.90, 0.53), (0.62, 0.92, 0.52), (0.76, 0.89, 0.48), (0.84, 0.80, 0.41),
    (0.885, 0.62, 0.31), (0.90, 0.34, 0.17),
]
# (z, radius) of the floating forearm, wrist -> elbow end
FOREARM_PROFILE = [
    (-0.42, 0.0), (-0.42, 0.17), (-0.39, 0.20), (-0.30, 0.235), (-0.15, 0.28), (0.02, 0.32),
    (0.16, 0.335), (0.27, 0.32), (0.36, 0.28), (0.43, 0.21), (0.48, 0.12), (0.5, 0.0),
]
FLAME_PROFILE = [
    (-1.50, 0.0), (-1.38, 0.025), (-1.20, 0.065), (-1.02, 0.11), (-0.88, 0.14), (-0.80, 0.135),
    (-0.76, 0.11), (-0.75, 0.0),
]
ARM_Z = -0.68                   # forearm centre height
RINGS = [(-1.05, 0.81, (rad(7), rad(-2), 0)), (-1.28, 0.61, (rad(5), rad(3), 0)),
         (-1.49, 0.47, (rad(8), rad(-1), 0))]


# ----------------------------------------------------------------------------- args
def get_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"blend": None, "render": None, "samples": "128", "res": "100", "arms": "floating",
           "view": "front"}
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        if k in out and i + 1 < len(argv):
            out[k] = argv[i + 1]
            i += 2
        else:
            i += 1
    out["samples"], out["res"] = int(out["samples"]), int(out["res"])
    return out


# ----------------------------------------------------------------------------- scene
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


# ----------------------------------------------------------------------------- materials
def _nodes(m):
    try:
        m.use_nodes = True
    except Exception:
        pass
    return m.node_tree


def principled(name, color=(0.8, 0.8, 0.8), metallic=0.0, rough=0.5, coat=0.0,
               coat_rough=0.03, emission=None, estr=0.0, transmission=0.0, ior=1.45,
               alpha=1.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    b = _nodes(m).nodes.get("Principled BSDF")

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
    if emission:
        s("Emission Color", (*emission, 1))
        s("Emission Strength", estr)
    m.diffuse_color = (*(emission or color), 1)
    if (transmission > 0 or alpha < 1) and hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    return m


def flame_material():
    """Fire: noise-broken gradient (yellow core at the nozzle -> red tip), edges fade out."""
    m = bpy.data.materials.get("Robot_Flame") or bpy.data.materials.new("Robot_Flame")
    nt = _nodes(m)
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (1100, 0)
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-1100, 0)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-900, 150)
    noise = N.new("ShaderNodeTexNoise"); noise.location = (-900, -150)
    noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = 5.0
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    try:
        drv = noise.inputs["W"].driver_add("default_value")
        drv.driver.expression = "frame/5"
    except Exception:
        pass
    # t = 0 at the nozzle (z=-0.75) -> 1 at the tip (z=-1.5), perturbed by noise
    t = N.new("ShaderNodeMapRange"); t.location = (-650, 150)
    t.inputs["From Min"].default_value = -0.75
    t.inputs["From Max"].default_value = -1.5
    tn = N.new("ShaderNodeMath"); tn.location = (-430, 100); tn.operation = "MULTIPLY_ADD"
    tn.inputs[1].default_value = 0.35
    tn2 = N.new("ShaderNodeMath"); tn2.location = (-250, 100); tn2.operation = "SUBTRACT"
    tn2.inputs[1].default_value = 0.22
    ramp = N.new("ShaderNodeValToRGB"); ramp.location = (-50, 250)
    r = ramp.color_ramp
    r.elements[0].position, r.elements[0].color = 0.0, (1.0, 0.85, 0.45, 1)
    r.elements[1].position, r.elements[1].color = 1.0, (0.35, 0.0, 0.0, 1)
    for pos, col in ((0.25, (1.0, 0.55, 0.08, 1)), (0.55, (0.95, 0.22, 0.02, 1))):
        e = r.elements.new(pos); e.color = col
    aramp = N.new("ShaderNodeValToRGB"); aramp.location = (-50, -50)
    a = aramp.color_ramp
    a.elements[0].position, a.elements[0].color = 0.75, (1, 1, 1, 1)
    a.elements[1].position, a.elements[1].color = 1.3, (0, 0, 0, 1)
    lw = N.new("ShaderNodeLayerWeight"); lw.location = (-50, -300)
    lw.inputs["Blend"].default_value = 0.2
    inv = N.new("ShaderNodeMath"); inv.location = (200, -300); inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    mul = N.new("ShaderNodeMath"); mul.location = (400, -150); mul.operation = "MULTIPLY"
    mul.use_clamp = True
    emit = N.new("ShaderNodeEmission"); emit.location = (400, 200)
    emit.inputs["Strength"].default_value = 10.0
    tr = N.new("ShaderNodeBsdfTransparent"); tr.location = (600, 50)
    mix = N.new("ShaderNodeMixShader"); mix.location = (850, 0)
    L.new(tc.outputs["Object"], sep.inputs[0])
    L.new(tc.outputs["Object"], noise.inputs["Vector"])
    L.new(sep.outputs["Z"], t.inputs["Value"])
    L.new(noise.outputs["Fac"], tn.inputs[0])
    L.new(t.outputs["Result"], tn.inputs[2])
    L.new(tn.outputs[0], tn2.inputs[0])
    L.new(tn2.outputs[0], ramp.inputs[0])
    L.new(tn2.outputs[0], aramp.inputs[0])
    L.new(ramp.outputs["Color"], emit.inputs["Color"])
    L.new(lw.outputs["Facing"], inv.inputs[1])
    L.new(aramp.outputs["Color"], mul.inputs[0])
    L.new(inv.outputs[0], mul.inputs[1])
    L.new(mul.outputs[0], mix.inputs[0])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (1, 0.45, 0.05, 1)
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    return m


def build_materials():
    return {
        "red": principled("Robot_RedPaint", (0.40, 0.005, 0.012), metallic=0.55, rough=0.26,
                          coat=1.0, coat_rough=0.035),
        "red_dark": principled("Robot_RedDark", (0.10, 0.002, 0.005), metallic=0.7, rough=0.3,
                               coat=0.7, coat_rough=0.06),
        "red_bright": principled("Robot_RedBright", (0.6, 0.01, 0.02), metallic=0.1,
                                 rough=0.38, coat=0.25, coat_rough=0.2),
        "metal": principled("Robot_DarkMetal", (0.025, 0.025, 0.03), metallic=1.0, rough=0.28),
        "chrome": principled("Robot_Chrome", (0.85, 0.86, 0.9), metallic=1.0, rough=0.1),
        "visor": principled("Robot_Visor", (0.003, 0.006, 0.014), metallic=0.3, rough=0.03,
                            coat=1.0, coat_rough=0.0),
        "glass": principled("Robot_Glass", (0.92, 0.96, 1.0), rough=0.0, transmission=1.0,
                            ior=1.2, alpha=0.25),
        "glass_frost": principled("Robot_GlassFrosted", (0.85, 0.9, 1.0), rough=0.18,
                                  transmission=1.0, ior=1.35, alpha=0.4),
        "led": principled("Robot_LED", (0, 0, 0), emission=(0.92, 0.95, 1.0), estr=5.0),
        "white_glow": principled("Robot_WhiteGlow", (0, 0, 0), emission=(1, 0.96, 0.94), estr=9.0),
        "white": principled("Robot_WhitePlastic", (0.86, 0.86, 0.86), rough=0.3, coat=0.5,
                            emission=(1, 1, 1), estr=0.5),
        "red_glow": principled("Robot_RedGlow", (0.2, 0.0, 0.0), emission=(1.0, 0.06, 0.05),
                               estr=4.0),
        "red_haze": principled("Robot_RedHaze", (0.2, 0.0, 0.0), rough=0.2,
                               emission=(1.0, 0.05, 0.06), estr=1.6, alpha=0.45),
        "seam_glow": principled("Robot_SeamGlow", (0.2, 0.0, 0.0), emission=(1.0, 0.22, 0.06),
                                estr=7.0),
        "red_mid": principled("Robot_RedMid", (0.22, 0.003, 0.008), metallic=0.5, rough=0.2,
                              coat=1.0, coat_rough=0.02),
        "ring_core": principled("Robot_RingCore", (0, 0, 0), emission=(1.0, 0.55, 0.55), estr=6.0),
        "orb_core": principled("Robot_OrbCore", (0.92, 0.92, 0.94), rough=0.35,
                               emission=(1, 1, 1), estr=0.8),
        "flame": flame_material(),
    }


# ----------------------------------------------------------------------------- mesh helpers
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
                                      (R + r * math.cos(b)) * math.sin(a), r * math.sin(b))))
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


def _close_loft(bm, rings):
    """Faces between consecutive vertex rings, with fan caps on both ends."""
    n = len(rings[0])
    for a, b in zip(rings[:-1], rings[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    for ring, up in ((rings[0], False), (rings[-1], True)):
        c = sum((v.co for v in ring), Vector()) / n
        cv = bm.verts.new(c)
        for i in range(n):
            bm.faces.new((ring[i], ring[(i + 1) % n], cv))


def bm_lathe(profile, seg=64):
    """Surface of revolution around Z from [(z, r), ...]; r=0 points become poles."""
    bm = bmesh.new()
    rings = []
    for z, r in profile:
        if r <= 1e-6:
            rings.append(None if not rings else "pole_top")
            continue
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / seg),
                                    r * math.sin(2 * math.pi * i / seg), z)) for i in range(seg)])
    body = [r for r in rings if isinstance(r, list)]
    for a, b in zip(body[:-1], body[1:]):
        for i in range(seg):
            bm.faces.new((a[i], a[(i + 1) % seg], b[(i + 1) % seg], b[i]))
    # poles
    if profile[0][1] <= 1e-6:
        p = bm.verts.new((0, 0, profile[0][0]))
        for i in range(seg):
            bm.faces.new((body[0][(i + 1) % seg], body[0][i], p))
    if profile[-1][1] <= 1e-6:
        p = bm.verts.new((0, 0, profile[-1][0]))
        for i in range(seg):
            bm.faces.new((body[-1][i], body[-1][(i + 1) % seg], p))
    return bm


def superellipse_ring(bm, z, w, d, n, seg, y_off=0.0):
    pts = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        c, s = math.cos(a), math.sin(a)
        x = w * math.copysign(abs(c) ** (2 / n), c)
        y = d * math.copysign(abs(s) ** (2 / n), s)
        pts.append(bm.verts.new((x, y + y_off, z)))
    return pts


def torso_half_width(z):
    """Interpolated torso half width / half depth at height z."""
    p = TORSO_PROFILE
    if z <= p[0][0]:
        return p[0][1], p[0][2]
    for (z0, w0, d0), (z1, w1, d1) in zip(p[:-1], p[1:]):
        if z0 <= z <= z1:
            t = (z - z0) / (z1 - z0)
            return w0 + (w1 - w0) * t, d0 + (d1 - d0) * t
    return p[-1][1], p[-1][2]


def bm_sphere_cap(r, alpha, seg=96, rings=64):
    """Spherical cap of half-angle alpha, pointing to -Y. Returns (bm, rim_radius, rim_dist)."""
    bm = bm_sphere(r, seg, rings)
    zc = r * math.cos(alpha)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < zc - 1e-6], context="VERTS")
    zmin = min(v.co.z for v in bm.verts)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(rad(90), 3, "X"))
    return bm, math.sqrt(max(r * r - zmin * zmin, 0)), zmin


def text_obj(name, body, coll, mat, size, loc, rot=(rad(90), 0, 0), extrude=0.01, weight=0.006):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.offset = weight  # fattens the default font
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    ob.location, ob.rotation_euler = loc, rot
    cu.materials.append(mat)
    return ob


def tube(name, coll, mat, pts, bevel, closed=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(pts) - 1)
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    sp.use_cyclic_u = closed
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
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
    """Rest-pose world matrix, translation only (all pivots are created unrotated)."""
    m = Matrix.Translation(ob.location)
    if ob.parent:
        m = world_loc(ob.parent) @ ob.matrix_parent_inverse @ m
    return m


def parent_to(child, parent):
    child.parent = parent
    child.matrix_parent_inverse = world_loc(parent).inverted()


def look_rot(direction, up_axis="Z"):
    """Euler that turns local +Z onto `direction`."""
    return Vector(direction).normalized().to_track_quat("Z", "Y").to_euler()


# ----------------------------------------------------------------------------- head
def led_face(coll, mat):
    """LED-matrix face (rounded-square eyes + wide smile) as emissive cells on the visor."""
    r = HEAD_R * 0.995
    pitch, half = 0.033, 0.0118

    def rrect(x, y, x0, x1, y0, y1, cr):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hx, hy = (x1 - x0) / 2 - cr, (y1 - y0) / 2 - cr
        dx, dy = max(abs(x - cx) - hx, 0), max(abs(y - cy) - hy, 0)
        return dx * dx + dy * dy <= cr * cr

    def ell(x, y, cx, cy, ax, ay):
        return ((x - cx) / ax) ** 2 + ((y - cy) / ay) ** 2 <= 1

    def lit(az, el):
        eye = rrect(abs(az), el, 0.155, 0.53, -0.02, 0.42, 0.11)
        smile = (el < -0.165 and ell(az, el, 0, -0.165, 0.60, 0.42)
                 and not ell(az, el, 0, -0.165, 0.535, 0.245))
        return eye or smile

    def p(az, el):
        return HEAD_C + r * Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el),
                                    math.sin(el)))

    bm = bmesh.new()
    n = int(0.75 / pitch)
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            az, el = (i + 0.5) * pitch, j * pitch
            if not lit(az, el):
                continue
            vs = [bm.verts.new(p(az + dx, el + dy)) for dx, dy in
                  ((-half, -half), (half, -half), (half, half), (-half, half))]
            bm.faces.new(vs)
    return to_object("Head_LED_Face", bm, coll, mat, smooth=False)


def build_head(c, M, rig):
    head = empty("Rig_Head", c["Rig"], (0, 0, 1.0), parent=rig["torso"])
    H = c["Head"]
    parts = []
    parts.append(to_object("Head_Shell", bm_sphere(HEAD_R * 0.97, 96, 48), H, M["red"], HEAD_C))
    bm, rim_r, rim_d = bm_sphere_cap(HEAD_R * 0.985, rad(71))
    parts.append(to_object("Head_Visor", bm, H, M["visor"], HEAD_C))
    parts.append(led_face(H, M["led"]))
    bm, _, _ = bm_sphere_cap(HEAD_R * 1.03, rad(73))
    parts.append(to_object("Head_Glass", bm, H, M["glass"], HEAD_C))
    rim_loc = HEAD_C + Vector((0, -rim_d, 0))
    parts.append(to_object("Head_Rim", bm_torus(rim_r + 0.03, 0.075, 160, 28), H, M["red"],
                           rim_loc, (rad(90), 0, 0), scale=(1, 1, 0.75)))
    parts.append(to_object("Head_RimInner", bm_torus(rim_r - 0.02, 0.022, 160, 12), H,
                           M["red_glow"], rim_loc + Vector((0, -0.06, 0)), (rad(90), 0, 0)))
    # side ears: speaker ring + perforated grille + red slot plate in front of it
    for s, tag in ((1, "L"), (-1, "R")):
        ax = HEAD_C + Vector((s * HEAD_R * 0.9, 0.12, -0.05))
        rot = (0, rad(90), 0)
        parts.append(to_object(f"Head_Ear_{tag}", bm_cylinder(0.42, 0.22, 96), H, M["red"],
                               ax, rot))
        parts.append(to_object(f"Head_EarRim_{tag}", bm_torus(0.36, 0.045, 96, 16), H,
                               M["red_dark"], ax + Vector((s * 0.12, 0, 0)), rot))
        parts.append(to_object(f"Head_EarGrille_{tag}", bm_cylinder(0.33, 0.04, 96), H,
                               M["metal"], ax + Vector((s * 0.11, 0, 0)), rot))
        bm = bmesh.new()
        for gy in range(-7, 8):
            for gz in range(-7, 8):
                y, z = gy * 0.042, gz * 0.042 + (0.021 if gy % 2 else 0)
                if y * y + z * z > 0.29 ** 2:
                    continue
                for v in bmesh.ops.create_circle(bm, cap_ends=True, segments=8, radius=0.014)["verts"]:
                    v.co = Vector((0, v.co.x + y, v.co.y + z))
        parts.append(to_object(f"Head_EarHoles_{tag}", bm, H, M["chrome"],
                               ax + Vector((s * 0.135, 0, 0)), smooth=False))
        parts.append(to_object(f"Head_EarSlot_{tag}", bm_rounded_box(0.12, 0.16, 0.26, 0.04, 4),
                               H, M["red_bright"],
                               HEAD_C + Vector((s * HEAD_R * 0.99, -0.42, -0.2)),
                               (0, 0, s * rad(-25))))
    # floating orb: glass bubble around a white ball
    parts.append(to_object("Head_Orb_Glass", bm_sphere(ORB_R, 64, 32), H, M["glass"], ORB_C))
    parts.append(to_object("Head_Orb_Core", bm_sphere(ORB_R * 0.56, 48, 24), H, M["orb_core"],
                           ORB_C + Vector((-0.05, -0.08, 0.04))))
    parts.append(to_object("Head_Orb_Band", bm_torus(ORB_R * 0.57, 0.018, 64, 10), H, M["metal"],
                           ORB_C + Vector((-0.05, -0.08, 0.04)), (rad(70), rad(-20), 0)))
    for o in parts:
        parent_to(o, head)
    return head


# ----------------------------------------------------------------------------- body
def build_torso_shell(c, M):
    bm = bmesh.new()
    rings = [superellipse_ring(bm, z, w, d, TORSO_N, 96) for z, w, d in TORSO_PROFILE]
    _close_loft(bm, rings)
    torso = to_object("Body_Torso", bm, c["Body"], M["red"])
    # transparent lower bowl hugging the tapered belly
    bm = bmesh.new()
    rows = [(-0.9, 0.12, 0.1), (-0.86, 0.28, 0.21), (-0.8, 0.42, 0.31), (-0.7, 0.53, 0.39),
            (-0.58, 0.64, 0.46), (-0.5, 0.7, 0.5)]
    rings = [superellipse_ring(bm, z, w, d, TORSO_N, 96) for z, w, d in rows]
    n = 96
    for a, b in zip(rings[:-1], rings[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bowl = to_object("Body_GlassBowl", bm, c["Body"], M["glass_frost"])
    # waist band where the bowl meets the shell
    w, d = torso_half_width(-0.5)
    band = to_object("Body_WaistBand", bm_torus(1.0, 0.03, 128, 12), c["Body"], M["red_dark"],
                     (0, 0, -0.5), scale=(w + 0.06, d + 0.05, 1))
    return [torso, bowl, band]


def front_y(x, z, t=0.0):
    """Y of the torso's front surface at (x, z), pushed outward by t."""
    w, d = torso_half_width(z)
    u = min(abs(x) / max(w, 1e-4), 0.999)
    return -d * (1 - u ** TORSO_N) ** (1 / TORSO_N) - t


def interp(pts, z):
    """Piecewise-linear lookup in [(z, value), ...] sorted by z."""
    if z <= pts[0][0]:
        return pts[0][1]
    for (z0, a), (z1, b) in zip(pts[:-1], pts[1:]):
        if z0 <= z <= z1:
            return a + (b - a) * (z - z0) / (z1 - z0)
    return pts[-1][1]


# half-width of the front bib (the raised V-shaped plate) by height, measured from the close-up
BIB_HALF = [(-0.6, 0.2), (-0.56, 0.28), (-0.5, 0.315), (0.2, 0.405), (0.27, 0.5), (0.81, 0.675),
            (0.9, 0.69)]
BIB_Z0 = -0.6


def bib_top(x):
    """Top edge of the bib dips around the neck."""
    return 0.9 - 0.09 * max(0.0, 1 - (x / 0.42) ** 2)


def rrect_fns(cx, cz, hw, hh, r):
    """x-range functions of a rounded rectangle in the (x, z) front plane."""
    def half(z):
        dz = max(0.0, abs(z - cz) - (hh - r))
        return hw - r + math.sqrt(max(r * r - dz * dz, 0.0))
    return (lambda z: cx - half(z)), (lambda z: cx + half(z)), cz - hh, cz + hh


def bm_conform_patch(xl, xr, z0, z1, t, ztop=None, nu=36, nv=36):
    """Single-sided grid hugging the torso front between x=xl(z)..xr(z), z0..z1 (normal -Y)."""
    bm = bmesh.new()
    grid = []
    for i in range(nv + 1):
        v = i / nv
        row = []
        for j in range(nu + 1):
            u = j / nu
            z = z0 + (z1 - z0) * v
            x = xl(z) + (xr(z) - xl(z)) * u
            if ztop and i == nv:
                z = ztop(x)
                x = xl(z) + (xr(z) - xl(z)) * u
            elif ztop:
                zt = ztop(x)
                z = z0 + (zt - z0) * v
                x = xl(z) + (xr(z) - xl(z)) * u
            row.append(bm.verts.new((x, front_y(x, z, t), z)))
        grid.append(row)
    for i in range(nv):
        for j in range(nu):
            bm.faces.new((grid[i][j], grid[i][j + 1], grid[i + 1][j + 1], grid[i + 1][j]))
    return bm


def shell_panel(name, coll, mat, bm, thickness, bevel=0.012):
    """Mesh from a conformal patch, thickened outward with Solidify and edge-rounded with Bevel."""
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    me.materials.append(mat)
    so = ob.modifiers.new("Solidify", "SOLIDIFY")
    so.thickness = thickness
    so.offset = 1.0
    so.use_even_offset = True
    bv = ob.modifiers.new("Bevel", "BEVEL")
    bv.width = bevel
    bv.segments = 3
    bv.limit_method = "ANGLE"
    bv.angle_limit = rad(40)
    bv.harden_normals = True
    return ob


def surf_pts(xz, t):
    return [(x, front_y(x, z, t), z) for x, z in xz]


def rrect_outline(cx, cz, hw, hh, r, n=12):
    pts = []
    for (qx, qz, a0) in ((hw - r, hh - r, 0), (-(hw - r), hh - r, 90), (-(hw - r), -(hh - r), 180),
                         (hw - r, -(hh - r), 270)):
        for k in range(n + 1):
            a = rad(a0 + 90 * k / n)
            pts.append((cx + qx + r * math.cos(a), cz + qz + r * math.sin(a)))
    return pts


def build_body(c, M, rig):
    B = c["Body"]
    parts = build_torso_shell(c, M)
    T_BIB, TH_BIB = 0.004, 0.05
    bib_front = T_BIB + TH_BIB
    # neck + collar clips
    parts.append(to_object("Body_Neck", bm_cylinder(0.34, 0.3, 64), B, M["metal"], (0, 0, 0.98)))
    parts.append(to_object("Body_Collar", bm_torus(0.36, 0.05, 96, 16), B, M["red_dark"],
                           (0, 0, 0.9)))
    for k, a in enumerate((-125, -55)):
        x, y = 0.4 * math.cos(rad(a)), 0.4 * math.sin(rad(a))
        parts.append(to_object(f"Body_CollarClip_{k}", bm_rounded_box(0.12, 0.08, 0.11, 0.03, 3),
                               B, M["red"], (x, y, 0.96), (0, 0, rad(a + 90))))

    # --- front bib: V-shaped raised plate from the neck down between the light bars
    bib = bm_conform_patch(lambda z: -interp(BIB_HALF, z), lambda z: interp(BIB_HALF, z),
                           BIB_Z0, 0.9, T_BIB, ztop=bib_top, nu=48, nv=60)
    parts.append(shell_panel("Body_Bib", B, M["red"], bib, TH_BIB, 0.016))
    # glowing seam around the bib (light leaking from inside)
    zs = [BIB_Z0 + (0.88 - BIB_Z0) * k / 40 for k in range(41)]
    left = [(-interp(BIB_HALF, z) - 0.012, z) for z in reversed(zs)]
    bottom = [(-0.12, BIB_Z0 - 0.012), (0.12, BIB_Z0 - 0.012)]
    right = [(interp(BIB_HALF, z) + 0.012, z) for z in zs]
    parts.append(tube("Body_BibSeam", B, M["seam_glow"],
                      surf_pts(left[:-1] + bottom + right[1:], 0.02), 0.016))

    # --- shoulder plates beside the bib, with clear acrylic rims on top
    for s, tag in ((1, "L"), (-1, "R")):
        lo = lambda z: interp(BIB_HALF, z) + 0.035
        hi = lambda z: torso_half_width(z)[0] * 0.965
        fx = (lambda z, lo=lo, hi=hi: lo(z)) if s > 0 else (lambda z, hi=hi: -hi(z))
        gx = (lambda z, hi=hi: hi(z)) if s > 0 else (lambda z, lo=lo: -lo(z))
        sp = bm_conform_patch(fx, gx, 0.32, 0.86, T_BIB, nu=24, nv=30)
        parts.append(shell_panel(f"Body_ShoulderPlate_{tag}", B, M["red"], sp, 0.045, 0.014))
        rim = [(s * 0.72, 0.875), (s * 0.8, 0.86), (s * 0.87, 0.8), (s * 0.9, 0.7), (s * 0.91, 0.55),
               (s * 0.9, 0.4)]
        parts.append(tube(f"Body_ShoulderRim_{tag}", B, M["glass_frost"], surf_pts(rim, 0.06), 0.045))
        parts.append(tube(f"Body_ShoulderRimGlow_{tag}", B, M["white_glow"],
                          surf_pts([(x, z - 0.005) for x, z in rim], 0.052), 0.006))

    # --- logo cushion + wordmark
    xl, xr, z0, z1 = rrect_fns(0, 0.47, 0.62, 0.135, 0.09)
    lp = bm_conform_patch(xl, xr, z0, z1, bib_front, nu=48, nv=16)
    parts.append(shell_panel("Body_LogoPanel", B, M["red_mid"], lp, 0.016, 0.02))
    parts.append(tube("Body_LogoPanelRim", B, M["red"],
                      surf_pts(rrect_outline(0, 0.47, 0.62, 0.135, 0.09), bib_front + 0.004),
                      0.01, closed=True))
    ty = front_y(0, 0.47, bib_front + 0.016) - 0.012
    parts.append(text_obj("Body_Logo_Text", "ooredoo", B, M["white"], 0.205, (-0.02, ty, 0.465)))
    parts.append(to_object("Body_Logo_Degree", bm_torus(0.02, 0.009, 24, 8), B, M["white"],
                           (0.395, ty, 0.53), (rad(90), 0, 0)))

    # --- white light bars set into the seam, converging downward
    for s, tag in ((1, "L"), (-1, "R")):
        zz = [0.2 - 0.7 * k / 12 for k in range(13)]
        pts = surf_pts([(s * (interp(BIB_HALF, z) - 0.035), z) for z in zz], bib_front - 0.01)
        if s > 0:
            fx = lambda z: interp(BIB_HALF, z) - 0.078
            gx = lambda z: interp(BIB_HALF, z) - 0.008
        else:
            fx = lambda z: -interp(BIB_HALF, z) + 0.008
            gx = lambda z: -interp(BIB_HALF, z) + 0.078
        fx_, gx_, z0, z1 = fx, gx, -0.5, 0.2
        parts.append(shell_panel(f"Body_Strip_{tag}", B, M["white_glow"],
                                 bm_conform_patch(fx_, gx_, z0, z1, bib_front, nu=6, nv=30),
                                 0.012, 0.005))
        parts.append(tube(f"Body_StripHaze_{tag}", B, M["red_haze"],
                          [(p[0], p[1] + 0.02, p[2]) for p in pts], 0.065))
    parts.append(tube("Body_StripBottom", B, M["red_glow"],
                      surf_pts([(-0.27, -0.53), (0, -0.56), (0.27, -0.53)], bib_front), 0.016))

    # --- side windows: dark cavity, frosted glass cover, bright frame
    for s, tag in ((1, "L"), (-1, "R")):
        cx, cz, hw, hh = s * 0.715, -0.14, 0.11, 0.42
        xl, xr, z0, z1 = rrect_fns(cx, cz, hw + 0.03, hh + 0.03, hw + 0.03)
        parts.append(shell_panel(f"Body_WindowFrame_{tag}", B, M["red"],
                                 bm_conform_patch(xl, xr, z0, z1, T_BIB, nu=16, nv=40), 0.03))
        xl, xr, z0, z1 = rrect_fns(cx, cz, hw, hh, hw)
        parts.append(shell_panel(f"Body_WindowCavity_{tag}", B, M["red_dark"],
                                 bm_conform_patch(xl, xr, z0, z1, 0.036, nu=16, nv=40), 0.004))
        parts.append(shell_panel(f"Body_WindowGlass_{tag}", B, M["glass_frost"],
                                 bm_conform_patch(xl, xr, z0, z1, 0.05, nu=16, nv=40), 0.014))
        parts.append(tube(f"Body_WindowRim_{tag}", B, M["chrome"],
                          surf_pts(rrect_outline(cx, cz, hw + 0.012, hh + 0.012, hw + 0.012, 8),
                                   0.05), 0.011, closed=True))

    # --- 5G badge: red disc, white ring, two-row diamond knurl, dark bezel
    bc = Vector((0, front_y(0, 0.07, bib_front), 0.07))
    rot = (rad(90), 0, 0)
    parts.append(to_object("Body_5G_Bezel", bm_cylinder(0.205, 0.05, 96), B, M["metal"],
                           bc + Vector((0, -0.01, 0)), rot))
    parts.append(to_object("Body_5G_BezelLip", bm_torus(0.2, 0.014, 96, 10), B, M["metal"],
                           bc + Vector((0, -0.04, 0)), rot))
    for row, (rr, n, off) in enumerate(((0.183, 44, 0.0), (0.16, 38, 0.5))):
        for k in range(n):
            a = 2 * math.pi * (k + off) / n
            parts.append(to_object(f"Body_5G_Knurl_{row}_{k:02d}",
                                   bm_rounded_box(0.017, 0.014, 0.017, 0.002, 1), B,
                                   M["chrome"] if (k + row) % 2 else M["metal"],
                                   bc + Vector((rr * math.cos(a), -0.04, rr * math.sin(a))),
                                   (0, -a + rad(45), 0)))
    parts.append(to_object("Body_5G_WhiteRing", bm_torus(0.138, 0.008, 96, 8), B, M["white"],
                           bc + Vector((0, -0.045, 0)), rot))
    parts.append(to_object("Body_5G_Disc", bm_cylinder(0.132, 0.08, 96), B, M["red_bright"],
                           bc + Vector((0, -0.01, 0)), rot))
    parts.append(text_obj("Body_5G_Text", "5G", B, M["white"], 0.19,
                          bc + Vector((0, -0.055, -0.004)), weight=0.012))

    # --- thruster ring at the bottom
    parts.append(to_object("Body_Nozzle", bm_cone(0.1, 0.15, 0.1, 64), B, M["metal"], (0, 0, -0.84)))
    parts.append(to_object("Body_NozzleGlow", bm_torus(0.125, 0.018, 64, 10), B, M["ring_core"],
                           (0, 0, -0.89)))

    # --- shoulders: dark socket + barrel pauldron pointing out/down with a chrome end ring
    for s, tag in ((1, "L"), (-1, "R")):
        base = Vector((s * 0.86, 0, 0.42))
        d = Vector((s * math.cos(rad(38)), 0, -math.sin(rad(38))))
        rot = look_rot(d)
        parts.append(to_object(f"Body_ShoulderSocket_{tag}", bm_sphere(0.2), B, M["metal"], base))
        parts.append(to_object(f"Body_Pauldron_{tag}",
                               bm_lathe([(0.0, 0.0), (0.0, 0.17), (0.04, 0.24), (0.12, 0.275),
                                         (0.34, 0.28), (0.44, 0.26), (0.47, 0.2), (0.47, 0.0)], 72),
                               B, M["red"], base + d * 0.08, rot))
        parts.append(to_object(f"Body_PauldronEnd_{tag}", bm_cylinder(0.2, 0.06, 72), B, M["chrome"],
                               base + d * 0.57, rot))
        parts.append(to_object(f"Body_PauldronEndRing_{tag}", bm_torus(0.215, 0.022, 72, 12), B,
                               M["chrome"], base + d * 0.56, rot))
        parts.append(to_object(f"Body_PauldronEndGlow_{tag}", bm_torus(0.2, 0.01, 72, 8), B,
                               M["white_glow"], base + d * 0.605, rot))
    for o in parts:
        parent_to(o, rig["torso"])


# ----------------------------------------------------------------------------- arms
def build_hand(c, M, parent, s, tag, at):
    """Open robot hand hanging below `at`; palm faces the body (-s X)."""
    hand = empty(f"Rig_Hand_{tag}", c["Rig"], at, parent=parent, size=0.12)
    hand.scale = (1.3, 1.3, 1.3)
    A = c["Arms"]
    parts = []

    def P(x, y, z):
        return at + Vector((x, y, z))

    parts.append(to_object(f"Hand_Cuff_{tag}", bm_cylinder(0.155, 0.08, 64), A, M["metal"],
                           P(0, 0, -0.02)))
    parts.append(to_object(f"Hand_CuffRing_{tag}", bm_torus(0.15, 0.022, 64, 10), A, M["red_dark"],
                           P(0, 0, -0.07)))
    parts.append(to_object(f"Hand_Wrist_{tag}", bm_sphere(0.1, 32, 16), A, M["metal"],
                           P(0, 0, -0.1)))
    parts.append(to_object(f"Hand_Palm_{tag}", bm_rounded_box(0.11, 0.3, 0.22, 0.04, 4, (1, 0.95)),
                           A, M["red_dark"], P(0, 0, -0.22), sharp_angle=40))
    parts.append(to_object(f"Hand_Back_{tag}", bm_rounded_box(0.06, 0.27, 0.19, 0.03, 4), A,
                           M["red"], P(s * 0.05, 0, -0.21), sharp_angle=40))
    seg_l = (0.1, 0.085, 0.075)
    w = 0.068
    for fi, yoff in enumerate((-0.108, -0.036, 0.036, 0.108)):
        pos = Vector((0, yoff, -0.33))
        ext = 1.0 - 0.06 * abs(fi - 1.5)
        for k in range(3):
            a = rad(8 + 14 * k + 3 * fi)
            d = Vector((-s * math.sin(a), 0, -math.cos(a)))
            parts.append(to_object(f"Hand_Knuckle{fi}_{k}_{tag}", bm_cylinder(0.031, 0.07, 24), A,
                                   M["metal"], P(*pos), (rad(90), 0, 0)))
            L = seg_l[k] * ext
            ctr = pos + d * (L / 2 + 0.015)
            parts.append(to_object(f"Hand_Finger{fi}_{k}_{tag}",
                                   bm_rounded_box(w, w, L, 0.018 if k < 2 else 0.028, 3), A,
                                   M["red"], P(*ctr), (0, s * a, 0), sharp_angle=40))
            pos = pos + d * (L + 0.03)
    # thumb on the front edge, angled forward/inward
    pos = Vector((-s * 0.04, -0.16, -0.18))
    for k in range(3):
        phi = rad(-30 - 12 * k)
        d = Vector((-s * 0.25, math.sin(phi), -math.cos(phi))).normalized()
        parts.append(to_object(f"Hand_ThumbKnuckle_{k}_{tag}", bm_sphere(0.034, 20, 10), A,
                               M["metal"], P(*pos)))
        L = (0.09, 0.08, 0.07)[k]
        ctr = pos + d * (L / 2 + 0.015)
        parts.append(to_object(f"Hand_Thumb_{k}_{tag}", bm_rounded_box(w, w, L, 0.02, 3), A,
                               M["red"], P(*ctr), look_rot(-d), sharp_angle=40))
        pos = pos + d * (L + 0.03)
    for o in parts:
        parent_to(o, hand)
    return hand


def build_arm(c, M, rig, s, tag, style):
    pivot = Vector((s * 1.62, -0.06, ARM_Z))
    arm = empty(f"Rig_Arm_{tag}", c["Rig"], pivot, parent=rig["torso"])
    arm.rotation_euler = (rad(4), s * rad(6), s * rad(-42))
    A = c["Arms"]
    parts = []

    def P(x, y, z):
        return pivot + Vector((x, y, z))

    parts.append(to_object(f"Arm_Forearm_{tag}", bm_lathe(FOREARM_PROFILE, 96), A, M["red"],
                           P(0, 0, 0)))
    parts.append(to_object(f"Arm_ForearmSeam_{tag}", bm_torus(0.33, 0.012, 96, 8), A,
                           M["red_dark"], P(0, 0, 0.2)))
    # flat logo boss on the outside with the brand "o"
    parts.append(to_object(f"Arm_LogoBoss_{tag}", bm_cylinder(0.16, 0.12, 64), A, M["red"],
                           P(s * 0.28, 0, 0.04), (0, rad(90), 0)))
    parts.append(to_object(f"Arm_LogoO_{tag}", bm_torus(0.065, 0.024, 48, 12), A, M["white"],
                           P(s * 0.345, 0, 0.03), (0, rad(90), 0)))
    parts.append(to_object(f"Arm_LogoDot_{tag}", bm_sphere(0.022, 16, 8), A, M["white"],
                           P(s * 0.345, -0.075, 0.105)))
    # inner knob
    parts.append(to_object(f"Arm_KnobStem_{tag}", bm_cylinder(0.032, 0.16, 24), A, M["red_dark"],
                           P(-s * 0.33, -0.02, 0.12), (0, rad(90), 0)))
    parts.append(to_object(f"Arm_KnobCap_{tag}", bm_cylinder(0.06, 0.05, 32), A, M["red"],
                           P(-s * 0.41, -0.02, 0.12), (0, rad(90), 0)))
    if style == "floating":
        parts.append(to_object(f"Arm_Halo_{tag}", bm_torus(0.11, 0.016, 64, 10), A,
                               M["white_glow"], P(0, 0, 0.68), (rad(12), 0, 0)))
    build_hand(c, M, arm, s, tag, pivot + Vector((0, 0, -0.44)))
    for o in parts:
        parent_to(o, arm)
    if style == "connected":
        # upper arm + elbow ball bridging shoulder cap and forearm top (rest pose)
        top = pivot + Vector((0, 0, 0.42))
        sh = Vector((s * 1.33, 0, 0.18))
        d = top - sh
        up = to_object(f"Arm_Upper_{tag}", bm_lathe([(0, 0), (0, 0.12), (0.06, 0.15),
                                                     (d.length - 0.06, 0.13), (d.length, 0)], 48),
                       A, M["red"], sh, look_rot(d))
        el = to_object(f"Arm_Elbow_{tag}", bm_sphere(0.17), A, M["metal"], top)
        for o in (up, el):
            parent_to(o, rig["torso"])
    return arm


# ----------------------------------------------------------------------------- fx
def build_fx(c, M, rig):
    fl = to_object("FX_Flame", bm_lathe(FLAME_PROFILE, 48), c["FX"], M["flame"])
    core = to_object("FX_FlameCore", bm_lathe([(-1.1, 0), (-1.0, 0.03), (-0.85, 0.07),
                                               (-0.78, 0.07), (-0.76, 0)], 32), c["FX"],
                     M["ring_core"])
    for o in (fl, core):
        parent_to(o, rig["torso"])
    rings = []
    for i, (z, R, rot) in enumerate(RINGS):
        r_empty = empty(f"Rig_Ring_{i}", c["Rig"], (0, 0, z), parent=rig["root"], size=0.15)
        r_empty.rotation_euler = rot
        g = to_object(f"FX_Ring_{i}_Glow", bm_torus(R, 0.032, 160, 16), c["FX"], M["red_haze"],
                      (0, 0, z))
        w = to_object(f"FX_Ring_{i}_Core", bm_torus(R, 0.013, 160, 10), c["FX"], M["ring_core"],
                      (0, 0, z))
        for o in (g, w):
            parent_to(o, r_empty)
        rings.append(r_empty)
    return rings


# ----------------------------------------------------------------------------- stage
def build_stage(c, view="front"):
    scn = bpy.context.scene
    cam_data = bpy.data.cameras.new("Robot_Camera")
    cam_data.lens = 70
    cam = bpy.data.objects.new("Robot_Camera", cam_data)
    c["Stage"].objects.link(cam)
    target = Vector((0, 0, 0.95))
    if view == "threequarter":
        cam.location = target + Vector((-7.5, -11.5, 1.2))
    elif view == "chest":  # matches the torso close-up reference
        target = Vector((0, 0, 0.42))
        cam.location = target + Vector((0, -7.2, -0.05))
    else:
        cam.location = target + Vector((0, -14.5, 0.35))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scn.camera = cam

    def area(name, loc, tgt, energy, color, size):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.color, ld.size = energy, color, size
        lo = bpy.data.objects.new(name, ld)
        c["Stage"].objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Light_Key", (-5, -7, 5), (0, 0, 1.2), 1600, (1.0, 0.93, 0.88), 4)
    area("Light_Fill", (7, -4, -0.5), (0, 0, 0.3), 450, (0.65, 0.72, 1.0), 5)
    area("Light_Rim_L", (-5, 4.5, 3.5), (0, 0, 1.6), 2600, (0.3, 0.5, 1.0), 3)
    area("Light_Rim_R", (5, 4.5, 3.5), (0, 0, 1.6), 2600, (0.3, 0.5, 1.0), 3)
    area("Light_Top", (0, 0.5, 7.5), (0, 0, 2), 900, (0.7, 0.82, 1.0), 3)
    area("Light_Under", (0, -3, -4), (0, 0, 0), 500, (1.0, 0.2, 0.12), 3)

    world = scn.world or bpy.data.worlds.new("World")
    scn.world = world
    bg = _nodes(world).nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.003, 0.004, 0.008, 1)
        bg.inputs[1].default_value = 1.0


def setup_bloom():
    """Compositor bloom so the LEDs, strips and rings glow like the reference."""
    scn = bpy.context.scene
    try:
        if hasattr(scn, "compositing_node_group"):           # Blender 5.x
            ng = bpy.data.node_groups.get("Robot_Bloom") or bpy.data.node_groups.new(
                "Robot_Bloom", "CompositorNodeTree")
            ng.nodes.clear()
            if not ng.interface.items_tree:
                ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            rl = ng.nodes.new("CompositorNodeRLayers")
            gl = ng.nodes.new("CompositorNodeGlare")
            out = ng.nodes.new("NodeGroupOutput")
            gl.inputs["Type"].default_value = "Bloom"
            gl.inputs["Threshold"].default_value = 1.6
            gl.inputs["Strength"].default_value = 0.35
            gl.inputs["Size"].default_value = 0.4
            ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
            ng.links.new(gl.outputs[0], out.inputs[0])
            scn.compositing_node_group = ng
        else:                                                 # Blender 4.x
            scn.use_nodes = True
            nt = scn.node_tree
            rl = nt.nodes.get("Render Layers")
            comp = nt.nodes.get("Composite")
            gl = nt.nodes.new("CompositorNodeGlare")
            gl.glare_type = "BLOOM" if hasattr(gl, "glare_type") else gl.glare_type
            gl.threshold = 1.0
            nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
            nt.links.new(gl.outputs[0], comp.inputs["Image"])
    except Exception as exc:  # bloom is cosmetic; never fail the build over it
        print("Bloom setup skipped:", exc)


# ----------------------------------------------------------------------------- animation
def animate(rig, arms, rings, head, style, frames=120):
    scn = bpy.context.scene
    scn.frame_start, scn.frame_end = 1, frames
    scn.render.fps = 24
    tau = 2 * math.pi
    for f in range(1, frames + 2, 4):
        t = (f - 1) / frames
        rig["torso"].location.z = 0.07 * math.sin(tau * t)
        rig["torso"].keyframe_insert("location", index=2, frame=f)
        head.rotation_euler = (rad(3) * math.sin(tau * t + 1.0), 0, rad(5) * math.sin(tau * t))
        head.keyframe_insert("rotation_euler", frame=f)
        if style == "floating":
            for i, arm in enumerate(arms):
                arm.location.z = ARM_Z + 0.05 * math.sin(tau * t + 0.9 + i * 1.4)
                arm.keyframe_insert("location", index=2, frame=f)
        for i, rg in enumerate(rings):
            rg.rotation_euler.z = tau * t * (1 if i % 2 == 0 else -1)
            rg.keyframe_insert("rotation_euler", index=2, frame=f)
            sc = 1 + 0.04 * math.sin(tau * t * 2 + i)
            rg.scale = (sc, sc, 1)
            rg.keyframe_insert("scale", frame=f)
    scn.frame_set(1)


# ----------------------------------------------------------------------------- render
def setup_render(samples, res_pct, view="front"):
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.samples = samples
    scn.cycles.use_denoising = True
    scn.cycles.device = "CPU"
    scn.cycles.transparent_max_bounces = 32
    scn.render.resolution_x, scn.render.resolution_y = (1920, 930) if view == "chest" else (1514, 2000)
    scn.render.resolution_percentage = res_pct
    scn.view_settings.view_transform = "AgX"
    try:
        scn.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass


def main():
    args = get_args()
    if bpy.app.background:
        clear_default_scene()
    style = args["arms"] if args["arms"] in ("floating", "connected") else "floating"
    c = reset_collection()
    M = build_materials()
    rig = {"root": empty("Rig_Root", c["Rig"], (0, 0, 0), size=0.6)}
    rig["torso"] = empty("Rig_Torso", c["Rig"], (0, 0, 0), parent=rig["root"], size=0.5)
    head = build_head(c, M, rig)
    build_body(c, M, rig)
    arms = [build_arm(c, M, rig, 1, "L", style), build_arm(c, M, rig, -1, "R", style)]
    rings = build_fx(c, M, rig)
    build_stage(c, args["view"])
    animate(rig, arms, rings, head, style)
    setup_render(args["samples"], args["res"], args["view"])
    setup_bloom()
    if args["blend"]:
        bpy.ops.wm.save_as_mainfile(filepath=args["blend"])
    if args["render"]:
        bpy.context.scene.render.filepath = args["render"]
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
