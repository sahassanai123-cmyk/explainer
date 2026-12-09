"""Blocky characters for the town style: the look vocabulary and the builder.

Imported by kit.py inside Blender (needs bpy through the `box`/`empty` helpers it is given) and,
for `normalize`, `signature` and `describe`, by plain Python (check.py, town.py), so the top of this
file must not import bpy.

A look (script.json "actors": {id: look}):
  name, role, personality, identity, special      words for the character sheet
  skin                                            hex colour
  build      normal | slim | broad | kid | tall | chubby
  hair       {style, color}   style: short spiky messy side_part fringe long ponytail pigtails bun bob
                                     afro curly mohawk buzz bald
  face       {eyes, brows, extras}  eyes: oval dot wide sleepy lashes tired
                                    brows: none thin thick angled
                                    extras: freckles blush mustache beard glasses round_glasses
                                            eye_bags bandaid scar
  expr       smile neutral sad scared angry blank      (the default expression; shots may change it)
  top        {kind, color, color2, pattern}   kind: tshirt hoodie jacket sweater shirt_tie dress tank
                                              pattern: none stripes
  bottom     {kind, color}                    kind: pants shorts skirt
  shoes      hex colour
  accessories [{kind, color}]  kind: cap beanie headphones backpack scarf bow glasses hood_up badge
  glow       glowing eye colour (a story moment, not identity)
Older flat looks (shirt, pants, hair (a colour), hair_style, face (an expression), hat) still work.
"""

BUILDS = {  # torso w, d, h; arm width; leg length scale; head scale
    "normal": (2.0, 1.0, 2.1, 0.96, 1.0, 1.0),
    "slim":   (1.7, 0.9, 2.1, 0.82, 1.06, 0.98),
    "broad":  (2.45, 1.2, 2.25, 1.12, 1.0, 1.04),
    "kid":    (1.8, 0.95, 1.6, 0.86, 0.72, 1.14),
    "tall":   (2.0, 1.0, 2.45, 0.96, 1.25, 1.0),
    "chubby": (2.45, 1.45, 2.0, 1.06, 0.88, 1.06),
}
HAIR_STYLES = ("short", "spiky", "messy", "side_part", "fringe", "long", "ponytail", "pigtails", "bun",
               "bob", "afro", "curly", "mohawk", "buzz", "bald")
EYES = ("oval", "dot", "wide", "sleepy", "lashes", "tired")
BROWS = ("none", "thin", "thick", "angled")
EXTRAS = ("freckles", "blush", "mustache", "beard", "glasses", "round_glasses", "eye_bags", "bandaid", "scar")
EXPRS = ("smile", "neutral", "sad", "scared", "angry", "blank")
TOPS = ("tshirt", "hoodie", "jacket", "sweater", "shirt_tie", "dress", "tank")
BOTTOMS = ("pants", "shorts", "skirt")
ACCESSORIES = ("cap", "beanie", "headphones", "backpack", "scarf", "bow", "glasses", "hood_up", "badge")
# what a shot may change about an actor ("look" in a cast entry): never their identity
SHOT_LOOK_KEYS = {"expr", "glow"}


def normalize(look):
    """Any look (old flat or new) -> the full new form with every field filled."""
    L = dict(look or {})
    hair = L.get("hair")
    if not isinstance(hair, dict):
        hair = {"style": L.get("hair_style", "short"), "color": hair or "#3a2716"}
    face = L.get("face")
    expr = L.get("expr")
    if not isinstance(face, dict):  # old looks used "face" for the expression
        expr = expr or face
        face = {}
    top = L.get("top") if isinstance(L.get("top"), dict) else {"kind": "sweater", "color": L.get("shirt", "#2f6fd6")}
    bottom = L.get("bottom") if isinstance(L.get("bottom"), dict) else {"kind": "pants", "color": L.get("pants", "#2c3e66")}
    acc = [a if isinstance(a, dict) else {"kind": a} for a in L.get("accessories", [])]
    if L.get("hat") == "cap" and not any(a["kind"] == "cap" for a in acc):
        acc.append({"kind": "cap", "color": L.get("hat_color", "#d23a3a")})
    out = {k: L[k] for k in ("name", "role", "personality", "identity", "special", "glow", "roblox", "rbx_manifest") if k in L}
    out.update({
        "skin": L.get("skin", "#f2c84b"),
        "build": L.get("build", "normal"),
        "hair": {"style": hair.get("style", "short"), "color": hair.get("color", "#3a2716")},
        "face": {"eyes": face.get("eyes", "oval"), "brows": face.get("brows", "none"),
                 "extras": list(face.get("extras", []))},
        "expr": expr or "smile",
        "top": {"kind": top.get("kind", "sweater"), "color": top.get("color", "#2f6fd6"),
                "color2": top.get("color2"), "pattern": top.get("pattern", "none")},
        "bottom": {"kind": bottom.get("kind", "pants"), "color": bottom.get("color", "#2c3e66")},
        "shoes": L.get("shoes", "#222222"),
        "accessories": acc,
    })
    return out


