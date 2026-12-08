// Shared helpers and state: $, S, api(), the work log in the right panel (status()), ask().
// One of the Studio page's scripts (see index.html for the order); globals are shared.

const $ = id => document.getElementById(id);
const FPS = 30;
let W = 1080, H = 1920;  // the open video's size (script.json "format", else the profile's)
// the key's place on the keyboard, not the letter it types: with the Thai layout on, V types "อ"
// and Ctrl+G sends "เ", so shortcuts go by the physical key (KeyV -> "v", Digit1 -> "1", Equal -> "=")
const CODE_KEYS = { Equal: "=", Minus: "-", Slash: "/" };
function keyOf(e) {
  if (/^Key[A-Z]$/.test(e.code)) return e.code.slice(3).toLowerCase();
  if (/^(Digit|Numpad)[0-9]$/.test(e.code)) return e.code.slice(-1);
  return CODE_KEYS[e.code] || e.key.toLowerCase();
}
const icon = (name, cls = "") => `<svg class="ic ${cls}"><use href="#i-${name}"/></svg>`;

const S = {
  slug: null, state: null, info: null,   // project state from the server, preview timing
  cur: 0, playing: false,                 // selected scene, playback
  layout: [], pick: null,                 // preview layout problems, element the user clicked
  stamp: 0, saving: null, refreshing: false, pending: {},
  zoom: 0, peaks: null,                   // timeline zoom (0 = fit), audio peaks for the waveform
  tool: "move", view: 0,                  // preview tool; preview zoom (0 = fit, else a scale)
};

