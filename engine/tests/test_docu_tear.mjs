// node tests/test_docu_tear.mjs: scenes change with a paper tear (documentary default)
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { openDocu, closeAll, FORMATS, fixture } from "./docu_page.mjs";

const state = page => page.evaluate(() => ({
  scenes: [...document.querySelectorAll(".scene")].map(e => +getComputedStyle(e).opacity),
  tears: [...document.querySelectorAll(".tear")].filter(e => +getComputedStyle(e).opacity > 0.5)
    .map(e => ({ side: e.dataset.side, x: new DOMMatrix(getComputedStyle(e).transform).m41 })),
}));

try {
  for (const fmt of FORMATS) {
    const tag = `${fmt.width}x${fmt.height}`;
    const { page, data } = await openDocu(fixture("docu-scenes"), fmt);
    const L = data.timeline.lines;
    assert.equal(await page.evaluate(() => document.querySelectorAll(".scene").length), L.length, `${tag} one .scene per line`);
    // just before the cut: the old scene, no tear
    await page.evaluate(t => window.seekTo(t, 0), L[1].start - 0.1);
    let s = await state(page);
    assert.equal(s.tears.length, 0, `${tag} no tear before the cut`);
    // mid-tear: the new scene is underneath, the old one torn in two halves pulling apart
    await page.evaluate(t => window.seekTo(t, 0), L[1].start + 0.3);
    s = await state(page);
    assert.equal(s.scenes[0], 0, `${tag} old scene replaced by its torn halves`);
    assert.equal(s.scenes[1], 1, `${tag} new scene shown under the tear`);
    assert.equal(s.tears.length, 2, `${tag} two halves`);
    const left = s.tears.find(t => t.side === "l"), right = s.tears.find(t => t.side === "r");
    assert.ok(left.x < -5 && right.x > 5, `${tag} halves move apart: ${JSON.stringify(s.tears)}`);
    // after the tear: gone
    await page.evaluate(t => window.seekTo(t, 0), L[1].start + 1.0);
    assert.equal((await state(page)).tears.length, 0, `${tag} tear finished`);
    const ev = await page.evaluate(() => window.SFX_EVENTS);
    assert.ok(ev.some(e => e.kind === "tear" && Math.abs(e.t - L[1].start) < 0.2), `${tag} tear sound at the cut`);
    assert.deepEqual(page.errors.filter(e => !e.includes("nope.jpg") && !e.includes("ERR_FILE_NOT_FOUND")), [], tag);
  }
  // "transition": "fade" keeps the soft cross-fade
  const { page } = await openDocu(fixture("docu-scenes"), FORMATS[0], d => { d.timeline.transition = "fade"; });
  assert.equal(await page.evaluate(() => document.querySelectorAll(".tear").length), 0, "fade: no tear");
  // sfx.py can make the tear sound
  execFileSync("python", ["-c", "import sys; sys.path.insert(0, '.'); import sfx; assert 'tear' in sfx.SOUNDS"], { cwd: new URL("..", import.meta.url) });
  console.log("test_docu_tear: ok");
} finally { await closeAll(); }
