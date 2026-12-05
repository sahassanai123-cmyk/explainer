// node tests/test_docu_news.mjs: the news look (headline, red tags, source credits, red swipe
// cuts, full-screen photos) and the drawing scene
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { openDocu, closeAll, FORMATS, fixture } from "./docu_page.mjs";

const dir = fixture("docu-scenes");
const news = d => {
  d.timeline.look = "news";
  d.timeline.transition = "wipe";
  d.timeline.headline = "เชลซี [พลิก] ชนะ";
  d.timeline.kicker = "ข่าวด่วน";
  const l = d.timeline.lines[1];
  l.scene = { type: "drawing", svg: "art/plan.svg", title: "แผนการเล่น", svgText: readFileSync(path.join(dir, "art", "plan.svg"), "utf8") };
  l.scene.credit = null;
};

try {
  for (const fmt of FORMATS) {
    const tag = `${fmt.width}x${fmt.height}`;
    const { page, data } = await openDocu(dir, fmt, news);
    const L = data.timeline.lines;
    assert.ok(await page.evaluate(() => document.body.classList.contains("news")), `${tag} news class`);

    // line 1: the headline with its accent word and kicker, inside the frame
    await page.evaluate(t => window.seekTo(t, 0), L[0].end - 0.1);
    const h = await page.evaluate(() => {
      const e = document.querySelector(".headline"), r = e.getBoundingClientRect();
      return { op: +getComputedStyle(e).opacity, hl: e.querySelector(".hl")?.textContent, kicker: e.querySelector(".kicker")?.textContent,
        rows: [...e.querySelectorAll(".row")].map(x => { const b = x.getBoundingClientRect(); return [b.left, b.right]; }) };
    });
    assert.equal(h.op, 1, `${tag} headline shown on line 1`);
    assert.equal(h.hl, "พลิก", `${tag} accent word`);
    assert.equal(h.kicker, "ข่าวด่วน", `${tag} kicker`);
    for (const [l, r] of h.rows) assert.ok(l >= 0 && r <= fmt.width + 1, `${tag} headline row inside: ${l}..${r}`);
    await page.evaluate(t => window.seekTo(t, 0), L[1].start + 0.8);
    assert.equal(await page.evaluate(() => +getComputedStyle(document.querySelector(".headline")).opacity), 0, `${tag} headline gone after line 1`);

    // credits: the clip's recorded credit, the Commons photo's site; none on the drawing
    const credits = await page.evaluate(() => [...document.querySelectorAll(".credit")].map(c => c.textContent));
    const want = L.map(l => l.scene.credit).filter(Boolean).map(c => "ที่มา: " + c);
    assert.deepEqual(credits, want, `${tag} one credit per scene with someone else's media`);
    assert.ok(want.includes("ที่มา: Test FC"), `${tag} clip credit from sources.json: ${want}`);
    assert.ok(want.includes("ที่มา: Wikimedia Commons"), `${tag} photo credit from its site: ${want}`);
    const ci = L.findIndex(l => l.scene.credit === "Test FC");
    await page.evaluate(t => window.seekTo(t, 0), (L[ci].start + L[ci].end) / 2);
    const shown = await page.evaluate(() => [...document.querySelectorAll(".credit")].filter(c => +getComputedStyle(c).opacity > 0.5)
      .map(c => { const r = c.getBoundingClientRect(); return { text: c.textContent, l: r.left, r: r.right, t: r.top, b: r.bottom }; }));
    assert.equal(shown.length, 1, `${tag} one credit at a time`);
    assert.equal(shown[0].text, "ที่มา: Test FC");
    assert.ok(shown[0].l >= 0 && shown[0].r <= fmt.width && shown[0].t >= 0 && shown[0].b <= fmt.height, `${tag} credit inside the frame`);

    // the drawing: a board, its strokes drawing in
    await page.evaluate(t => window.seekTo(t, 0), L[1].start + 0.05);
    const early = await page.evaluate(() => getComputedStyle(document.querySelector(".board path")).strokeDashoffset);
    await page.evaluate(t => window.seekTo(t, 0), L[1].end - 0.05);
    const late = await page.evaluate(() => ({ off: getComputedStyle(document.querySelector(".board path")).strokeDashoffset,
      title: document.querySelector(".board .btitle").textContent }));
    assert.ok(parseFloat(early) > 1 && parseFloat(late.off) < 1, `${tag} stroke draws in: ${early} -> ${late.off}`);
    assert.equal(late.title, "แผนการเล่น");

    // a photo in the news look fills the screen, straight (no print border)
    const pi = 0;  // the portrait photo
    await page.evaluate(t => window.seekTo(t, 0), L[pi].end - 0.1);
    const ph = await page.evaluate(i => {
      const m = document.querySelectorAll(".scene")[i].querySelector(".media");
      return { full: m.classList.contains("full"), rot: new DOMMatrix(getComputedStyle(m).transform).b };
    }, pi);
    assert.ok(ph.full && Math.abs(ph.rot) < 0.001, `${tag} photo full and straight: ${JSON.stringify(ph)}`);

    // cuts: red swipe bars cross mid-cut, gone after; no paper tear
    await page.evaluate(t => window.seekTo(t, 0), L[2].start);
    const bars = await page.evaluate(() => [...document.getElementById("tears").children].filter(b => +getComputedStyle(b).opacity > 0.5).length);
    assert.ok(bars >= 2, `${tag} swipe bars at the cut (${bars})`);
    await page.evaluate(t => window.seekTo(t, 0), L[2].start + 0.6);
    assert.equal(await page.evaluate(() => [...document.getElementById("tears").children].filter(b => +getComputedStyle(b).opacity > 0.5).length), 0, `${tag} swipe over`);
    assert.equal(await page.evaluate(() => document.querySelectorAll(".tear").length), 0, `${tag} no paper tear`);

    assert.deepEqual(page.errors.filter(e => !e.includes("nope.jpg") && !e.includes("ERR_FILE_NOT_FOUND")), [], tag);
    await page.screenshot({ path: path.join(dir, "build", `news-${tag}.png`) });
  }
  console.log("test_docu_news: ok");
} finally { await closeAll(); }
