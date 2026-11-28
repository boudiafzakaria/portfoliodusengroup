"""
Ooredoo 5G robot - rigging + posing script.

Run AFTER the robot exists in the scene (open ooredoo_5g_robot.blend, or run ooredoo_5g_robot.py).
If the robot is missing, this script tries to run ooredoo_5g_robot.py from the same folder first.

What it builds
--------------
* Armature "Robot_Rig" (replaces the helper empties of the build script). Every robot part is
  bone-parented (rigid robot parts: no weight painting needed).
      root > hover > torso > head > orb
                           > shoulder.L/R > [upper_arm.L/R] > forearm.L/R > hand.L/R > fingers/thumb
                           > halo.L/R (floats above the forearm), arm_ctrl.L/R (floating arm controls)
                           > flame,  hand_ik.L/R (IK targets)
      root > ring_0..2
* Arm IK (hand_ik.L/R) with an IK<->FK slider ("ik" on hand_ik bones).
* Finger rig driven by sliders on hand.L/R: curl, spread, thumb, finger_0..3 (per-finger offset).
* LED face expressions (smile, blink, happy, surprised, wink, sad, love, talk), switched by the
  "expression" slider on the head bone; "blink" overrides with closed eyes.
* Automatic motion on the root bone: hover_amp (floating bob), ring_speed, flame_flicker.
* Pose library: one action per pose, marked as assets (Pose Library in the Asset Browser),
  plus a "Robot" tab in the 3D view sidebar (N panel) with pose buttons and all sliders.
* "Robot_Demo" action: 240-frame sequence idle > wave > present > celebrate > think > idle.

Headless:
  blender -b ooredoo_5g_robot.blend -P ooredoo_5g_robot_rig.py -- --save rigged.blend
      [--render-poses DIR] [--res 30] [--samples 24]
"""

import math
import os
import re
import sys

import bpy
from mathutils import Euler, Matrix, Vector

rad = math.radians
RIG_NAME = "Robot_Rig"
ROBOT_COLL = "Ooredoo5G_Robot"
HEAD_C = Vector((0, 0, 2.23))   # must match the build script
HEAD_R = 1.25
ARM_Z = -0.68
SIDES = (("L", 1), ("R", -1))
EXPRESSIONS = ["smile", "blink", "happy", "surprised", "wink", "sad", "love", "talk"]


# ============================================================================ helpers
def get_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"save": None, "render-poses": None, "res": "30", "samples": "24"}
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        if k in out and i + 1 < len(argv):
            out[k] = argv[i + 1]; i += 2
        else:
            i += 1
    return out


def ensure_robot():
    if bpy.data.objects.get("Body_Torso"):
        return
    here = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else ""
    try:
        here = os.path.dirname(os.path.abspath(__file__)) or here
    except NameError:
        pass
    path = os.path.join(here, "ooredoo_5g_robot.py")
    if not os.path.exists(path):
        raise RuntimeError("Robot not found: run ooredoo_5g_robot.py first (or open its .blend).")
    ns = {"__name__": "robot_build"}
    exec(compile(open(path).read(), path, "exec"), ns)
    ns["main"]()


def coll(name, parent=None):
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    return c


def obj(name):
    return bpy.data.objects.get(name)


def wloc(name, local=(0, 0, 0)):
    return obj(name).matrix_world @ Vector(local)


def side_of(name):
    m = re.search(r"_(L|R)$", name)
    return m.group(1) if m else None


# ============================================================================ 1. flatten old rig
def remove_old_rig():
    """Delete a previous Robot_Rig and the build script's helper empties, keeping parts in place."""
    old = obj(RIG_NAME)
    parts = [o for o in bpy.data.objects
             if o.type in {"MESH", "CURVE", "FONT"} and o.users_collection
             and any(c.name.startswith("Robot_") for c in o.users_collection)]
    # put the empties back into their rest pose before baking world transforms
    for o in bpy.data.objects:
        if o.type == "EMPTY" and o.name.startswith("Rig_"):
            o.animation_data_clear()
            if o.name == "Rig_Torso":
                o.location.z = 0
            elif o.name == "Rig_Head":
                o.rotation_euler = (0, 0, 0)
            elif o.name.startswith("Rig_Arm_"):
                o.location.z = ARM_Z
            elif o.name.startswith("Rig_Ring_"):
                o.rotation_euler.z = 0
                o.scale = (1, 1, 1)
    if old:
        old.animation_data_clear()
        for pb in old.pose.bones:
            pb.location = (0, 0, 0)
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)
            for c in pb.constraints:
                c.influence = 0.0
        for fc in list(old.animation_data.drivers if old.animation_data else []):
            old.driver_remove(fc.data_path, fc.array_index)
    for o in parts:
        o.animation_data_clear() if o.animation_data and not o.name.startswith("Head_Face_") else None
    bpy.context.view_layer.update()
    snap = {o.name: o.matrix_world.copy() for o in parts}
    for o in parts:
        o.parent = None
        o.matrix_world = snap[o.name]
    for o in list(bpy.data.objects):
        if (o.type == "EMPTY" and o.name.startswith("Rig_")) or o.name.startswith("WGT_robot_"):
            bpy.data.objects.remove(o, do_unlink=True)
    if old:
        arm_data = old.data
        bpy.data.objects.remove(old, do_unlink=True)
        bpy.data.armatures.remove(arm_data)
    for o in list(bpy.data.objects):  # face variants are regenerated
        if o.name.startswith("Head_Face_"):
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.update()
    return snap