def problems(look):
    """Words outside the vocabulary (for check.py)."""
    L, out = normalize(look), []
    def bad(what, v, allowed):
        if v not in allowed:
            out.append(f"{what} {v!r}; use one of {', '.join(allowed)}")
    bad("build", L["build"], BUILDS)
    bad("hair style", L["hair"]["style"], HAIR_STYLES)
    bad("eyes", L["face"]["eyes"], EYES)
    bad("brows", L["face"]["brows"], BROWS)
    for e in L["face"]["extras"]:
        bad("face extra", e, EXTRAS)
    bad("expr", L["expr"], EXPRS)
    bad("top", L["top"]["kind"], TOPS)
    bad("bottom", L["bottom"]["kind"], BOTTOMS)
    for a in L["accessories"]:
        bad("accessory", a["kind"], ACCESSORIES)
    return out


def signature(look):
    """The parts of a look that make it a different character (colours aside)."""
    L = normalize(look)
    return {
        "build": L["build"], "hair": L["hair"]["style"], "eyes": L["face"]["eyes"], "brows": L["face"]["brows"],
        "extras": tuple(sorted(L["face"]["extras"])), "top": L["top"]["kind"] + ("+stripes" if L["top"]["pattern"] == "stripes" else ""),
        "bottom": L["bottom"]["kind"], "acc": tuple(sorted(a["kind"] for a in L["accessories"])),
    }


def shape_difference(a, b):
    """How many shape features (not colours) two looks differ in."""
    sa, sb = signature(a), signature(b)
    return sum(sa[k] != sb[k] for k in sa)


def describe(look):
    """The character sheet's lines (English field names, the user's own words for the story parts)."""
    L = normalize(look)
    acc = ", ".join(f"{a['kind']}{' ' + a['color'] if a.get('color') else ''}" for a in L["accessories"]) or "none"
    top = L["top"]
    return [
        ("Build", L["build"]),
        ("Skin", L["skin"]),
        ("Hair", f"{L['hair']['style']} {L['hair']['color']}"),
        ("Face", f"eyes {L['face']['eyes']}, brows {L['face']['brows']}"
                 + (f", {', '.join(L['face']['extras'])}" if L['face']['extras'] else "")),
        ("Default expression", L["expr"]),
        ("Top", f"{top['kind']} {top['color']}" + (f" / {top['color2']}" if top.get('color2') else "")
                + (f", {top['pattern']}" if top['pattern'] != 'none' else "")),
        ("Bottom", f"{L['bottom']['kind']} {L['bottom']['color']}"),
        ("Shoes", L["shoes"]),
        ("Accessories", acc),
    ]


# ------------------------------------------------------------------ Blender side

