"""Free Roblox avatar items for the town style, fetched straight from Roblox's asset servers.

    python rbx.py info <assetId>...          name, type, creator, price (free?) of catalog items
    python rbx.py search <hair|hat|face_acc|back|shirt|pants|tshirt|...> [keyword]   free items of a kind
    python rbx.py browse <kind> <keyword|-> <sheet.png> [pages]   the same as a picture to choose from
    python rbx.py prepare <look.json> <out_dir>   everything kit.py needs for one actor:
                                              composited clothing textures, face decals, accessory meshes

An actor's "roblox" look (script.json actors.<id>.roblox):
    {"skin": "#f2c84b", "shirt": 123, "pants": 456, "tshirt": 789,
     "face": 111, "faces": {"scared": 222, "smile": 111},   (expression -> face decal item)
     "accessories": [333, 444]}                              (hair, hats, glasses... any Accessory item)
Every id must be a real catalog item (never invented): `info` checks it exists, what it is and that
it is free. Downloads are cached in <output_dir>/town/rbx/.

Roblox space: X right, Y up, -Z forward (a character faces -Z, its right hand at +X).
Our rig: Z up, faces -Y, its right hand at -X. to_blender() converts (a proper rotation).
"""
import gzip
import io
import json
import re
import struct
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (town-style renderer)"}
ASSET = "https://assetdelivery.roblox.com/v1/asset/?id={}"
DETAILS = "https://economy.roblox.com/v2/assets/{}/details"
SEARCH = "https://catalog.roblox.com/v1/search/items?{}&maxPrice=0&salesTypeFilter=1&limit=30"
KINDS = {  # search query per kind (category/subcategory names from catalog.roblox.com/v1/categories)
    "hair": "category=Body&subcategory=HairAccessories",
    "hat": "category=Accessories&subcategory=HeadAccessories",
    "face_acc": "category=Accessories&subcategory=FaceAccessories",
    "neck": "category=Accessories&subcategory=NeckAccessories",
    "shoulder": "category=Accessories&subcategory=ShoulderAccessories",
    "front": "category=Accessories&subcategory=FrontAccessories",
    "back": "category=Accessories&subcategory=BackAccessories",
    "waist": "category=Accessories&subcategory=WaistAccessories",
    "shirt": "category=Clothing&subcategory=ClassicShirts",
    "pants": "category=Clothing&subcategory=ClassicPants",
    "tshirt": "category=Clothing&subcategory=ClassicTShirts",
}
THUMBS = "https://thumbnails.roblox.com/v1/assets?assetIds={}&size=150x150&format=Png"
ASSET_TYPES = {2: "TShirt", 8: "Hat", 11: "Shirt", 12: "Pants", 18: "Face", 41: "HairAccessory",
               42: "FaceAccessory", 43: "NeckAccessory", 44: "ShoulderAccessory", 45: "FrontAccessory",
               46: "BackAccessory", 47: "WaistAccessory"}

# R15 blocky body attachment points, in each part's own space (studs; head 1.2 cube, torso 2x2x1 split)
HEAD_ATT = {"HairAttachment": (0, 0.6, 0), "HatAttachment": (0, 0.6, 0), "FaceFrontAttachment": (0, 0, -0.6),
            "FaceCenterAttachment": (0, 0, 0)}
TORSO_ATT = {"NeckAttachment": (0, 1.0, 0), "BodyFrontAttachment": (0, 0, -0.5), "BodyBackAttachment": (0, 0, 0.5),
             "LeftCollarAttachment": (-1, 1, 0), "RightCollarAttachment": (1, 1, 0),
             "WaistFrontAttachment": (0, -1.0, -0.5), "WaistBackAttachment": (0, -1.0, 0.5),
             "WaistCenterAttachment": (0, -1.0, 0),
             "LeftShoulderAttachment": (-1, 1, 0), "RightShoulderAttachment": (1, 1, 0)}


def cache_dir():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from common import load_profile
    d = Path(load_profile()["output_dir"]) / "town" / "rbx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return data


