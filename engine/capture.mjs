// Screenshot a GitHub repository into <project>/assets for image scenes.
//   node capture.mjs <project_dir> https://github.com/<owner>/<repo>
// Writes assets/*.png plus assets/manifest.json describing each shot. Only
// screenshots the repo page itself (header, README, its images, first code
// block); nothing is downloaded from other sites.
import { chromium } from "playwright-core";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { ensureFfmpeg, probe } from "./tools.mjs";

const PROJECT = path.resolve(process.argv[2] || ".");
const url = process.argv[3];
if (!url || !/^https:\/\/github\.com\/[^/]+\/[^/]+/.test(url)) {
  console.error("usage: node capture.mjs <project_dir> https://github.com/<owner>/<repo>");
  process.exit(2);
}
const ASSETS = path.join(PROJECT, "assets");
mkdirSync(ASSETS, { recursive: true });

const browser = await chromium.launch({ channel: "msedge" });
// dark theme to match the video; 2x pixels so zooms stay sharp
const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2, colorScheme: "dark" });
await page.goto(url, { waitUntil: "domcontentloaded", timeout: 60000 });
await page.waitForSelector("article.markdown-body, #repository-container-header", { timeout: 30000 }).catch(() => {});
await page.waitForTimeout(1500);

const shots = [];
async function shoot(name, kind, locator, note, transparent = false) {
  try {
    await locator.scrollIntoViewIfNeeded({ timeout: 5000 });
    const file = `${name}.png`;
    // a transparent shot drops the page background, so a logo keeps its own shape
    const style = transparent && await page.addStyleTag({ content: "html, body, body * { background: transparent !important; }" });
    await locator.screenshot({ path: path.join(ASSETS, file), timeout: 15000, omitBackground: transparent });
    if (style) await style.evaluate(e => e.remove());
    const box = await locator.boundingBox();
    shots.push({ file: `assets/${file}`, kind, width: Math.round(box.width), height: Math.round(box.height), note });
  } catch (e) {
    console.error(`skip ${name}: ${e.message.split("\n")[0]}`);
  }
}

// GitHub's markup changes often; find sections by stable test ids and headings
// rather than class names, and tag them so plain locators can reach them.
const meta = await page.evaluate(() => {
  const clean = e => (e?.textContent || "").trim().replace(/\s+/g, " ");
  const tag = (e, name) => e && e.setAttribute("data-capture", name);
  const nameEl = document.querySelector("[data-testid=repo-name-wrapper]");
  const actions = document.querySelector("[data-testid=repo-header-actions]");
  let header = nameEl;
  while (header && actions && !header.contains(actions)) header = header.parentElement;
  tag(header || document.querySelector("#repository-container-header"), "header");
  const aboutH = [...document.querySelectorAll("h2")].find(h => clean(h) === "About" && h.getBoundingClientRect().height > 0);
  const about = aboutH?.parentElement;
  tag(about, "about");
  tag(document.querySelector("[data-testid=directory-content]")?.closest("table, div[role=grid], div") , "files");
  const star = document.querySelector("[data-testid=star-button]") || document.querySelector("a[href$='/stargazers']");
  const fork = document.querySelector("[data-testid=fork-button]") || document.querySelector("a[href$='/forks']");
  return {
    title: document.title,
    about: clean(about?.querySelector("p")),
    stars: clean(star).replace(/^Star\s*/i, "").split(" ")[0],
    forks: clean(fork).replace(/^Fork\s*/i, "").split(" ")[0],
  };
});

// the top of the repo page: name, star/fork buttons and the start of the file list
const top = await page.evaluate(() => {
  const h = document.querySelector("[data-capture=header]");
  const main = document.querySelector("main") || document.body;
  if (!h) return null;
  const r = h.getBoundingClientRect(), m = main.getBoundingClientRect();
  return { x: Math.max(0, m.x + 8), y: r.y + window.scrollY - 24, width: Math.min(m.width - 16, 1264), height: 560 };
});
if (top) {
  await page.screenshot({ path: path.join(ASSETS, "repo-top.png"), clip: top, fullPage: true });
  shots.push({ file: "assets/repo-top.png", kind: "top", width: Math.round(top.width), height: top.height,
    note: "top of the repo page: name, star and fork buttons, file list" });
}

for (const [name, kind, note] of [
  ["repo-about", "about", "About box: description, topics, stars"],
  ["repo-files", "files", "file list with the latest commit"],
]) {
  const loc = page.locator(`[data-capture=${kind}]`).first();
  if (await loc.count()) await shoot(name, kind, loc, note);
}

