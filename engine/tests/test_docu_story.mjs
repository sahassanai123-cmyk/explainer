// node tests/test_docu_story.mjs: person, quote, number, around, table in both sizes
import assert from "node:assert/strict";
import { openDocu, closeAll, FORMATS, fixture } from "./docu_page.mjs";

try {
  for (const fmt of FORMATS) {
    const tag = `${fmt.width}x${fmt.height}`;
    const { page, data } = await openDocu(fixture("docu-story"), fmt);
    const L = data.timeline.lines;
    for (let i = 0; i < L.length; i++) {
      await page.evaluate(t => window.seekTo(t, 0), L[i].end - 0.1);
      // every piece of text in the scene: inside the frame, and inside its own box
      const bad = await page.evaluate(([i, W, H]) => {
        const sc = document.querySelectorAll(".scene")[i], out = [];
        const walker = document.createTreeWalker(sc, NodeFilter.SHOW_TEXT);
        for (let n = walker.nextNode(); n; n = walker.nextNode()) {
          if (!n.textContent.trim()) continue;
          const range = document.createRange(); range.selectNodeContents(n);
          // the quote mark hangs over the box corner on purpose; it only has to stay in the frame
          const box = n.parentElement.classList.contains("mark") ? sc : n.parentElement.closest(".tag,.quote,.number,.table,.around-label") || sc;
          const b = box.getBoundingClientRect();
          for (const r of range.getClientRects())
            if (r.left < -1 || r.top < -1 || r.right > W + 1 || r.bottom > H + 1 ||
                r.left < b.left - 1 || r.right > b.right + 1 || r.top < b.top - 1 || r.bottom > b.bottom + 1)
              out.push(n.textContent.slice(0, 20));
        }
        return out;
      }, [i, fmt.width, fmt.height]);
      assert.deepEqual(bad, [], `${tag} line ${i + 1} text out of bounds`);
      // nothing with text sits under the subtitle band
      const under = await page.evaluate(i => {
        const sub = [...document.querySelectorAll(".subpage")].find(e => +getComputedStyle(e).opacity > 0.5);
        if (!sub) return [];
        const b = sub.getBoundingClientRect();
        return [...document.querySelectorAll(".scene")[i].querySelectorAll(".tag,.quote,.table .row,.number,.item,.cut")]
          .filter(e => { const r = e.getBoundingClientRect(); return r.bottom > b.top + 2 && r.top < b.bottom && r.right > b.left && r.left < b.right; })
          .map(e => e.className);
      }, i);
      assert.deepEqual(under, [], `${tag} line ${i + 1} overlaps the subtitles`);
      // pictures inside the frame (number and quote backdrops are full-bleed, so skipped)
      const pics = await page.evaluate(([i, W, H]) => [...document.querySelectorAll(".scene")[i].querySelectorAll(".media:not(.full), .cut")]
        .map(e => e.getBoundingClientRect()).filter(r => r.left < -1 || r.top < -1 || r.right > W + 1 || r.bottom > H + 1).length, [i, fmt.width, fmt.height]);
      assert.equal(pics, 0, `${tag} line ${i + 1} pictures inside`);
    }
    // quote wraps only between words
    await page.evaluate(t => window.seekTo(t, 0), L[1].end - 0.1);
    const rows = await page.evaluate(() => [...document.querySelectorAll(".scene")[1].querySelectorAll(".quote .row")].map(e => e.textContent));
    assert.ok(rows.length >= 1);
    const seg = new Intl.Segmenter("th", { granularity: "word" });
    const text = data.timeline.lines[1].scene.text, bounds = new Set([0]);
    let k = 0;
    for (const { segment } of seg.segment(text)) bounds.add(k += segment.replace(/\s+/g, "").length);
    let pos = 0;
    for (const r of rows) { assert.ok(bounds.has(pos), `${tag} quote breaks inside a word: ${r}`); pos += r.replace(/\s+/g, "").length; }
    // number reaches its value
    await page.evaluate(t => window.seekTo(t, 0), L[2].end - 0.1);
    assert.equal(await page.evaluate(() => document.querySelectorAll(".scene")[2].querySelector(".number .value").textContent), "30", `${tag} number`);
    // around: six items shown
    await page.evaluate(t => window.seekTo(t, 0), L[3].end - 0.1);
    assert.equal(await page.evaluate(() => [...document.querySelectorAll(".scene")[3].querySelectorAll(".item")].filter(e => +getComputedStyle(e).opacity > 0.9).length), 6, `${tag} around items`);
    // table: highlighted row
    assert.equal(await page.evaluate(() => document.querySelectorAll(".scene")[4].querySelectorAll(".table .row.hl").length), 1, `${tag} table highlight`);
    assert.deepEqual(page.errors, [], tag);
  }
  console.log("test_docu_story: ok");
} finally { await closeAll(); }