def fetch(asset_id):
    f = cache_dir() / f"{asset_id}.bin"
    if not f.is_file():
        f.write_bytes(get(ASSET.format(asset_id)))
    return f.read_bytes()


def info(asset_id):
    d = json.loads(get(DETAILS.format(asset_id)))
    return {"id": int(asset_id), "name": d.get("Name"), "type": ASSET_TYPES.get(d.get("AssetTypeId"), d.get("AssetTypeId")),
            "creator": (d.get("Creator") or {}).get("Name"), "price": d.get("PriceInRobux"),
            "free": bool(d.get("IsPublicDomain")) or (d.get("IsForSale") and (d.get("PriceInRobux") or 0) == 0),
            "url": f"https://www.roblox.com/catalog/{asset_id}"}


def search(kind, keyword=None, pages=1):
    q = KINDS[kind] + (f"&keyword={urllib.parse.quote(keyword)}" if keyword else "")
    ids, cursor = [], ""
    for _ in range(pages):
        data = json.loads(get(SEARCH.format(q) + (f"&cursor={cursor}" if cursor else "")))
        ids += [x["id"] for x in data.get("data", [])]
        cursor = data.get("nextPageCursor")
        if not cursor:
            break
    return ids


def browse(kind, keyword, out, pages=1):
    """A contact sheet of free items (thumbnail, id, name) to choose from; returns [(id, name)]."""
    from PIL import Image, ImageDraw
    ids = search(kind, keyword, pages)
    if not ids:
        return []
    thumbs = {}
    for i in range(0, len(ids), 30):
        part = ids[i:i + 30]
        for t in json.loads(get(THUMBS.format(",".join(map(str, part))))).get("data", []):
            if t.get("imageUrl"):
                thumbs[t["targetId"]] = t["imageUrl"]
    names = {}
    for a in ids:
        try:
            names[a] = info(a)["name"]
            if kind not in ("shirt", "pants", "tshirt") and any(c == "WrapLayer" for c, _ in instances(fetch(a))):
                names[a] = "[layered] " + names[a]
        except urllib.error.HTTPError as e:  # newer community items need a signed-in download
            names[a] = f"[locked {e.code}] " + names.get(a, "?")
        except Exception:
            names[a] = names.get(a, "?")
    cols, cw, ch = 6, 190, 200
    rows = (len(ids) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw, rows * ch), "white")
    d = ImageDraw.Draw(sheet)
    for n, a in enumerate(ids):
        x, y = n % cols * cw, n // cols * ch
        if a in thumbs:
            try:
                sheet.paste(Image.open(io.BytesIO(get(thumbs[a]))).convert("RGB").resize((150, 150)), (x + 20, y))
            except Exception:
                pass
        d.text((x + 4, y + 152), str(a), fill="black")
        d.text((x + 4, y + 168), names[a][:30], fill="#333")
    sheet.save(out)
    return [(a, names[a]) for a in ids]


import urllib.parse  # noqa: E402  (used by search)


# ------------------------------------------------------------------ the item file (rbxm / rbxmx)

def instances(data):
    """[(class, {prop: value})] from an item file (binary .rbxm or XML .rbxmx)."""
    if data.startswith(b"<roblox!"):
        return binary_instances(data)
    root = ET.fromstring(data.decode("utf-8", "replace"))
    out = []
    for item in root.iter("Item"):
        props = {}
        p = item.find("Properties")
        for el in list(p) if p is not None else []:
            name = el.get("name")
            url = el.find("url")
            if url is not None:
                props[name] = url.text or ""
            elif el.tag in ("Vector3", "CoordinateFrame"):
                props[name] = {c.tag: float(c.text) for c in el}
            else:
                props[name] = (el.text or "").strip()
        out.append((item.get("class"), props))
    return out


# the binary model format: chunks (INST, PROP, ...) each LZ4- or zstd-compressed; only the property
# types an avatar item needs are decoded (strings, content, vectors, cframes); the rest are skipped

