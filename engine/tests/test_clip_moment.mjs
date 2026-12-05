// node tests/test_clip_moment.mjs: a clip scene with "moment" shows the part leading to it
import assert from "node:assert/strict";
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { prepare } from "../prepare.mjs";
import { probe } from "../tools.mjs";
import { fixture } from "./docu_page.mjs";

const dir = mkdtempSync(path.join(os.tmpdir(), "moment-"));
try {
  cpSync(fixture("docu-scenes"), dir, { recursive: true });
  const len = probe(path.join(dir, "media", "clip.mp4")).duration;
  const script = JSON.parse(readFileSync(path.join(dir, "script.json"), "utf8"));
  const i = script.lines.findIndex(l => l.scene.type === "clip");
  const run = scene => {
    script.lines[i].scene = { type: "clip", media: "media/clip.mp4", ...scene };
    writeFileSync(path.join(dir, "script.json"), JSON.stringify(script));
    const { timeline } = prepare(dir, path.join(dir, "build", "timeline.json"));
    return timeline.lines[i];
  };
  // no moment: from the top, as before
  assert.equal(run({}).scene.start, undefined);
  // a moment late in the clip: the window ends at the clip's end and holds the last frame
  let l = run({ moment: len - 0.2 });
  const show = l.end - l.start + 0.3;
  assert.ok(Math.abs(l.scene.start - Math.max(0, len - show)) < 0.02, `late moment: ${l.scene.start} (len ${len}, show ${show})`);
  assert.equal(l.scene.loop, false);
  // a moment at the very start: the window starts at 0
  assert.equal(run({ moment: 0.1 }).scene.start, 0);
  // an explicit start wins
  assert.equal(run({ moment: 1, start: 0.5 }).scene.start, 0.5);
  console.log("test_clip_moment: ok");
} finally { rmSync(dir, { recursive: true, force: true }); }