// ------------------------------------------------------------------ helpers
const api = async (path, opts = {}) => {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
const fmt = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
// editor timecode: minutes:seconds:frames
const tc = t => {
  const f = Math.round(Math.max(0, t) * FPS);
  const p = n => String(n).padStart(2, "0");
  return `${p(Math.floor(f / FPS / 60))}:${p(Math.floor(f / FPS) % 60)}:${p(f % FPS)}`;
};
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const frameWin = () => $("frame").contentWindow;
// The work log (the บันทึก tab). Every status() call is one line with its time and a kind:
// err (red), ok (green: "...เสร็จ/แล้ว"), busy (amber: "กำลัง...", "...%", "…"), or info.
// A busy line is replaced by the next message instead of piling up, so a polling loop that
// reports "อัปโหลด 10%… 20%…" leaves one line that ends as the result.
const LOG_MAX = 200;
function logKind(text, err) {
  if (err) return "err";
  if (/กำลัง|…|\.\.\.|\d+%|รอคิว/.test(text)) return "busy";
  if (/เสร็จ|แล้ว|สำเร็จ|✓/.test(text)) return "ok";
  return "info";
}
// A scrolling list follows new lines only while the reader is at its bottom: scrolled up to read
// older lines, it stays put, and (with a jump button) offers "ข้อความใหม่" to go back down.
const atBottom = el => el.scrollHeight - el.scrollTop - el.clientHeight < 32;
function followBottom(el, wasAtBottom, jump = false) {
  if (wasAtBottom) { el.scrollTop = el.scrollHeight; return; }
  if (!jump) return;
  let b = el.querySelector(":scope > .newBelow");
  if (!b) {
    b = document.createElement("button");
    b.type = "button"; b.className = "newBelow"; b.innerHTML = "ข้อความใหม่ ↓";
    b.onclick = () => { el.scrollTop = el.scrollHeight; b.hidden = true; };
    el.addEventListener("scroll", () => { if (atBottom(el)) b.hidden = true; });
  }
  el.append(b);
  b.hidden = false;
}
// One log row per message, tagged with the clip it is about (the open project unless told).
// A clip's "busy" row is updated in place until that clip's next non-busy message replaces it.
// Long messages and errors fold to one line; a click opens the whole text (an error's details).
function status(text, err, clip = S.slug || "") {
  S.statusErr = !!err && !!text;
  if (!text) return;  // "" used to hide the old bar; the log keeps its history
  const list = $("logList"), kind = logKind(text, err);
  const t = new Date(), p = n => String(n).padStart(2, "0");
  let li = [...list.querySelectorAll("li.busy")].find(r => r.dataset.clip === clip);
  if (li && li.dataset.text === text) return;
  const stick = atBottom(list);
  let added = false;
  if (!li || kind !== "busy") {
    li?.remove();
    li = document.createElement("li");
    list.querySelector(":scope > .newBelow") ? list.querySelector(":scope > .newBelow").before(li) : list.append(li);
    added = true;
    while (list.querySelectorAll(":scope > li").length > LOG_MAX) list.firstElementChild.remove();
  }
  li.dataset.kind = kind; li.dataset.text = text; li.dataset.clip = clip;
  const time = `${p(t.getHours())}:${p(t.getMinutes())}:${p(t.getSeconds())}`;
  li.dataset.time = time;
  const long = text.length > 90 || text.includes("\n");
  li.className = "logRow " + kind + (long ? " long" : "");
  const ic = { err: "alert", ok: "check", busy: null, info: null }[kind];
  li.innerHTML = `<time>${time}</time>`
    + (ic ? icon(ic) : `<i class="dot"></i>`) + (clip && clip !== S.slug ? `<b class="clip">${esc(clip)}</b>` : "") + `<span class="txt">${esc(text)}</span>`;
  li.title = long ? "คลิกเพื่อดูข้อความเต็ม" : (clip ? clip + ": " : "") + text;
  if (long) li.onclick = () => li.classList.toggle("open");
  applyLogFilter(li);
  const busy = [...list.querySelectorAll("li.busy")].pop();
  $("logNow").textContent = busy ? (busy.dataset.clip ? busy.dataset.clip + ": " : "") + busy.dataset.text : "";
  $("busyBar").hidden = !busy && $("statusStop").hidden;
  // an error while the log is out of sight: count it on the tab
  if (kind === "err" && !$("tab-log").classList.contains("on")) {
    const b = $("logBadge"); b.textContent = (+b.textContent || 0) + 1; b.hidden = false;
  }
  if (added || stick) followBottom(list, stick, true);
}
// which rows show: all, errors only, or the open clip's
let LOG_FILTER = "all";
function applyLogFilter(li) {
  li.hidden = LOG_FILTER === "err" ? li.dataset.kind !== "err" : LOG_FILTER === "clip" ? li.dataset.clip !== (S.slug || "") : false;
}
for (const b of $("logFilter").querySelectorAll("button")) b.onclick = () => {
  LOG_FILTER = b.dataset.f;
  for (const x of $("logFilter").querySelectorAll("button")) x.classList.toggle("on", x === b);
  $("logList").querySelectorAll(":scope > li").forEach(applyLogFilter);
};
$("logClear").onclick = () => { $("logList").innerHTML = ""; $("logNow").textContent = ""; $("busyBar").hidden = $("statusStop").hidden; };
$("logCopy").onclick = async () => {
  const rows = [...$("logList").querySelectorAll(":scope > li:not([hidden])")].map(li => `${li.dataset.time} ${li.dataset.clip ? "[" + li.dataset.clip + "] " : ""}${li.dataset.text}`);
  try { await navigator.clipboard.writeText(rows.join("\n")); status(`คัดลอกบันทึก ${rows.length} บรรทัดแล้ว`); }
  catch { status("คัดลอกไม่ได้ เบราว์เซอร์ไม่อนุญาต", true); }
};
// the stop button lives in the top bar so a running export can be stopped from any tab
new MutationObserver(() => { $("busyBar").hidden = !$("logNow").textContent && $("statusStop").hidden; })
  .observe($("statusStop"), { attributes: true, attributeFilter: ["hidden"] });

// styled replacement for confirm()/alert(): resolves with the clicked action's value
function ask({ title, icon: ic, body, actions }) {
  const d = $("dialog");
  $("dialogTitle").innerHTML = (ic ? icon(ic) : "") + esc(title);
  $("dialogBody").innerHTML = body || "";
  $("dialogActions").innerHTML = actions.map((a, k) =>
    `<button value="${k}" class="${a.primary ? "primary" : ""}" ${a.primary ? "autofocus" : ""}>${a.icon ? icon(a.icon) : ""}${esc(a.label)}</button>`).join("");
  d.returnValue = "";
  d.showModal();
  return new Promise(res => d.addEventListener("close", () => res(actions[+d.returnValue]?.value ?? null), { once: true }));
}

// ------------------------------------------------------------------ this window is open
// The server started by Explainer Studio.bat stops once no Studio window is open (lifetime.py):
// say hello now and every 20 s, and goodbye when the window closes or reloads.
const PAGE_ID = Math.random().toString(36).slice(2, 12);
const sayAlive = () => fetch(`/api/alive?id=${PAGE_ID}`, { method: "POST", keepalive: true }).catch(() => {});
sayAlive();
setInterval(sayAlive, 20000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) sayAlive(); });
addEventListener("pagehide", () => navigator.sendBeacon(`/api/bye?id=${PAGE_ID}`));
addEventListener("pageshow", e => { if (e.persisted) sayAlive(); });