def _lz4(src, size):
    out, i, n = bytearray(), 0, len(src)
    while i < n:
        tok = src[i]
        i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1; lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i >= n:
            break
        off = src[i] | src[i + 1] << 8
        i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1; ml += b
                if b != 255:
                    break
        ml += 4
        st = len(out) - off
        for k in range(ml):
            out.append(out[st + k])
    return bytes(out[:size])


def _chunks(data):
    off = 32
    while off + 16 <= len(data):
        name = data[off:off + 4].rstrip(b"\x00").decode()
        comp, size = struct.unpack_from("<II", data, off + 4)
        raw = data[off + 16: off + 16 + (comp or size)]
        if comp:
            if raw[:4] == bytes((0x28, 0xB5, 0x2F, 0xFD)):  # zstd magic
                import zstandard
                raw = zstandard.ZstdDecompressor().decompress(raw, max_output_size=size)
            else:
                raw = _lz4(raw, size)
        yield name, raw
        off += 16 + (comp or size)
        if name == "END":
            break


def _deinterleave(b, n, width):
    return bytes(b[j * n + i] for i in range(n) for j in range(width))


def _rfloats(b, off, n):
    """n interleaved 'Roblox floats' (big-endian, sign in the lowest bit)."""
    raw = _deinterleave(b[off:off + 4 * n], n, 4)
    out = []
    for i in range(n):
        u = struct.unpack_from(">I", raw, i * 4)[0]
        u = (u >> 1) | ((u & 1) << 31)
        out.append(struct.unpack("<f", struct.pack("<I", u))[0])
    return out, off + 4 * n


def _ints(b, off, n):
    raw = _deinterleave(b[off:off + 4 * n], n, 4)
    out = []
    for i in range(n):
        u = struct.unpack_from(">I", raw, i * 4)[0]
        out.append((u >> 1) ^ -(u & 1))
    return out, off + 4 * n


_AXES = ((1, 0, 0), (0, 1, 0), (0, 0, 1), (-1, 0, 0), (0, -1, 0), (0, 0, -1))