const readme = page.locator("article.markdown-body").first();
if (await readme.count()) {
  // the README top as one tall shot; image scenes pan down tall images
  await page.evaluate(() => window.scrollTo(0, 0));
  const clip = await readme.evaluate(e => {
    const r = e.getBoundingClientRect();
    return { x: r.x, y: r.y + window.scrollY, width: r.width, height: Math.min(r.height, 1600) };
  });
  await page.screenshot({ path: path.join(ASSETS, "readme-top.png"), clip, fullPage: true });
  shots.push({ file: "assets/readme-top.png", kind: "readme", width: Math.round(clip.width), height: Math.round(clip.height), note: "top of the README" });

  // Images hosted in the repo itself (not camo-proxied badges or charts from other sites).
  // The logo / mascot is kept even when small; others must be real content images.
  const imgs = readme.locator("img");
  const n = await imgs.count();
  let k = 0, logo = false;
  for (let i = 0; i < n && k < 10; i++) {
    const img = imgs.nth(i);
    const info = await img.evaluate(e => ({ w: e.naturalWidth, h: e.naturalHeight, src: e.currentSrc || e.src,
      rw: e.getBoundingClientRect().width, alt: e.alt }));
    // animated GIFs are kept as media files below, not as a still of their first frame
    if (/\.gif(\?|$)/i.test(info.src)) continue;
    const own = /github\.com\/[^/]+\/[^/]+\/(raw|blob)\/|raw\.githubusercontent\.com|user-images\.githubusercontent|github\.com\/user-attachments/.test(info.src);
    if (!own || /\.svg(\?|$)/.test(info.src)) continue;
    const isLogo = !logo && /logo|mascot|avatar|icon/i.test(info.src + " " + info.alt) && info.w >= 200;
    if (!isLogo && (info.w < 300 || info.h < 150)) continue;
    // show the image at its natural size so the 2x screenshot keeps every pixel
    await img.evaluate((e, w) => { e.style.width = w + "px"; e.style.maxWidth = "none"; e.style.height = "auto"; },
      Math.min(Math.round(info.w / 2), 1100));
    if (isLogo) {
      logo = true;
      await shoot("logo", "logo", img, `logo / mascot (transparent): ${info.alt || "no alt text"}`, true);
    } else {
      k++;
      await shoot(`readme-image-${k}`, "image", img, `README image: ${info.alt || "no alt text"}`);
    }
  }

  // Animated GIFs and videos in the README, kept as the original files for video scenes.
  // Only files hosted by the repo itself (or uploaded to GitHub for it) are fetched.
  ensureFfmpeg();
  const media = await readme.evaluate(root => [
    ...[...root.querySelectorAll("img")].map(i => ({ url: i.currentSrc || i.src, alt: i.alt }))
      .filter(m => /\.gif(\?|$)/i.test(m.url)),
    ...[...root.querySelectorAll("video")].map(v => ({ url: v.currentSrc || v.src || v.querySelector("source")?.src || "",
      alt: v.getAttribute("aria-label") || v.title || "" })),
  ].filter(m => m.url));
  // GitHub renders some GIFs twice (a still and an animated copy): keep each file once
  const seen = new Set();
  let mi = 0;
  for (const m of media) {
    const own = /github\.com\/[^/]+\/[^/]+\/(raw|blob)\/|raw\.githubusercontent\.com|github\.com\/user-attachments\/|user-images\.githubusercontent|private-user-images\.githubusercontent/.test(m.url);
    const key = m.url.split("?")[0];
    if (!own || mi >= 4 || seen.has(key)) continue;
    seen.add(key);
    try {
      const res = await fetch(m.url, { redirect: "follow" });
      const buf = Buffer.from(await res.arrayBuffer());
      if (!res.ok || buf.length > 60e6) throw new Error(`HTTP ${res.status}, ${buf.length} bytes`);
      const type = res.headers.get("content-type") || "";
      const ext = /gif/.test(type) || /\.gif(\?|$)/i.test(m.url) ? "gif" : "mp4";
      const file = `readme-media-${++mi}.${ext}`;
      writeFileSync(path.join(ASSETS, file), buf);
      const info = probe(path.join(ASSETS, file));
      shots.push({ file: `assets/${file}`, kind: "media", width: info.width, height: info.height,
        duration: info.duration && Math.round(info.duration * 10) / 10,
        note: `README ${ext === "gif" ? "animated GIF" : "video"}: ${m.alt || "no alt text"}` });
    } catch (e) {
      console.error(`skip media ${m.url}: ${e.message}`);
    }
  }

  const code = readme.locator("pre").first();
  if (await code.count()) await shoot("readme-code", "code", code, "first code block (often the install command)");
}

writeFileSync(path.join(ASSETS, "manifest.json"), JSON.stringify({ url, ...meta, shots }, null, 1));
console.log(JSON.stringify({ url, ...meta, shots: shots.map(s => `${s.file} (${s.kind}, ${s.width}x${s.height})`) }, null, 1));
await browser.close();
