"""Blender side of the "town" style: builds one 3D shot from a JSON spec and renders it.

Run by engine/town.py, never by hand:
    blender -b --factory-startup -P kit.py -- <job.json>

job.json = {"out": "<dir for PNG frames>", "seconds": 3.4, "fps": 30, "width": 1080, "height": 1920,
            "cast": {<id>: {look}}, "shot": {<shot spec>}, "samples": 24, "still": null|<seconds>}

Everything is built from primitives: blocky 15-part characters (head, torso, two-part arms and legs
with hands and feet), a studded baseplate town, a sun with real shadows. The look is our own
blocky-toy style; no game's assets, logos or textures are used.

Units: one stud = 1. A character stands 5.2 tall.
"""
import json
import math
import os
import random
import sys

import bpy
from mathutils import Euler, Vector

args = sys.argv[sys.argv.index("--") + 1:]
JOB = json.loads(open(args[0], encoding="utf-8").read())
SHOT = JOB["shot"]
FPS = JOB.get("fps", 30)
SECONDS = float(JOB["seconds"])
NFRAMES = max(1, round(SECONDS * FPS))
RNG = random.Random(SHOT.get("seed", 7))
SUN_DIR, SUN_EL = Vector((1, 0, 0)), 0.6
SAMPLES_CAM = []  # (camera, target) along the shot, to clear what stands between them

# ---------------------------------------------------------------- helpers

def hex_rgb(h, a=1.0):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    # sRGB -> linear, so colours match the hex the script gives
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return (*lin, a)


_MATS = {}


