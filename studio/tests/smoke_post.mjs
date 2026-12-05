// node studio/tests/smoke_post.mjs: the post dialogs in a real browser (Edge, headless), with every
// posting route faked in the page, so nothing reaches the Studio's posting code, YouTube or Facebook.
//
//   1. batch: on the start page pick two exported clips, schedule them a day apart, confirm, and
//      check what the page sends to /api/p/<slug>/publish (order, times, channel/page, covers).
//   2. single: open the first clip's post dialog, check the Facebook card offers the cover, post,
//      and check the Facebook target asks for it.
// Opening a clip rebuilds its preview files (build/), as the Studio does. Exits 1 on any problem.
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const studio = path.resolve(here, "..");
const require = createRequire(path.join(studio, "..", "engine", "package.json"));
const { chromium } = require("playwright-core");

const port = await new Promise(res => { const s = createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); }); });
const base = `http://127.0.0.1:${port}`;
const server = spawn(process.platform === "win32" ? "python" : "python3", ["server.py", "--port", String(port), "--no-open"],
  { cwd: studio, stdio: "ignore" });
const stop = () => { try { server.kill(); } catch {} };
process.on("exit", stop);
for (let i = 0; ; i++) {
  try { if ((await fetch(base + "/api/projects")).ok) break; } catch {}
  if (i > 60) { console.error("server did not start"); process.exit(1); }
  await new Promise(r => setTimeout(r, 500));
}

const problems = [];
const check = (ok, what) => { if (!ok) problems.push(what); console.log(`  ${ok ? "ok  " : "FAIL"} ${what}`); };
const slugs = (await (await fetch(base + "/api/projects")).json()).filter(p => p.mp4).slice(0, 2).map(p => p.slug);
if (slugs.length < 2) { console.error("needs two exported clips"); process.exit(1); }

// ---- the fakes
const PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
const accounts = {
  youtube: { connected: true, channels: [{ id: "C1", title: "BEHIND THE PITCH STORY" }, { id: "C2", title: "PITCH STORY" }], default: "C2" },
  facebook: { connected: true, pages: [{ id: "P1", name: "Behind The Pitch" }, { id: "P2", name: "Other Page" }], default: "P2" },
};
const clip = slug => ({ slug, style: "explainer", channel: "@BEHIND THE PITCH", prefs: {}, posts: [], cover_t: 1,
  covers: [{ size: "", url: PNG }],
  draft: { title: `ชื่อ ${slug}`, description: "คำอธิบาย", tags: ["a", "b"], fb_caption: "แคปชัน" },
  files: [{ name: `${slug}.mp4`, width: 1080, height: 1920, seconds: 75, url: "", cover: PNG }] });
const posted = [], polls = {};

const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
page.on("pageerror", e => problems.push(`page error: ${e.message}`));
page.on("console", m => { if (m.type() === "error" && !/favicon|Failed to load resource/.test(m.text())) problems.push(`console: ${m.text()}`); });
// anything about posting that is not faked below must not reach the server
await page.route(/\/publish|post-draft|youtube-login/, route => { problems.push(`unfaked: ${route.request().method()} ${route.request().url()}`); route.abort(); });
await page.route("**/api/publish/batch-info?*", route => {
  const want = new URL(route.request().url()).searchParams.getAll("slug");
  route.fulfill({ json: { ...accounts, clips: want.map(clip) } });
});
await page.route(/\/api\/p\/[^/]+\/publish$/, route => {
  const slug = decodeURIComponent(route.request().url().split("/api/p/")[1].split("/")[0]);
  if (route.request().method() === "GET") return route.fulfill({ json: { ...clip(slug), ...accounts } });
  const body = route.request().postDataJSON();
  posted.push({ slug, body });
  route.fulfill({ json: { id: `fake-${posted.length}`, kind: "publish", slug, queued: posted.length > 1, ahead: posted.length - 1, done: false, ok: null, log: [] } });
});
await page.route(/\/api\/jobs\/fake-\d+/, route => {
  const id = route.request().url().match(/fake-\d+/)[0], n = (polls[id] = (polls[id] || 0) + 1);
  const { slug, body } = posted[+id.split("-")[1] - 1];
  const res = body.targets.map(t => t.platform === "youtube"
    ? { platform: "youtube", id: "Y1", url: "https://youtu.be/Y1", channel: "BEHIND THE PITCH STORY", privacy: "private", publish_at: body.publish_at, thumbnail: !!t.thumb }
    : { platform: "facebook", kind: t.reel ? "reel" : "video", id: "F1", url: "https://www.facebook.com/reel/F1", page: "Behind The Pitch", publish_at: body.publish_at, thumbnail: !!t.thumb });
  route.fulfill({ json: n < 2 ? { id, kind: "publish", slug, queued: false, done: false, log: [{ text: "YouTube: อัปโหลด 50%" }] }
    : { id, kind: "publish", slug, queued: false, done: true, ok: true, log: res.map(r => ({ text: "RESULT " + JSON.stringify(r) })) } });
});
const primary = () => page.click("#dialogActions button.primary");
const title = () => page.textContent("#dialogTitle");

