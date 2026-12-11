// Turn a project's script.json + a timeline into the data template.html builds from.
// Shared by render.mjs (file URLs) and the studio preview (URLs on its own server).
//   node prepare.mjs <project_dir> <timeline.json> <url_prefix> [WxH]   -> prints the data as JSON
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, realpathSync, statSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { ensureFfmpeg, probe } from "./tools.mjs";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const ENGINE = path.dirname(fileURLToPath(import.meta.url));

export function loadProfile() {
  return JSON.parse(readFileSync(path.join(ENGINE, "..", "profile.json"), "utf8"));
}

// The page a project is built with: real-photo documentaries have their own template.
export function templateFor(script) {
  return { documentary: "docu.html", editorial: "editorial.html", viral: "viral.html", town: "viral.html" }[script.style] || "template.html";
}

// When a cue is spoken in a timeline line (null when it is not in say).
function line_cue(l, text) {
  const i = l.say.indexOf(text);
  return i >= 0 && l.charT ? l.charT[i] : null;
}

// Hand adjustments for one video size. A documentary is exported in several sizes, so its
// scenes keep one set per size ("tweaks@1920x1080"); an explainer has a single "tweaks".
export function tweaksFor(scene, width, height, docu) {
  return (docu ? scene[`tweaks@${width}x${height}`] : scene.tweaks) || {};
}

// The name to credit for a media file (its media/sources.json entry): the credit media.py
// recorded (a YouTube channel, a photo's author), else the site it came from.
export function creditOf(src) {
  if (!src) return null;
  if (src.credit) return src.credit;
  if (src.source && !src.url) return null;  // a cut-out of another file: credited through that one
  const u = src.page || src.url;
  if (!u) return null;
  try {
    const host = new URL(u).hostname.replace(/^www\.|^m\./, "");
    const known = { "youtube.com": "YouTube", "youtu.be": "YouTube", "commons.wikimedia.org": "Wikimedia Commons",
      "upload.wikimedia.org": "Wikimedia Commons" };
    return known[host] || host;
  } catch { return null; }
}