def mat(color, rough=0.45, emit=None, studs=False, alpha=1.0, name=None):
    key = (color, rough, emit, studs, alpha, name)
    if key in _MATS:
        return _MATS[key]
    m = bpy.data.materials.new(name or f"m{len(_MATS)}")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = hex_rgb(color)
    bsdf.inputs["Roughness"].default_value = rough
    if emit:
        bsdf.inputs["Emission Color"].default_value = hex_rgb(emit[0])
        bsdf.inputs["Emission Strength"].default_value = emit[1]
    if alpha < 1:
        bsdf.inputs["Alpha"].default_value = alpha
        try:
            m.surface_render_method = "BLENDED"
        except (AttributeError, TypeError):
            m.blend_method = "BLEND"
    if studs:
        # round studs on a 1-unit grid, as a bump: the toy-baseplate look
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs[0])
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        for i, ax in enumerate("XY"):
            fr = nt.nodes.new("ShaderNodeMath"); fr.operation = "FRACT"
            nt.links.new(sep.outputs[ax], fr.inputs[0])
            sub = nt.nodes.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.inputs[1].default_value = 0.5
            nt.links.new(fr.outputs[0], sub.inputs[0])
            nt.links.new(sub.outputs[0], comb.inputs[i])
        ln = nt.nodes.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"
        nt.links.new(comb.outputs[0], ln.inputs[0])
        ramp = nt.nodes.new("ShaderNodeMapRange")
        ramp.inputs["From Min"].default_value = 0.30
        ramp.inputs["From Max"].default_value = 0.26
        nt.links.new(ln.outputs["Value"], ramp.inputs["Value"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.35
        bump.inputs["Distance"].default_value = 0.08
        nt.links.new(ramp.outputs["Result"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _MATS[key] = m
    return m


def caster_mat():
    """Unseen by the camera, yet it blocks the light: the shadow of something that is not there.
    (Hiding the object from the camera would also drop its shadow in EEVEE.)"""
    if "caster" in _MATS:
        return _MATS["caster"]
    m = bpy.data.materials.new("caster")
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(n)
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    lp = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(dif.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        m.surface_render_method = "DITHERED"
    except (AttributeError, TypeError):
        pass
    _MATS["caster"] = m
    return m


def box(name, size, loc=(0, 0, 0), color="#999999", bevel=0.08, parent=None, origin=(0, 0, 0), **mk):
    """A cube of `size` whose pivot sits at `origin` (relative to its centre), placed at `loc`."""
    sx, sy, sz = size
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.active_object
    o.name = name
    me = o.data
    for v in me.vertices:
        v.co = Vector((v.co.x * sx - origin[0], v.co.y * sy - origin[1], v.co.z * sz - origin[2]))
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 3
        b.limit_method = "NONE"
    me.materials.append(mat(color, **mk))
    for p in me.polygons:
        p.use_smooth = True
    if parent:
        o.parent = parent
    o.location = loc
    return o


def empty(name, loc=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    o.empty_display_size = 0.3
    if parent:
        o.parent = parent
    o.location = loc
    return o


def ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- characters

DEFAULT_LOOK = {"skin": "#f2c84b", "shirt": "#2f6fd6", "pants": "#2c3e66", "shoes": "#222222",
                "hair": "#3a2716", "hair_style": "short", "face": "smile", "hat": None}


def face(head, kind, eyes_color="#111111", glow=None):
    """Eyes and mouth as thin dark blocks on the front (-Y) of the head."""
    m = {"emit": (glow, 3.5)} if glow else {}
    col = glow or eyes_color
    y = -0.61
    if kind in ("scared", "shock"):
        for sx in (-0.24, 0.24):
            box("eye", (0.2, 0.04, 0.26), (sx, y, 0.08), col, bevel=0.05, parent=head, rough=0.3, **m)
        box("mouth", (0.22, 0.04, 0.2), (0, y, -0.26), "#111111", bevel=0.06, parent=head)
    elif kind == "angry":
        for sx, r in ((-0.24, -0.35), (0.24, 0.35)):
            box("eye", (0.2, 0.04, 0.12), (sx, y, 0.06), col, bevel=0.03, parent=head, **m)
            b = box("brow", (0.28, 0.04, 0.06), (sx, y, 0.22), "#111111", bevel=0.02, parent=head)
            b.rotation_euler = (0, r, 0)
        box("mouth", (0.36, 0.04, 0.06), (0, y, -0.24), "#111111", bevel=0.02, parent=head)
    elif kind == "blank":
        for sx in (-0.24, 0.24):
            box("eye", (0.14, 0.04, 0.14), (sx, y, 0.08), col, bevel=0.06, parent=head, **m)
    else:  # smile / neutral / sad
        for sx in (-0.24, 0.24):
            box("eye", (0.13, 0.04, 0.22), (sx, y, 0.1), col, bevel=0.06, parent=head, **m)
        if kind == "smile":
            for i, (mx, mz, r) in enumerate(((-0.17, -0.2, 0.5), (0, -0.27, 0), (0.17, -0.2, -0.5))):
                b = box("mouth", (0.16 if i != 1 else 0.2, 0.04, 0.06), (mx, y, mz), "#111111", bevel=0.02, parent=head)
                b.rotation_euler = (0, r, 0)
        elif kind == "sad":
            for i, (mx, mz, r) in enumerate(((-0.17, -0.27, -0.5), (0, -0.21, 0), (0.17, -0.27, 0.5))):
                b = box("mouth", (0.16 if i != 1 else 0.2, 0.04, 0.06), (mx, y, mz), "#111111", bevel=0.02, parent=head)
                b.rotation_euler = (0, r, 0)
        else:
            box("mouth", (0.3, 0.04, 0.06), (0, y, -0.24), "#111111", bevel=0.02, parent=head)


def hair(head, look):
    st, c = look.get("hair_style") or "short", look.get("hair") or "#3a2716"
    if st == "none":
        return
    box("hair", (1.3, 1.3, 0.34), (0, 0.04, 0.55), c, bevel=0.12, parent=head)
    if st in ("short", "spiky"):
        box("hair_back", (1.3, 0.3, 0.9), (0, 0.56, 0.2), c, bevel=0.1, parent=head)
        if st == "spiky":
            for i in range(-2, 3):
                s = box("spike", (0.26, 0.5, 0.36), (i * 0.24, -0.2 + abs(i) * 0.1, 0.78), c, bevel=0.06, parent=head)
                s.rotation_euler = (0.5, i * 0.2, 0)
    elif st == "long":
        box("hair_back", (1.34, 0.34, 1.7), (0, 0.56, -0.2), c, bevel=0.12, parent=head)
        for sx in (-0.62, 0.62):
            box("hair_side", (0.16, 0.9, 1.2), (sx, 0.18, -0.06), c, bevel=0.06, parent=head)
    elif st == "bun":
        box("hair_back", (1.3, 0.3, 0.9), (0, 0.56, 0.2), c, bevel=0.1, parent=head)
        box("bun", (0.6, 0.6, 0.6), (0, 0.5, 0.95), c, bevel=0.2, parent=head)
    if look.get("hat") == "cap":
        hc = look.get("hat_color", "#d23a3a")
        box("cap", (1.36, 1.36, 0.36), (0, 0.04, 0.68), hc, bevel=0.12, parent=head)
        box("brim", (1.2, 0.7, 0.1), (0, -0.85, 0.56), hc, bevel=0.04, parent=head)


class Rig:
    """A blocky character: root at its feet, every joint an empty that the poses rotate."""

    def __init__(self, cid, look, shadow_of=None, glow_eyes=None):
        L = {**DEFAULT_LOOK, **(look or {})}
        self.id, self.look = cid, L
        dark = shadow_of is not None
        k = dict(alpha=0.93, rough=1.0) if dark else {}
        skin = "#050505" if dark else L["skin"]
        shirt = "#050505" if dark else L["shirt"]
        pants = "#050505" if dark else L["pants"]
        shoes = "#050505" if dark else L["shoes"]
        self.root = empty(f"{cid}_root")
        self.hip = empty(f"{cid}_hip", (0, 0, 2.1), self.root)
        self.torso = box(f"{cid}_torso", (2, 1, 2.1), (0, 0, 0), shirt, parent=self.hip, origin=(0, 0, -1.05), **k)
        self.neck = empty(f"{cid}_neck", (0, 0, 2.1), self.hip)
        self.head = box(f"{cid}_head", (1.25, 1.2, 1.2), (0, 0, 0.68), skin, bevel=0.26, parent=self.neck, **k)
        if not dark:
            face(self.head, L["face"], glow=L.get("glow"))
            hair(self.head, L)
            if L.get("logo"):
                box("logo", (0.8, 0.04, 0.8), (0, -0.52, 1.1), L["logo"], bevel=0.05, parent=self.torso)
        elif glow_eyes:
            face(self.head, "blank", glow=glow_eyes)
        self.sh, self.el, self.hp, self.kn = {}, {}, {}, {}
        for side, sx in (("L", -1.5), ("R", 1.5)):
            s = empty(f"{cid}_sh{side}", (sx, 0, 1.85), self.hip)
            box(f"{cid}_uarm{side}", (0.96, 0.96, 1.0), (0, 0, 0), shirt, parent=s, origin=(0, 0, 0.42), **k)
            e = empty(f"{cid}_el{side}", (0, 0, -0.95), s)
            box(f"{cid}_larm{side}", (0.92, 0.92, 0.75), (0, 0, 0), shirt, parent=e, origin=(0, 0, 0.35), **k)
            box(f"{cid}_hand{side}", (0.9, 0.9, 0.42), (0, 0, -0.85), skin, bevel=0.14, parent=e, **k)
            h = empty(f"{cid}_hp{side}", (sx / 3, 0, 0.02), self.hip)
            box(f"{cid}_uleg{side}", (0.98, 0.98, 1.1), (0, 0, 0), pants, parent=h, origin=(0, 0, 0.53), **k)
            kn = empty(f"{cid}_kn{side}", (0, 0, -1.08), h)
            box(f"{cid}_lleg{side}", (0.96, 0.96, 0.78), (0, 0, 0), pants, parent=kn, origin=(0, 0, 0.37), **k)
            box(f"{cid}_foot{side}", (0.98, 1.1, 0.26), (0, -0.06, -0.86), shoes, bevel=0.08, parent=kn, **k)
            self.sh[side], self.el[side], self.hp[side], self.kn[side] = s, e, h, kn
        self.joints = [self.root, self.hip, self.neck, *self.sh.values(), *self.el.values(), *self.hp.values(), *self.kn.values()]
        self.meshes = [o for o in bpy.data.objects if o.type == "MESH" and self._under(o)]

    def _under(self, o):
        while o:
            if o == self.root:
                return True
            o = o.parent
        return False

    def cast_shadow(self, on):
        for o in self.meshes:
            try:
                o.visible_shadow = on
            except AttributeError:
                pass

    def key(self, f):
        for j in self.joints:
            j.keyframe_insert("rotation_euler", frame=f)
        self.root.keyframe_insert("location", frame=f)
        self.root.keyframe_insert("scale", frame=f)
        self.hip.keyframe_insert("location", frame=f)

    def reset(self):
        for j in self.joints[1:]:
            j.rotation_euler = (0, 0, 0)
        self.hip.location = (0, 0, 2.1)


# ---------------------------------------------------------------- poses

R = math.radians


def pose(rig, act, t, life):
    """Set rig's joints for action `act` at time t (seconds). life: 0..1 through the shot."""
    rig.reset()
    sh, el, hp, kn = rig.sh, rig.el, rig.hp, rig.kn
    breathe = math.sin(t * 2.2) * 0.04
    rig.hip.location.z = 2.1 + breathe
    sh["L"].rotation_euler.y = R(4)
    sh["R"].rotation_euler.y = R(-4)
    if act in ("walk", "run", "sneak"):
        hz, amp, lean = {"walk": (1.8, 32, 2), "run": (2.8, 58, 12), "sneak": (1.2, 18, 18)}[act]
        s = math.sin(t * hz * 2 * math.pi)
        hp["L"].rotation_euler.x = R(amp * s)
        hp["R"].rotation_euler.x = R(-amp * s)
        kn["L"].rotation_euler.x = R(-max(0, -s) * amp * 1.1)
        kn["R"].rotation_euler.x = R(-max(0, s) * amp * 1.1)
        sh["L"].rotation_euler.x = R(-amp * 0.85 * s)
        sh["R"].rotation_euler.x = R(amp * 0.85 * s)
        el["L"].rotation_euler.x = R(-20 - (25 if act == "run" else 0))
        el["R"].rotation_euler.x = R(-20 - (25 if act == "run" else 0))
        rig.hip.rotation_euler.x = R(-lean)
        rig.hip.location.z = 2.1 - (0.25 if act == "sneak" else 0) + abs(math.cos(t * hz * 2 * math.pi)) * (0.22 if act == "run" else 0.1)
    elif act == "idle":
        sh["L"].rotation_euler.x = R(math.sin(t * 1.3) * 4)
        sh["R"].rotation_euler.x = R(-math.sin(t * 1.3) * 4)
        rig.neck.rotation_euler.z = R(math.sin(t * 0.7) * 8)
    elif act == "talk":
        sh["R"].rotation_euler.x = R(-35 + math.sin(t * 5) * 12)
        el["R"].rotation_euler.x = R(-40)
        sh["L"].rotation_euler.x = R(-10 + math.sin(t * 4 + 1) * 6)
        rig.neck.rotation_euler.x = R(math.sin(t * 6) * 5)
    elif act == "wave":
        sh["R"].rotation_euler.y = R(-150)
        el["R"].rotation_euler.y = R(math.sin(t * 9) * 30)
    elif act == "point":
        sh["R"].rotation_euler.x = R(-88 * ease(t * 3))
        rig.neck.rotation_euler.z = R(-6)
    elif act == "scared":
        k = ease(t * 4)
        sh["L"].rotation_euler.x = R(-130 * k); el["L"].rotation_euler.x = R(-70 * k)
        sh["R"].rotation_euler.x = R(-130 * k); el["R"].rotation_euler.x = R(-70 * k)
        sh["L"].rotation_euler.y = R(30 * k); sh["R"].rotation_euler.y = R(-30 * k)
        rig.hip.rotation_euler.x = R(8 * k)
        rig.hip.location.z = 2.1 - 0.3 * k + math.sin(t * 40) * 0.03
        hp["L"].rotation_euler.x = R(15 * k); kn["L"].rotation_euler.x = R(-30 * k)
        hp["R"].rotation_euler.x = R(15 * k); kn["R"].rotation_euler.x = R(-30 * k)
    elif act == "look_down":
        rig.neck.rotation_euler.x = R(-28)
        sh["L"].rotation_euler.x = R(-5); sh["R"].rotation_euler.x = R(-5)
    elif act == "look_back":
        rig.neck.rotation_euler.z = R(70 * ease(t * 2.5))
        rig.hip.rotation_euler.z = R(25 * ease(t * 2.5))
    elif act == "shrug":
        k = ease(t * 3)
        for s, sg in (("L", 1), ("R", -1)):
            sh[s].rotation_euler.y = R(sg * 35 * k); el[s].rotation_euler.x = R(-80 * k)
        rig.neck.rotation_euler.y = R(10 * k)
    elif act == "jump":
        ph = (t * 1.3) % 1.0
        h = max(0.0, math.sin(ph * math.pi)) * 3.0
        rig.hip.location.z = 2.1 + h
        sh["L"].rotation_euler.y = R(60 * (h / 3)); sh["R"].rotation_euler.y = R(-60 * (h / 3))
        kn["L"].rotation_euler.x = R(-40 * (h / 3)); kn["R"].rotation_euler.x = R(-40 * (h / 3))
    elif act == "fall":
        k = ease(t * 1.8)
        rig.hip.rotation_euler.x = R(85 * k)
        rig.hip.location.z = 2.1 - 1.55 * k
        sh["L"].rotation_euler.y = R(70 * k); sh["R"].rotation_euler.y = R(-70 * k)
    elif act == "sit":
        rig.hip.location.z = 1.15
        hp["L"].rotation_euler.x = R(85); hp["R"].rotation_euler.x = R(85)
        kn["L"].rotation_euler.x = R(-85); kn["R"].rotation_euler.x = R(-85)
    elif act == "reach":  # arms forward, slow: a zombie-like grab
        k = ease(t * 1.5)
        sh["L"].rotation_euler.x = R(-90 * k); sh["R"].rotation_euler.x = R(-90 * k)
        rig.neck.rotation_euler.x = R(-8 * k)
    elif act == "cheer":
        for s, sg in (("L", 1), ("R", -1)):
            sh[s].rotation_euler.y = R(sg * (150 + math.sin(t * 10) * 12))
        rig.hip.location.z = 2.1 + abs(math.sin(t * 5)) * 0.6
    elif act == "freeze":
        pass


# ---------------------------------------------------------------- sets

GROUND_Z = 0.0


def ground(color, size=400):
    box("baseplate", (size, size, 1), (0, 0, -0.5), color, bevel=0, studs=True, rough=0.6)


def house(x, y, w, d, h, wall, roof, face_dir, lit=False):
    """A blocky house whose front faces face_dir (+1: towards +X, -1: towards -X)."""
    g = empty("house", (x, y, 0))
    box("walls", (w, d, h), (0, 0, h / 2), wall, bevel=0.1, parent=g)
    box("roof", (w + 1.2, d + 1.2, 1.2), (0, 0, h + 0.6), roof, bevel=0.15, parent=g)
    box("roof2", (w * 0.7, d * 0.7, 1.4), (0, 0, h + 1.8), roof, bevel=0.15, parent=g)
    fx = face_dir * (w / 2 + 0.05)
    box("door", (0.3, 2.4, 4.4), (fx, 0, 2.2), "#6b4226", bevel=0.05, parent=g)
    glow = ("#ffd889", 3.5) if lit else None
    for wy in (-d / 3.2, d / 3.2):
        for wz in ([h * 0.62] if h < 12 else [h * 0.35, h * 0.75]):
            box("window", (0.3, 2.2, 2.2), (fx, wy, wz), "#ffe6a3" if lit else "#9fd3ff",
                bevel=0.04, parent=g, rough=0.1, emit=glow)
    return g


def tree(x, y, s=1.0, leaf="#3f9b3a"):
    box("trunk", (1.2 * s, 1.2 * s, 4 * s), (x, y, 2 * s), "#7a4b2a", bevel=0.1)
    box("leaves", (5 * s, 5 * s, 4 * s), (x, y, 5.5 * s), leaf, bevel=0.3)
    box("leaves2", (3.4 * s, 3.4 * s, 2.4 * s), (x, y, 8.4 * s), leaf, bevel=0.3)


def lamp(x, y, night):
    box("post", (0.5, 0.5, 9), (x, y, 4.5), "#3b3f46", bevel=0.05)
    box("lamp", (1.4, 1.4, 1.0), (x, y, 9.4), "#fff3c4", bevel=0.1,
        emit=("#ffe6a0", 8.0) if night else None)
    if night:
        bpy.ops.object.light_add(type="POINT", location=(x, y, 8.6))
        L = bpy.context.active_object
        L.data.energy = 2500
        L.data.color = (1.0, 0.82, 0.55)
        L.data.shadow_soft_size = 0.8


def build_set(name, night):
    pal_walls = ["#e9e2d0", "#f0b8a0", "#a8d0e6", "#f5e08a", "#c9b2e8", "#b8e0b0", "#f2f2f2"]
    pal_roof = ["#b8433a", "#3a5f9e", "#4a4a4a", "#8a5a2b", "#2f7a4a"]
    if name in ("street", "town"):
        ground("#4f9e3c")
        box("road", (12, 400, 0.2), (0, 0, 0.1), "#62666e", bevel=0, rough=0.8)
        for sx in (-1, 1):
            box("walk", (4, 400, 0.4), (sx * 8, 0, 0.2), "#b9bcc2", bevel=0, studs=True)
        for i in range(-12, 13):
            box("dash", (0.5, 3, 0.05), (0, i * 8, 0.22), "#f4d03f", bevel=0)
        for i in range(-6, 7):
            y = i * 18 + RNG.uniform(-2, 2)
            for side in (-1, 1):
                w, d, h = RNG.uniform(10, 14), RNG.uniform(10, 14), RNG.choice([8, 9, 10, 14, 16])
                house(side * (10 + 2 + w / 2 + 1), y, w, d, h, RNG.choice(pal_walls), RNG.choice(pal_roof),
                      -side, lit=night)
                if RNG.random() < 0.6:
                    tree(side * 11.2, y + 9, 0.8)
            if i % 2 == 0:
                lamp(-7, y + 4, night)
                lamp(7, y - 5, night)
    elif name == "plaza":
        ground("#4f9e3c")
        box("square", (60, 60, 0.3), (0, 0, 0.15), "#c9c3b5", bevel=0, studs=True)
        box("fountain", (10, 10, 1.6), (0, 24, 0.8), "#9aa3ad", bevel=0.2)
        box("water", (8.6, 8.6, 0.2), (0, 24, 1.55), "#4aa8e0", bevel=0, rough=0.05)
        box("pillar", (2, 2, 4.5), (0, 24, 2.2), "#9aa3ad", bevel=0.2)
        for a in range(8):
            ang = a / 8 * 2 * math.pi
            x, y = math.cos(ang) * 40, math.sin(ang) * 40
            house(x, y, 12, 12, RNG.choice([9, 12, 16]), RNG.choice(pal_walls), RNG.choice(pal_roof),
                  -1 if x > 0 else 1, lit=night)
        for a in range(6):
            ang = a / 6 * 2 * math.pi + 0.3
            tree(math.cos(ang) * 22, math.sin(ang) * 22, 0.8)
            lamp(math.cos(ang + 0.5) * 18, math.sin(ang + 0.5) * 18, night)
    elif name == "room":
        box("floor", (30, 30, 0.4), (0, 0, -0.2), "#b9875a", bevel=0, studs=False, rough=0.5)
        box("wall_b", (30, 0.8, 16), (0, 12, 8), "#e9e2d0", bevel=0)
        box("wall_l", (0.8, 30, 16), (-12, 0, 8), "#dcd3bd", bevel=0)
        box("window", (0.3, 6, 5), (-11.5, 2, 9), "#9fd3ff" if not night else "#1b2440", bevel=0.05,
            emit=None if night else ("#cfe9ff", 1.5))
        box("bed", (8, 5, 1.6), (6, 8, 0.8), "#f2f2f2", bevel=0.2)
        box("blanket", (5.6, 5.1, 0.4), (7.2, 8, 1.7), "#3a6ec2", bevel=0.15)
        box("pillow", (1.8, 4, 0.6), (3, 8, 1.9), "#ffffff", bevel=0.2)
        box("desk", (5, 3, 3.2), (-8, 9, 1.6), "#8a5a2b", bevel=0.1)
        box("lampshade", (1.4, 1.4, 1.2), (-8, 9.4, 4.0), "#ffe9a8", bevel=0.2,
            emit=("#ffe0a0", 5.0) if night else None)
        bpy.ops.object.light_add(type="POINT", location=(0, 0, 12))
        L = bpy.context.active_object
        L.data.energy = 1500 if night else 3000
        L.data.color = (1, 0.86, 0.68) if night else (1, 0.97, 0.92)
        L.data.shadow_soft_size = 2
    elif name == "void":
        ground("#2a2f36")


def world(time_of_day):
    sky = {"day": ("#8cc8ff", "#e6f4ff", 0.7), "dusk": ("#ff9a62", "#ffd0a0", 0.5),
           "night": ("#0b1430", "#2a3c78", 0.6)}[time_of_day]
    w = bpy.data.worlds.new("sky")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Window"], sep.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = hex_rgb(sky[1])
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = hex_rgb(sky[0])
    nt.links.new(sep.outputs["Y"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = sky[2]
    return sky


def sun(time_of_day, az, el):
    bpy.ops.object.light_add(type="SUN")
    s = bpy.context.active_object
    s.data.energy = {"day": 4.6, "dusk": 3.4, "night": 1.1}[time_of_day]
    s.data.color = {"day": (1, 0.96, 0.9), "dusk": (1, 0.7, 0.45), "night": (0.55, 0.65, 1.0)}[time_of_day]
    s.data.angle = math.radians(1.5)
    # light travels along the sun's -Z: point it from (az, el) down at the ground
    s.rotation_euler = Euler((math.radians(90 - el), 0, math.radians(az + 90)), "XYZ")
    d = s.matrix_world.to_quaternion() @ Vector((0, 0, -1))
    return Vector((d.x, d.y, 0)).normalized(), math.radians(el)


# ---------------------------------------------------------------- scene

def setup_render():
    sc = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            continue
    sc.render.resolution_x = JOB.get("width", 1080)
    sc.render.resolution_y = JOB.get("height", 1920)
    sc.render.resolution_percentage = 100
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = 1, NFRAMES
    sc.render.image_settings.file_format = "PNG"
    ee = sc.eevee
    for attr, val in (("taa_render_samples", JOB.get("samples", 24)), ("use_shadows", True),
                      ("use_raytracing", True), ("shadow_ray_count", 2), ("shadow_step_count", 8),
                      ("use_gtao", True), ("gtao_distance", 2.0)):
        try:
            setattr(ee, attr, val)
        except (AttributeError, TypeError):
            pass
    vs = sc.view_settings
    try:
        vs.view_transform = "AgX"
        vs.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    sc.render.film_transparent = False


def cast_path(c, t):
    """Where a cast member is at time t: walks from `at` to `to` at the action's speed."""
    a = Vector((*c.get("at", [0, 0]), 0))
    if "to" not in c:
        return a, None
    b = Vector((*c["to"], 0))
    dist = (b - a).length
    speed = c.get("speed") or {"walk": 4.2, "run": 10.0, "sneak": 2.4}.get(c.get("act"), 4.2)
    t0 = c.get("delay", 0)
    k = min(1.0, max(0.0, (t - t0) * speed / dist)) if dist else 1.0
    return a.lerp(b, k), (b - a).normalized() if dist else None


def heading(c, direction):
    if "face" in c:
        return math.radians(c["face"])
    if direction is not None:
        return math.atan2(direction.x, -direction.y)  # the rig's front is -Y
    return 0.0


CAM_DEFAULT_AZ = {"push": 25, "pull": 25, "orbit": -10, "dolly": 80, "low": 20, "top": 0, "follow": 180,
                  "static": 25, "close": 15, "crane": 30}


def sun_azimuth():
    """World azimuth for sun(). By default the sun sits behind the subject as the camera sees it
    ("sun": "back"), so shadows stretch towards the lens and read on screen; "front" lights faces and
    throws shadows away, "side" across. "sun_az" sets it outright."""
    if "sun_az" in SHOT:
        return SHOT["sun_az"]
    cs = SHOT.get("cam", {})
    tid = (cs.get("target") or "").removesuffix("_shadow")
    cast = {c["id"]: c for c in SHOT.get("cast", [])}
    c = cast.get(tid) or next(iter(cast.values()), None)
    yaw = 0.0
    if c and not cs.get("look_at"):
        _, d = cast_path(c, 0.0)
        yaw = math.degrees(heading(c, d))
    cam_az = yaw + cs.get("az", CAM_DEFAULT_AZ.get(cs.get("move", "push"), 25))
    off = {"back": 30, "side": 90, "front": 160}.get(SHOT.get("sun", "back"), 30)
    # sun() sends light towards (-cos az, -sin az); the camera sits at (sin A, -cos A) from its subject
    return cam_az + off + 90


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    setup_render()
    tod = SHOT.get("time", "day")
    world(tod)
    global SUN_DIR, SUN_EL
    sun_dir, sun_el = sun(tod, sun_azimuth(), SHOT.get("sun_el", 30))
    SUN_DIR, SUN_EL = sun_dir, sun_el
    build_set(SHOT.get("set", "street"), tod == "night")

    rigs = {}
    shadows = {}
    for c in SHOT.get("cast", []):
        look = JOB["cast"].get(c["id"], {})
        look = {**look, **c.get("look", {})}
        r = Rig(c["id"], look)
        rigs[c["id"]] = (r, c)
        sp = c.get("shadow")
        if sp:
            # its own shadow: an unseen copy casts the real sun shadow, so the shadow can do
            # something its owner does not; a dark figure (eyes optional) is the shadow standing up
            r.cast_shadow(False)
            caster = Rig(c["id"] + "_caster", look)
            cm = caster_mat()
            for o in ([] if os.environ.get("TOWN_SHOW_CASTER") else caster.meshes):
                o.data.materials.clear()
                o.data.materials.append(cm)
            fig = Rig(c["id"] + "_figure", look, shadow_of=r, glow_eyes=sp.get("eyes"))
            fig.cast_shadow(False)
            shadows[c["id"]] = (caster, fig, sp)

    for f in range(1, NFRAMES + 1):
        t = (f - 1) / FPS
        life = (f - 1) / max(1, NFRAMES - 1)
        for cid, (r, c) in rigs.items():
            pos, d = cast_path(c, t)
            moving = d is not None and (pos - Vector((*c["to"], 0))).length > 0.05
            act = c.get("act", "idle")
            if not moving and act in ("walk", "run", "sneak"):
                act = c.get("then", "idle")
            sink = c.get("sink")  # [[seconds, depth], ...]: sinks into the ground
            r.root.location = pos - Vector((0, 0, interp(sink, t) if sink else 0))
            r.root.rotation_euler = (0, 0, heading(c, d))
            pose(r, act, t, life)
            r.key(f)
            if cid in shadows:
                caster, fig, sp = shadows[cid]
                rise = sp.get("rise", 0)  # 0: a shadow on the ground .. 1: standing up as a dark figure
                if isinstance(rise, list):  # [[seconds, value], ...]
                    rise = interp(rise, t)
                at = sp.get("at")
                spos = Vector((*at, 0)) if at else (Vector((*c.get("at", [0, 0]), 0)) if sp.get("stay") else pos)
                sact = sp.get("act") or act
                caster.root.location = spos
                caster.root.rotation_euler = (0, 0, math.radians(sp["face"]) if "face" in sp else heading(c, d))
                caster.root.scale = (0.97, 0.97, 0.985) if rise < 0.02 else (0.001, 0.001, 0.001)
                pose(caster, sact, t + sp.get("offset", 0), life)
                caster.key(f)
                # the figure lies along the shadow (feet at the owner, head away from the sun) and stands up
                ang = math.atan2(sun_dir.x, -sun_dir.y)
                # standing up, it slides off the owner to where its head lay, and turns to face them
                fig.root.location = spos + SUN_DIR * (3.2 * rise) + Vector((0, 0, 0.02))
                fig.root.rotation_euler = Euler(((1 - rise) * math.radians(88), 0, ang + math.pi * (1 - rise)), "XYZ")
                fig.root.scale = (1, 1, 1) if rise >= 0.02 else (0.001, 0.001, 0.001)
                pose(fig, sp.get("figure_act", sact), t + sp.get("offset", 0), life)
                fig.key(f)

    camera(rigs)
    clear_view(rigs)
    sc = bpy.context.scene
    still = JOB.get("still")
    out = JOB["out"].rstrip("/\\")
    if still is not None:
        sc.frame_set(min(NFRAMES, max(1, round(still * FPS) + 1)))
        sc.render.filepath = out + ".png"
        bpy.ops.render.render(write_still=True)
    else:
        sc.render.filepath = out + "/f_####"
        bpy.ops.render.render(animation=True)


def interp(keys, t):
    keys = sorted(keys)
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * ease((t - t0) / (t1 - t0 or 1))
    return keys[-1][1]


def camera(rigs):
    cs = SHOT.get("cam", {})
    move = cs.get("move", "push")
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    bpy.context.scene.camera = cam
    cam.data.lens = cs.get("lens", 32)
    cam.data.clip_end = 1000
    # a soft light from the camera keeps faces readable, more so at dusk and night
    bpy.ops.object.light_add(type="AREA", location=(0, 1.5, 0))
    fill = bpy.context.active_object
    fill.parent = cam
    fill.data.size = 8
    fill.data.energy = {"day": 160, "dusk": 320, "night": 700}[SHOT.get("time", "day")] * cs.get("fill", 1)
    fill.data.color = (1, 0.93, 0.85) if SHOT.get("time") != "night" else (0.7, 0.8, 1.0)
    try:
        fill.data.use_shadow = False
    except AttributeError:
        pass
    tgt = empty("cam_target")
    tid = cs.get("target") or (next(iter(rigs)) if rigs else None)
    height = cs.get("height", 3.6)
    if move == "close":
        height = cs.get("height", 4.6)  # a face close-up looks at the head
    if cs.get("look_at"):
        base_target = lambda f: Vector((*cs["look_at"][:2], cs["look_at"][2] if len(cs["look_at"]) > 2 else height))
    elif tid and tid.endswith("_shadow") and tid[:-7] in rigs:
        # the middle of a cast member's shadow on the ground
        r, c = rigs[tid[:-7]]
        sp = c.get("shadow") or {}
        fixed = sp.get("at") or (c.get("at", [0, 0]) if sp.get("stay") else None)
        reach = SUN_DIR * (2.6 / max(0.25, math.tan(SUN_EL)))
        h0 = cs.get("height", 0.5)
        base_target = (lambda f: Vector((*fixed, 0)) + reach + Vector((0, 0, h0))) if fixed else             (lambda f: _loc(r.root, f) + reach + Vector((0, 0, h0)))
        height = h0
    elif tid and tid in rigs:
        r = rigs[tid][0]
        sink = rigs[tid][1].get("sink")  # the camera stays on the spot where they sink
        base_target = lambda f: _loc(r.root, f) + Vector((0, 0, height + (interp(sink, (f - 1) / FPS) if sink else 0)))
    else:
        base_target = lambda f: Vector((0, 0, height))
    tr = cam.constraints.new("TRACK_TO")
    tr.target = tgt
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"
    defaults = {"push": (25, 8, 16, 10), "pull": (25, 8, 9, 16), "orbit": (-10, 10, 13, 13),
                "dolly": (80, 6, 13, 13), "low": (20, -6, 11, 8), "top": (0, 70, 22, 18),
                "follow": (180, 12, 12, 12), "static": (25, 8, 13, 13), "close": (15, 4, 7, 5.5),
                "crane": (30, 2, 14, 18)}
    az0, el0, d0, d1 = defaults.get(move, defaults["push"])
    az0 = cs.get("az", az0)
    # azimuths are measured from the target's face: 0 = in front of it, 90 = its left side seen from... its right
    yaw0 = 0.0
    if tid in rigs and not cs.get("look_at"):
        yaw0 = math.degrees(_rot(rigs[tid][0].root, 1))
    elif tid and tid.endswith("_shadow") and tid[:-7] in rigs:
        yaw0 = math.degrees(_rot(rigs[tid[:-7]][0].root, 1))
    el0 = cs.get("el", el0)
    d0 = cs.get("dist", d0)
    d1 = cs.get("dist_to", d1 if "dist" not in cs else d0 * d1 / defaults.get(move, defaults["push"])[2])
    az1 = cs.get("az_to", az0 + {"orbit": 45, "dolly": -30, "crane": 15}.get(move, 6))
    el1 = cs.get("el_to", el0 + {"crane": 30, "low": 4}.get(move, 0))
    for f in range(1, NFRAMES + 1):
        k = ease((f - 1) / max(1, NFRAMES - 1)) if move != "static" else 0
        t = (f - 1) / FPS
        base = base_target(f)
        if move == "follow" and tid in rigs and not tid.endswith("_shadow"):
            r = rigs[tid][0]
            yaw = _rot(r.root, f)
            az = math.degrees(yaw) + az0
        else:
            az = yaw0 + az0 + (az1 - az0) * k
        el = el0 + (el1 - el0) * k
        d = d0 + (d1 - d0) * k
        a, e = math.radians(az - 90), math.radians(el)
        # azimuth 0 = in front of the target (the -Y side), positive = to its right
        off = Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))) * d
        shake = Vector((math.sin(t * 1.7), math.sin(t * 1.3 + 1), math.sin(t * 2.1 + 2))) * cs.get("shake", 0.06)
        loc = base + off + shake
        if SHOT.get("set", "street") in ("street", "town") and abs(loc.x) > 10.5:
            loc.x = math.copysign(10.5, loc.x)
        if SHOT.get("set") == "room":
            loc.x, loc.y, loc.z = max(-11, min(14, loc.x)), max(-14, min(11, loc.y)), min(15, loc.z)
        loc.z = max(0.6, loc.z)
        cam.location = loc
        SAMPLES_CAM.append((loc.copy(), base.copy()))
        tgt.location = base + shake * 0.5
        cam.keyframe_insert("location", frame=f)
        tgt.keyframe_insert("location", frame=f)
        if cs.get("lens_to"):
            cam.data.lens = cs.get("lens", 32) + (cs["lens_to"] - cs.get("lens", 32)) * k
            cam.data.keyframe_insert("lens", frame=f)


def _seg_hits_box(p0, p1, lo, hi):
    """Does the segment p0-p1 pass through the axis-aligned box lo-hi (slab test)?"""
    t0, t1 = 0.0, 1.0
    d = p1 - p0
    for i in range(3):
        if abs(d[i]) < 1e-9:
            if p0[i] < lo[i] or p0[i] > hi[i]:
                return False
            continue
        a, b = (lo[i] - p0[i]) / d[i], (hi[i] - p0[i]) / d[i]
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True


def clear_view(rigs):
    """Hide from the camera (but keep their shadows) set pieces between the camera and its subject:
    a lamp post or a wall in front of the lens would fill the frame."""
    keep = set()
    for r, c in rigs.values():
        keep |= {o.name for o in r.meshes}
    pts = SAMPLES_CAM[::max(1, len(SAMPLES_CAM) // 12)] + SAMPLES_CAM[-1:]
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or o.name in keep or o.name.startswith(("baseplate", "road", "walk", "dash", "square", "floor")):
            continue
        cs = [o.matrix_world @ Vector(v) for v in o.bound_box]
        lo = Vector((min(v.x for v in cs), min(v.y for v in cs), min(v.z for v in cs))) - Vector((0.4, 0.4, 0.4))
        hi = Vector((max(v.x for v in cs), max(v.y for v in cs), max(v.z for v in cs))) + Vector((0.4, 0.4, 0.4))
        for cam, tgt in pts:
            # stop short of the subject so the ground under it is never hidden
            end = cam.lerp(tgt, 0.9)
            near = Vector((max(lo.x - cam.x, 0, cam.x - hi.x), max(lo.y - cam.y, 0, cam.y - hi.y), max(lo.z - cam.z, 0, cam.z - hi.z))).length
            if _seg_hits_box(cam, end, lo, hi) or near < 4.0:
                # a house goes as a whole (walls, roof, door and windows)
                group = o.parent if o.parent and o.parent.type == "EMPTY" else o
                for ob in [group, *group.children_recursive]:
                    if ob.type == "MESH":
                        ob.visible_camera = False
                break


def _fc(o):
    ad = o.animation_data
    act = ad.action if ad else None
    if not act:
        return []
    try:
        return list(act.fcurves)
    except AttributeError:  # layered actions (Blender 4.4+)
        out = []
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    out += list(cb.fcurves)
        return out


def _loc(o, f):
    v = Vector(o.location)
    for fc in _fc(o):
        if fc.data_path == "location":
            v[fc.array_index] = fc.evaluate(f)
    return v


def _rot(o, f):
    for fc in _fc(o):
        if fc.data_path == "rotation_euler" and fc.array_index == 2:
            return fc.evaluate(f)
    return o.rotation_euler.z


main()
