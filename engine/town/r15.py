"""A Roblox-style R15 blocky body inside Blender, dressed in free catalog items that rbx.py prepared.

chars.build() hands over here when a look carries "rbx_manifest" (the manifest.json rbx.prepare wrote).
The body keeps the same joints as every other rig (hip, neck, sh/el/hp/kn L/R), so poses, cameras and
shadow tricks work unchanged.

Classic clothing template (585x559): each body part is unfolded around its front face.
Rig side "L" sits at -X, which is the character's own right (it faces -Y), so it wears the template's
right arm / right leg.
"""
import json

import bpy

from types import SimpleNamespace

from chars import accessories, eyes, face_parts, hair_parts, normalize

TW, TD, TH = 2.0, 1.0, 2.0      # torso
AW = 1.0                         # arm and leg thickness
LEG = 2.0
UPPER_ARM = 1.05                 # shoulder to elbow; the rest down to the fingertips is 0.95
UPPER_LEG = 1.05
HEAD_Z = 0.66                    # head centre above the neck
HEAD_SCALE = (0.96, 0.86, 0.95)  # our head box -> about the classic head's size
HEAD_BEVEL = 0.42                # the classic head is round at the top and the sides

# template rects (x, y, w, h): front, back, outer side, inner side, up, down.
# "out"/"in" for a limb; for the torso "r" is the character's right side, "l" its left
TORSO = {"front": (231, 74, 128, 128), "back": (427, 74, 128, 128), "r": (165, 74, 64, 128),
         "l": (361, 74, 64, 128), "up": (231, 8, 128, 64), "down": (231, 204, 128, 64)}
LIMB_R = {"front": (217, 355, 64, 128), "back": (85, 355, 64, 128), "r": (151, 355, 64, 128),
          "l": (19, 355, 64, 128), "up": (217, 289, 64, 64), "down": (217, 485, 64, 64)}
LIMB_L = {"front": (308, 355, 64, 128), "back": (440, 355, 64, 128), "l": (374, 355, 64, 128),
          "r": (506, 355, 64, 128), "up": (308, 289, 64, 64), "down": (308, 485, 64, 64)}
TEX_W, TEX_H = 585, 559

_IMG_MATS = {}


def img_mat(path, alpha=False, dark=False):
    key = (path, alpha, dark)
    if key in _IMG_MATS:
        return _IMG_MATS[key]
    m = bpy.data.materials.new("rbx")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 0.55
    if dark:
        bsdf.inputs["Base Color"].default_value = (0.0015, 0.0015, 0.0015, 1)
        bsdf.inputs["Roughness"].default_value = 1.0
    if path:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(path, check_existing=True)
        tex.interpolation = "Linear"
        if not dark:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha:
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
            try:
                m.surface_render_method = "DITHERED"
            except (AttributeError, TypeError):
                m.blend_method = "HASHED"
    if dark:
        bsdf.inputs["Alpha"].default_value = 0.93
        try:
            m.surface_render_method = "BLENDED"
        except (AttributeError, TypeError):
            m.blend_method = "BLEND"
    _IMG_MATS[key] = m
    return m


def _uv(rect, u, v):
    """u, v in 0..1 across a template rect (v down) -> Blender UV (v up)."""
    x, y, w, h = rect
    return ((x + u * w) / TEX_W, 1 - (y + v * h) / TEX_H)


def tbox(name, size, rects, v0, v1, material, parent, loc, top=True, bottom=True, bevel=0.035):
    """A box (pivot at its top centre) textured from template rects. v0..v1: the slice of the side
    faces this box shows (0 = the part's top, 1 = its bottom), so a limb can be split at a joint."""
    sx, sy, sz = size
    x0, x1, y0, y1, z0, z1 = -sx / 2, sx / 2, -sy / 2, sy / 2, -sz, 0.0
    faces = []  # (four corners, four (u, v)) corners counter-clockwise seen from outside
    # front (y0), seen from -Y: image right = +X, image down = -Z
    faces.append(([(x0, y0, z1), (x0, y0, z0), (x1, y0, z0), (x1, y0, z1)],
                  [_uv(rects["front"], 0, v0), _uv(rects["front"], 0, v1), _uv(rects["front"], 1, v1), _uv(rects["front"], 1, v0)]))
    # back (y1), seen from +Y: image right = -X
    faces.append(([(x1, y1, z1), (x1, y1, z0), (x0, y1, z0), (x0, y1, z1)],
                  [_uv(rects["back"], 0, v0), _uv(rects["back"], 0, v1), _uv(rects["back"], 1, v1), _uv(rects["back"], 1, v0)]))
    # the character's right side (x0), seen from -X: image right = -Y (towards the front)
    faces.append(([(x0, y1, z1), (x0, y1, z0), (x0, y0, z0), (x0, y0, z1)],
                  [_uv(rects["r"], 0, v0), _uv(rects["r"], 0, v1), _uv(rects["r"], 1, v1), _uv(rects["r"], 1, v0)]))
    # its left side (x1), seen from +X: image right = +Y (towards the back)
    faces.append(([(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)],
                  [_uv(rects["l"], 0, v0), _uv(rects["l"], 0, v1), _uv(rects["l"], 1, v1), _uv(rects["l"], 1, v0)]))
    # top: front edge at the image bottom; bottom: front edge at the image top
    up, dn = rects["up"] if top else rects["front"], rects["down"] if bottom else rects["front"]
    faces.append(([(x0, y1, z1), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1)],
                  [_uv(up, 0, 0), _uv(up, 0, 1), _uv(up, 1, 1), _uv(up, 1, 0)] if top else [_uv(up, 0, v0)] * 4))
    faces.append(([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)],
                  [_uv(dn, 0, 0), _uv(dn, 0, 1), _uv(dn, 1, 1), _uv(dn, 1, 0)] if bottom else [_uv(dn, 0, v1)] * 4))
    verts, polys, uvs = [], [], []
    for corners, uv in faces:
        polys.append(tuple(range(len(verts), len(verts) + 4)))
        verts += corners
        uvs += uv
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], polys)
    layer = me.uv_layers.new(name="UVMap")
    for li, loop in enumerate(me.loops):
        layer.data[li].uv = uvs[loop.vertex_index]
    me.materials.append(material)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 2
        b.limit_method = "NONE"
    o.parent = parent
    o.location = loc
    return o


