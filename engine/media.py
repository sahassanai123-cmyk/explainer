"""Find, fetch, cut out and record the real photos and clips of a documentary video.

Every command prints JSON on stdout; on failure it prints {"error": ...} and exits 1.
Candidates land in <project>/media/cand/; `use` moves the chosen one into media/.
Where every file came from is kept in <project>/media/sources.json.

    python media.py commons <project> "<query>" [--n 8]     Wikimedia Commons search, downloads candidates
    python media.py grab    <project> <page_url> [--n 4]    the main pictures of a web page (og:image first)
    python media.py url     <project> <image_url> [--page <page_url>]
    python media.py yt      <project> "<query>" [--n 5] [--views] [--cc]
                                                             YouTube search, metadata only; --views: most
                                                             viewed first; --cc: Creative Commons only
    python media.py stories <project> <category|any> [--n 12] [--cc]   (skips videos used before)
    python media.py used <project>                    viral clips made so far: topic, story, videos
                                                             viral-clip story ideas for a category (animals,
                                                             cats, dogs, funny, places, kindness, nature) or
                                                             any words: most viewed YouTube videos, merged
    python media.py yt-sheet <project> <video_url>          storyboard contact sheet with timestamps
    python media.py clip    <project> <video_url> <start> <end>   only those seconds, muted
    python media.py song    <project> <video_url> [--title "<song>"] [--hook "<hook lyric>"]
                                                             a song's audio (media/audio/<id>.m4a), timed
                                                             lyrics, and where its hook or riff is
    python media.py cutout  <project> <media/file>           person cut out of the background (PNG)
    python media.py sheet   <project> <files...>             numbered contact sheet to look at
    python media.py use     <project> <media/cand/file> <scene#> [--as <name>]
    python media.py frames  <project> <media/clip.mp4> [--from s] [--to s] [--fps n] [--grid]
                                                             2 frames a second, stamped: find the scene's "moment";
                                                             --grid: bigger, with a 0-1 grid to place a viral "mark"
    python media.py credits <project>                       fill in older clips' on-screen credit (YouTube channel)
    python media.py analyze <project> [media/file ...]       close-up or wide shot, and where the person is
                                                             (default: every picture and clip in media/)
"""
import datetime
import hashlib
import html.parser
import io
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

UA = "ExplainerStudio/0.1 (personal video tool) python-urllib"
MIN_SIDE = 480
VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv")


# ---- small pieces (tested directly) ---------------------------------------------------------

class _Images(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta, self.imgs = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and (a.get("property") or a.get("name") or "").lower() in ("og:image", "og:image:url", "twitter:image") and a.get("content"):
            self.meta.append(a["content"])
        elif tag == "img":
            src = a.get("src") or a.get("data-src") or ""
            try:
                w, h = int(a.get("width") or 0), int(a.get("height") or 0)
            except ValueError:
                w = h = 0
            self.imgs.append((src, w, h))


def parse_page_images(page_html, base):
    """The page's main pictures, best first: og:image / twitter:image, then <img>s that are not
    known to be small, as absolute URLs without duplicates."""
    p = _Images()
    p.feed(page_html)
    found = list(p.meta)
    # bigger declared images first; undeclared sizes after them
    imgs = sorted(p.imgs, key=lambda i: -(i[1] * i[2]))
    found += [src for src, w, h in imgs if src and not ((w and w < MIN_SIDE) or (h and h < MIN_SIDE * 0.5))]
    out = []
    for u in found:
        if u.startswith("data:"):
            continue
        u = urllib.parse.urljoin(base, u)
        if u not in out:
            out.append(u)
    return out


def valid_image(path, min_side=MIN_SIDE):
    """A complete picture file whose shorter side is at least min_side pixels."""
    try:
        with Image.open(path) as im:
            im.load()
            return min(im.size) >= min_side
    except Exception:
        return False


def safe_name(url):
    """A short file name for a URL: readable stem + hash, the URL's image extension."""
    path = urllib.parse.urlparse(url).path
    stem = Path(urllib.parse.unquote(path)).stem
    ext = Path(path).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif") + VIDEO_EXT:
        ext = ".jpg"
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:40] or "img"
    return f"{stem}-{hashlib.md5(url.encode()).hexdigest()[:6]}{ext}"


