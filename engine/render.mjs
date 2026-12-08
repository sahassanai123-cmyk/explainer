// Render a project's scenes frame by frame and mux them with its voice and sound effects.
//   node render.mjs <project_dir>                    -> <project>/<name>.mp4
//   node render.mjs <project_dir> --draft            -> faster GPU encode, same frames
//   node render.mjs <project_dir> --stills 1,4,9     -> build/still_<sec>.png only (quick review)
//   node render.mjs <project_dir> --stills 4 --timeline build/preview/timeline.json   (stills on the preview voice)
//   node render.mjs <project_dir> --draft --half --timeline <t.json> --voice <v.wav> [--songs <s.wav>] --out <f.mp4>
//                                                    -> studio draft: half size, any voice, own file
import { chromium } from "playwright-core";
import { spawn, spawnSync } from "node:child_process";
import { existsSync, realpathSync, writeFileSync } from "node:fs";
import { ensureFfmpeg } from "./tools.mjs";
import { prepare, templateFor } from "./prepare.mjs";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";
import os from "node:os";

const ENGINE = path.dirname(fileURLToPath(import.meta.url));
// realpath expands Windows short names (SUPERB~1), which Chromium cannot open as file URLs
const PROJECT = realpathSync.native(path.resolve(process.argv[2] || "."));
const BUILD = path.join(PROJECT, "build");
const arg = name => process.argv.includes(name);

// --timeline picks another timing file (the studio's preview voice); the default is the real voice
const tArg = process.argv.indexOf("--timeline");
// --format 1920x1080 picks one of a documentary's sizes
const fArg = process.argv.indexOf("--format");
const [fw, fh] = fArg > 0 ? process.argv[fArg + 1].split("x").map(Number) : [];
const { timeline, profile, script } = prepare(PROJECT, tArg > 0 ? path.resolve(process.argv[tArg + 1]) : path.join(BUILD, "timeline.json"),
  undefined, fw ? { format: { width: fw, height: fh } } : {});
const FPS = profile.format.fps;
const { width: W, height: H } = profile.format;
ensureFfmpeg();

const stillsArg = process.argv.indexOf("--stills");
const stills = stillsArg > 0 ? process.argv[stillsArg + 1].split(",").map(Number) : null;

// Below-normal priority (inherited by Edge and ffmpeg) keeps the computer responsive while rendering;
// it only gives way to other programs, so an idle machine renders just as fast.
try { os.setPriority(os.constants.priority.PRIORITY_BELOW_NORMAL); } catch {}
const browser = await chromium.launch({ channel: "msedge" });
async function openPage(quiet) {
  // --half: the same layout captured at 540x960, for quick drafts
  const p = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: arg("--half") ? 0.5 : 1 });
  if (!quiet) {
    p.on("pageerror", e => console.error("page error:", e.message));
    p.on("console", m => { if (m.type() === "error") console.error("page console:", m.text()); });
    p.on("requestfailed", r => console.error("load failed:", r.url(), r.failure()?.errorText));
  }
  await p.addInitScript(([t, pr]) => { window.TIMELINE = t; window.PROFILE = pr; }, [timeline, profile]);
  await p.goto(pathToFileURL(path.join(ENGINE, templateFor(script))).href);
  await p.evaluate(() => window.READY);
  return p;
}
const page = await openPage(false);

// The GPU encoder when this machine has a working one, else x264 on the CPU.
function videoCodec() {
  const probeNv = spawnSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
    "-c:v", "h264_nvenc", "-f", "null", "-"]);
  if (probeNv.status === 0) {
    return arg("--draft")
      ? ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"]
      : ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "21", "-b:v", "0", "-maxrate", "12M", "-bufsize", "24M", "-profile:v", "high"];
  }
  return ["-c:v", "libx264", "-preset", arg("--draft") ? "veryfast" : "medium", "-crf", "18"];
}