# ============================================================================ 2. LED faces
def _rrect(x, y, x0, x1, y0, y1, cr):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 - cr, (y1 - y0) / 2 - cr
    dx, dy = max(abs(x - cx) - hx, 0), max(abs(y - cy) - hy, 0)
    return dx * dx + dy * dy <= cr * cr


def _ell(x, y, cx, cy, ax, ay):
    return ((x - cx) / ax) ** 2 + ((y - cy) / ay) ** 2 <= 1


def _smile(az, el):
    return el < -0.165 and _ell(az, el, 0, -0.165, 0.60, 0.42) and not _ell(az, el, 0, -0.165, 0.535, 0.245)


def _eye(az, el):
    return _rrect(abs(az), el, 0.155, 0.53, -0.02, 0.42, 0.11)


def _eye_closed(az, el):
    return _rrect(abs(az), el, 0.155, 0.53, 0.12, 0.2, 0.035)


def _heart(az, el):
    x, y = (abs(az) - 0.34) / 0.2, (el - 0.18) / 0.2
    return (x * x + y * y - 1) ** 3 - x * x * y ** 3 <= 0


FACES = {
    "smile": lambda a, e: _eye(a, e) or _smile(a, e),
    "blink": lambda a, e: _eye_closed(a, e) or _smile(a, e),
    "happy": lambda a, e: (e > 0.1 and _ell(abs(a), e, 0.34, 0.1, 0.2, 0.26)
                           and not _ell(abs(a), e, 0.34, 0.1, 0.12, 0.17))
                          or (e < -0.15 and _ell(a, e, 0, -0.15, 0.58, 0.47)),
    "surprised": lambda a, e: _ell(abs(a), e, 0.34, 0.22, 0.16, 0.19)
                              or (_ell(a, e, 0, -0.42, 0.16, 0.17) and not _ell(a, e, 0, -0.42, 0.08, 0.09)),
    "wink": lambda a, e: (_eye(a, e) if a < 0 else _eye_closed(a, e)) or _smile(a, e),
    "sad": lambda a, e: _rrect(abs(a), e, 0.17, 0.5, -0.05, 0.3, 0.1)
                        or (e > -0.6 and _ell(a, e, 0, -0.6, 0.45, 0.3) and not _ell(a, e, 0, -0.6, 0.38, 0.19)),
    "love": lambda a, e: _heart(a, e) or _smile(a, e),
    "talk": lambda a, e: _eye(a, e) or (e < -0.17 and _ell(a, e, 0, -0.17, 0.5, 0.42)),
}


def build_face(name, lit, coll_, mat):
    r = HEAD_R * 0.995
    pitch, half = 0.033, 0.0118
    verts, faces = [], []

    def p(az, el):
        return HEAD_C + r * Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el),
                                    math.sin(el)))

    n = int(0.75 / pitch)
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            az, el = (i + 0.5) * pitch, j * pitch
            if not lit(az, el):
                continue
            base = len(verts)
            verts += [p(az + dx, el + dy) for dx, dy in
                      ((-half, -half), (half, -half), (half, half), (-half, half))]
            faces.append((base, base + 1, base + 2, base + 3))
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    coll_.objects.link(o)
    return o


def build_faces():
    led = obj("Head_LED_Face")
    mat = (led.data.materials[0] if led and led.data.materials
           else bpy.data.materials.get("Robot_LED"))
    c = led.users_collection[0] if led else coll("Robot_Head")
    if led:
        bpy.data.objects.remove(led, do_unlink=True)
    return [build_face(f"Head_Face_{i}_{n}", FACES[n], c, mat) for i, n in enumerate(EXPRESSIONS)]