def build(rig, cid, look, box, empty, dark=False, glow_eyes=None):
    """Make rig's parts. box/empty are kit.py's helpers. dark: an all-black silhouette (a shadow figure)
    with the same outline: hair and accessories included, face details left out."""
    if (look or {}).get("rbx_manifest"):  # a Roblox R15 body in free catalog clothing (r15.py)
        import r15
        return r15.build(rig, cid, look, box, empty, dark=dark, glow_eyes=glow_eyes)
    L = normalize(look)
    tw, td, th, aw, ls, hs = BUILDS.get(L["build"], BUILDS["normal"])
    BLACK = "#050505"
    c = (lambda x: BLACK) if dark else (lambda x: x)
    k = dict(alpha=0.93, rough=1.0) if dark else {}
    skin = c(L["skin"])
    top, bottom = L["top"], L["bottom"]
    tc, tc2 = c(top["color"]), c(top.get("color2") or shade(top["color"], 0.75))
    bc = c(bottom["color"])
    leg_h = 2.1 * ls
    rig.hz = leg_h
    rig.root = empty(f"{cid}_root")
    rig.hip = empty(f"{cid}_hip", (0, 0, leg_h), rig.root)
    torso_col = tc
    if top["kind"] == "shirt_tie":
        torso_col = tc
    rig.torso = box(f"{cid}_torso", (tw, td, th), (0, 0, 0), torso_col, parent=rig.hip, origin=(0, 0, -th / 2), **k)
    if not dark:
        clothes_details(rig.torso, top, tw, td, th, box, c)
    rig.neck = empty(f"{cid}_neck", (0, 0, th), rig.hip)
    rig.head = box(f"{cid}_head", (1.25, 1.2, 1.2), (0, 0, 0.68 * hs), skin, bevel=0.26, parent=rig.neck, **k)
    rig.head.scale = (hs, hs, hs)
    if not dark:
        face_parts(rig.head, L, box)
    elif glow_eyes:
        eyes(rig.head, "oval", "blank", glow_eyes, box)
    hair_parts(rig.head, L, box, c, k)
    accessories(rig, L, box, c, k, tw, td, th)
    # sleeves: a t-shirt or dress shows skin from the elbow, a tank top the whole arm
    upper = skin if top["kind"] == "tank" else tc
    lower = skin if top["kind"] in ("tshirt", "dress", "tank") else tc
    if top["kind"] == "jacket":
        upper = lower = tc
    rig.sh, rig.el, rig.hp, rig.kn = {}, {}, {}, {}
    lw = tw / 2 - 0.02
    al = th / 2.1  # arms as long as the torso is tall
    for side, sg in (("L", -1), ("R", 1)):
        s = empty(f"{cid}_sh{side}", (sg * (tw / 2 + aw / 2), 0, th - 0.25 * al), rig.hip)
        box(f"{cid}_uarm{side}", (aw, aw, 1.0 * al), (0, 0, 0), upper, parent=s, origin=(0, 0, 0.42 * al), **k)
        e = empty(f"{cid}_el{side}", (0, 0, -0.95 * al), s)
        box(f"{cid}_larm{side}", (aw * 0.96, aw * 0.96, 0.75 * al), (0, 0, 0), lower, parent=e, origin=(0, 0, 0.35 * al), **k)
        box(f"{cid}_hand{side}", (aw * 0.94, aw * 0.94, 0.42), (0, 0, -0.85 * al), skin, bevel=0.14, parent=e, **k)
        h = empty(f"{cid}_hp{side}", (sg * tw / 4, 0, 0.02), rig.hip)
        up_leg = skin if bottom["kind"] == "skirt" or top["kind"] == "dress" else bc
        lo_leg = skin if bottom["kind"] in ("shorts", "skirt") or top["kind"] == "dress" else bc
        box(f"{cid}_uleg{side}", (lw, td * 0.98, 1.1 * ls), (0, 0, 0), up_leg, parent=h, origin=(0, 0, 0.53 * ls), **k)
        kn = empty(f"{cid}_kn{side}", (0, 0, -1.08 * ls), h)
        box(f"{cid}_lleg{side}", (lw * 0.98, td * 0.96, 0.78 * ls), (0, 0, 0), lo_leg, parent=kn, origin=(0, 0, 0.37 * ls), **k)
        box(f"{cid}_foot{side}", (lw, td * 1.1, 0.26), (0, -0.06, -0.86 * ls), c(L["shoes"]), bevel=0.08, parent=kn, **k)
        rig.sh[side], rig.el[side], rig.hp[side], rig.kn[side] = s, e, h, kn
    # a skirt or a dress flares over the hips and does not swing with the legs
    if bottom["kind"] == "skirt" or top["kind"] == "dress":
        col = tc if top["kind"] == "dress" else bc
        box(f"{cid}_skirt", (tw * 1.12, td * 1.25, 1.0 * ls), (0, 0, -0.45 * ls), col, bevel=0.12, parent=rig.hip, **k)