// urlFor maps a file inside the project to the URL the page loads it from.
// opts.format ({ width, height }) picks one of a documentary's sizes.
export function prepare(project, timelinePath, urlFor = f => pathToFileURL(f).href, opts = {}) {
  const profile = loadProfile();
  const script0 = JSON.parse(readFileSync(path.join(project, "script.json"), "utf8"));
  // the size: the caller's choice, else a documentary's first size, else the video's own
  // (script.json "format": { width, height }), else the profile's
  profile.format = { ...profile.format, ...(opts.format || (script0.formats || [])[0] || script0.format || {}) };
  const FPS = profile.format.fps;
  const BUILD = path.join(project, "build");
  const script = JSON.parse(readFileSync(path.join(project, "script.json"), "utf8"));
  const timeline = JSON.parse(readFileSync(timelinePath, "utf8"));
  // Visuals come from script.json so they can change without regenerating the voice;
  // timing comes from the timeline.
  if (timeline.lines.length !== script.lines.length) {
    throw new Error("script.json lines changed since the voice was made; run tts.py first");
  }
  // town: every line plays its rendered 3D shot (town.py), or its still while the shot is not made yet
  if (script.style === "town") {
    script.lines.forEach((l, i) => {
      const n = String(i + 1).padStart(2, "0"), s = l.scene || {};
      const shot = `media/shot-${n}.mp4`, still = `build/town/still-${n}.png`;
      const media = existsSync(path.join(project, shot)) ? shot : existsSync(path.join(project, still)) ? still : null;
      l.scene = { hl: s.hl, punch: s.punch, freeze: s.freeze, sfx: s.sfx, like: s.like, mark: s.mark, tweaks: s.tweaks,
        title: s.title, type: media && media.endsWith(".png") ? "photo" : "clip", media, start: 0, loop: false,
        missing: media ? null : "render the shot: python engine/town.py <project>" };
    });
  }
  timeline.lines = timeline.lines.map((l, i) => ({ ...script.lines[i], say: l.say, start: l.start, end: l.end, charT: l.charT,
    songAt: l.song }));
  // town: big karaoke subtitles, a title card on line 1
  timeline.town = script.style === "town";
  timeline.title = script.title || null;
  timeline.theme = script.theme || null;
  // The channel shown in the video: the video's own (script.json "channel_name" for an explainer,
  // "channel_handle" for a documentary or editorial; present but empty means none), else the
  // style's default in profile.json "channels", else the older per-style settings.
  const style = script.style || "explainer";
  const own = style === "explainer" ? "channel_name" : "channel_handle";
  const fallback = (profile.channels || {})[style]
    ?? (style === "explainer" ? profile.channel_name : style === "documentary" ? (profile.documentary || {}).channel_handle : null);
  const channel = (own in script ? script[own] : fallback) || null;
  timeline.channel_name = style === "explainer" ? channel : script.channel_name;
  profile.channel_name = style === "explainer" ? channel : profile.channel_name;
  // documentary and editorial: the @handle burned into every frame; whether 16:9 shows subtitles
  timeline.channel_handle = style === "explainer" ? script.channel_handle || null : channel;
  timeline.subtitles_16x9 = script.subtitles_16x9 !== false;
  // a documentary's look: "news" (sports-news style: headline, red labels, source credits, the
  // default) or "classic" (photos in tilted print borders, torn-paper cuts)
  timeline.look = script.look || (profile.documentary || {}).look || "news";
  // news: a headline kept on screen ([words] in accent) under a small red kicker pill
  timeline.headline = script.headline || null;
  timeline.kicker = script.kicker || null;
  // viral: the clip's name (picks its mark style) and the mark style it asks for
  timeline.name = script.name || path.basename(project);
  timeline.mark_style = script.mark_style || null;
  // how a documentary changes scenes: "tear" (paper ripped in two), "wipe" (a red swipe) or "fade"
  timeline.transition = script.transition || (timeline.look === "news" ? "wipe" : "tear");
  // words a subtitle row must never split: proper names (studio.json "names") and the
  // glossary's Thai readings, which the browser's word breaker does not know
  const studio = existsSync(path.join(project, "studio.json")) ? JSON.parse(readFileSync(path.join(project, "studio.json"), "utf8")) : {};
  timeline.keep_words = [...new Set([...(studio.names || []), ...Object.values(profile.say_glossary || {}), ...(script.keep_words || [])])]
    .filter(w => typeof w === "string" && /[ก-๛]/.test(w)).sort((a, b) => b.length - a.length);
  timeline.cast = Object.fromEntries(Object.entries(script.cast || {}).map(([k, v]) => [k, { name: v.name || k, narrator: !!v.narrator }]));
  // image paths in script.json are relative to the project; the page needs URLs
  for (const l of timeline.lines) {
    if (l.scene.src) l.scene.srcUrl = urlFor(path.resolve(project, l.scene.src));
  }
  // documentary media (any field named "media", at any depth) gets its URL alongside
  // width / height of a picture or clip (ffprobe), so editorial sticker frames take its shape
  const aspects = {};
  function aspectOf(file) {
    if (file in aspects) return aspects[file];
    const r = spawnSync("ffprobe", ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
      "-of", "csv=p=0:s=x", file], { encoding: "utf8" });
    const [w, h] = String(r.stdout || "").trim().split("x").map(Number);
    return (aspects[file] = w > 0 && h > 0 ? w / h : null);
  }
  function mediaUrls(o) {
    if (Array.isArray(o)) return o.forEach(mediaUrls);
    if (!o || typeof o !== "object") return;
    if (typeof o.media === "string") {
      o.mediaUrl = urlFor(path.resolve(project, o.media));
      if (editorial && o.mediaAspect === undefined) o.mediaAspect = aspectOf(path.resolve(project, o.media));
    }
    Object.values(o).forEach(mediaUrls);
  }
  const docu = script.style === "documentary";
  // viral: real viral footage, credited like a documentary
  const viral = script.style === "viral" || script.style === "town";
  const editorial = script.style === "editorial";
  // media.py analyze: is a picture a close-up, and where is its subject (hand settings win)
  const analysisFile = path.join(project, "media", "analysis.json");
  const analysis = existsSync(analysisFile) ? JSON.parse(readFileSync(analysisFile, "utf8")) : {};
  for (const l of timeline.lines) {
    const a = analysis[l.scene.media];
    if (a) {
      if (l.scene.closeup === undefined) l.scene.closeup = !!a.closeup;
      if (!l.scene.focus) l.scene.focus = { x: a.x, y: a.y };
    }
  }
  // news: who each picture or clip came from, shown as "ที่มา: ..." (scene "source" wins)
  const srcFile = path.join(project, "media", "sources.json");
  const sources = (docu || viral) && existsSync(srcFile) ? JSON.parse(readFileSync(srcFile, "utf8")) : {};
  for (const l of timeline.lines) {
    if (!docu && !viral) break;
    const s = l.scene, found = [];
    for (const h of [s, ...(Array.isArray(s.items) ? s.items : [])]) {
      const c = h && h.media && creditOf(sources[h.media]);
      if (c && !found.includes(c)) found.push(c);
    }
    s.credit = s.source || found.join(", ") || null;
  }
  for (const l of timeline.lines) {
    mediaUrls(l.scene);
    l.scene.tweaks = tweaksFor(l.scene, profile.format.width, profile.format.height, docu || editorial);
  }

  // Illustrations are inlined, so their parts can be animated by id.
  // Every "svg" (scene drawing, story actor, podium figure, scene figure) and every "bg" anywhere in a
  // scene gets its text alongside it as svgText / bgText.
  function inlineDrawings(o) {
    if (Array.isArray(o)) return o.forEach(inlineDrawings);
    if (!o || typeof o !== "object") return;
    if (typeof o.svg === "string") o.svgText = readFileSync(path.resolve(project, o.svg), "utf8");
    if (typeof o.bg === "string" && /\.svg$/i.test(o.bg)) o.bgText = readFileSync(path.resolve(project, o.bg), "utf8");
    Object.values(o).forEach(inlineDrawings);
  }
  for (const l of timeline.lines) inlineDrawings(l.scene);

  // Video scenes play pre-extracted frames, so every rendered frame shows exactly the right one.
  // Frames are cached in build/media/<hash>/ and reused while the source and trim are unchanged.
  for (const l of timeline.lines) {
    const s = l.scene;
    // explainer "video" scenes, and documentary clip/full scenes whose media is a video
    const clipFile = s.type === "video" ? s.src
      : (editorial || viral || ["clip", "full", "number", "quote"].includes(s.type)) && /\.(mp4|webm|mov|mkv|gif)$/i.test(s.media || "") ? s.media : null;
    if (!clipFile || !existsSync(path.resolve(project, clipFile))) continue;
    ensureFfmpeg();
    const src = path.resolve(project, clipFile);
    const speed = s.speed || 1;
    // "moment": the second in the file where the thing happens (the goal goes in). A scene is
    // usually shorter than its clip, and played from the top it would end before that moment, so
    // the part shown is picked to reach it about 60% into the scene, then hold its last frame.
    // "momentCue" (viral): the moment lands exactly when that word is spoken
    if (s.moment != null && s.momentCue && s.start == null && line_cue(l, s.momentCue) != null) {
      s.start = +Math.max(0, s.moment - (line_cue(l, s.momentCue) - l.start) * speed).toFixed(2);
      if (s.loop == null) s.loop = false;
    }
    if (s.moment != null && s.start == null) {
      const len = probe(src).duration || Infinity, show = (l.end - l.start + 0.3) * speed;
      s.start = +Math.max(0, Math.min(s.moment - show * 0.6, len - show)).toFixed(2);
      if (s.loop == null) s.loop = false;
    }
    const key = createHash("md5").update(JSON.stringify([clipFile, statSync(src).mtimeMs, s.start || 0, s.end || null, speed, FPS]))
      .digest("hex").slice(0, 12);
    const dir = path.join(BUILD, "media", key);
    if (!existsSync(path.join(dir, "done"))) {
      mkdirSync(dir, { recursive: true });
      // trim as a filter: input-side -ss/-to are not honoured for every format (GIFs ignore -to)
      const trim = `trim=start=${s.start || 0}${s.end ? `:end=${s.end}` : ""},setpts=PTS-STARTPTS`;
      const args = ["-v", "error", "-y", "-i", src, "-vf",
        `${trim},setpts=PTS/${speed},fps=${FPS},scale='min(1840,iw)':-2`, "-q:v", "3", path.join(dir, "%05d.jpg")];
      const r = spawnSync("ffmpeg", args, { stdio: ["ignore", "ignore", "pipe"] });
      if (r.status !== 0) {
        // a broken clip must not stop the preview: a documentary shows its missing-picture slot
        if (s.type === "video") throw new Error(`could not read frames from ${clipFile}`);
        console.error(`could not read frames from ${clipFile}`);
        continue;
      }
      writeFileSync(path.join(dir, "done"), "");
    }
    const count = readdirSync(dir).filter(f => f.endsWith(".jpg")).length;
    const { width, height } = probe(path.join(dir, "00001.jpg"));
    s.frames = { base: urlFor(dir) + "/", count, w: width, h: height };
  }
  return { timeline, profile, script };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const project = realpathSync.native(path.resolve(process.argv[2]));
  const prefix = process.argv[4];
  const urlFor = f => prefix + path.relative(project, f).split(path.sep).map(encodeURIComponent).join("/");
  // optional 5th argument: a documentary's size, e.g. 1920x1080
  const [w, h] = (process.argv[5] || "").split("x").map(Number);
  const { timeline, profile } = prepare(project, path.resolve(process.argv[3]), urlFor, w ? { format: { width: w, height: h } } : {});
  process.stdout.write(JSON.stringify({ timeline, profile }));
}
