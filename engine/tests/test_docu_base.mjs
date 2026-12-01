// node tests/test_docu_base.mjs: docu.html stage, channel pill and subtitles in both sizes
import assert from "node:assert/strict";
import { openDocu, closeAll, FORMATS, fixture } from "./docu_page.mjs";

const fx = fixture("docu-base");
try {
  for (const fmt of FORMATS) {
    const { page, data } = await openDocu(fx, fmt);
    const tag = `${fmt.width}x${fmt.height}`;
    const total = data.timeline.total;
    for (const t of [0, total / 2, total]) await page.evaluate(t => window.seekTo(t, 0), t);
    assert.ok(Array.isArray(await page.evaluate(() => window.SFX_EVENTS)), "SFX_EVENTS");

    // the channel pill: centred, inside the frame
    const pill = await page.evaluate(() => {
      const e = document.getElementById("channel-pill"), r = e.getBoundingClientRect();
      return { text: e.textContent, l: r.left, r: r.right, t: r.top, b: r.bottom };
    });
    assert.equal(pill.text, "@BehindThePitch", tag);
    assert.ok(Math.abs((pill.l + pill.r) / 2 - fmt.width / 2) < 2, `${tag} pill centred`);
    assert.ok(pill.l >= 0 && pill.r <= fmt.width && pill.t >= 0 && pill.b <= fmt.height, `${tag} pill inside`);

    // subtitle_pages_long_line: every page of the long line is ≤ 2 lines and breaks only between words
    const line = data.timeline.lines[1];
    const pages = await page.evaluate(i => window.SUB_PAGES[i], 1);
    assert.ok(pages.length >= 2, `${tag} long line paged`);
    assert.equal(pages.map(p => p.lines.join("")).join("").replace(/\s+/g, ""), line.say.replace(/\s+/g, ""), `${tag} pages keep every character`);
    const seg = new Intl.Segmenter("th", { granularity: "word" });
    const bounds = new Set([0]);
    let k = 0;
    for (const { segment } of seg.segment(line.say)) bounds.add(k += segment.replace(/\s+/g, "").length);
    let pos = 0;
    for (const p of pages) {
      assert.ok(p.lines.length <= (fmt.height > fmt.width ? 2 : 1), `${tag} lines per page`);
      for (const l of p.lines) { assert.ok(bounds.has(pos), `${tag} break inside a word at ${pos}`); pos += l.replace(/\s+/g, "").length; }
    }
    // names from studio.json are never split, and rows break at a space when the phrase fits
    const keep = data.timeline.keep_words;
    assert.ok(keep.includes("แมนเชสเตอร์ยูไนเต็ด"), `${tag} keep words from studio.json`);
    for (const p of pages) for (const l of p.lines)
      for (const w of keep) {
        const head = [...Array(w.length - 1).keys()].map(n => w.slice(0, n + 1));
        assert.ok(!head.some(h => l.endsWith(h) && !l.endsWith(w) && line.say.includes(l.slice(-h.length) + w.slice(h.length))),
          `${tag} "${w}" split at the end of "${l}"`);
      }
    for (const p of pages) {
      await page.evaluate(t => window.seekTo(t, 0), (p.start + p.end) / 2);
      const shown = await page.evaluate(() => [...document.querySelectorAll(".subpage")].filter(e => +getComputedStyle(e).opacity > 0.5)
        .map(e => { const r = e.getBoundingClientRect(); return { text: e.textContent, rows: e.children.length, l: r.left, r: r.right }; }));
      assert.equal(shown.length, 1, `${tag} one page at a time`);
      assert.equal(shown[0].text, p.lines.join(""));
      assert.equal(shown[0].rows, p.lines.length);
      assert.ok(shown[0].l >= 0 && shown[0].r <= fmt.width, `${tag} subtitle inside the frame`);
    }
    assert.deepEqual(page.errors, [], tag);
  }
  // 16:9 with subtitles switched off
  const { page } = await openDocu(fx, FORMATS[1], d => { d.timeline.subtitles_16x9 = false; });
  assert.equal(await page.evaluate(() => document.querySelectorAll(".subpage").length), 0, "16:9 subtitles off");
  console.log("test_docu_base: ok");
} finally { await closeAll(); }