def shade(hexc, f):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v * f))) for v in (r, g, b))


def clothes_details(torso, top, tw, td, th, box, c):
    kind, c2 = top["kind"], c(top.get("color2") or shade(top["color"], 0.7))
    fy = -td / 2 - 0.02
    if top.get("pattern") == "stripes":
        for i in range(3):
            z = th * (0.25 + i * 0.25)
            box("stripe", (tw + 0.04, td + 0.04, 0.22), (0, 0, z), c2, bevel=0.02, parent=torso)
    if kind == "hoodie":
        box("pocket", (tw * 0.6, 0.06, th * 0.25), (0, fy, th * 0.22), c2, bevel=0.04, parent=torso)
        box("hood", (tw * 0.7, 0.4, 0.5), (0, td / 2 + 0.1, th - 0.1), c(top["color"]), bevel=0.15, parent=torso)
        for x in (-0.25, 0.25):
            box("string", (0.06, 0.05, 0.6), (x, fy, th - 0.35), "#f2f2f2", bevel=0.01, parent=torso)
    elif kind == "jacket":
        box("inner", (tw * 0.34, 0.06, th * 0.95), (0, fy, th / 2), c2, bevel=0.02, parent=torso)
        for x in (-1, 1):
            box("lapel", (0.18, 0.08, th * 0.5), (x * tw * 0.2, fy - 0.01, th * 0.72), c(shade(top["color"], 0.8)), bevel=0.02, parent=torso)
    elif kind == "shirt_tie":
        box("collar", (tw * 0.45, 0.07, 0.18), (0, fy, th - 0.12), "#ffffff", bevel=0.02, parent=torso)
        box("tie", (0.26, 0.07, th * 0.7), (0, fy - 0.01, th * 0.55), c2, bevel=0.03, parent=torso)
    elif kind == "sweater":
        box("hem", (tw + 0.04, td + 0.04, 0.16), (0, 0, 0.08), c2, bevel=0.03, parent=torso)
        box("neckband", (tw * 0.5, td + 0.04, 0.12), (0, 0, th - 0.06), c2, bevel=0.03, parent=torso)
    elif kind in ("tshirt", "tank", "dress"):
        box("neckline", (tw * 0.35, 0.06, 0.12), (0, fy, th - 0.08), c2, bevel=0.02, parent=torso)


def eyes(head, kind, expr, col, box, glow=None):
    m = {"emit": (glow, 3.5)} if glow else {}
    col = glow or col
    y = -0.61
    if expr == "scared":
        kind = "wide"
    if expr == "blank":
        kind = "dot"
    for sx in (-0.24, 0.24):
        if kind == "dot":
            box("eye", (0.14, 0.04, 0.14), (sx, y, 0.08), col, bevel=0.06, parent=head, **m)
        elif kind == "wide":
            box("eye", (0.22, 0.04, 0.28), (sx, y, 0.08), col, bevel=0.06, parent=head, rough=0.3, **m)
            if not glow:
                box("shine", (0.07, 0.05, 0.07), (sx - 0.04, y - 0.01, 0.15), "#ffffff", bevel=0.02, parent=head)
        elif kind == "sleepy":
            box("eye", (0.22, 0.04, 0.07), (sx, y, 0.03), col, bevel=0.03, parent=head, **m)
        elif kind == "tired":
            box("eye", (0.16, 0.04, 0.16), (sx, y, 0.06), col, bevel=0.05, parent=head, **m)
        else:  # oval, lashes
            box("eye", (0.13, 0.04, 0.22), (sx, y, 0.1), col, bevel=0.06, parent=head, **m)
            if kind == "lashes" and not glow:
                l = box("lash", (0.12, 0.04, 0.05), (sx + (0.1 if sx > 0 else -0.1), y, 0.23), col, bevel=0.01, parent=head)
                l.rotation_euler = (0, -0.6 if sx > 0 else 0.6, 0)


