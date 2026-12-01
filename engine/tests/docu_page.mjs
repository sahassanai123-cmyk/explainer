// Test helper: open engine/docu.html for a fixture project at one size, as render.mjs does.
import { chromium } from "playwright-core";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { prepare } from "../prepare.mjs";

const ENGINE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
let browser;

export async function openDocu(project, format, edit = s => s) {
  browser ??= await chromium.launch({ channel: "msedge" });
  const data = prepare(project, path.join(project, "build", "timeline.json"), undefined, { format });
  edit(data);
  const page = await browser.newPage({ viewport: { width: format.width, height: format.height } });
  page.errors = [];
  page.on("pageerror", e => page.errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") page.errors.push(m.text()); });
  await page.addInitScript(([t, pr]) => { window.TIMELINE = t; window.PROFILE = pr; }, [data.timeline, data.profile]);
  await page.goto(pathToFileURL(path.join(ENGINE, "docu.html")).href);
  await page.evaluate(() => window.READY);
  return { page, data };
}

export async function closeAll() { await browser?.close(); browser = undefined; }

export const FORMATS = [{ width: 1080, height: 1920 }, { width: 1920, height: 1080 }];
export const fixture = name => path.join(ENGINE, "tests", "fixtures", name);