def record(project, path, **info):
    """Remember where a media file came from (media/sources.json, keyed by project-relative path)."""
    project = Path(project)
    f = project / "media" / "sources.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    entry = data.setdefault(str(path).replace("\\", "/"), {"added": datetime.date.today().isoformat()})
    entry.update({k: v for k, v in info.items() if v is not None})
    f.write_bytes(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
    return entry


def contact_sheet(paths, out, cell=360):
    """Pictures side by side, each numbered from 1, to look at in one go."""
    paths = [Path(p) for p in paths]
    cols = min(4, len(paths))
    rows = -(-len(paths) // cols)
    sheet = Image.new("RGB", (cols * (cell + 10) + 10, rows * (cell + 10) + 10), (34, 34, 34))
    try:
        font = ImageFont.truetype("arialbd.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    for k, p in enumerate(paths):
        try:
            im = Image.open(p).convert("RGB")
        except Exception:
            im = Image.new("RGB", (cell, cell), (90, 0, 0))
        im.thumbnail((cell, cell))
        x, y = 10 + (k % cols) * (cell + 10), 10 + (k // cols) * (cell + 10)
        sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        d = ImageDraw.Draw(sheet)
        d.rectangle((x, y, x + 54, y + 46), fill=(255, 210, 63))
        d.text((x + 10, y + 4), str(k + 1), fill=(0, 0, 0), font=font)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


# ---- network --------------------------------------------------------------------------------

def fetch(url, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
                return r.read(), r.headers.get_content_type()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and k < tries - 1:
                time.sleep(4 * (k + 1))
                continue
            raise


def download(project, url, page=None, sub="cand", **info):
    """One picture into media/<sub>/, kept only when it is a real image of usable size."""
    data, ctype = fetch(url)
    out = Path(project) / "media" / sub / safe_name(url)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    part.write_bytes(data)
    if not valid_image(part):
        part.unlink()
        return None
    part.replace(out)
    rel = out.relative_to(project).as_posix()
    with Image.open(out) as im:
        w, h = im.size
    record(project, rel, url=url, page=page, kind="image", w=w, h=h, **info)
    return {"file": rel, "url": url, "page": page, "w": w, "h": h, **{k: v for k, v in info.items() if v}}


def commons(project, query, n=8):
    params = {"action": "query", "generator": "search", "gsrsearch": query + " filetype:bitmap", "gsrnamespace": 6,
              "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 1280, "format": "json"}
    data = json.loads(fetch("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))[0])
    out = []
    for p in sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        ii = p["imageinfo"][0]
        meta = ii.get("extmetadata", {})
        desc = re.sub(r"<[^>]+>", "", (meta.get("ImageDescription") or {}).get("value") or "")[:200]
        artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value") or "").strip()[:40]
        got = download(project, ii.get("thumburl") or ii["url"], page=ii.get("descriptionurl"),
                       license=(meta.get("LicenseShortName") or {}).get("value"), title=p["title"][5:], desc=desc,
                       credit=f"{artist} / Wikimedia Commons" if artist else "Wikimedia Commons")
        if got:
            out.append(got)
        time.sleep(1)
    return out


def grab(project, page_url, n=4):
    body, _ = fetch(page_url)
    urls = parse_page_images(body.decode("utf-8", "replace"), page_url)
    out = []
    for u in urls:
        if len(out) >= n:
            break
        try:
            got = download(project, u, page=page_url)
        except Exception:
            continue
        if got:
            out.append(got)
    return out


# ---- YouTube --------------------------------------------------------------------------------

def ytdlp(*args):
    return subprocess.run(["yt-dlp", "--js-runtimes", "node", "--no-warnings", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


# YouTube's search filters (the "sp" parameter): sort by views, Creative Commons only, or both
_SP = {(True, False): "CAM%3D", (False, True): "EgIwAQ%3D%3D", (True, True): "CAMSAjAB"}


def yt_search(query, n=5, views=False, cc=False):
    if views or cc:
        target = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp={_SP[(views, cc)]}"
        r = ytdlp("-J", "--flat-playlist", "--playlist-end", str(n), target)
    else:
        r = ytdlp("-J", "--flat-playlist", f"ytsearch{n}:{query}")
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-400:] or "yt-dlp failed")
    return [{"id": e.get("id"), "title": e.get("title"), "channel": e.get("channel"), "duration": e.get("duration"),
             "views": e.get("view_count"),
             "url": e.get("url") or f"https://www.youtube.com/watch?v={e.get('id')}"}
            for e in json.loads(r.stdout).get("entries", []) if e.get("id")][:n]


# searches behind each viral category; any other words are searched as they are
STORY_QUERIES = {
    "animals": ["animals caught on camera incredible", "wild animal rescue caught on camera", "predator vs prey unexpected ending"],
    "cats": ["cat saves", "cat caught on camera amazing", "hero cat"],
    "dogs": ["dog waits for owner", "dog rescue caught on camera", "loyal dog story"],
    "funny": ["funny animals caught on camera", "unexpected funny moment caught on camera"],
    "places": ["strangest town in the world", "most unusual place on earth drone"],
    "kindness": ["stranger helps caught on camera", "act of kindness caught on camera"],
    "nature": ["nature caught on camera rare", "rare natural phenomenon caught on camera"],
}


def used_stories():
    """Every viral clip already made (the projects in profile.json output_dir with style "viral"):
    its name, the topic it was made from, its first lines and the source videos, so a new clip
    never repeats a story or its footage."""
    from common import load_profile
    root = Path(load_profile()["output_dir"])
    out = []
    from common import project_dirs
    for sj in sorted(d / "script.json" for d in project_dirs(root)):
        try:
            script = json.loads(sj.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if script.get("style") != "viral":
            continue
        proj = sj.parent
        src, st = proj / "media" / "sources.json", proj / "studio.json"
        sources = json.loads(src.read_text(encoding="utf-8")) if src.exists() else {}
        topic = json.loads(st.read_text(encoding="utf-8")).get("topic") if st.exists() else None
        urls = sorted({v["url"] for v in sources.values() if isinstance(v, dict) and v.get("url")})
        out.append({"project": proj.name, "topic": topic, "category": script.get("category"),
                    "story": " ".join(l.get("say", "") for l in script.get("lines", [])[:3]),
                    "videos": urls, "ids": [video_id(u) for u in urls]})
    return out


def stories(category, n=12, cc=False):
    """Story ideas for a viral clip: the most viewed videos for the category's searches, merged and
    deduplicated, short ones (under 15 minutes) first. "any": every category. Videos an earlier
    viral clip already used are left out. Verify every story before using it."""
    seen = {i for u in used_stories() for i in u["ids"] if i}
    out = []
    queries = [q for qs in STORY_QUERIES.values() for q in qs[:1]] if category.lower() == "any"         else STORY_QUERIES.get(category.lower(), [category])
    for q in queries:
        for e in yt_search(q, n, views=True, cc=cc):
            if e["id"] in seen or (e.get("duration") or 0) > 900:
                continue
            seen.add(e["id"])
            out.append({**e, "query": q})
    out.sort(key=lambda e: -(e.get("views") or 0))
    return out[: n * 2]


def video_id(url):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    return (q.get("v") or [None])[0] or re.sub(r"[^A-Za-z0-9_-]", "", urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]) \
        or hashlib.md5(url.encode()).hexdigest()[:8]


def yt_sheet(project, url):
    """The video's storyboard (YouTube's own preview thumbnails) as one sheet, each cell stamped with
    its time, for choosing which seconds to cut."""
    r = ytdlp("-J", url)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-400:] or "yt-dlp failed")
    info = json.loads(r.stdout)
    sb = [f for f in info.get("formats", []) if str(f.get("format_id", "")).startswith("sb")]
    if not sb:
        raise RuntimeError("no storyboard for this video")
    fmt = max(sb, key=lambda f: f.get("width") or 0)
    cols, rows = fmt.get("columns") or 1, fmt.get("rows") or 1
    cells, t0 = [], 0.0
    for frag in fmt.get("fragments", []):
        data, _ = fetch(frag["url"])
        board = Image.open(io.BytesIO(data)).convert("RGB")
        cw, ch = board.width // cols, board.height // rows
        step = (frag.get("duration") or 0) / (cols * rows)
        for k in range(cols * rows):
            t = t0 + k * step
            if t > (info.get("duration") or 1e9):
                break
            cells.append((board.crop(((k % cols) * cw, (k // cols) * ch, (k % cols + 1) * cw, (k // cols + 1) * ch)), t))
        t0 += frag.get("duration") or 0
    per = 8
    cw, ch = cells[0][0].size
    sheet = Image.new("RGB", (per * cw, -(-len(cells) // per) * (ch + 18)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, (im, t) in enumerate(cells):
        x, y = (k % per) * cw, (k // per) * (ch + 18)
        sheet.paste(im, (x, y))
        d.text((x + 3, y + ch + 2), f"{int(t // 60)}:{int(t % 60):02d}", fill=(255, 210, 63))
    out = Path(project) / "media" / "cand" / f"sheet-{video_id(url)}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return {"sheet": str(out), "title": info.get("title"), "duration": info.get("duration")}


_CHANNELS = {}


def yt_meta(url):
    """Who posted a video and under which licence: {channel, license} (None when unknown)."""
    vid = video_id(url)
    if vid not in _CHANNELS:
        r = ytdlp("--skip-download", "--no-playlist", "--print", "%(channel,uploader)s	%(license)s", url)
        row = (r.stdout.strip().splitlines() or [""])[0].split("	") if not r.returncode else []
        clean = lambda v: v if v and v not in ("NA", "None") else None
        _CHANNELS[vid] = {"channel": clean(row[0]) if row else None, "license": clean(row[1]) if len(row) > 1 else None}
    return _CHANNELS[vid]


def yt_channel(url):
    """The channel that posted a video, credited on screen as the clip's source (None if unknown)."""
    return yt_meta(url)["channel"]


def frames(project, rel, fps=2, start=None, end=None, grid=False):
    """A clip's frames as one sheet, each stamped with its second in the file, for finding the
    moment (the goal, the save) a scene must show: set it as the scene's "moment".
    start/end: only that part; grid: bigger frames with a 0-1 grid, to read a viral "mark"'s x, y."""
    project = Path(project)
    src = project / rel
    tmp = project / "media" / "cand" / f"frames-{src.stem}"
    tmp.mkdir(parents=True, exist_ok=True)
    for old in tmp.glob("*.jpg"):
        old.unlink()
    t0 = float(start or 0)
    cut = (["-ss", str(t0)] if start is not None else []) + (["-to", str(end)] if end is not None else [])
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, "-i", str(src), "-vf", f"fps={fps},scale={480 if grid else 320}:-2",
                        str(tmp / "%04d.jpg")], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-400:] or "ffmpeg failed")
    shots = sorted(tmp.glob("*.jpg"))
    if not shots:
        raise RuntimeError("no frames")
    per = 4 if grid else 6
    w, h = Image.open(shots[0]).size
    sheet = Image.new("RGB", (per * w, -(-len(shots) // per) * (h + 22)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, f in enumerate(shots):
        x, y = (k % per) * w, (k // per) * (h + 22)
        sheet.paste(Image.open(f), (x, y))
        if grid:  # tenths of the picture: x across, y down, as a "mark" takes them
            for g in range(1, 10):
                col = (255, 255, 0) if g == 5 else (255, 255, 255)
                d.line([(x + w * g / 10, y), (x + w * g / 10, y + h)], fill=col, width=1)
                d.line([(x, y + h * g / 10), (x + w, y + h * g / 10)], fill=col, width=1)
                d.text((x + w * g / 10 + 2, y + 2), f".{g}", fill=(255, 255, 0))
                d.text((x + 2, y + h * g / 10 + 2), f".{g}", fill=(0, 255, 255))
        d.text((x + 4, y + h + 4), f"{t0 + k / fps:.1f}s", fill=(255, 210, 63))
    out = project / "media" / "cand" / f"frames-{src.stem}{'-grid' if grid else ''}{f'-{t0:g}' if start is not None else ''}.png"
    sheet.save(out)
    shutil.rmtree(tmp, ignore_errors=True)
    return {"sheet": str(out), "seconds": round(len(shots) / fps, 1)}


def credits(project):
    """Fill in the on-screen credit of older clips (the YouTube channel), for the news look."""
    f = Path(project) / "media" / "sources.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    done = {}
    for rel, e in data.items():
        if e.get("credit") or "youtu" not in (e.get("url") or ""):
            continue
        c = yt_channel(e["url"])
        if c:
            e["credit"] = done[rel] = c
    if done:
        f.write_bytes(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
    return done


def clip(project, url, start, end):
    """Only start..end seconds of a video, without sound, as media/clip-<id>-<start>.mp4."""
    project = Path(project)
    vid, s0 = video_id(url), f"{float(start):g}"
    media = project / "media"
    media.mkdir(exist_ok=True)
    stem = f"clip-{vid}-{s0}"
    out = media / f"{stem}.mp4"

    def cleanup():
        for p in media.glob(stem + ".part*"):
            p.unlink(missing_ok=True)

    raw = media / f"{stem}.part.mp4"
    r = ytdlp("-f", "bv*/b", "-S", "res:1080,vcodec:h264,ext:mp4", "--download-sections", f"*{start}-{end}",
              "--force-keyframes-at-cuts", "--no-playlist", "-o", str(raw), url)
    if r.returncode or not raw.exists():
        cleanup()
        raise RuntimeError((r.stderr or "").strip()[-400:] or "yt-dlp failed")
    m = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-an", "-c:v", "copy", "-movflags", "+faststart", str(out)],
                       capture_output=True, text=True)
    cleanup()
    if m.returncode:
        out.unlink(missing_ok=True)
        raise RuntimeError(m.stderr.strip()[-400:] or "ffmpeg failed")
    rel = out.relative_to(project).as_posix()
    meta = yt_meta(url)
    record(project, rel, url=url, kind="clip", start=float(start), end=float(end), credit=meta["channel"], license=meta["license"])
    try:  # close-up or wide shot, for the tall format
        kind = analyze(project, [rel])[rel]
    except Exception:
        kind = None
    return {"file": rel, "start": float(start), "end": float(end), "shot": kind, "license": meta["license"]}


def song(project, url, title=None, hook=None):
    """A song's audio (editorial style hooks) as media/audio/<id>.m4a, its sung lines with their
    times (faster-whisper, word by word), and where its hook is (hooks.py): {"file", "hooks":
    [{kind, start, end, lyric, why}], "lyrics": [[start, end, text]]}. Name the song (--title) and
    the hook lyric as you know it (--hook "Billie Jean is not my lover") for the surest pick."""
    import hooks
    project = Path(project)
    out_dir = project / "media" / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    vid = video_id(url)
    out = out_dir / f"{vid}.m4a"
    if not out.exists():
        r = ytdlp("-f", "bestaudio", "-x", "--audio-format", "m4a", "--no-playlist", "-o", str(out_dir / f"{vid}.%(ext)s"), url)
        if r.returncode or not out.exists():
            raise RuntimeError((r.stderr or "").strip()[-400:] or "yt-dlp failed")
    rel = out.relative_to(project).as_posix()
    record(project, rel, url=url, kind="song")
    lyr = out.with_suffix(".lyrics.json")
    lyrics = json.loads(lyr.read_text(encoding="utf-8")) if lyr.exists() else []
    # older files hold whole segments without word times, which often start seconds early
    if not lyrics or len(lyrics[0]) < 4:
        lyrics = hooks.transcribe(out)
        lyr.write_text(json.dumps(lyrics, ensure_ascii=False), encoding="utf-8")
    found = hooks.find(out, lyrics, title, hook)
    out.with_suffix(".hooks.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"file": rel, "hooks": found, "lyrics": [l[:3] for l in lyrics]}


# ---- local ------------------------------------------------------------------------------------

def cutout(project, rel):
    """The person in a photo cut out of the background (rembg), trimmed to them, as <stem>-cut.png."""
    from rembg import remove
    project = Path(project)
    src = project / rel
    im = remove(Image.open(src).convert("RGB"))
    box = im.getchannel("A").point(lambda a: 255 if a > 16 else 0).getbbox()
    if not box:
        raise RuntimeError("nobody found to cut out")
    out = project / "media" / f"{src.stem}-cut.png"
    im.crop(box).save(out)
    outrel = out.relative_to(project).as_posix()
    srcinfo = json.loads((project / "media" / "sources.json").read_text(encoding="utf-8")).get(Path(rel).as_posix(), {}) \
        if (project / "media" / "sources.json").exists() else {}
    record(project, outrel, kind="cutout", source=Path(rel).as_posix(), url=srcinfo.get("url"), page=srcinfo.get("page"),
           license=srcinfo.get("license"), credit=srcinfo.get("credit"))
    return {"file": outrel}


def shot_kind(masks):
    """From person masks (2-D arrays, 1 = person) of a few frames: is it a close-up, and where is
    the subject's head (0-1)? The head is taken near the top of the person: down 15% of their
    height, across at the middle of their top 30% (so a raised arm doesn't pull it sideways).
    Cropping on the head keeps faces in frame; the middle of the body cut them off.
    A close-up has people covering at least an eighth of the frame, or one standing taller than half of it."""
    import numpy as np
    area, xs, ys, tall = [], [], [], []
    for m in masks:
        m = np.asarray(m, dtype=float) > 0.5
        frac = m.mean()
        area.append(frac)
        if frac > 0.002:
            yy, xx = np.nonzero(m)
            top, h = yy.min(), yy.max() - yy.min() + 1
            xs.append(float(np.median(xx[yy < top + 0.3 * h])) / m.shape[1])
            ys.append((top + 0.15 * h) / m.shape[0])
            tall.append(h / m.shape[0])
    a = float(np.median(area)) if area else 0.0
    closeup = a >= 0.125 or (bool(tall) and float(np.median(tall)) > 0.5 and a >= 0.05)
    return {"closeup": bool(closeup), "x": round(float(np.median(xs)), 3) if xs else 0.5,
            "y": round(float(np.median(ys)), 3) if ys else 0.4, "area": round(a, 3)}


def analyze(project, rels=None):
    """Close-up or wide shot for each picture and clip (three frames of a clip), saved in
    media/analysis.json; the documentary page crops close-ups to fill a tall screen."""
    import numpy as np
    from rembg import new_session, remove
    project = Path(project)
    media = project / "media"
    rels = rels or [p.relative_to(project).as_posix() for p in sorted(media.glob("*"))
                    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") + VIDEO_EXT and not p.stem.endswith("-cut")]
    out_file = media / "analysis.json"
    done = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}
    session = new_session("u2net_human_seg")
    for rel in rels:
        src = project / rel
        frames = []
        if src.suffix.lower() in VIDEO_EXT:
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                       capture_output=True, text=True).stdout.strip() or 0)
            for t in (dur * 0.2, dur * 0.5, dur * 0.8):
                r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=320:-2",
                                    "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True)
                if r.returncode == 0 and r.stdout:
                    frames.append(Image.open(io.BytesIO(r.stdout)).convert("RGB"))
        else:
            im = Image.open(src).convert("RGB")
            im.thumbnail((320, 320))
            frames.append(im)
        masks = [np.asarray(remove(f, session=session, only_mask=True)) / 255.0 for f in frames]
        done[rel] = shot_kind(masks)
    out_file.write_bytes(json.dumps(done, ensure_ascii=False, indent=1).encode("utf-8"))
    return {r: done[r] for r in rels}


def use(project, rel, scene, name=None):
    """Move a candidate into media/ for a scene, keeping where it came from."""
    project = Path(project)
    src = project / rel
    dst = project / "media" / (name + src.suffix if name else src.name)
    shutil.move(str(src), str(dst))
    f = project / "media" / "sources.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    info = data.pop(Path(rel).as_posix(), {})
    f.write_bytes(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
    out = dst.relative_to(project).as_posix()
    record(project, out, **info, scene=int(scene))
    try:  # where the person is, so the picture is cropped on their face
        analyze(project, [out])
    except Exception:
        pass
    return {"file": out}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    def opt(name, default=None):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return default
    try:
        n = int(opt("--n", 0)) or None
        views, cc, grid = "--views" in argv, "--cc" in argv, "--grid" in argv
        argv = [a for a in argv if a not in ("--views", "--cc", "--grid")]
        opt_from, opt_to, opt_fps = opt("--from"), opt("--to"), opt("--fps")
        page, as_name = opt("--page"), opt("--as")
        opt_title, opt_hook = opt("--title"), opt("--hook")
        cmd, project, *rest = argv
        if cmd == "commons":
            out = commons(project, rest[0], n or 8)
        elif cmd == "grab":
            out = grab(project, rest[0], n or 4)
        elif cmd == "url":
            out = download(project, rest[0], page=page) or {"error": "not a usable image (too small or not a picture)"}
        elif cmd == "yt":
            out = yt_search(rest[0], n or 5, views=views, cc=cc)
        elif cmd == "used":
            out = used_stories()
        elif cmd == "stories":
            out = stories(rest[0], n or 12, cc=cc)
        elif cmd == "yt-sheet":
            out = yt_sheet(project, rest[0])
        elif cmd == "clip":
            out = clip(project, rest[0], rest[1], rest[2])
        elif cmd == "song":
            out = song(project, rest[0], opt_title, opt_hook)
        elif cmd == "cutout":
            out = cutout(project, rest[0])
        elif cmd == "sheet":
            out = {"sheet": str(contact_sheet([Path(project) / r for r in rest],
                                               Path(project) / "media" / "cand" / f"look-{int(time.time())}.png"))}
        elif cmd == "use":
            out = use(project, rest[0], rest[1], as_name)
        elif cmd == "frames":
            out = frames(project, rest[0], float(opt_fps or (1 if grid else 2)), opt_from, opt_to, grid)
        elif cmd == "credits":
            out = credits(project)
        elif cmd == "analyze":
            out = analyze(project, rest or None)
        else:
            raise RuntimeError(f"unknown command {cmd}")
    except Exception as e:  # one JSON answer either way, for Claude to read
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 1 if isinstance(out, dict) and "error" in out else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
