// Shared helpers for the Node side of the engine.
import { spawnSync } from "node:child_process";
import { readdirSync } from "node:fs";
import path from "node:path";

// Put ffmpeg on PATH even when this process started before it was installed.
export function ensureFfmpeg() {
  if (spawnSync("ffmpeg", ["-version"], { stdio: "ignore" }).status === 0) return;
  const root = path.join(process.env.LOCALAPPDATA || "", "Microsoft", "WinGet", "Packages");
  try {
    for (const pkg of readdirSync(root).filter(d => d.startsWith("Gyan.FFmpeg"))) {
      for (const build of readdirSync(path.join(root, pkg)).filter(d => d.startsWith("ffmpeg-"))) {
        process.env.PATH += path.delimiter + path.join(root, pkg, build, "bin");
        return;
      }
    }
  } catch {}
  throw new Error("ffmpeg not found. Install it with: winget install Gyan.FFmpeg");
}

// Width, height and duration of a media file.
export function probe(file) {
  const r = spawnSync("ffprobe", ["-v", "error", "-select_streams", "v:0",
    "-show_entries", "stream=width,height:format=duration", "-of", "json", file], { encoding: "utf8" });
  const j = JSON.parse(r.stdout || "{}");
  const st = (j.streams || [])[0] || {};
  return { width: st.width, height: st.height, duration: parseFloat((j.format || {}).duration) || null };
}