def mouth(head, expr, box):
    y = -0.61
    if expr == "smile":
        for i, (mx, mz, r) in enumerate(((-0.17, -0.2, 0.5), (0, -0.27, 0), (0.17, -0.2, -0.5))):
            b = box("mouth", (0.16 if i != 1 else 0.2, 0.04, 0.06), (mx, y, mz), "#111111", bevel=0.02, parent=head)
            b.rotation_euler = (0, r, 0)
    elif expr == "sad":
        for i, (mx, mz, r) in enumerate(((-0.17, -0.27, -0.5), (0, -0.21, 0), (0.17, -0.27, 0.5))):
            b = box("mouth", (0.16 if i != 1 else 0.2, 0.04, 0.06), (mx, y, mz), "#111111", bevel=0.02, parent=head)
            b.rotation_euler = (0, r, 0)
    elif expr == "scared":
        box("mouth", (0.22, 0.04, 0.2), (0, y, -0.26), "#111111", bevel=0.06, parent=head)
    elif expr == "angry":
        box("mouth", (0.36, 0.04, 0.06), (0, y, -0.26), "#111111", bevel=0.02, parent=head)
    elif expr == "neutral":
        box("mouth", (0.28, 0.04, 0.06), (0, y, -0.24), "#111111", bevel=0.02, parent=head)


def face_parts(head, L, box):
    f, expr, hc = L["face"], L["expr"], L["hair"]["color"]
    y = -0.61
    eyes(head, f["eyes"], expr, "#111111", box, glow=L.get("glow"))
    mouth(head, expr, box)
    brows = "angled" if expr == "angry" else f["brows"]
    if brows != "none":
        for sx in (-0.24, 0.24):
            hgt = 0.09 if brows == "thick" else 0.05
            b = box("brow", (0.28, 0.04, hgt), (sx, y, 0.3), hc, bevel=0.02, parent=head)
            if brows == "angled":
                b.rotation_euler = (0, 0.35 if sx > 0 else -0.35, 0)
            elif expr in ("sad", "scared"):
                b.rotation_euler = (0, -0.3 if sx > 0 else 0.3, 0)
    ex = set(f["extras"])
    if "freckles" in ex:
        for sx in (-1, 1):
            for dx, dz in ((0.0, 0.0), (0.1, 0.05), (0.08, -0.07)):
                box("freckle", (0.05, 0.03, 0.05), (sx * (0.36 + dx), y, -0.08 + dz), "#9a5a32", bevel=0.01, parent=head)
    if "blush" in ex:
        for sx in (-0.38, 0.38):
            box("blush", (0.2, 0.03, 0.09), (sx, y, -0.1), "#ff8fa0", bevel=0.03, parent=head)
    if "eye_bags" in ex:
        for sx in (-0.24, 0.24):
            box("bag", (0.2, 0.03, 0.04), (sx, y, -0.07), "#7d6a8a", bevel=0.01, parent=head)
    if "mustache" in ex:
        for sx in (-1, 1):
            m = box("mustache", (0.24, 0.06, 0.09), (sx * 0.12, y - 0.01, -0.12), hc, bevel=0.03, parent=head)
            m.rotation_euler = (0, sx * -0.25, 0)
    if "beard" in ex:
        box("beard", (1.1, 0.12, 0.34), (0, y + 0.02, -0.45), hc, bevel=0.08, parent=head)
        for sx in (-0.58, 0.58):
            box("sideburn", (0.1, 0.7, 0.6), (sx, -0.25, -0.2), hc, bevel=0.04, parent=head)
    if "bandaid" in ex:
        b = box("bandaid", (0.26, 0.04, 0.09), (0.36, y, -0.12), "#f0c8a0", bevel=0.02, parent=head)
        b.rotation_euler = (0, 0.5, 0)
    if "scar" in ex:
        b = box("scar", (0.04, 0.04, 0.34), (-0.24, y - 0.01, 0.1), "#a33a3a", bevel=0.01, parent=head)
        b.rotation_euler = (0, 0.3, 0)
    for g in ("glasses", "round_glasses"):
        if g in ex:
            glasses(head, "#1a1a1a", box, round_=g == "round_glasses")