# ============================================================================ 3. armature
def build_widgets(rig_coll):
    wc = coll("Robot_Widgets", rig_coll)
    shapes = {}

    def mesh(name, verts, edges):
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, edges, [])
        o = bpy.data.objects.new(name, me)
        wc.objects.link(o)
        shapes[name] = o

    n = 32
    mesh("WGT_robot_circle", [(math.cos(2 * math.pi * i / n), 0, math.sin(2 * math.pi * i / n))
                              for i in range(n)], [(i, (i + 1) % n) for i in range(n)])
    c = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    mesh("WGT_robot_cube", c, [(0, 1), (0, 2), (0, 4), (1, 3), (1, 5), (2, 3), (2, 6), (3, 7),
                               (4, 5), (4, 6), (5, 7), (6, 7)])
    d = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
    mesh("WGT_robot_diamond", d, [(a, b) for a in range(6) for b in range(a + 1, 6)
                                  if a // 2 != b // 2])
    sq = [(math.cos(a) * 1.4, 0, math.sin(a) * 1.4) for a in (0.785, 2.356, 3.927, 5.498)]
    mesh("WGT_robot_root", sq + [(0, 0, 1.9)], [(0, 1), (1, 2), (2, 3), (3, 0), (0, 4), (1, 4)])
    for o in shapes.values():
        o.hide_render = True
        o.hide_viewport = True
    try:
        bpy.context.view_layer.layer_collection.children[ROBOT_COLL].children[
            rig_coll.name].children[wc.name].exclude = True
    except KeyError:
        pass
    return shapes


def bone_layout(connected):
    """{bone: (head, tail, parent, roll_vector_or_None, collection)} from the parts' positions."""
    B = {}
    B["root"] = (Vector((0, 0, -1.9)), Vector((0, 0.9, -1.9)), None, None, "Body")
    B["hover"] = (Vector((0, 0, -0.95)), Vector((0, 0, -0.55)), "root", Vector((0, -1, 0)), "Body")
    B["torso"] = (Vector((0, 0, -0.45)), Vector((0, 0, 0.88)), "hover", Vector((0, -1, 0)), "Body")
    B["head"] = (Vector((0, 0, 1.0)), HEAD_C + Vector((0, 0, HEAD_R)), "torso", Vector((0, -1, 0)), "Body")
    oc = wloc("Head_Orb_Glass")
    B["orb"] = (oc, oc + Vector((0, 0, 0.45)), "head", Vector((0, -1, 0)), "Body")
    B["flame"] = (Vector((0, 0, -0.75)), Vector((0, 0, -1.5)), "torso", Vector((0, -1, 0)), "FX")
    for i in range(3):
        rc = wloc(f"FX_Ring_{i}_Core")
        B[f"ring_{i}"] = (rc, rc + Vector((0, 0, 0.3)), "root", Vector((0, -1, 0)), "FX")
    for t, s in SIDES:
        sock = wloc(f"Body_ShoulderSocket_{t}")
        B[f"shoulder.{t}"] = (sock, wloc(f"Body_PauldronEnd_{t}"), "torso", Vector((0, -1, 0)), "Arms")
        fm = obj(f"Arm_Forearm_{t}").matrix_world
        top, wrist = fm @ Vector((0, 0, 0.45)), fm @ Vector((0, 0, -0.42))
        parent = f"shoulder.{t}"
        if connected:
            B[f"upper_arm.{t}"] = (wloc(f"Arm_Upper_{t}"), top, parent, Vector((0, -1, 0)), "Arms")
            parent = f"upper_arm.{t}"
        if connected:
            B[f"forearm.{t}"] = (top, wrist, parent, Vector((0, -1, 0)), "Arms")
            B[f"hand_ik.{t}"] = (wrist, wrist + Vector((0, 0, -0.3)), "torso", Vector((0, -1, 0)),
                                 "Arms")
        else:  # floating forearm follows its own control (no physical link to the shoulder)
            B[f"forearm.{t}"] = (top, wrist, "torso", Vector((0, -1, 0)), "Arms")
            B[f"arm_ctrl.{t}"] = (top, wrist, "torso", Vector((0, -1, 0)), "Arms")
        if obj(f"Arm_Halo_{t}"):
            h = wloc(f"Arm_Halo_{t}")
            # bone sits on the forearm's elbow end; the halo mesh keeps its offset above it
            B[f"halo.{t}"] = (top, top + Vector((0, 0, 0.18)), "torso", Vector((0, -1, 0)), "FX")
        palm_m = obj(f"Hand_Palm_{t}").matrix_world
        palm_dir = (palm_m.to_3x3() @ Vector((-s, 0, 0))).normalized()  # toward the body
        cuff, palm = wloc(f"Hand_Cuff_{t}"), palm_m.translation
        B[f"hand.{t}"] = (cuff, cuff + (palm - cuff) * 2.0, f"forearm.{t}", palm_dir, "Arms")
        for fi in range(4):
            parent = f"hand.{t}"
            for k in range(3):
                kn = wloc(f"Hand_Knuckle{fi}_{k}_{t}")
                if k < 2:
                    tip = wloc(f"Hand_Knuckle{fi}_{k + 1}_{t}")
                else:
                    tip = kn + (wloc(f"Hand_Finger{fi}_{k}_{t}") - kn) * 2.0
                name = f"finger{fi}_{k}.{t}"
                B[name] = (kn, tip, parent, palm_dir, "Fingers")
                parent = name
        parent = f"hand.{t}"
        for k in range(3):
            kn = wloc(f"Hand_ThumbKnuckle_{k}_{t}")
            tip = (wloc(f"Hand_ThumbKnuckle_{k + 1}_{t}") if k < 2
                   else kn + (wloc(f"Hand_Thumb_{k}_{t}") - kn) * 2.0)
            name = f"thumb_{k}.{t}"
            B[name] = (kn, tip, parent, palm_dir, "Fingers")
            parent = name
    return B


def bone_for(name, connected):
    """Which bone a robot part follows."""
    t = side_of(name)
    m = re.match(r"Hand_(?:Finger|Knuckle)(\d)_(\d)_", name)
    if m:
        return f"finger{m.group(1)}_{m.group(2)}.{t}"
    m = re.match(r"Hand_Thumb(?:Knuckle)?_(\d)_", name)
    if m:
        return f"thumb_{m.group(1)}.{t}"
    m = re.match(r"FX_Ring_(\d)_", name)
    if m:
        return f"ring_{m.group(1)}"
    if name.startswith("FX_Flame"):
        return "flame"
    if name.startswith("Head_Orb"):
        return "orb"
    if name.startswith("Head_"):
        return "head"
    if name.startswith(("Body_ShoulderSocket", "Body_Pauldron")):
        return f"shoulder.{t}"
    if name.startswith("Arm_Halo"):
        return f"halo.{t}"
    if name.startswith(("Arm_Upper", "Arm_Elbow")):
        return f"upper_arm.{t}"
    if name.startswith("Arm_"):
        return f"forearm.{t}"
    if name.startswith("Hand_"):
        return f"hand.{t}"
    return "torso"


def build_armature(rig_coll, connected):
    layout = bone_layout(connected)
    arm = bpy.data.armatures.new(RIG_NAME)
    arm.display_type = "OCTAHEDRAL"
    rig = bpy.data.objects.new(RIG_NAME, arm)
    rig_coll.objects.link(rig)
    rig.show_in_front = True
    bpy.context.view_layer.objects.active = rig
    for o in bpy.context.selected_objects:
        o.select_set(False)
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    cols = {}
    for cname in ("Body", "Arms", "Fingers", "FX"):
        cols[cname] = arm.collections.new(cname)
    for name, (h, t, parent, roll, cname) in layout.items():
        eb = arm.edit_bones.new(name)
        eb.head, eb.tail = h, t
        if roll is not None:
            eb.align_roll(roll)
        cols[cname].assign(eb)
    for name, (_, _, parent, _, _) in layout.items():
        if parent:
            arm.edit_bones[name].parent = arm.edit_bones[parent]
    for name in layout:
        if name.startswith(("hand_ik", "arm_ctrl")):
            arm.edit_bones[name].use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    cols["Fingers"].is_visible = False
    return rig, layout


def style_bones(rig, shapes):
    palettes = {"Body": "THEME09", "Arms": "THEME03", "Fingers": "THEME04", "FX": "THEME01"}
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        b = pb.bone
        col = b.collections[0].name if b.collections else "Body"
        try:
            b.color.palette = palettes[col]
            if pb.name.endswith(".R"):
                b.color.palette = {"THEME03": "THEME01"}.get(palettes[col], palettes[col])
        except Exception:
            pass
        n = pb.name
        if n == "root":
            pb.custom_shape = shapes["WGT_robot_root"]
        elif n.startswith("hand_ik"):
            pb.custom_shape = shapes["WGT_robot_cube"]
            pb.custom_shape_scale_xyz = (0.35, 0.35, 0.35)
        elif n.startswith("arm_ctrl"):
            pb.custom_shape = shapes["WGT_robot_cube"]
            pb.custom_shape_scale_xyz = (0.42, 0.5, 0.42)
        elif n.startswith(("finger", "thumb", "ring_", "flame", "halo")):
            pb.custom_shape = shapes["WGT_robot_diamond"]
            pb.custom_shape_scale_xyz = (0.25, 0.25, 0.25)
        else:
            pb.custom_shape = shapes["WGT_robot_circle"]
            pb.custom_shape_scale_xyz = {"hover": (2.4, 1, 2.4), "torso": (1.25, 1, 1.25),
                                         "head": (0.7, 1, 0.7)}.get(n, (0.6, 1, 0.6))
        if n.startswith(("finger", "thumb")):
            pb.rotation_mode = "XYZ"
    rig.pose.bones["hover"].lock_rotation = (True, True, True)


def parent_parts(rig, snap, connected):
    bpy.context.view_layer.update()
    for name, mw in snap.items():
        o = obj(name)
        if not o:
            continue
        o.parent = rig
        o.parent_type = "BONE"
        o.parent_bone = bone_for(name, connected)
        o.matrix_world = mw


# ============================================================================ 4. controls & drivers
def add_prop(pb, key, val, lo, hi, desc):
    pb[key] = val
    try:
        pb.id_properties_ui(key).update(min=lo, max=hi, soft_min=lo, soft_max=hi, description=desc)
    except Exception:
        pass


def driver(target, path, index, expr, rig, vars_):
    fc = target.driver_add(path, index) if index is not None else target.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    for v in list(d.variables):
        d.variables.remove(v)
    for vname, dpath in vars_.items():
        v = d.variables.new()
        v.name, v.type = vname, "SINGLE_PROP"
        v.targets[0].id_type = "OBJECT"
        v.targets[0].id = rig
        v.targets[0].data_path = dpath
    d.expression = expr
    return fc


def setup_controls(rig, faces, connected):
    P = rig.pose.bones
    root, head = P["root"], P["head"]
    add_prop(root, "hover_amp", 0.07, 0.0, 0.5, "Height of the idle floating bob")
    add_prop(root, "ring_speed", 1.0, -4.0, 4.0, "Spin speed of the glow rings")
    add_prop(root, "flame_flicker", 1.0, 0.0, 3.0, "Thruster flame flicker amount")
    add_prop(head, "expression", 0, 0, len(EXPRESSIONS) - 1,
             "LED face: " + ", ".join(f"{i}={n}" for i, n in enumerate(EXPRESSIONS)))
    add_prop(head, "blink", 0.0, 0.0, 1.0, "Close the eyes (>0.5)")
    # hover bob: bone points up so local Y = world Z
    driver(P["hover"], "location", 1, "sin(frame*2*pi/120)*a", rig,
           {"a": 'pose.bones["root"]["hover_amp"]'})
    for i in range(3):
        rot = P[f"ring_{i}"]
        rot.rotation_mode = "XYZ"
        driver(rot, "rotation_euler", 1, f"frame*2*pi/120*sp*{1 if i % 2 == 0 else -1}", rig,
               {"sp": 'pose.bones["root"]["ring_speed"]'})
    fl = P["flame"]
    for ax in (0, 1, 2):
        expr = ("1+0.12*f*sin(frame*1.9)*sin(frame*0.71+1)" if ax == 1
                else "1+0.06*f*sin(frame*2.3+2)")
        driver(fl, "scale", ax, expr, rig, {"f": 'pose.bones["root"]["flame_flicker"]'})
    # face switching
    for i, f in enumerate(faces):
        for path in ("hide_viewport", "hide_render"):
            driver(f, path, None, f"not ((b>0.5 and {i}==1) or (b<=0.5 and round(e)=={i}))", rig,
                   {"e": 'pose.bones["head"]["expression"]', "b": 'pose.bones["head"]["blink"]'})
    # arms: IK + finger sliders
    for t, s in SIDES:
        ctrl = arm_control(rig, t)
        cp = P[ctrl]
        add_prop(cp, "ik", 1.0, 0.0, 1.0, "1 = arm follows the cube control, 0 = rotate arm bones (FK)")
        if connected:
            con = P[f"forearm.{t}"].constraints.new("IK")
            con.name = "Arm_IK"
            con.target, con.subtarget = rig, ctrl
            con.chain_count = 2
            con.use_stretch = False
        else:
            con = P[f"forearm.{t}"].constraints.new("COPY_TRANSFORMS")
            con.name = "Follow_Control"
            con.target, con.subtarget = rig, ctrl
            trk = P[f"shoulder.{t}"].constraints.new("DAMPED_TRACK")
            trk.name = "Lean_To_Arm"
            trk.target, trk.subtarget = rig, ctrl
            trk.track_axis = "TRACK_Y"
            trk.influence = 0.35
        driver(con, "influence", None, "ik", rig, {"ik": f'pose.bones["{ctrl}"]["ik"]'})
        if f"halo.{t}" in P:  # halo hovers above whichever end of the forearm is higher
            for k, end in enumerate((0.0, 1.0)):
                cl = P[f"halo.{t}"].constraints.new("COPY_LOCATION")
                cl.name = f"Follow_Forearm_{'top' if k == 0 else 'wrist'}"
                cl.target, cl.subtarget, cl.head_tail = rig, f"forearm.{t}", end
                cl.use_offset = False
            cl = P[f"halo.{t}"].constraints[-1]
            driver(cl, "influence", None, "1 if wz > hz else 0", rig,
                   {"wz": f'pose.bones["forearm.{t}"].tail[2]',
                    "hz": f'pose.bones["forearm.{t}"].head[2]'})
        hand = P[f"hand.{t}"]
        add_prop(hand, "curl", 0.15, -0.3, 1.0, "Curl all fingers (1 = fist)")
        add_prop(hand, "spread", 0.2, -0.5, 1.0, "Spread the fingers apart")
        add_prop(hand, "thumb", 0.2, -0.5, 1.0, "Curl the thumb")
        for fi in range(4):
            add_prop(hand, f"finger_{fi}", 0.0, -1.0, 1.0,
                     f"Extra curl for finger {fi} ({['index', 'middle', 'ring', 'pinky'][fi]})")
        hp = f'pose.bones["hand.{t}"]'
        for fi in range(4):
            for k in range(3):
                pb = P[f"finger{fi}_{k}.{t}"]
                amt = (0.55, 0.85, 0.7)[k]
                driver(pb, "rotation_euler", 0, f"(c+o)*{amt}", rig,
                       {"c": hp + '["curl"]', "o": hp + f'["finger_{fi}"]'})
                if k == 0:
                    driver(pb, "rotation_euler", 2, f"sp*{(fi - 1.5) * 0.14:.3f}", rig,
                           {"sp": hp + '["spread"]'})
        for k in range(3):
            driver(P[f"thumb_{k}.{t}"], "rotation_euler", 0, f"th*{(0.5, 0.7, 0.6)[k]}", rig,
                   {"th": hp + '["thumb"]'})


# ============================================================================ 5. poses
# Body rotations ("rot") are XYZ euler degrees around the rest-pose world axes of the bone
# (robot faces -Y, +X is the robot's left).
# "arm": forearm placement in torso space -> (elbow-end position, direction to the wrist,
#        direction the palm faces). Floating arms move their arm_ctrl cube there; connected arms put
#        the IK cube on the resulting wrist. Use mirror() to copy a left-arm spec to the right.
# "hand_rot": local hand rotation in degrees (X = bend toward the palm, Y = twist, Z = side bend).
def mirror(spec):
    (tx, ty, tz), (dx, dy, dz), (px, py, pz) = spec
    return (-tx, ty, tz), (-dx, dy, dz), (-px, py, pz)


POSES = {
    "rest": {},
    "idle": {
        "rot": {"head": (4, 5, 0), "torso": (3, 0, 0)},
        "arm": {"L": ((1.6, -0.2, -0.22), (0.05, -0.25, -1), (-0.6, -0.5, 0)),
                "R": mirror(((1.6, -0.2, -0.22), (0.05, -0.25, -1), (-0.6, -0.5, 0)))},
        "hand": {"L": {"curl": 0.35}, "R": {"curl": 0.35}},
        "expression": "smile",
    },
    "wave": {
        "rot": {"head": (0, 10, -8), "torso": (0, 6, -6)},
        "arm": {"L": ((1.55, -0.3, 0.55), (0.2, -0.15, 1), (0, -1, 0)),
                "R": mirror(((1.55, -0.15, -0.25), (0.05, -0.2, -1), (-0.7, -0.4, 0)))},
        "hand": {"L": {"curl": 0.0, "spread": 0.8, "thumb": 0.0}, "R": {"curl": 0.4}},
        "expression": "happy",
    },
    "present": {   # the poster pose: robot's right arm sweeping out, palms up
        "rot": {"head": (6, -12, 14), "torso": (4, -8, 14)},
        "arm": {"R": ((-1.3, -0.35, -0.05), (-1, -0.45, -0.1), (0, 0, 1)),
                "L": ((1.25, -0.55, -0.35), (0.45, -0.85, -0.35), (0, 0, 1))},
        "hand_rot": {"R": (-15, 0, 0), "L": (-15, 0, 0)},
        "hand": {"L": {"curl": 0.25, "spread": 0.5}, "R": {"curl": 0.1, "spread": 0.6}},
        "expression": "smile",
    },
    "point": {
        "rot": {"head": (5, 0, -12), "torso": (2, 0, -10)},
        "arm": {"R": ((-1.25, -0.55, 0.25), (-0.25, -1, 0.2), (0, 0, -1)),
                "L": ((1.6, -0.2, -0.22), (0.05, -0.25, -1), (-0.6, -0.5, 0))},
        "hand": {"R": {"curl": 0.95, "thumb": 0.7, "finger_0": -0.95}, "L": {"curl": 0.4}},
        "expression": "wink",
    },
    "celebrate": {
        "rot": {"head": (-12, 0, 0), "torso": (-6, 0, 0)},
        "arm": {"L": ((1.45, -0.1, 0.75), (0.3, -0.05, 1), (-1, 0, 0)),
                "R": mirror(((1.45, -0.1, 0.75), (0.3, -0.05, 1), (-1, 0, 0)))},
        "hand": {"L": {"curl": 1.0, "thumb": 0.9}, "R": {"curl": 1.0, "thumb": 0.9}},
        "expression": "happy",
    },
    "think": {
        "rot": {"head": (-6, -12, -8), "torso": (3, 0, 0)},
        "arm": {"R": ((-0.62, -1.0, 0.12), (0.35, -0.2, 0.92), (0, 1, 0)),
                "L": ((0.95, -0.85, -0.55), (-0.9, -0.15, 0.15), (0, 0, 1))},
        "hand": {"R": {"curl": 0.75, "thumb": 0.4}, "L": {"curl": 0.6}},
        "expression": "talk",
    },
    "sad": {
        "rot": {"head": (18, 0, 0), "torso": (8, 0, 0)},
        "arm": {"L": ((1.35, 0.0, -0.35), (0, 0.15, -1), (-1, 0, 0)),
                "R": mirror(((1.35, 0.0, -0.35), (0, 0.15, -1), (-1, 0, 0)))},
        "hand": {"L": {"curl": 0.2}, "R": {"curl": 0.2}},
        "expression": "sad",
    },
    "surprised": {
        "rot": {"head": (-10, 0, 0), "torso": (-8, 0, 0)},
        "arm": {"L": ((1.6, -0.35, 0.35), (0.15, -0.25, 1), (0, -1, 0)),
                "R": mirror(((1.6, -0.35, 0.35), (0.15, -0.25, 1), (0, -1, 0)))},
        "hand": {"L": {"curl": 0.0, "spread": 1.0}, "R": {"curl": 0.0, "spread": 1.0}},
        "expression": "surprised",
    },
    "love": {
        "rot": {"head": (0, 12, 0), "torso": (0, 5, 0)},
        "arm": {"L": ((1.15, -0.75, -0.45), (-0.55, -0.35, 0.75), (-0.6, -0.2, -0.3)),
                "R": mirror(((1.15, -0.75, -0.45), (-0.55, -0.35, 0.75), (-0.6, -0.2, -0.3)))},
        "hand": {"L": {"curl": 0.5}, "R": {"curl": 0.5}},
        "expression": "love",
    },
}
POSED_BONES = ("torso", "head", "orb", "hand.L", "hand.R", "hand_ik.L", "hand_ik.R",
               "arm_ctrl.L", "arm_ctrl.R",
               "shoulder.L", "shoulder.R", "forearm.L", "forearm.R", "upper_arm.L", "upper_arm.R")
HAND_DEFAULTS = {"curl": 0.15, "spread": 0.2, "thumb": 0.2,
                 "finger_0": 0.0, "finger_1": 0.0, "finger_2": 0.0, "finger_3": 0.0}


def arm_control(rig, t):
    return f"arm_ctrl.{t}" if f"arm_ctrl.{t}" in rig.pose.bones else f"hand_ik.{t}"


def set_rot_world(pb, deg):
    r = pb.bone.matrix_local.to_3x3()
    rw = Euler([rad(a) for a in deg], "XYZ").to_matrix()
    pb.rotation_quaternion = (r.inverted() @ rw @ r).to_quaternion()


def set_loc_world(pb, vec):
    pb.location = pb.bone.matrix_local.to_3x3().inverted() @ Vector(vec)


def _frame(fwd, side):
    f = Vector(fwd).normalized()
    sd = (Vector(side) - f * f.dot(Vector(side))).normalized()
    return Matrix((f, sd, f.cross(sd))).transposed()


def place_arm(rig, t, spec):
    """Move the arm control so the forearm sits at spec = (top, direction, palm direction)."""
    top, direction, palm = spec
    fa = rig.data.bones[f"forearm.{t}"]
    rest_top, rest_dir = fa.head_local, (fa.tail_local - fa.head_local).normalized()
    rest_palm = rig.data.bones[f"hand.{t}"].matrix_local.to_3x3().col[2]
    rot_w = _frame(direction, palm) @ _frame(rest_dir, rest_palm).transposed()
    ctrl = rig.pose.bones[arm_control(rig, t)]
    if ctrl.name.startswith("arm_ctrl"):
        set_loc_world(ctrl, Vector(top) - rest_top)
        r = ctrl.bone.matrix_local.to_3x3()
        ctrl.rotation_quaternion = (r.inverted() @ rot_w @ r).to_quaternion()
    else:  # connected arm: drop the IK cube on the wrist this placement implies
        wrist = Vector(top) + Vector(direction).normalized() * (fa.tail_local - fa.head_local).length
        set_loc_world(ctrl, wrist - ctrl.bone.head_local)


def apply_pose(rig, name):
    pose = POSES[name]
    P = rig.pose.bones
    for b in POSED_BONES:
        if b in P:
            P[b].location = (0, 0, 0)
            P[b].rotation_quaternion = (1, 0, 0, 0)
    for b, deg in pose.get("rot", {}).items():
        set_rot_world(P[b], deg)
    for t, _ in SIDES:
        if t in pose.get("arm", {}):
            place_arm(rig, t, pose["arm"][t])
        hr = pose.get("hand_rot", {}).get(t)
        if hr:
            P[f"hand.{t}"].rotation_quaternion = Euler([rad(a) for a in hr], "XYZ").to_quaternion()
        vals = dict(HAND_DEFAULTS, **pose.get("hand", {}).get(t, {}))
        for k, v in vals.items():
            P[f"hand.{t}"][k] = v
    P["head"]["expression"] = EXPRESSIONS.index(pose.get("expression", "smile"))
    P["head"]["blink"] = 0.0
    rig.update_tag()
    bpy.context.view_layer.update()


def key_pose(rig, frame):
    P = rig.pose.bones
    for b in POSED_BONES:
        if b in P:
            P[b].keyframe_insert("location", frame=frame)
            P[b].keyframe_insert("rotation_quaternion", frame=frame)
    for t, _ in SIDES:
        for k in HAND_DEFAULTS:
            P[f"hand.{t}"].keyframe_insert(f'["{k}"]', frame=frame)
    P["head"].keyframe_insert('["expression"]', frame=frame)
    P["head"].keyframe_insert('["blink"]', frame=frame)


def action_fcurves(rig, action):
    if hasattr(action, "fcurves") and not hasattr(action, "slots"):
        return action.fcurves
    try:
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(action, rig.animation_data.action_slot)
        return cb.fcurves if cb else []
    except Exception:
        return getattr(action, "fcurves", [])


def make_pose_library(rig):
    rig.animation_data_create()
    for name in POSES:
        act = bpy.data.actions.get(f"Pose_{name}")
        if act:
            bpy.data.actions.remove(act)
        act = bpy.data.actions.new(f"Pose_{name}")
        act.use_fake_user = True
        rig.animation_data.action = act
        apply_pose(rig, name)
        key_pose(rig, 1)
        try:
            act.asset_mark()
            act.asset_data.description = f"Ooredoo robot pose: {name}"
        except Exception:
            pass
    rig.animation_data.action = None


def make_demo(rig):
    act = bpy.data.actions.get("Robot_Demo")
    if act:
        bpy.data.actions.remove(act)
    act = bpy.data.actions.new("Robot_Demo")
    act.use_fake_user = True
    rig.animation_data.action = act
    seq = [(1, "idle"), (30, "idle"), (50, "wave"), (90, "wave"), (115, "present"), (145, "present"),
           (165, "celebrate"), (185, "celebrate"), (205, "think"), (225, "think"), (240, "idle")]
    for f, name in seq:
        apply_pose(rig, name)
        key_pose(rig, f)
    # wave the hand back and forth
    P = rig.pose.bones
    for i, f in enumerate(range(54, 90, 8)):
        apply_pose(rig, "wave")
        P["hand.L"].rotation_quaternion = Euler((0, 0, rad(30 if i % 2 else -30))).to_quaternion()
        P["hand.L"].keyframe_insert("rotation_quaternion", frame=f)
    # blinks
    for f in (20, 130, 200):
        for df, v in ((-1, 0.0), (0, 1.0), (3, 1.0), (4, 0.0)):
            P["head"]["blink"] = v
            P["head"].keyframe_insert('["blink"]', frame=f + df)
    for fc in action_fcurves(rig, act):
        if '"expression"' in fc.data_path or '"blink"' in fc.data_path:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
    scn = bpy.context.scene
    scn.frame_start, scn.frame_end = 1, 240
    scn.frame_set(1)


# ============================================================================ 6. UI panel
class ROBOT_OT_apply_pose(bpy.types.Operator):
    bl_idname = "robot.apply_pose"
    bl_label = "Apply Robot Pose"
    bl_options = {"REGISTER", "UNDO"}
    pose: bpy.props.StringProperty()
    key: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        rig = bpy.data.objects.get(RIG_NAME)
        if not rig:
            self.report({"ERROR"}, "Robot_Rig not found")
            return {"CANCELLED"}
        apply_pose(rig, self.pose)
        if self.key:
            key_pose(rig, context.scene.frame_current)
        return {"FINISHED"}


class ROBOT_PT_panel(bpy.types.Panel):
    bl_label = "Ooredoo Robot"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Robot"

    def draw(self, context):
        lay = self.layout
        rig = bpy.data.objects.get(RIG_NAME)
        if not rig:
            lay.label(text="Run ooredoo_5g_robot_rig.py")
            return
        P = rig.pose.bones
        lay.label(text="Poses (shift: key at current frame)")
        grid = lay.grid_flow(columns=3, align=True)
        for name in POSES:
            op = grid.operator("robot.apply_pose", text=name.title())
            op.pose = name
        row = lay.row()
        row.operator("robot.apply_pose", text="Key current pose").pose = "rest"
        row.enabled = False
        box = lay.box()
        box.label(text="Face  (" + ", ".join(f"{i}:{n}" for i, n in enumerate(EXPRESSIONS)) + ")")
        box.prop(P["head"], '["expression"]', text="Expression")
        box.prop(P["head"], '["blink"]', text="Blink")
        box = lay.box()
        box.label(text="Motion")
        for k in ("hover_amp", "ring_speed", "flame_flicker"):
            box.prop(P["root"], f'["{k}"]', text=k.replace("_", " ").title())
        for t, _ in SIDES:
            box = lay.box()
            box.label(text=f"Hand {t}")
            box.prop(P[arm_control(rig, t)], '["ik"]', text="Control / FK")
            for k in HAND_DEFAULTS:
                box.prop(P[f"hand.{t}"], f'["{k}"]', text=k.replace("_", " ").title())


def register_ui():
    for cls in (ROBOT_OT_apply_pose, ROBOT_PT_panel):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
        bpy.utils.register_class(cls)


# ============================================================================ 7. main
def build_rig():
    ensure_robot()
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    snap = remove_old_rig()
    connected = obj("Arm_Upper_L") is not None
    faces = build_faces()
    for f in faces:
        snap[f.name] = f.matrix_world.copy()
    root_coll = coll(ROBOT_COLL)
    rig_coll = coll("Robot_Rig", root_coll)
    shapes = build_widgets(rig_coll)
    rig, _ = build_armature(rig_coll, connected)
    style_bones(rig, shapes)
    parent_parts(rig, snap, connected)
    setup_controls(rig, faces, connected)
    make_pose_library(rig)
    make_demo(rig)
    return rig


def render_poses(rig, out_dir, res, samples):
    scn = bpy.context.scene
    scn.render.resolution_percentage = res
    scn.cycles.samples = samples
    act = rig.animation_data.action
    rig.animation_data.action = None
    os.makedirs(out_dir, exist_ok=True)
    for name in POSES:
        apply_pose(rig, name)
        scn.render.filepath = os.path.join(out_dir, f"pose_{name}.png")
        bpy.ops.render.render(write_still=True)
    rig.animation_data.action = act


def main():
    args = get_args()
    rig = build_rig()
    if not bpy.app.background:
        register_ui()
    if args["render-poses"]:
        render_poses(rig, args["render-poses"], int(args["res"]), int(args["samples"]))
    if args["save"]:
        bpy.ops.wm.save_as_mainfile(filepath=args["save"])
    print("Robot rig ready:", len(rig.pose.bones), "bones")


if __name__ == "__main__":
    main()
