// node studio/tests/smoke_ui.mjs [--all | slug ...]: the Studio in a real browser (Edge, headless).
//
// Starts its own server on a free port, opens the start page, then opens the clips changed in the
// last 7 days (every clip with --all, or the ones named) the way a user does, lets the preview build and the layout scan run, and reports:
//   - page errors and console errors,
//   - layout errors the scan found (text off screen, too big for its box, a Thai word split),
//   - clips whose preview did not load.
// Opening a clip rebuilds its preview files (build/), as the Studio does; nothing else is written.
// Exits 1 when anything is wrong.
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

const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const problems = [];
page.on("pageerror", e => problems.push(`page error: ${e.message}`));
page.on("console", m => { if (m.type() === "error" && !/favicon|Failed to load resource/.test(m.text())) problems.push(`console: ${m.text()}`); });

await page.goto(base + "/");
await page.waitForFunction(() => document.querySelectorAll(".pCard").length > 0 || document.querySelector("#projectGrid .muted"), null, { timeout: 30000 });
const cards = await page.$$eval(".pCard[data-slug]", cs => cs.map(c => c.dataset.slug));
console.log(`start page: ${cards.length} clips`);

const args = process.argv.slice(2);
const week = (await (await fetch(base + "/api/projects")).json())
  .filter(p => Date.now() / 1000 - p.modified < 7 * 86400).map(p => p.slug);
const slugs = args.includes("--all") ? cards : args.length ? args : week;
for (const slug of slugs) {
  const t0 = Date.now();
  const r = await page.evaluate(async slug => {
    await openProject(slug);
    while (S.refreshing) await new Promise(r => setTimeout(r, 200));
    const src = document.getElementById("frame").src;
    if (!src.includes("p=" + encodeURIComponent(slug))) return { error: "preview did not load" };
    return { lines: S.info?.lines?.length || 0, layout: S.layout.map(x => ({ level: x.level, line: x.line, text: x.text })) };
  }, slug).catch(e => ({ error: e.message }));
  const s = ((Date.now() - t0) / 1000).toFixed(1);
  if (r.error) { problems.push(`${slug}: ${r.error}`); console.log(`  ${slug}: ${r.error}`); continue; }
  const errs = r.layout.filter(x => x.level === "error"), warns = r.layout.filter(x => x.level === "warn");
  console.log(`  ${slug}: ${r.lines} lines, ${errs.length} layout errors, ${warns.length} warnings (${s}s)`);
  for (const x of errs) problems.push(`${slug} line ${x.line}: ${x.text}`);
  for (const x of warns) console.log(`    warn line ${x.line}: ${x.text}`);
}

await browser.close();
stop();
if (problems.length) {
  console.log(`\n${problems.length} problems:`);
  for (const p of problems) console.log("  " + p);
  process.exit(1);
}
console.log("\nok");