// ---- 1. batch from the start page
console.log(`batch: ${slugs.join(", ")}`);
await page.goto(base + "/");
await page.waitForSelector(".pCard[data-slug]");
await page.click("#batchPick");
for (const s of slugs) await page.click(`.pCard[data-slug="${s}"]`);
check((await page.$$eval(".pCard.picked .pPick", els => els.map(e => e.textContent))).sort().join() === "1,2", "picked cards show their order");
await page.click("#batchGo");
await page.waitForSelector(".batchDlg .bRow");
check(await page.$$eval(".bRow .bTitle", els => els.map(e => e.value).join("|")) === slugs.map(s => `ชื่อ ${s}`).join("|"), "each clip shows its own draft title");
check(await page.$eval(".bRow .bYtChan", e => e.value) === "C1" && await page.$eval(".bRow .bFbPage", e => e.value) === "P1", "channel and page follow the clip's channel name");
await page.click('input[name="bWhen"][value="later"] + span');
await page.selectOption("#bGap", "1440");
check(/ตั้งเวลา 2 คลิป/.test(await page.textContent("#dialogActions button.primary")), "button reads ตั้งเวลา 2 คลิป");
await primary();
await page.waitForSelector(".bSure li");
check(await page.$$eval(".bSure li", els => els.length) === 2, "confirm lists both clips");
await primary();
await page.waitForFunction(() => /โพสต์ครบ/.test(document.getElementById("dialogTitle").textContent), null, { timeout: 20000 });
check(posted.length === 2 && posted.map(p => p.slug).join() === slugs.join(), "posted both, in picking order");
const [a, b] = posted.map(p => p.body);
check(a.publish_at && b.publish_at && new Date(b.publish_at) - new Date(a.publish_at) === 864e5, "scheduled a day apart");
check(/[+-]\d\d:\d\d$/.test(a.publish_at), "times carry the UTC offset");
const fbA = a.targets.find(t => t.platform === "facebook"), ytA = a.targets.find(t => t.platform === "youtube");
check(ytA?.channel === "C1" && ytA.thumb === true && fbA?.page === "P1" && fbA.reel === true && fbA.thumb === true, "targets: channel, page, Reels, covers");
check(a.title === `ชื่อ ${slugs[0]}` && a.fb_desc === "แคปชัน" && a.tags.join() === "a,b", "each clip's own text");
check(/ใส่ปกแล้ว/.test(await page.textContent("#bProgList")), "result shows the cover went on");
await primary();

// ---- 2. the single post dialog: the Facebook card offers the cover
console.log(`single: ${slugs[0]}`);
posted.length = 0;
await page.evaluate(async slug => { await openProject(slug); while (S.refreshing) await new Promise(r => setTimeout(r, 200)); }, slugs[0]);
page.evaluate(() => { postDialog(); });
await page.waitForSelector("#pFbCover #pFbThumb");
check(await page.$eval("#pFbThumb", e => e.checked && !e.disabled), "Facebook cover box is ticked");
check(!!await page.$("#pFbCover img"), "Facebook card shows the cover");
await primary();
await page.waitForSelector("#dialogActions button.primary");
check(/ยืนยัน/.test(await title()), "asks to confirm");
await primary();
await page.waitForFunction(() => /โพสต์แล้ว/.test(document.getElementById("dialogTitle").textContent), null, { timeout: 20000 });
const fb = posted[0]?.body.targets.find(t => t.platform === "facebook");
check(fb?.thumb === true && fb.page === "P1", "single post sends the Facebook cover");

await browser.close();
stop();
if (problems.length) {
  console.log(`\n${problems.length} problems:`);
  for (const p of problems) console.log("  " + p);
  process.exit(1);
}
console.log("\nok");