def glasses(head, col, box, round_=False):
    y = -0.66
    w = 0.34 if round_ else 0.36
    for sx in (-0.24, 0.24):
        box("rim_t", (w, 0.04, 0.05), (sx, y, 0.26), col, bevel=0.015, parent=head)
        box("rim_b", (w, 0.04, 0.05), (sx, y, -0.06), col, bevel=0.015, parent=head)
        for dx in (-w / 2, w / 2):
            box("rim_s", (0.05, 0.04, 0.34), (sx + dx, y, 0.1), col, bevel=0.015, parent=head)
    box("bridge", (0.14, 0.04, 0.04), (0, y, 0.18), col, bevel=0.01, parent=head)
    for sx in (-0.63, 0.63):
        box("arm", (0.04, 0.9, 0.04), (sx, -0.2, 0.2), col, bevel=0.01, parent=head)


def hair_parts(head, L, box, c, k):
    st, col = L["hair"]["style"], c(L["hair"]["color"])
    hat = any(a["kind"] in ("cap", "beanie", "hood_up") for a in L["accessories"])
    if st == "bald":
        return
    if st == "buzz":
        box("buzz", (1.29, 1.24, 0.3), (0, 0.02, 0.5), col, bevel=0.12, parent=head, **k)
        return
    if st == "afro":
        box("afro", (1.9, 1.75, 1.4), (0, 0.15, 0.6), col, bevel=0.5, parent=head, **k)
        return
    if st == "mohawk":
        box("buzz", (1.28, 1.23, 0.22), (0, 0.02, 0.52), c(shade(L["hair"]["color"], 0.8)), bevel=0.1, parent=head, **k)
        if not hat:
            for i in range(5):
                box("mohawk", (0.28, 0.32, 0.5 + 0.12 * (2 - abs(i - 2))), (0, -0.48 + i * 0.25, 0.85), col, bevel=0.08, parent=head, **k)
        return
    box("hair", (1.33, 1.3, 0.34), (0, 0.04, 0.55), col, bevel=0.12, parent=head, **k)
    if st in ("short", "spiky", "messy", "side_part", "fringe", "curly"):
        box("hair_back", (1.33, 0.3, 0.9), (0, 0.56, 0.2), col, bevel=0.1, parent=head, **k)
    if st == "spiky" and not hat:
        for i in range(-2, 3):
            s = box("spike", (0.26, 0.5, 0.36), (i * 0.24, -0.2 + abs(i) * 0.1, 0.78), col, bevel=0.06, parent=head, **k)
            s.rotation_euler = (0.5, i * 0.2, 0)
    elif st == "messy" and not hat:
        for x, yy, r in ((-0.4, -0.3, 0.6), (0.1, -0.35, -0.4), (0.45, 0.0, 0.8), (-0.2, 0.3, -0.7), (0.3, 0.4, 0.3)):
            t = box("tuft", (0.32, 0.32, 0.3), (x, yy, 0.76), col, bevel=0.08, parent=head, **k)
            t.rotation_euler = (r, r * 0.6, r)
    elif st == "side_part":
        s = box("sweep", (0.9, 0.36, 0.26), (-0.18, -0.5, 0.48), col, bevel=0.1, parent=head, **k)
        s.rotation_euler = (0, 0.25, 0)
    elif st == "fringe":
        box("fringe", (1.3, 0.2, 0.36), (0, -0.58, 0.42), col, bevel=0.08, parent=head, **k)
    elif st == "curly":
        for x in (-0.45, 0, 0.45):
            for yy in (-0.35, 0.1, 0.5):
                box("curl", (0.42, 0.42, 0.36), (x, yy, 0.74), col, bevel=0.16, parent=head, **k)
    elif st == "long":
        box("hair_back", (1.37, 0.34, 1.7), (0, 0.56, -0.2), col, bevel=0.12, parent=head, **k)
        for sx in (-0.64, 0.64):
            box("hair_side", (0.16, 0.9, 1.2), (sx, 0.18, -0.06), col, bevel=0.06, parent=head, **k)
    elif st == "bob":
        box("hair_back", (1.4, 0.36, 1.05), (0, 0.55, 0.12), col, bevel=0.14, parent=head, **k)
        for sx in (-0.66, 0.66):
            box("hair_side", (0.18, 1.1, 0.95), (sx, 0.05, 0.12), col, bevel=0.08, parent=head, **k)
        box("fringe", (1.3, 0.2, 0.3), (0, -0.58, 0.44), col, bevel=0.08, parent=head, **k)
    elif st == "ponytail":
        box("hair_back", (1.33, 0.3, 0.9), (0, 0.56, 0.2), col, bevel=0.1, parent=head, **k)
        box("tie", (0.3, 0.3, 0.2), (0, 0.78, 0.35), "#e84a6a" if not k else col, bevel=0.06, parent=head, **k)
        t = box("tail", (0.36, 0.36, 1.3), (0, 0.95, -0.25), col, bevel=0.14, parent=head, **k)
        t.rotation_euler = (0.35, 0, 0)
    elif st == "pigtails":
        box("hair_back", (1.33, 0.3, 0.9), (0, 0.56, 0.2), col, bevel=0.1, parent=head, **k)
        for sx in (-0.8, 0.8):
            box("pigtail", (0.34, 0.34, 1.0), (sx, 0.3, -0.1), col, bevel=0.14, parent=head, **k)
    elif st == "bun":
        box("hair_back", (1.33, 0.3, 0.9), (0, 0.56, 0.2), col, bevel=0.1, parent=head, **k)
        box("bun", (0.62, 0.62, 0.6), (0, 0.45, 0.98), col, bevel=0.22, parent=head, **k)


