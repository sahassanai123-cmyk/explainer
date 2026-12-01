// node tests/test_render_format.mjs: format override, media URLs, template choice, per-format tweaks
import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { prepare, templateFor, tweaksFor } from "../prepare.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const fx = path.join(HERE, "fixtures", "docu-min");
const tl = path.join(fx, "build", "timeline.json");
const id = f => f;

const wide = prepare(fx, tl, id, { format: { width: 1920, height: 1080 } });
assert.equal(wide.profile.format.width, 1920, "override wins");
assert.equal(wide.profile.format.height, 1080);
const tall = prepare(fx, tl, id);
assert.equal(tall.profile.format.width, 1080, "formats[0] without override");
const s = tall.timeline.lines[0].scene;
assert.ok(s.mediaUrl.endsWith(path.join("media", "a.jpg")), "mediaUrl on scene");
assert.ok(s.nested.mediaUrl.endsWith(path.join("media", "a.jpg")), "mediaUrl at any depth");

assert.equal(templateFor({ style: "documentary" }), "docu.html");
assert.equal(templateFor({}), "template.html");

// tweaks_per_format
assert.deepEqual(tweaksFor({ "tweaks@1080x1920": { a: 1 } }, 1920, 1080, true), {});
assert.deepEqual(tweaksFor({ "tweaks@1080x1920": { a: 1 } }, 1080, 1920, true), { a: 1 });
assert.deepEqual(tweaksFor({ tweaks: { a: 1 } }, 1080, 1920, false), { a: 1 });
// prepare resolves the format's tweaks into scene.tweaks, which the templates read
assert.deepEqual(tall.timeline.lines[0].scene.tweaks, { "0": { x: 10 } });
assert.deepEqual(wide.timeline.lines[0].scene.tweaks, {});
// media/analysis.json (media.py analyze): close-up flag and the subject's position, unless set by hand
assert.equal(tall.timeline.lines[0].scene.closeup, true, "closeup from analysis");
assert.deepEqual(tall.timeline.lines[0].scene.focus, { x: 0.7, y: 0.4 }, "focus from analysis");
console.log("test_render_format: ok");