def _rot_from_id(i):
    a, b = _AXES[(i - 1) // 6], _AXES[(i - 1) % 6]
    c = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    return (a, b, c)


def _strings(b, off, n):
    out = []
    for _ in range(n):
        ln = struct.unpack_from("<I", b, off)[0]
        out.append(b[off + 4: off + 4 + ln].decode("utf-8", "replace"))
        off += 4 + ln
    return out, off


def binary_instances(data):
    classes, objs = {}, {}
    for name, b in _chunks(data):
        if name == "INST":
            cid, ln = struct.unpack_from("<iI", b, 0)
            cname = b[8:8 + ln].decode()
            n = struct.unpack_from("<I", b, 9 + ln)[0]
            refs, _ = _ints(b, 13 + ln, n)
            acc = 0
            ids = []
            for r in refs:
                acc += r
                ids.append(acc)
            classes[cid] = (cname, ids)
            for r in ids:
                objs[r] = (cname, {})
        elif name == "PROP":
            cid, ln = struct.unpack_from("<iI", b, 0)
            pname = b[8:8 + ln].decode()
            t = b[8 + ln]
            off = 9 + ln
            if cid not in classes:
                continue
            ids = classes[cid][1]
            n = len(ids)
            vals = None
            try:
                if t == 0x01:
                    vals, _ = _strings(b, off, n)
                elif t == 0x0E:
                    xs, off = _rfloats(b, off, n); ys, off = _rfloats(b, off, n); zs, off = _rfloats(b, off, n)
                    vals = [{"X": x, "Y": y, "Z": z} for x, y, z in zip(xs, ys, zs)]
                elif t == 0x10:
                    rots = []
                    for _ in range(n):
                        rid = b[off]; off += 1
                        if rid == 0:
                            rots.append(struct.unpack_from("<9f", b, off)); off += 36
                        else:
                            r = _rot_from_id(rid)
                            rots.append((*r[0], *r[1], *r[2]))
                    xs, off = _rfloats(b, off, n); ys, off = _rfloats(b, off, n); zs, off = _rfloats(b, off, n)
                    vals = [{"X": x, "Y": y, "Z": z, **{f"R{i // 3}{i % 3}": r[i] for i in range(9)}}
                            for x, y, z, r in zip(xs, ys, zs, rots)]
                elif t == 0x22:  # Content: source kinds, then the uri strings in order
                    kinds, off = _ints(b, off, n)
                    cnt = struct.unpack_from("<I", b, off)[0]
                    uris, off = _strings(b, off + 4, cnt)
                    it = iter(uris)
                    vals = [next(it, "") if k else "" for k in kinds]
            except (struct.error, IndexError):
                vals = None
            if vals:
                for r, v in zip(ids, vals):
                    objs[r][1][pname] = v
    return list(objs.values())


def asset_id_of(url):
    m = re.search(r"(\d{4,})", url or "")
    return int(m.group(1)) if m else None


def image(asset_id):
    """The PNG behind an image or decal id (a Decal item resolves to its texture)."""
    data = fetch(asset_id)
    if data[:4] == b"\x89PNG" or data[:2] == b"\xff\xd8":
        return data
    for cls, p in instances(data):
        if cls == "Decal" and p.get("Texture"):
            return image(asset_id_of(p["Texture"]))
    raise ValueError(f"{asset_id}: no image found")


# ------------------------------------------------------------------ meshes

def parse_mesh(data):
    """(verts [(x,y,z)], uvs [(u,v)], faces [(a,b,c)]) of a Roblox .mesh, versions 1-7 (no Draco)."""
    head = data[:13].decode("ascii", "replace")
    if head.startswith("version 1.0"):
        lines = data.decode("ascii", "replace").splitlines()
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", lines[2])]
        scale = 0.5 if lines[0].strip() == "version 1.00" else 1.0
        verts, uvs, faces = [], [], []
        for i in range(0, len(nums) - 8, 9):
            verts.append((nums[i] * scale, nums[i + 1] * scale, nums[i + 2] * scale))
            uvs.append((nums[i + 6], 1 - nums[i + 7]))
        faces = [(i, i + 1, i + 2) for i in range(0, len(verts) - 2, 3)]
        return verts, uvs, faces
    nl = data.index(b"\n") + 1
    ver = data[8:nl].decode().strip()
    b = data[nl:]
    if ver.startswith("2."):
        hsize, vsize, fsize, nv, nf = struct.unpack_from("<HBBII", b, 0)
        return _vf(b, hsize, vsize, nv, nf, None)
    if ver.startswith("3."):
        hsize, vsize, fsize, lsize, nl_, nv, nf = struct.unpack_from("<HBBHHII", b, 0)
        verts, uvs, faces = _vf(b, hsize, vsize, nv, nf, None)
        if nl_ > 1:
            lods = struct.unpack_from(f"<{nl_}I", b, hsize + nv * vsize + nf * 12)
            faces = faces[lods[0]:lods[1]]
        return verts, uvs, faces
    if ver.startswith("4.") or ver.startswith("5."):
        hsize, lodtype, nv, nf, nl_, nb, _bn, _ns, _hq, _u = struct.unpack_from("<HHIIHHIHBB", b, 0)
        off = hsize
        verts, uvs = _verts(b, off, 40, nv)
        off += nv * 40
        if nb:
            off += nv * 8
        faces = [struct.unpack_from("<III", b, off + i * 12) for i in range(nf)]
        lods = struct.unpack_from(f"<{nl_}I", b, off + nf * 12) if nl_ else (0, nf)
        if len(lods) > 1:
            faces = faces[lods[0]:lods[1]]
        return verts, uvs, faces
    if ver.startswith("6.") or ver.startswith("7."):
        off = 0
        lods = None
        core = None
        while off + 16 <= len(b):
            ctype = b[off:off + 8]
            cver, csize = struct.unpack_from("<II", b, off + 8)
            body = b[off + 16: off + 16 + csize]
            if ctype == b"COREMESH":
                if cver != 1:
                    raise ValueError("Draco-compressed mesh (not supported): pick another item")
                nv = struct.unpack_from("<I", body, 0)[0]
                verts, uvs = _verts(body, 4, 40, nv)
                nf = struct.unpack_from("<I", body, 4 + nv * 40)[0]
                faces = [struct.unpack_from("<III", body, 8 + nv * 40 + i * 12) for i in range(nf)]
                core = (verts, uvs, faces)
            elif ctype == b"LODS\x00\x00\x00\x00" and cver == 1:
                _t, n = struct.unpack_from("<HI", body, 0)
                lods = struct.unpack_from(f"<{n}I", body, 6)
            off += 16 + csize
        if not core:
            raise ValueError("no COREMESH chunk")
        verts, uvs, faces = core
        if lods and len(lods) > 1:
            faces = faces[lods[0]:lods[1]]
        return verts, uvs, faces
    raise ValueError(f"mesh version {ver} not supported")


def _verts(b, off, size, n):
    verts, uvs = [], []
    for i in range(n):
        x, y, z, _nx, _ny, _nz, u, v = struct.unpack_from("<8f", b, off + i * size)
        verts.append((x, y, z))
        uvs.append((u, 1 - v))
    return verts, uvs


def _vf(b, hsize, vsize, nv, nf, _):
    verts, uvs = _verts(b, hsize, vsize, nv)
    off = hsize + nv * vsize
    faces = [struct.unpack_from("<III", b, off + i * 12) for i in range(nf)]
    return verts, uvs, faces


def to_blender(p):
    x, y, z = p
    return (-x, z, y)


# ------------------------------------------------------------------ CFrames

def cf_of(d):
    """A CoordinateFrame dict -> (position, 3x3 rows)."""
    pos = (d["X"], d["Y"], d["Z"])
    rot = ((d["R00"], d["R01"], d["R02"]), (d["R10"], d["R11"], d["R12"]), (d["R20"], d["R21"], d["R22"]))
    return pos, rot


def cf_apply(cf, p):
    pos, r = cf
    return tuple(pos[i] + r[i][0] * p[0] + r[i][1] * p[1] + r[i][2] * p[2] for i in range(3))


def cf_inverse(cf):
    pos, r = cf
    rt = tuple(tuple(r[j][i] for j in range(3)) for i in range(3))
    ip = tuple(-(rt[i][0] * pos[0] + rt[i][1] * pos[1] + rt[i][2] * pos[2]) for i in range(3))
    return ip, rt


# ------------------------------------------------------------------ one actor

def accessory(asset_id, out):
    """An accessory item -> {mesh json, texture png, which body part, verts in that part's space}."""
    inst = instances(fetch(asset_id))
    handle = next(((c, p) for c, p in inst if c in ("Part", "MeshPart") and p.get("Name") == "Handle"), None)
    if not handle:
        raise ValueError(f"{asset_id}: no Handle")
    hcls, hp = handle
    if any(c == "WrapLayer" for c, _ in inst):
        raise ValueError(f"{asset_id}: layered item (WrapLayer, fitted to the body at run time): pick a rigid one")
    sm = next((p for c, p in inst if c == "SpecialMesh"), None)
    sa = next((p for c, p in inst if c == "SurfaceAppearance" and p.get("ColorMap")), None)
    att = next(((p.get("Name"), p) for c, p in inst if c == "Attachment"), None)
    if hcls == "MeshPart":
        mesh_id = asset_id_of(hp.get("MeshId") or hp.get("MeshContent"))
        tex_id = asset_id_of(hp.get("TextureID") or hp.get("TextureContent"))
        size = hp.get("size") or hp.get("Size")
    else:
        mesh_id, tex_id = asset_id_of(sm.get("MeshId")), asset_id_of(sm.get("TextureId"))
    if sa:
        tex_id = asset_id_of(sa["ColorMap"])
    verts, uvs, faces = parse_mesh(fetch(mesh_id))
    if hcls == "MeshPart":
        # a MeshPart stretches its mesh's bounds to the part's size, centred
        lo = [min(v[i] for v in verts) for i in range(3)]
        hi = [max(v[i] for v in verts) for i in range(3)]
        sz = (size["X"], size["Y"], size["Z"]) if size else tuple(hi[i] - lo[i] for i in range(3))
        scale = tuple(sz[i] / (hi[i] - lo[i]) if hi[i] > lo[i] else 1 for i in range(3))
        offset = tuple(-(hi[i] + lo[i]) / 2 * scale[i] for i in range(3))
    else:
        s, o = sm.get("Scale") or {"X": 1, "Y": 1, "Z": 1}, sm.get("Offset") or {"X": 0, "Y": 0, "Z": 0}
        scale, offset = (s["X"], s["Y"], s["Z"]), (o["X"], o["Y"], o["Z"])
    verts = [tuple(v[i] * scale[i] + offset[i] for i in range(3)) for v in verts]
    name, ap = att if att else ("HatAttachment", {"CFrame": {"X": 0, "Y": 0, "Z": 0, "R00": 1, "R01": 0, "R02": 0,
                                                              "R10": 0, "R11": 1, "R12": 0, "R20": 0, "R21": 0, "R22": 1}})
    a_cf = cf_of(ap.get("CFrame") or ap.get("CoordinateFrame"))
    part, body_pt = ("head", HEAD_ATT.get(name)) if name in HEAD_ATT else ("torso", TORSO_ATT.get(name, (0, 0, 0)))
    # handle space -> attachment space -> the body part's space (the body attachment has no rotation)
    inv = cf_inverse(a_cf)
    placed = []
    for v in verts:
        p = cf_apply(inv, v)
        placed.append(to_blender(tuple(p[i] + body_pt[i] for i in range(3))))
    tex = None
    if tex_id:
        tex = out / f"acc-{asset_id}.png"
        tex.write_bytes(image(tex_id))
    mesh = out / f"acc-{asset_id}.json"
    mesh.write_text(json.dumps({"verts": placed, "uvs": uvs, "faces": faces}), encoding="utf-8")
    return {"id": asset_id, "part": part, "attachment": name, "mesh": str(mesh), "texture": str(tex) if tex else None}


TORSO_BOX = (165, 0, 585, 270)  # the torso part of a clothing template (x0, y0, x1, y1)


def composite(skin, layers, out, torso_only=()):
    """Skin colour under the clothing templates (585x559), first layer at the bottom.
    Layers whose index is in torso_only keep only their torso part (pants under a shirt)."""
    from PIL import Image
    img = Image.new("RGBA", (585, 559), skin)
    for i, data in enumerate(layers):
        if data:
            lay = Image.open(io.BytesIO(data)).convert("RGBA").resize((585, 559))
            if i in torso_only:
                part = Image.new("RGBA", (585, 559), (0, 0, 0, 0))
                part.paste(lay.crop(TORSO_BOX), TORSO_BOX[:2])
                lay = part
            img.alpha_composite(lay)
    img.convert("RGB").save(out)
    return str(out)


def template_of(item_id, cls, prop):
    if not item_id:
        return None
    for c, p in instances(fetch(item_id)):
        if c == cls and p.get(prop):
            return image(asset_id_of(p[prop]))
    raise ValueError(f"{item_id}: not a {cls}")


def tshirt_layer(item_id):
    """A T-shirt is a square picture on the torso front: put it on the template's front square."""
    if not item_id:
        return None
    from PIL import Image
    pic = None
    for c, p in instances(fetch(item_id)):
        if c == "ShirtGraphic" and p.get("Graphic"):
            pic = image(asset_id_of(p["Graphic"]))
    if not pic:
        raise ValueError(f"{item_id}: not a T-shirt")
    lay = Image.new("RGBA", (585, 559), (0, 0, 0, 0))
    lay.paste(Image.open(io.BytesIO(pic)).convert("RGBA").resize((128, 128)), (231, 74))
    buf = io.BytesIO()
    lay.save(buf, "PNG")
    return buf.getvalue()



# ------------------------------------------------------------------ drawn clothing (no free item fits)
# Our own templates in the classic layout, drawn from the look vocabulary (top/bottom/shoes).

T_TORSO = {"front": (231, 74, 128, 128), "back": (427, 74, 128, 128), "r": (165, 74, 64, 128),
           "l": (361, 74, 64, 128), "up": (231, 8, 128, 64), "down": (231, 204, 128, 64)}
T_ARMS = [{"front": (217, 355, 64, 128), "back": (85, 355, 64, 128), "r": (151, 355, 64, 128),
           "l": (19, 355, 64, 128), "up": (217, 289, 64, 64), "down": (217, 485, 64, 64)},
          {"front": (308, 355, 64, 128), "back": (440, 355, 64, 128), "l": (374, 355, 64, 128),
           "r": (506, 355, 64, 128), "up": (308, 289, 64, 64), "down": (308, 485, 64, 64)}]
SIDES = ("front", "back", "r", "l")


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def _shade(h, f):
    r, g, b, _ = _rgb(h)
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v * f))) for v in (r, g, b))