def accessories(rig, L, box, c, k, tw, td, th):
    head, torso = rig.head, rig.torso
    for a in L["accessories"]:
        kind, col = a["kind"], c(a.get("color") or "#d23a3a")
        if kind == "cap":
            box("cap", (1.38, 1.36, 0.38), (0, 0.04, 0.68), col, bevel=0.12, parent=head, **k)
            box("brim", (1.2, 0.7, 0.1), (0, -0.85, 0.56), col, bevel=0.04, parent=head, **k)
        elif kind == "beanie":
            box("beanie", (1.38, 1.36, 0.6), (0, 0.03, 0.72), col, bevel=0.25, parent=head, **k)
            box("fold", (1.42, 1.4, 0.2), (0, 0.03, 0.46), c(shade(a.get("color") or "#d23a3a", 0.75)), bevel=0.06, parent=head, **k)
            box("pom", (0.34, 0.34, 0.3), (0, 0.03, 1.1), "#f2f2f2" if not k else col, bevel=0.14, parent=head, **k)
        elif kind == "hood_up":
            box("hood", (1.5, 1.45, 1.45), (0, 0.12, 0.12), col, bevel=0.3, parent=head, **k)
        elif kind == "headphones":
            box("band", (1.5, 0.22, 0.16), (0, 0.0, 0.72), col, bevel=0.06, parent=head, **k)
            for sx in (-0.72, 0.72):
                box("cup", (0.24, 0.5, 0.5), (sx, 0.0, 0.05), col, bevel=0.1, parent=head, **k)
        elif kind == "bow":
            for sx in (-0.2, 0.2):
                box("bow", (0.34, 0.16, 0.3), (0.35 + sx, 0.1, 0.72), col, bevel=0.08, parent=head, **k)
        elif kind == "glasses" and not k:
            glasses(head, col, box)
        elif kind == "backpack":
            box("pack", (tw * 0.75, 0.6, th * 0.75), (0, td / 2 + 0.3, th * 0.5), col, bevel=0.15, parent=torso, **k)
            if not k:
                for x in (-1, 1):
                    box("strap", (0.16, td + 0.06, 0.12), (x * tw * 0.28, 0, th - 0.12), shade(a.get("color") or "#d23a3a", 0.7), bevel=0.02, parent=torso)
        elif kind == "scarf":
            box("scarf", (tw * 0.62, td + 0.12, 0.3), (0, 0, th - 0.08), col, bevel=0.1, parent=torso, **k)
            box("scarf_end", (0.3, 0.12, 0.9), (tw * 0.18, -td / 2 - 0.08, th - 0.6), col, bevel=0.05, parent=torso, **k)
        elif kind == "badge" and not k:
            box("badge", (0.3, 0.05, 0.36), (-tw * 0.25, -td / 2 - 0.03, th * 0.72), a.get("color") or "#f4d03f", bevel=0.04, parent=torso)
