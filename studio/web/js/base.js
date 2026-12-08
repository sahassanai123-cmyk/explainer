// Shared helpers and state: $, S, api(), the log under the timeline (status()), ask().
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
// The log under the timeline. Every status() call is one line with its time and a kind:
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
  li.className = "logRow " + kind;
  const ic = { err: "alert", ok: "check", busy: null, info: null }[kind];
  li.innerHTML = `<time>${p(t.getHours())}:${p(t.getMinutes())}:${p(t.getSeconds())}</time>`
    + (ic ? icon(ic) : `<i class="dot"></i>`) + (clip ? `<b class="clip">${esc(clip)}</b>` : "") + `<span>${esc(text)}</span>`;
  li.title = (clip ? clip + ": " : "") + text;
  const busy = [...list.querySelectorAll("li.busy")].pop();
  $("logNow").textContent = busy ? busy.title : "";
  if (added || stick) followBottom(list, stick, true);
}
$("logClear").onclick = () => { $("logList").innerHTML = ""; $("logNow").textContent = ""; };
// log panel height: drag its header up/down; double-click folds it to the header or opens it again
(() => {
  const log = $("log"), head = $("logHead"), HEAD = 27, OPEN = 142;
  const max = () => Math.round(innerHeight * 0.6);
  const set = h => { h = Math.max(HEAD, Math.min(max(), Math.round(h))); log.style.height = h + "px";
    log.classList.toggle("folded", h <= HEAD); return h; };
  let last = +localStorage.getItem("logOpenH") || OPEN;
  set(+localStorage.getItem("logH") || OPEN);
  const save = h => { localStorage.setItem("logH", h); if (h > HEAD) localStorage.setItem("logOpenH", last = h); };
  head.addEventListener("pointerdown", e => {
    if (e.button || e.target.closest("button")) return;
    e.preventDefault();
    const y0 = e.clientY, h0 = log.offsetHeight; let h = h0;
    head.setPointerCapture(e.pointerId); log.classList.add("sizing");
    const move = ev => { h = set(h0 + (y0 - ev.clientY)); };
    const up = () => { head.removeEventListener("pointermove", move); log.classList.remove("sizing");
      if (h !== h0) save(h); };
    head.addEventListener("pointermove", move);
    head.addEventListener("pointerup", up, { once: true });
    head.addEventListener("pointercancel", up, { once: true });
  });
  head.addEventListener("dblclick", e => {
    if (e.target.closest("button")) return;
    save(set(log.offsetHeight > HEAD ? HEAD : last));
  });
})();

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