def _band(d, rect, v0, v1, col):
    x, y, w, h = rect
    d.rectangle([x, y + int(v0 * h), x + w - 1, y + int(v1 * h) - 1], fill=_rgb(col))


def draw_shirt(top):
    from PIL import Image, ImageDraw
    kind, col = top.get("kind", "sweater"), top.get("color", "#2f6fd6")
    c2 = top.get("color2") or _shade(col, 0.7)
    img = Image.new("RGBA", (585, 559), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for k in (*SIDES, "up", "down"):
        _band(d, T_TORSO[k], 0, 1, col)
    sleeve = {"tshirt": 0.42, "dress": 0.3, "tank": 0.0}.get(kind, 1.0)
    for arm in T_ARMS:
        if sleeve:
            for k in SIDES:
                _band(d, arm[k], 0, sleeve, col)
            _band(d, arm["up"], 0, 1, col)
            if sleeve == 1.0:
                _band(d, arm["down"], 0, 1, c2 if kind in ("hoodie", "sweater") else col)
        if kind in ("hoodie", "sweater") and sleeve == 1.0:
            for k in SIDES:
                _band(d, arm[k], 0.9, 1, c2)
        elif kind == "tshirt":
            for k in SIDES:
                _band(d, arm[k], sleeve - 0.06, sleeve, c2)
    if top.get("pattern") == "stripes":
        for v in (0.12, 0.37, 0.62, 0.87):
            for k in SIDES:
                _band(d, T_TORSO[k], v, v + 0.12, c2)
            for arm in T_ARMS:
                for k in SIDES:
                    if v + 0.12 <= sleeve:
                        _band(d, arm[k], v, v + 0.12, c2)
    fx, fy, fw, fh = T_TORSO["front"]
    bx, by, bw, bh = T_TORSO["back"]
    if kind == "hoodie":
        for k in SIDES:
            _band(d, T_TORSO[k], 0.9, 1, c2)  # ribbed hem
        d.rectangle([fx + 28, fy + 74, fx + fw - 29, fy + 108], fill=_rgb(_shade(col, 0.8)))  # pocket
        d.line([fx + 64, fy + 6, fx + 64, fy + 74], fill=_rgb(c2), width=3)  # zip
        for x in (fx + 50, fx + 78):  # strings
            d.line([x, fy + 2, x, fy + 38], fill=(240, 240, 240, 255), width=3)
        d.rectangle([bx + 14, by, bx + bw - 15, by + 34], fill=_rgb(_shade(col, 0.82)))  # hood down the back
        d.rectangle([bx + 14, by + 34, bx + bw - 15, by + 38], fill=_rgb(c2))
    elif kind == "sweater":
        for k in SIDES:
            _band(d, T_TORSO[k], 0.88, 1, c2)
        d.pieslice([fx + 34, fy - 30, fx + fw - 35, fy + 26], 0, 180, fill=_rgb(c2))  # crew neck
        d.pieslice([fx + 42, fy - 24, fx + fw - 43, fy + 16], 0, 180, fill=_rgb(col))
    elif kind == "shirt_tie":
        d.polygon([(fx + 58, fy), (fx + 70, fy), (fx + 72, fy + 90), (fx + 64, fy + 102), (fx + 56, fy + 90)], fill=_rgb(c2))
    elif kind == "tshirt":
        d.pieslice([fx + 40, fy - 22, fx + fw - 41, fy + 18], 0, 180, fill=_rgb(c2))
    elif kind == "jacket":
        d.rectangle([fx + 44, fy, fx + fw - 45, fy + fh], fill=_rgb(c2))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def draw_pants(bottom, shoes="#222222"):
    from PIL import Image, ImageDraw
    kind, col = bottom.get("kind", "pants"), bottom.get("color", "#2c3e66")
    img = Image.new("RGBA", (585, 559), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for k in SIDES:
        _band(d, T_TORSO[k], 0.72, 1, col)
        _band(d, T_TORSO[k], 0.72, 0.78, _shade(col, 0.6))  # belt
    _band(d, T_TORSO["down"], 0, 1, col)
    length = {"shorts": 0.45, "skirt": 0.55}.get(kind, 1.0)
    for arm in T_ARMS:
        for k in SIDES:
            _band(d, arm[k], 0, length, col)
            _band(d, arm[k], 0.86, 1, shoes)
        _band(d, arm["up"], 0, 1, col)
        _band(d, arm["down"], 0, 1, shoes)
        if kind == "skirt":
            for k in SIDES:
                _band(d, arm[k], length - 0.05, length, _shade(col, 0.75))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def prepare(look, out, full=None):
    """Everything kit.py needs for one actor's "roblox" look, written into out/ (returns the manifest).
    full: the actor's whole look; its top/bottom/shoes are drawn when no shirt/pants item is given."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    full = full or {}
    skin = look.get("skin") or full.get("skin", "#f2c84b")
    pants = template_of(look.get("pants"), "Pants", "PantsTemplate")
    if not pants and full.get("bottom"):
        pants = draw_pants(full["bottom"], full.get("shoes", "#222222"))
    shirt = template_of(look.get("shirt"), "Shirt", "ShirtTemplate")
    if not shirt and full.get("top"):
        shirt = draw_shirt(full["top"])
    tee = tshirt_layer(look.get("tshirt"))
    man = {"skin": skin,
           "upper": composite(skin, [pants, shirt, tee], out / "upper.png", torso_only=(0,)),
           "lower": composite(skin, [pants], out / "lower.png"),
           "faces": {}, "accessories": []}
    faces = dict(look.get("faces") or {})
    if look.get("face"):
        faces.setdefault("default", look["face"])
    for expr, fid in faces.items():
        f = out / f"face-{expr}.png"
        f.write_bytes(image(fid))
        man["faces"][expr] = str(f)
    for aid in look.get("accessories", []):
        man["accessories"].append(accessory(aid, out))
    # the record for the character sheet: every item used, checked to exist and to be free
    man["items"] = []
    for key in ("shirt", "pants", "tshirt"):
        if look.get(key):
            man["items"].append({"use": key, **info(look[key])})
    for aid in look.get("accessories", []):
        man["items"].append({"use": "accessory", **info(aid)})
    for it in man["items"]:
        if not it["free"]:
            raise ValueError(f"{it['id']} {it['name']}: not free (price {it['price']})")
    man["drawn"] = [k for k, item in (("shirt", look.get("shirt") or look.get("tshirt")), ("pants", look.get("pants")))
                    if not item and (full.get("top" if k == "shirt" else "bottom"))]
    (out / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    return man


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1]
    if cmd == "info":
        for a in sys.argv[2:]:
            print(json.dumps(info(a), ensure_ascii=False))
    elif cmd == "search":
        print(json.dumps(search(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)))
    elif cmd == "browse":  # browse <kind> <keyword|-> <out.png> [pages]
        kw = None if sys.argv[3] == "-" else sys.argv[3]
        for a, nm in browse(sys.argv[2], kw, sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 1):
            print(a, nm)
    elif cmd == "prepare":
        full = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        print(json.dumps(prepare(full.get("roblox", full), sys.argv[3], full), indent=1))