def mesh_obj(name, data, material, parent):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in data["verts"]], [], [tuple(f) for f in data["faces"]])
    if data.get("uvs"):
        layer = me.uv_layers.new(name="UVMap")
        for li, loop in enumerate(me.loops):
            layer.data[li].uv = data["uvs"][loop.vertex_index]
    me.validate()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(material)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.parent = parent
    return o


def build(rig, cid, look, box, empty, dark=False, glow_eyes=None):
    man = json.load(open(look["rbx_manifest"], encoding="utf-8"))
    L = normalize(look)
    skin = "#050505" if dark else man["skin"]
    k = dict(alpha=0.93, rough=1.0) if dark else {}
    upper = img_mat(man["upper"], dark=dark)
    lower = img_mat(man["lower"], dark=dark)
    rig.hz = LEG
    rig.root = empty(f"{cid}_root")
    rig.hip = empty(f"{cid}_hip", (0, 0, LEG), rig.root)
    rig.torso = tbox(f"{cid}_torso", (TW, TD, TH), TORSO, 0, 1, upper, rig.hip, (0, 0, TH))
    rig.neck = empty(f"{cid}_neck", (0, 0, TH), rig.hip)
    rig.head = box(f"{cid}_head", (1.25, 1.2, 1.2), (0, 0, HEAD_Z), skin, bevel=HEAD_BEVEL, parent=rig.neck, **k)
    # Roblox's classic head is rounder and shallower than our box: hats and hair are made for it, so
    # shrink the box (face and drawn hair with it) and hang the catalog items off the neck instead
    rig.head.scale = HEAD_SCALE
    if not dark:
        face_parts(rig.head, L, box)
    elif glow_eyes:
        eyes(rig.head, "oval", "blank", glow_eyes, box)
    # what no downloadable free item covers is drawn from the look's own words:
    # roblox.draw lists "hair" and/or accessory kinds (cap, backpack, bow, ...)
    draw = set((look.get("roblox") or {}).get("draw", []))
    c = (lambda x: "#050505") if dark else (lambda x: x)
    if "hair" in draw:
        hair_parts(rig.head, L, box, c, k)
    drawn = [a for a in L["accessories"] if a["kind"] in draw]
    if drawn:
        base = empty(f"{cid}_torso_base", (0, 0, 0), rig.hip)  # chars.accessories expects the torso's bottom
        accessories(SimpleNamespace(head=rig.head, torso=base), {**L, "accessories": drawn}, box, c, k, TW, TD, TH)
    for a in man["accessories"]:
        data = json.load(open(a["mesh"], encoding="utf-8"))
        m = img_mat(a.get("texture"), alpha=True, dark=dark)
        if a["part"] == "head":
            o = mesh_obj(f"{cid}_acc{a['id']}", data, m, rig.neck)
            o.location = (0, 0, HEAD_Z)
        else:  # torso attachments are given from the torso centre
            o = mesh_obj(f"{cid}_acc{a['id']}", data, m, rig.torso)
            o.location = (0, 0, -TH / 2)
    rig.sh, rig.el, rig.hp, rig.kn = {}, {}, {}, {}
    fa = UPPER_ARM / 2.0
    fl = UPPER_LEG / 2.0
    for side, sg, rects in (("L", -1, LIMB_R), ("R", 1, LIMB_L)):
        s = empty(f"{cid}_sh{side}", (sg * (TW / 2 + AW / 2), 0, TH - 0.5), rig.hip)
        tbox(f"{cid}_uarm{side}", (AW, AW, UPPER_ARM), rects, 0, fa, upper, s, (0, 0, 0.5), bottom=False)
        e = empty(f"{cid}_el{side}", (0, 0, 0.5 - UPPER_ARM), s)
        tbox(f"{cid}_larm{side}", (AW * 0.98, AW * 0.98, 2.0 - UPPER_ARM), rects, fa, 1, upper, e, (0, 0, 0), top=False)
        h = empty(f"{cid}_hp{side}", (sg * TW / 4, 0, 0), rig.hip)
        tbox(f"{cid}_uleg{side}", (AW * 0.99, AW, UPPER_LEG), rects, 0, fl, lower, h, (0, 0, 0), bottom=False)
        kn = empty(f"{cid}_kn{side}", (0, 0, -UPPER_LEG), h)
        tbox(f"{cid}_lleg{side}", (AW * 0.97, AW * 0.98, LEG - UPPER_LEG), rects, fl, 1, lower, kn, (0, 0, 0), top=False)
        rig.sh[side], rig.el[side], rig.hp[side], rig.kn[side] = s, e, h, kn
