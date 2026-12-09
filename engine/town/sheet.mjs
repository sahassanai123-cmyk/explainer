// The character sheet of a town story, as one picture with every character together.
//   node town/sheet.mjs <project>   reads build/town/sheet.json (town.py --sheet writes it)
//                                    -> <project>/characters.png
import { chromium } from "playwright-core";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ENGINE = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const project = path.resolve(process.argv[2]);
const data = JSON.parse(readFileSync(path.join(project, "build", "town", "sheet.json"), "utf8"));
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const font = f => pathToFileURL(path.join(ENGINE, "node_modules", "@fontsource", "kanit", "files", f)).href;
const img = f => pathToFileURL(f).href;

const cards = data.actors.map(a => `
  <section class="card">
    <header><h2>${esc(a.name)}</h2><span class="id">${esc(a.id)}</span><span class="role">${esc(a.role)}</span>
      ${a.protagonist ? '<span class="tag">ตัวเอก</span>' : ""}</header>
    <div class="views">${["front", "three", "side", "back", "face"].map(v =>
      `<figure><img src="${img(a.images[v])}"><figcaption>${{ front: "หน้า", three: "เฉียง", side: "ข้าง", back: "หลัง", face: "ใบหน้า" }[v]}</figcaption></figure>`).join("")}</div>
    <table>
      <tr><th>บุคลิก</th><td>${esc(a.personality)}</td></tr>
      <tr><th>ภาพจำ</th><td>${esc(a.identity)}</td></tr>
      ${a.special ? `<tr><th>จุดพิเศษ</th><td>${esc(a.special)}</td></tr>` : ""}
      ${a.fields.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v).replace(/#[0-9a-fA-F]{6}/g, m => `<i class="sw" style="background:${m}"></i>${m}`)}</td></tr>`).join("")}
      <tr><th>Model / source</th><td>${esc(a.source)}</td></tr>
    </table>
  </section>`).join("");

const notes = data.notes.length ? `<ul class="notes">${data.notes.map(n => `<li class="${n.level}">${esc(n.text)}</li>`).join("")}</ul>` : "";
const html = `<!doctype html><html lang="th"><head><meta charset="utf-8"><style>
@font-face{font-family:K;font-weight:400;src:url(${font("kanit-thai-400-normal.woff2")});unicode-range:U+0E01-0E5B}
@font-face{font-family:K;font-weight:400;src:url(${font("kanit-latin-400-normal.woff2")})}
@font-face{font-family:K;font-weight:700;src:url(${font("kanit-thai-700-normal.woff2")});unicode-range:U+0E01-0E5B}
@font-face{font-family:K;font-weight:700;src:url(${font("kanit-latin-700-normal.woff2")})}
*{box-sizing:border-box;margin:0;padding:0}
body{width:1900px;font-family:K,sans-serif;background:#14161b;color:#eef0f4;padding:36px}
h1{font-size:44px;margin-bottom:6px} .sub{color:#9aa3ad;font-size:22px;margin-bottom:22px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:26px}
.card{background:#1d2027;border:1px solid #2e333d;border-radius:18px;padding:22px}
header{display:flex;align-items:baseline;gap:14px;margin-bottom:12px;flex-wrap:wrap}
h2{font-size:38px} .id{color:#7d8794;font-size:20px} .role{font-size:22px;color:#ffd23f}
.tag{background:#e8553a;color:#fff;border-radius:999px;padding:2px 14px;font-size:18px}
.views{display:flex;gap:8px;margin-bottom:14px} figure{flex:1;background:#eef0f4;border-radius:10px;overflow:hidden}
figure img{width:100%;display:block} figcaption{background:#2a2e37;color:#c9ced6;text-align:center;font-size:16px;padding:2px}
table{width:100%;border-collapse:collapse;font-size:19px} th{width:190px;text-align:left;color:#9aa3ad;font-weight:400;vertical-align:top;padding:3px 0}
td{padding:3px 0} .sw{display:inline-block;width:16px;height:16px;border-radius:4px;margin:0 5px -2px 2px;border:1px solid #555}
.notes{margin-top:22px;font-size:22px;list-style:none} .notes li{padding:4px 0} .notes .error{color:#ff6b6b} .notes .ok{color:#5fd08a} .notes .warn{color:#ffd23f}
</style></head><body>
<h1>Character Sheet · ${esc(data.title || data.name)}</h1>
<div class="sub">${esc(data.status)}</div>
<div class="grid">${cards}</div>${notes}</body></html>`;

const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1900, height: 1000 } });
// a file page, so it may show the pictures on disk
const htmlFile = path.join(project, "build", "town", "sheet.html");
writeFileSync(htmlFile, html);
await page.goto(pathToFileURL(htmlFile).href, { waitUntil: "load" });
await page.evaluate(() => document.fonts.ready);
const out = path.join(project, "characters.png");
await page.screenshot({ path: out, fullPage: true });
await browser.close();
console.log(`sheet: ${out}`);
