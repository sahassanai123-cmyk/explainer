// node tests/test_docu_scenes.mjs: documentary scenes in both sizes
import assert from "node:assert/strict";
import { openDocu, closeAll, FORMATS, fixture } from "./docu_page.mjs";

const inside = (r, f) => r.l >= -1 && r.t >= -1 && r.r <= f.width + 1 && r.b <= f.height + 1;
const rectOf = (page, sel, i) => page.evaluate(([sel, i]) => {
  const e = document.querySelectorAll(".scene")[i].querySelector(sel);
  if (!e) return null;
  const r = e.getBoundingClientRect();
  return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height };
}, [sel, i]);

try {
  for (const fmt of FORMATS) {
    const tag = `${fmt.width}x${fmt.height}`;
    const { page, data } = await openDocu(fixture("docu-scenes"), fmt);
    const L = data.timeline.lines;
    const at = (i, f = 0.9) => page.evaluate(t => window.seekTo(t, 0), L[i].start + f * (L[i].end - L[i].start));

    // every media frame sits inside the picture at the end of its line
    for (const i of [0, 1, 2, 3]) {
      await at(i);
      const r = await rectOf(page, ".media", i);
      assert.ok(r && r.w > 100, `${tag} line ${i + 1} has media`);
      if (i === 3 || i === 2) assert.ok(r.l <= 0 && r.t <= 0 && r.r >= fmt.width && r.b >= fmt.height, `${tag} full scene covers the frame`);
      else assert.ok(inside(r, fmt), `${tag} line ${i + 1} media inside: ${JSON.stringify(r)}`);
    }
    // a name tag beside the photo
    await at(1);
    const t1 = await rectOf(page, ".tag", 1);
    assert.ok(t1 && inside(t1, fmt), `${tag} tag inside`);

    // photo_focus_kept: the red dot near the top of the portrait stays in view
    await at(0);
    const pos = await page.evaluate(() => getComputedStyle(document.querySelectorAll(".scene")[0].querySelector(".media img")).objectPosition);
        const r0 = await rectOf(page, ".media img", 0);
    const shot = await page.screenshot({ clip: { x: r0.l, y: r0.t, width: r0.w, height: r0.h } });
    const red = await page.evaluate(async b64 => {
      const img = new Image(); img.src = "data:image/png;base64," + b64; await img.decode();
      const c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
      const g = c.getContext("2d"); g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      for (let k = 0; k < d.length; k += 4) if (d[k] > 200 && d[k + 1] < 70 && d[k + 2] < 70) return true;
      return false;
    }, shot.toString("base64"));
    assert.ok(red, `${tag} focus point visible`);

    // the focus point sits near the middle of the frame when the picture has room to move
    const dotY = await page.evaluate(async b64 => {
      const img = new Image(); img.src = "data:image/png;base64," + b64; await img.decode();
      const c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
      const g = c.getContext("2d"); g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      let sum = 0, n = 0;
      for (let k = 0; k < d.length; k += 4) if (d[k] > 200 && d[k + 1] < 70 && d[k + 2] < 70) { sum += (k / 4 / c.width) | 0; n++; }
      return n ? sum / n / c.height : -1;
    }, shot.toString("base64"));
    assert.ok(dotY > 0.33 && dotY < 0.67, `${tag} focus point centred (at ${dotY.toFixed(2)} of the frame height)`);

    // a clip fills the frame: no white print border
    await at(2);
    const pad = await page.evaluate(() => getComputedStyle(document.querySelectorAll(".scene")[2].querySelector(".media")).paddingTop);
    assert.equal(pad, "0px", `${tag} clip has no border`);

    // clip: the frame changes while it plays
    await at(2, 0.1);
    const a = await page.evaluate(() => document.querySelectorAll(".scene")[2].querySelector(".media img").src);
    await at(2, 0.4);
    const b = await page.evaluate(() => document.querySelectorAll(".scene")[2].querySelector(".media img").src);
    assert.notEqual(a, b, `${tag} clip frames advance`);

    // missing and broken media show the placeholder with its text
    for (const i of [4, 5]) {
      await at(i);
      const m = await page.evaluate(i => { const e = document.querySelectorAll(".scene")[i].querySelector(".missing"); return e && e.textContent; }, i);
      assert.ok(m, `${tag} line ${i + 1} placeholder`);
      const r = await rectOf(page, ".missing", i);
      assert.ok(inside(r, fmt), `${tag} placeholder inside`);
    }
    assert.ok((await page.evaluate(() => document.querySelectorAll(".scene")[4].querySelector(".missing").textContent)).includes("รูปเดวิด มอยส์"));
    assert.deepEqual(page.errors.filter(e => !e.includes("nope.jpg") && !e.includes("ERR_FILE_NOT_FOUND")), [], tag);
  }
  // a clip behind a quote fills the screen too (clips are never framed)
  for (const fmt of FORMATS) {
    const { page, data } = await openDocu(fixture("docu-scenes"), fmt, d => {
      const c = d.timeline.lines[2].scene;
      d.timeline.lines[1].scene = { type: "quote", text: "ทดสอบคำพูด", by: "ใคร", media: c.media, mediaUrl: c.mediaUrl, frames: c.frames };
    });
    await page.evaluate(t => window.seekTo(t, 0), data.timeline.lines[1].end - 0.1);
    const cls = await page.evaluate(() => document.querySelectorAll(".scene")[1].querySelector(".media").className);
    assert.ok(cls.includes("full"), `${fmt.width}x${fmt.height} quote clip is full screen: ${cls}`);
  }
  // a wide clip in 9:16 shows its whole frame (nothing cut off, nothing blown up) over a blurred copy;
  // "fit": "cover" crops it to fill the screen instead; 16:9 just fills
  for (const fmt of FORMATS) {
    for (const fit of [undefined, "cover"]) {
      const { page, data } = await openDocu(fixture("docu-scenes"), fmt, d => { if (fit) d.timeline.lines[2].scene.fit = fit; });
      await page.evaluate(t => window.seekTo(t, 0), data.timeline.lines[2].end - 0.1);
      const r = await page.evaluate(() => {
        const m = document.querySelectorAll(".scene")[2].querySelector(".media");
        const fg = m.querySelector("img.fit"), b = fg && fg.getBoundingClientRect();
        return { blur: !!m.querySelector("img.blur"), fg: b && { w: b.width, h: b.height, t: b.top, mask: getComputedStyle(fg).maskImage || getComputedStyle(fg).webkitMaskImage } };
      });
      const want = fmt.height > fmt.width && !fit;
      assert.equal(r.blur, want, `${fmt.width}x${fmt.height} fit=${fit} blurred fill`);
      if (want) {
        // big (about 62% of the screen tall), edges soft: no hard box
        assert.ok(r.fg.h > fmt.height * 0.55 && r.fg.h < fmt.height * 0.72, `big picture: ${JSON.stringify(r.fg)}`);
        assert.ok(r.fg.mask.includes("linear-gradient"), `soft edges: ${r.fg.mask}`);
      }
    }
  }
  {
    const { page, data } = await openDocu(fixture("docu-scenes"), FORMATS[0], d => {
      Object.assign(d.timeline.lines[2].scene, { closeup: true, focus: { x: 0.8, y: 0.4 } });
    });
    await page.evaluate(t => window.seekTo(t, 0), data.timeline.lines[2].end - 0.1);
    const r = await page.evaluate(() => {
      const m = document.querySelectorAll(".scene")[2].querySelector(".media");
      return { blur: !!m.querySelector("img.blur"), pos: getComputedStyle(m.querySelector("img")).objectPosition };
    });
    assert.equal(r.blur, false, "close-up fills the screen");
    assert.ok(parseFloat(r.pos) > 70, `crop follows the subject on the right: ${r.pos}`);
  }
  console.log("test_docu_scenes: ok");
} finally { await closeAll(); }