if (stills) {
  for (const s of stills) {
    const frame = Math.round(s * FPS);
    await page.evaluate(([t, f]) => window.seekTo(t, f), [frame / FPS, frame]);
    writeFileSync(path.join(BUILD, `still_${s}.png`), await page.screenshot({ type: "png" }));
  }
  console.log(`wrote ${stills.length} stills`);
} else {
  // sound effects follow the cues the template registered while building
  const events = await page.evaluate(() => window.SFX_EVENTS);
  writeFileSync(path.join(BUILD, "sfx.json"), JSON.stringify({ total: timeline.total, events }));
  const py = spawnSync("python", [path.join(ENGINE, "sfx.py"), PROJECT], { stdio: "inherit" });
  if (py.status !== 0) throw new Error("sfx.py failed");

  const name = script.name || path.basename(PROJECT);
  const outArg = process.argv.indexOf("--out");
  // a documentary is exported once per size, so its files carry the size
  const out = outArg > 0 ? path.resolve(process.argv[outArg + 1])
    : path.join(PROJECT, ["documentary", "editorial"].includes(script.style) ? `${name}-${W}x${H}.mp4` : `${name}.mp4`);
  const vArg = process.argv.indexOf("--voice");
  const voice = vArg > 0 ? path.resolve(process.argv[vArg + 1]) : path.join(BUILD, "voice.wav");
  const frames = Math.round(timeline.total * FPS);
  const video = videoCodec();

  // Several pages capture different stretches of the video at once, each piping JPEG frames into
  // its own encoder; the pieces are then joined without re-encoding and the sound is added.
  const wArg = process.argv.indexOf("--workers");
  const workers = Math.max(1, Math.min(frames, wArg > 0 ? +process.argv[wArg + 1] : Math.min(6, Math.max(2, Math.floor(os.cpus().length / 2)))));
  const per = Math.ceil(frames / workers);
  // CDP ignores the page's device scale, so --half asks for the smaller size itself
  const CLIP = { x: 0, y: 0, width: W, height: H, scale: arg("--half") ? 0.5 : 1 };
  const pages = [page, ...(await Promise.all([...Array(workers - 1)].map(() => openPage(true))))];
  let done = 0;
  const t0 = Date.now();
  const segs = await Promise.all(pages.map(async (pg, k) => {
    const from = k * per, to = Math.min(frames, from + per);
    const seg = path.join(BUILD, `seg_${k}.mp4`);
    if (from >= to) return null;
    // CDP's optimizeForSpeed capture costs Edge ~10% less CPU per frame than page.screenshot
    const cdp = await pg.context().newCDPSession(pg);
    const ff = spawn("ffmpeg", ["-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", String(FPS), "-i", "-",
      ...video, "-pix_fmt", "yuv420p", "-r", String(FPS), seg], { stdio: ["pipe", "inherit", "inherit"] });
    for (let f = from; f < to; f++) {
      await pg.evaluate(([t, i]) => window.seekTo(t, i), [f / FPS, f]);
      const { data } = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 95, optimizeForSpeed: true, clip: CLIP });
      const jpg = Buffer.from(data, "base64");
      if (!ff.stdin.write(jpg)) await new Promise(r => ff.stdin.once("drain", r));
      if (++done % 90 === 0) process.stdout.write(`\rframe ${done}/${frames}`);
    }
    ff.stdin.end();
    await new Promise((res, rej) => ff.on("close", c => (c === 0 ? res() : rej(new Error("ffmpeg exit " + c)))));
    return seg;
  }));
  const list = path.join(BUILD, "segments.txt");
  writeFileSync(list, segs.filter(Boolean).map(s => `file '${s.replace(/\\/g, "/")}'`).join("\n"));
  // song hooks (songs.py) ride on their own track when the script has any
  // (a voice given with --voice is the Studio's preview voice: the free one has the hooks mixed in
  // already; with the real voice the Studio passes its hooks with --songs, as its preview plays them)
  const sArg = process.argv.indexOf("--songs");
  const songs = sArg > 0 ? path.resolve(process.argv[sArg + 1]) : path.join(BUILD, "songs.wav");
  const withSongs = (sArg > 0 || vArg < 0 && script.lines.some(l => l.song)) && existsSync(songs);
  // a viral clip's own music bed (music.py), only when its script asks for one ("music": a mood);
  // off by default: the user wants voice and sound effects only
  let music = null;
  if (script.style === "viral" && script.music && script.music !== "none") {
    music = path.join(BUILD, "music.wav");
    const mu = spawnSync("python", [path.join(ENGINE, "music.py"), PROJECT, "--total", String(timeline.total), "--out", music, "--voice", voice], { stdio: "inherit" });
    if (mu.status !== 0) throw new Error("music.py failed");
  }
  // every sound through the Studio's own mixer (mix.py): the audio tracks with their clips, levels,
  // fades and volume envelopes, the same mix the preview plays; then one loudness pass
  const mixed = path.join(BUILD, "mix.wav");
  const mx = spawnSync("python", [path.join(ENGINE, "mix.py"), PROJECT, "--out", mixed, "--total", String(timeline.total),
    "--voice", voice, "--sfx", path.join(BUILD, "sfx.wav"), ...(withSongs ? ["--songs", songs] : []), ...(music ? ["--music", music] : [])],
    { stdio: "inherit" });
  if (mx.status !== 0) throw new Error("mix.py failed");
  const join = spawnSync("ffmpeg", [
    "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", list,
    "-i", mixed,
    "-filter_complex", `[1:a]loudnorm=I=${profile.loudness_lufs}:TP=-1:LRA=11[a]`,
    "-map", "0:v", "-map", "[a]", "-c:v", "copy",
    "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
    "-frames:v", String(frames), "-shortest", "-movflags", "+faststart", out,
  ], { stdio: "inherit" });
  if (join.status !== 0) throw new Error("joining the video segments failed");
  console.log(`\rrendered ${frames} frames on ${workers} pages (${video[1]}) in ${((Date.now() - t0) / 1000).toFixed(1)}s -> ${out}`);
}
await browser.close();
