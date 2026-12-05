// Explainer Studio page: script on the left, the real template as a live preview in the
// middle, chat with Claude on the right, timeline below.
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
// One log row per message, tagged with the clip it is about (the open project unless told).
// A clip's "busy" row is updated in place until that clip's next non-busy message replaces it.
function status(text, err, clip = S.slug || "") {
  S.statusErr = !!err && !!text;
  if (!text) return;  // "" used to hide the old bar; the log keeps its history
  const list = $("logList"), kind = logKind(text, err);
  const t = new Date(), p = n => String(n).padStart(2, "0");
  let li = [...list.querySelectorAll("li.busy")].find(r => r.dataset.clip === clip);
  if (li && li.dataset.text === text) return;
  if (!li || kind !== "busy") {
    li?.remove();
    li = document.createElement("li");
    list.append(li);
    while (list.children.length > LOG_MAX) list.firstElementChild.remove();
  }
  li.dataset.kind = kind; li.dataset.text = text; li.dataset.clip = clip;
  li.className = "logRow " + kind;
  const ic = { err: "alert", ok: "check", busy: null, info: null }[kind];
  li.innerHTML = `<time>${p(t.getHours())}:${p(t.getMinutes())}:${p(t.getSeconds())}</time>`
    + (ic ? icon(ic) : `<i class="dot"></i>`) + (clip ? `<b class="clip">${esc(clip)}</b>` : "") + `<span>${esc(text)}</span>`;
  li.title = (clip ? clip + ": " : "") + text;
  const busy = [...list.querySelectorAll("li.busy")].pop();
  $("logNow").textContent = busy ? busy.title : "";
  list.scrollTop = list.scrollHeight;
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

// ------------------------------------------------------------------ home and projects
// the start modal: new project on the left, existing projects on the right. It opens over
// the editor at launch and from the home button; Esc closes it only while a project is open.
async function goHome(focusId = "projSearch") {
  pause();
  closeLaneEdit(); closeMenu();
  $("startClose").hidden = !S.slug;
  if (!$("start").open) $("start").showModal();
  [S.projects, S.chanDefaults] = await Promise.all([api("/api/projects"), api("/api/channels").catch(() => ({}))]);
  drawNewForm();
  drawProjects();
  setTimeout(() => $(focusId).focus(), 0);
}
// Chrome lets Esc close a modal without a cancelable cancel event, so stop the key itself
// and reopen if it closed anyway with nothing open behind it
$("start").addEventListener("cancel", e => { if (!S.slug) e.preventDefault(); });
$("start").addEventListener("keydown", e => { if (e.key === "Escape" && !S.slug) e.preventDefault(); });
$("start").addEventListener("close", () => { if (!S.slug) setTimeout(() => $("start").open || $("start").showModal(), 0); });
$("startClose").onclick = () => $("start").close();
$("projSearch").oninput = () => drawProjects();

// ---- the recent clips: two-column cards (cover, style, channel, title, what is done), grouped by day,
// filtered by channel and by the search box
const STYLE_NAME = { explainer: "อธิบาย", documentary: "สารคดี", editorial: "นิตยสาร" };
const chanKey = c => String(c || "").toLowerCase().replace(/[^a-z0-9฀-๿]/g, "");
S.projFilter = "";
async function renameClip(slug) {
  const p = (S.projects || []).find(x => x.slug === slug) || {};
  const now = p.topic || p.title || p.hook || slug;
  const go = ask({ title: "เปลี่ยนชื่อคลิป", icon: "text",
    body: `<input id="renameIn" maxlength="200" value="${esc(now)}" style="width:100%;background:var(--raised);border:1px solid var(--line);border-radius:6px;padding:6px 9px">
      <p class="fine">ชื่อนี้ใช้ในหน้าแรกเท่านั้น ชื่อโพสต์ YouTube แก้ได้ตอนโพสต์ · โฟลเดอร์ยังเป็น ${esc(slug)}</p>`,
    actions: [{ label: "ยกเลิก" }, { label: "บันทึก", primary: true, value: true }] });
  $("renameIn").select();
  $("renameIn").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); $("dialog").querySelector("button.primary")?.click(); } };
  if (!(await go)) return;
  const topic = $("renameIn").value.trim();
  if (!topic || topic === now) return;
  try {
    await api(`/api/p/${slug}/topic`, { method: "POST", body: { topic } });
    p.topic = topic; drawProjects();
  } catch (e) { status("เปลี่ยนชื่อไม่สำเร็จ: " + e.message, true); }
}

function drawProjects() {
  const all = S.projects || [];
  const fkey = c => chanKey(c) || "-";  // "-": clips without a channel ("" is the "all" chip)
  const q = $("projSearch").value.trim().toLowerCase();
  // channel chips: one per channel, spelled as the style's default spells it when they match
  const shown = new Map();
  for (const c of Object.values(S.chanDefaults || {})) if (c && typeof c === "string") shown.set(fkey(c), c);
  const counts = new Map();
  for (const p of all) {
    const k = fkey(p.channel);
    if (!shown.has(k)) shown.set(k, p.channel || "ไม่มีช่อง");
    counts.set(k, (counts.get(k) || 0) + 1);
  }
  if (S.projFilter && !counts.has(S.projFilter)) S.projFilter = "";
  const chips = [["", `ทั้งหมด`, all.length], ...[...counts].sort((a, b) => b[1] - a[1]).map(([k, n]) => [k, shown.get(k), n])];
  $("projFilter").innerHTML = chips.map(([k, name, n]) =>
    `<button type="button" class="chip${k === S.projFilter ? " on" : ""}" data-k="${esc(k)}">${esc(name)}<small>${n}</small></button>`).join("");
  for (const b of $("projFilter").children) b.onclick = () => { S.projFilter = b.dataset.k; drawProjects(); };

  const list = all.filter(p => (!S.projFilter || fkey(p.channel) === S.projFilter)
    && (!q || [p.slug, p.topic, p.title, p.hook].some(t => String(t || "").toLowerCase().includes(q))));
  const day = t => { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); return d; };
  const today = day(Date.now() / 1000);
  const group = t => { const n = Math.round((today - day(t)) / 864e5); return n <= 0 ? "วันนี้" : n === 1 ? "เมื่อวาน" : n < 7 ? "7 วันที่ผ่านมา" : "ก่อนหน้านั้น"; };
  const when = t => { const d = new Date(t * 1000), n = Math.round((today - day(t)) / 864e5);
    return n <= 0 ? `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")} น.` : n === 1 ? "เมื่อวาน" : `${n} วันก่อน`; };
  let html = "", last = "";
  for (const p of list) {
    const g = group(p.modified);
    if (g !== last) { html += `<h3 class="pGroup">${g}</h3>`; last = g; }
    const badges = [
      p.mp4 ? `<i class="bdg vid">${icon("film")}วิดีโอ</i>` : `<i class="bdg none">ยังไม่ส่งออก</i>`,
      ...(p.posted || []).map(x => `<i class="bdg ${x === "youtube" ? "yt" : "fb"}">${icon("check")}${x === "youtube" ? "YouTube" : "Facebook"}</i>`),
      ...(p.mp4 && !(p.posted || []).length ? [`<i class="bdg none">ยังไม่โพสต์</i>`] : []),
    ].join("");
    html += `<div class="pCard" role="button" tabindex="0" data-slug="${esc(p.slug)}" title="เปิด ${esc(p.slug)}">
      <div class="pThumb" ${p.thumb ? `style="background-image:url('${esc(p.thumb)}')"` : ""}>${p.thumb ? "" : icon("film")}</div>
      <div class="pInfo">
        <div class="pTop"><span class="sTag ${esc(p.style)}">${STYLE_NAME[p.style] || esc(p.style)}</span><span class="pCh">${esc(p.channel || "")}</span><span class="pWhen">${when(p.modified)}</span></div>
        <b class="pTitle"${p.topic && p.title ? ` title="ชื่อโพสต์: ${esc(p.title)}"` : ""}>${esc(p.topic || p.title || p.hook || p.slug)}</b>
        <small class="pSlug">${esc(p.slug)} · ${p.lines} ฉาก${p.seconds ? ` · ${fmt(p.seconds)}` : ""}</small>
        <div class="pFoot"><span class="pBadges">${badges}</span>
          <span class="acts"><button type="button" class="ghost" data-r="1" title="เปลี่ยนชื่อคลิป">${icon("text")}</button><button type="button" class="ghost" data-q="draft" title="ส่งออกร่างเข้าคิว">${icon("draft")}ร่าง</button><button type="button" class="ghost" data-q="render" title="ส่งออกเข้าคิว (เสียงจริงถ้าพากย์แล้ว ไม่งั้นใช้เสียงฟรี)">${icon("export")}ส่งออก</button></span></div>
      </div>
    </div>`;
  }
  $("projectGrid").innerHTML = html || `<p class="muted">${q || S.projFilter ? "ไม่พบคลิปที่ตรงกัน" : "ยังไม่มีคลิป เริ่มจากสร้างคลิปใหม่ทางซ้าย"}</p>`;
  for (const c of $("projectGrid").querySelectorAll(".pCard")) {
    c.onclick = e => {
      if (e.target.closest("button[data-r]")) return renameClip(c.dataset.slug);
      const b = e.target.closest("button[data-q]");
      if (b) return enqueue(c.dataset.slug, b.dataset.q);
      openProject(c.dataset.slug);
    };
    c.onkeydown = e => { if (e.key === "Enter") openProject(c.dataset.slug); };
  }
}

async function openProject(slug) {
  closeLaneEdit(); closeMenu();
  if (S.slug && S.slug !== slug && Object.keys(S.pending).length) { clearTimeout(S.saving); await saveNow(); }
  S.slug = slug; S.cur = 0; S.layout = []; S.pick = null; S.peaks = null; S.thumbs = null;
  if ($("start").open) $("start").close();
  $("crumb").hidden = false; $("projectTools").hidden = false;
  $("projectName").textContent = slug;
  pause();
  $("msgs").innerHTML = `<div class="empty">สั่งแก้ได้ เช่น "ฉากนี้ขยายสกอร์ให้ใหญ่ขึ้น" หรือหยุดพรีวิวแล้วคลิกชิ้นในภาพก่อนพิมพ์</div>`;
  // a chat job belongs to its project: leaving the project hands the stop button back
  S.chatJob = null; setSendStop(false);
  await loadState();
  attachChat().catch(() => {});
  renderScenes();
  fitStage();
  await refreshPreview();
}

async function loadState() {
  S.state = await api(`/api/p/${S.slug}`);
  S.stamp = S.state.stamp;
  renderTop(); renderFacts(); renderIssues();
}

// ------------------------------------------------------------------ preview
async function refreshPreview() {
  if (S.refreshing) { S.refreshAgain = true; return; }
  S.refreshing = true;
  $("loading").hidden = false;
  try {
    S.info = await api(`/api/p/${S.slug}/refresh`, { method: "POST" });
    const t = currentTime();
    const audio = $("audio");
    if (audio.dataset.src !== S.info.audio) { audio.src = S.info.audio; audio.dataset.src = S.info.audio; loadPeaks(S.info.audio); }
    await new Promise(res => {
      $("frame").onload = res;
      $("frame").src = `/engine/preview.html?p=${encodeURIComponent(S.slug)}&v=${S.info.version}`;
    });
    await frameWin().READY;
    $("tcTotal").textContent = tc(S.info.total);
    if (S.info.format && (S.info.format.width !== W || S.info.format.height !== H)) {
      W = S.info.format.width; H = S.info.format.height;
      fitStage();
    }
    renderTop(); renderTimeline(); renderSceneTimes(); renderLen(); renderFmtSwitch();
    viewerLoad();
    seek(Math.min(t, S.info.total - 0.05));
    if (S.statusErr) status("");
    reattachPick();
    addSfx();
    queueThumbs();
    if (!S.playing) await scanLayout();
  } catch (e) {
    status("พรีวิวไม่ขึ้น: " + e.message, true);
  } finally {
    $("loading").hidden = true;
    S.refreshing = false;
    if (S.refreshAgain) { S.refreshAgain = false; refreshPreview(); }
  }
}

// the template lists its sound effects once built; the server mixes them over the voice
async function addSfx() {
  const w = frameWin(), version = S.info.version;
  if (!w.SFX_EVENTS?.length) return;
  try {
    const { audio } = await api(`/api/p/${S.slug}/sfx`, { method: "POST", body: { events: w.SFX_EVENTS, total: S.info.total } });
    if (!S.info || S.info.version !== version) return;
    const a = $("audio");
    if (a.dataset.src === audio) return;
    const t = a.currentTime, playing = S.playing;
    a.src = audio; a.dataset.src = audio;
    await new Promise(r => a.addEventListener("loadedmetadata", r, { once: true }));
    a.currentTime = t;
    if (playing) a.play();
    loadPeaks(audio);
  } catch (e) { console.warn("sfx", e); }
}

// scene thumbnails take a few seconds to render, so they follow the preview a moment later
function queueThumbs() {
  clearTimeout(S.thumbTimer);
  S.thumbTimer = setTimeout(async () => {
    if (S.thumbBusy) return queueThumbs();
    const slug = S.slug;
    S.thumbBusy = true;
    try {
      const r = await api(`/api/p/${slug}/thumbs`, { method: "POST" });
      if (S.slug === slug) { S.thumbs = r; renderTimeline(); }
    } catch (e) { console.warn("thumbs", e); }
    S.thumbBusy = false;
  }, 1500);
}

function fitScale() {
  const box = $("stageWrap").getBoundingClientRect();
  return Math.min((box.width - 62) / W, (box.height - 20) / H);
}

function fitStage() {
  const scale = S.view || fitScale();
  $("frame").style.width = W + "px";
  $("frame").style.height = H + "px";
  $("stage").style.width = W * scale + "px";
  $("stage").style.height = H * scale + "px";
  $("frame").style.transform = `scale(${scale})`;
  S.scale = scale;
  $("zoomView").textContent = S.view ? Math.round(scale * 100) + "%" : "พอดี";
  drawMarks();
  drawGuides();
}

// preview zoom around a point of the video (stage coordinates); 0 = fit
function setView(scale, at) {
  const wrap = $("stageWrap"), before = S.scale;
  at = at || { x: W / 2, y: H / 2 };
  const sb = $("stage").getBoundingClientRect(), wb = wrap.getBoundingClientRect();
  const screen = { x: sb.left + at.x * before - wb.left, y: sb.top + at.y * before - wb.top };
  S.view = scale && Math.abs(scale - fitScale()) > 0.01 ? Math.max(0.1, Math.min(4, scale)) : 0;
  fitStage();
  const sa = $("stage").getBoundingClientRect();
  wrap.scrollLeft += sa.left + at.x * S.scale - wb.left - screen.x;
  wrap.scrollTop += sa.top + at.y * S.scale - wb.top - screen.y;
}
$("zoomView").onclick = () => setView(S.view ? 0 : 1);

function setTool(t) {
  S.tool = t;
  for (const b of $("toolBar").querySelectorAll("[data-tool]")) b.classList.toggle("on", b.dataset.tool === t);
  $("pickLayer").className = "t-" + t;
  closeTextEdit();
}
for (const b of $("toolBar").querySelectorAll("[data-tool]")) b.onclick = () => setTool(b.dataset.tool);

// ------------------------------------------------------------------ tool strip actions
const ACTS = {
  split: () => splitAtPlayhead(),
  safe: () => toggleGuide("safe"),
  grid: () => toggleGuide("grid"),
  fit: () => setView(0),
  full: () => toggleFullscreen(),
  popout: () => popOut(),
};
for (const b of $("toolBar").querySelectorAll("[data-act]")) b.onclick = () => ACTS[b.dataset.act]();

// cut the spoken line at the playhead, on the nearest word boundary (the voice gives each
// character a time, so the cut lands where you hear it)
function splitAtPlayhead() {
  if (!S.info || !S.state) return;
  pause();
  const t = currentTime(), i = sceneAt(t);
  const say = S.state.script.lines[i]?.say || "", charT = S.info.lines[i]?.charT || [];
  if (charT.length !== say.length) return status("ตัดตรงนี้ไม่ได้: เสียงพรีวิวของประโยคนี้ยังไม่พร้อม รอสักครู่แล้วลองอีกครั้ง", true);
  let k = charT.findIndex(c => c >= t);
  if (k < 0) k = say.length;
  const bounds = [...new Intl.Segmenter("th", { granularity: "word" }).segment(say)].map(s => s.index).filter(b => b > 0);
  const at = bounds.reduce((best, b) => Math.abs(b - k) < Math.abs(best - k) ? b : best, bounds[0] ?? 0);
  const a = say.slice(0, at).trim(), b = say.slice(at).trim();
  if (!a || !b) return status("เลื่อนหัวอ่านไปกลางประโยคก่อน แล้วกด S เพื่อตัด", true);
  return splitLine(i, a, b);
}

S.guides = (() => { try { return JSON.parse(localStorage.getItem("studio.guides")) || {}; } catch { return {}; } })();
function toggleGuide(kind) {
  S.guides[kind] = !S.guides[kind];
  try { localStorage.setItem("studio.guides", JSON.stringify(S.guides)); } catch {}
  drawGuides();
}
// safe area: where the app's own buttons and captions don't cover the video. Tall videos
// lose the top bar, the right-side buttons and the bottom caption block; others keep 5% margins.
function drawGuides() {
  const g = $("guides"), s = S.scale || 1;
  $("toolBar").querySelector('[data-act="safe"]').classList.toggle("toggled", !!S.guides.safe);
  $("toolBar").querySelector('[data-act="grid"]').classList.toggle("toggled", !!S.guides.grid);
  let html = "";
  if (S.guides.safe) {
    const tall = H / W > 1.5;
    const m = tall ? { t: 0.08, b: 0.2, l: 0.04, r: 0.12 } : { t: 0.05, b: 0.05, l: 0.05, r: 0.05 };
    html += `<div class="safe" style="left:${W * m.l * s}px;top:${H * m.t * s}px;right:${W * m.r * s}px;bottom:${H * m.b * s}px"><span>พื้นที่ปลอดภัย</span></div>`;
  }
  if (S.guides.grid) {
    for (const f of [1 / 3, 2 / 3]) {
      html += `<div class="third" style="left:${W * f * s}px;top:0;bottom:0;width:1px"></div><div class="third" style="top:${H * f * s}px;left:0;right:0;height:1px"></div>`;
    }
  }
  g.innerHTML = html;
}

// real full screen when the browser allows it; otherwise the preview fills the whole window
function setBigView(on) {
  document.body.classList.toggle("bigview", on);
  $("toolBar").querySelector('[data-act="full"]').classList.toggle("toggled", on || !!document.fullscreenElement);
  setTimeout(fitStage, 50);
}
function toggleFullscreen() {
  if (document.fullscreenElement) return document.exitFullscreen();
  if (document.body.classList.contains("bigview")) return setBigView(false);
  let settled = false;
  const fallback = () => { if (!settled) { settled = true; setBigView(true); } };
  $("mid").requestFullscreen?.().then(() => { settled = true; }, fallback);
  setTimeout(() => { if (!document.fullscreenElement) fallback(); }, 600);
}
document.addEventListener("fullscreenchange", () => {
  if (document.fullscreenElement) document.body.classList.remove("bigview");
  $("toolBar").querySelector('[data-act="full"]').classList.toggle("toggled", !!document.fullscreenElement);
  setTimeout(fitStage, 50);
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && document.body.classList.contains("bigview") && !$("dialog").open) { e.preventDefault(); setBigView(false); }
});

// a second window with the preview alone, kept in step with this one (drag it to another
// screen; double-click or F there for full screen). The sound stays in this window.
const viewerBus = "BroadcastChannel" in window ? new BroadcastChannel("explainer-preview") : null;
function viewerLoad() {
  if (!viewerBus || !S.slug || !S.info) return;
  viewerBus.postMessage({ type: "load", slug: S.slug, version: S.info.version, w: W, h: H, t: currentTime() });
}
if (viewerBus) viewerBus.onmessage = e => { if (e.data?.type === "hello") viewerLoad(); };
function popOut() {
  const win = window.open("/web/viewer.html", "explainer-viewer", `popup,width=${Math.round(480 * W / H) + 40},height=520`);
  if (!win) return status("เบราว์เซอร์บล็อกหน้าต่างใหม่ กดอนุญาตป๊อปอัปของหน้านี้แล้วลองอีกครั้ง", true);
  win.focus();
}

// text tool: an input over the clicked words; Enter changes them in the script or drawing
function closeTextEdit() { $("textEdit")?.remove(); }
function textEditAt(p) {
  closeTextEdit();
  const doc = frameWin().document;
  let best = null, area = Infinity;
  for (const el of doc.querySelectorAll("#camera *")) {
    if (!hasOwnText(el) || isLocked(el) || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const r = el instanceof frameWin().SVGElement ? el.getBoundingClientRect() : textRect(el, doc);
    if (!r || p.x < r.left || p.x > r.right || p.y < r.top || p.y > r.bottom) continue;
    if (r.width * r.height < area) { best = el; area = r.width * r.height; }
  }
  if (!best) return status("ใช้เครื่องมือข้อความ: คลิกที่ตัวหนังสือในภาพ");
  // titles animate letter by letter, one element per letter: edit the whole word they make
  const ownText = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join("");
  while (ownText(best).trim().length <= 2 && best.parentElement && !ownText(best.parentElement).trim()
         && [...best.parentElement.children].every(c => !c.children.length) && best.parentElement.children.length > 1) {
    best = best.parentElement;
  }
  const old = (ownText(best).trim() || best.textContent).replace(/ /g, " ").trim();
  const line = [...sceneEls()].indexOf(best.closest(".scene"));
  // where the letters actually are: the word's own text, or every letter element of the word
  let tr = best instanceof frameWin().SVGElement ? best.getBoundingClientRect() : textRect(best, doc);
  if (!tr) {
    const rs = [...best.children].map(c => textRect(c, doc)).filter(Boolean);
    tr = rs.length ? { left: Math.min(...rs.map(r => r.left)), top: Math.min(...rs.map(r => r.top)),
      width: Math.max(...rs.map(r => r.right)) - Math.min(...rs.map(r => r.left)),
      height: Math.max(...rs.map(r => r.bottom)) - Math.min(...rs.map(r => r.top)) } : best.getBoundingClientRect();
  }
  const s = S.scale, h = Math.max(22, tr.height * s);
  const inp = document.createElement("input");
  inp.id = "textEdit";
  inp.value = old;
  Object.assign(inp.style, { left: tr.left * s - 4 + "px", top: tr.top * s - 2 + "px", height: h + 4 + "px",
    width: Math.max(60, tr.width * s + 16) + "px", fontSize: Math.max(12, Math.min(40, h * 0.62)) + "px" });
  inp.oninput = () => { inp.style.width = Math.max(60, inp.value.length * parseFloat(inp.style.fontSize) * 0.62 + 16) + "px"; };
  $("stage").appendChild(inp);
  inp.focus(); inp.select();
  inp.onkeydown = async e => {
    if (e.key === "Escape") return closeTextEdit();
    if (e.key !== "Enter") return;
    const val = inp.value.trim();
    closeTextEdit();
    if (!val || val === old) return;
    try {
      await api(`/api/p/${S.slug}/text`, { method: "POST", body: { i: line, old, new: val } });
      status(`แก้ "${old}" เป็น "${val}" แล้ว`);
    } catch (err) { status(err.message, true); }
  };
  inp.onblur = () => setTimeout(closeTextEdit, 150);
}

const currentTime = () => $("audio").currentTime || 0;

function show(t) {
  const w = frameWin();
  if (w && w.seekTo) w.seekTo(t, Math.round(t * FPS));
  $("tcNow").textContent = tc(t);
  viewerBus?.postMessage({ type: "t", t });
  if (S.info) {
    $("playhead").style.left = t * pps() + "px";
    if (S.playing) keepInView(t);
    const i = sceneAt(t);
    if (i !== S.cur) selectScene(i, false);
  }
  drawMarks();
}

function seek(t) {
  t = Math.max(0, Math.min(t, (S.info?.total || 0)));
  $("audio").currentTime = t;
  show(t);
}

function sceneAt(t) {
  const L = S.info.lines;
  for (let i = L.length - 1; i >= 0; i--) if (t >= L[i].start) return i;
  return 0;
}

function setPlayIcon(playing) {
  $("playBtn").querySelector("use").setAttribute("href", playing ? "#i-pause" : "#i-play");
}

function play() {
  if (!S.info) return;
  clearPick();
  if (currentTime() >= S.info.total - 0.05) seek(0);
  S.playing = true;
  setPlayIcon(true);
  $("audio").play();
  const tick = () => {
    if (!S.playing) return;
    show(currentTime());
    if ($("audio").ended) return pause();
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function pause() {
  S.playing = false;
  $("audio").pause();
  setPlayIcon(false);
  drawMarks();
}

// ------------------------------------------------------------------ layout checks in the preview
// Every scene is shown at the moment just before it hands over; visible text is measured for
// running off the screen, spilling out of its box, a Thai word split across lines, and a word
// left alone on its own line.
async function scanLayout() {
  const w = frameWin(), doc = w.document;
  if (!w.seekTo) return;
  const keep = currentTime();
  const seg = new Intl.Segmenter("th", { granularity: "word" });
  const found = [];
  for (let i = 0; i < S.info.lines.length; i++) {
    const l = S.info.lines[i];
    const t = Math.max(l.start + 0.2, l.end - 0.35);
    await w.seekTo(t, Math.round(t * FPS));
    const seen = new Set();
    for (const el of doc.querySelectorAll("#stage *")) {
      if (!hasOwnText(el) || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      // measure the letters, not the element: a full-width block is fine while its words fit
      const r = el instanceof w.SVGElement ? el.getBoundingClientRect() : textRect(el, doc);
      if (!r || r.width < 2 || r.height < 2) continue;
      const text = el.textContent.trim().slice(0, 30);
      const add = (level, msg, rect = r) => {
        const key = msg + text;
        if (seen.has(key)) return;
        seen.add(key);
        found.push({ line: i + 1, level, text: `ภาพ: "${text}" ${msg}`, t, rect: { x: rect.left, y: rect.top, w: rect.width, h: rect.height } });
      };
      const svg = el instanceof w.SVGElement;
      // a decoration made only of punctuation (the big “ on a quote card) hangs outside its box
      // on purpose, and its line box is far taller than the glyph: only the screen edge counts
      const decor = !/[\p{L}\p{N}]/u.test(el.textContent);
      const box = svg || decor ? null : boxOf(el, w);
      // a reveal mask (a box that clips) slides its words in and out of view during the scene's
      // entrance and exit: measure them where they rest, not mid-slide. The slide can sit on a
      // wrapper (a big Thai word is a span inside the sliding span), so every element up to the
      // mask is put back where it rests.
      const rest = box && clips(box, w) ? restRect(el, doc, box) : null;
      const rr = rest || r;
      if (rr.left < -4 || rr.right > W + 4 || rr.top < -4 || rr.bottom > H + 4) { add("error", "ล้นออกนอกจอ", rr); continue; }
      if (box) {
        const b = box.getBoundingClientRect();
        if (rr.left < b.left - 4 || rr.right > b.right + 4 || rr.top < b.top - 4 || rr.bottom > b.bottom + 4) add("error", "ใหญ่เกินกรอบ", rr);
        // still sliding in this close to the cut: the word lands in the line's last moment
        else if (rest && Math.abs(r.top - rest.top) + Math.abs(r.left - rest.left) > rest.height * 0.25) {
          add("warn", "ขึ้นช้าไป ยังเลื่อนเข้าไม่สุดตอนตัดฉาก: ให้คำนี้มาก่อนท้ายประโยค หรือเติมคำหลังมันในบทพูด", r);
        }
      }
      for (const node of el.childNodes) {
        if (node.nodeType !== 3 || !node.textContent.trim()) continue;
        const rows = lineRows(node, doc);
        if (rows.length < 2) continue;
        const bounds = new Set([...seg.segment(node.textContent)].map(s => s.index));
        for (const row of rows.slice(1)) {
          const k = row.start;
          if (!bounds.has(k) && /[฀-๿]/.test(node.textContent[k - 1] || "") && /[฀-๿]/.test(node.textContent[k] || "")) {
            add("error", `ตัดคำกลางคำ ("${node.textContent.slice(Math.max(0, k - 4), k)}|${node.textContent.slice(k, k + 4)}")`);
          }
        }
        const last = rows[rows.length - 1];
        const lastText = node.textContent.slice(last.start).trim();
        const widest = Math.max(...rows.map(x => x.width));
        if ([...seg.segment(lastText)].filter(s => s.isWordLike).length <= 1 && last.width < widest * 0.3) {
          add("warn", `คำเดียวตกบรรทัด ("${lastText}")`);
        }
      }
    }
  }
  await w.seekTo(keep, Math.round(keep * FPS));
  S.layout = found;
  renderIssues(); renderSceneIssues(); renderTimeline();
}

const clips = (box, w) => w.getComputedStyle(box).overflow !== "visible";
// the text's rectangle with the animated shifts taken out (scale and rotation stay): its own and
// every wrapper's up to the box that clips it
function restRect(el, doc, box) {
  const w = doc.defaultView, moved = [];
  for (let p = el; p && p !== box; p = p.parentElement) {
    const m = w.getComputedStyle(p).transform;
    if (!m || m === "none") continue;
    const t = new w.DOMMatrix(m);
    if (!t.m41 && !t.m42) continue;
    moved.push([p, p.style.getPropertyValue("transform"), p.style.getPropertyPriority("transform")]);
    t.m41 = 0; t.m42 = 0;
    p.style.setProperty("transform", t.toString(), "important");
  }
  if (!moved.length) return null;
  const r = textRect(el, doc);
  for (const [p, keep, prio] of moved) p.style.setProperty("transform", keep, prio);
  return r;
}
const hasOwnText = el =>[...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());

// the area the element's own words cover
function textRect(el, doc) {
  const range = doc.createRange();
  let box = null;
  for (const node of el.childNodes) {
    if (node.nodeType !== 3 || !node.textContent.trim()) continue;
    range.selectNodeContents(node);
    const r = range.getBoundingClientRect();
    if (!r.width) continue;
    box = box ? { left: Math.min(box.left, r.left), top: Math.min(box.top, r.top), right: Math.max(box.right, r.right), bottom: Math.max(box.bottom, r.bottom) } : { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
  }
  return box && { ...box, width: box.right - box.left, height: box.bottom - box.top };
}

// the nearest ancestor drawn as a box (background, border or clipped), which text should stay inside
function boxOf(el, w) {
  for (let p = el.parentElement; p && p.id !== "camera" && p.id !== "stage"; p = p.parentElement) {
    if (p.classList.contains("scene")) return null;
    const cs = w.getComputedStyle(p);
    const painted = cs.backgroundColor !== "rgba(0, 0, 0, 0)" || cs.backgroundImage !== "none" || parseFloat(cs.borderTopWidth) > 0;
    if (painted || cs.overflow !== "visible") return p;
  }
  return null;
}

// lines a text node wraps onto: where each starts (character index) and how wide it is
function lineRows(node, doc) {
  const range = doc.createRange();
  const rows = [];
  for (let i = 0; i < node.textContent.length; i++) {
    range.setStart(node, i); range.setEnd(node, i + 1);
    const rect = range.getClientRects()[0];
    if (!rect || !rect.width) continue;
    const row = rows[rows.length - 1];
    if (!row || rect.top > row.top + rect.height * 0.6) rows.push({ start: i, top: rect.top, left: rect.left, right: rect.right });
    else { row.left = Math.min(row.left, rect.left); row.right = Math.max(row.right, rect.right); }
  }
  return rows.map(r => ({ ...r, width: r.right - r.left }));
}

// red boxes over problems in the scene on screen; blue boxes over the picked parts, with one
// box around all of them carrying the resize handle
function drawMarks() {
  const s = S.scale || 1;
  const box = (r, cls, inner = "") =>
    `<div class="mark ${cls}" style="left:${r.x * s - 3}px;top:${r.y * s - 3}px;width:${r.w * s + 6}px;height:${r.h * s + 6}px">${inner}</div>`;
  let html = S.playing ? "" : S.layout.filter(m => m.line === S.cur + 1).map(m => box(m.rect, "")).join("");
  if (S.pick && !S.playing) {
    const items = S.pick.items;
    if (items.length > 1) html += items.map(it => box(it.rect, "part")).join("");
    html += box(S.pick.rect, "pick", items.some(it => it.path) ? '<span class="handle"></span>' : "");
  }
  for (const g of (S.drag && S.guides) || []) {
    html += g.x != null ? `<div class="guide v" style="left:${g.x * s}px"></div>` : `<div class="guide h" style="top:${g.y * s}px"></div>`;
  }
  if (S.marquee) {
    const m = S.marquee;
    html += `<div class="marquee" style="left:${Math.min(m.x0, m.x1) * s}px;top:${Math.min(m.y0, m.y1) * s}px;width:${Math.abs(m.x1 - m.x0) * s}px;height:${Math.abs(m.y1 - m.y0) * s}px"></div>`;
  }
  $("marks").innerHTML = html;
}

// ------------------------------------------------------------------ pointing at the preview
// Click a part to point at it (Shift+click adds or removes parts), drag across empty space to
// box-select several, drag the selection to move it, drag its corner to resize it.

// stage coordinates (1080x1920) of a pointer event
function stagePoint(e) {
  const b = $("stage").getBoundingClientRect();
  return { x: (e.clientX - b.left) / S.scale, y: (e.clientY - b.top) / S.scale };
}

const rectOf = n => { const r = n.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
function unionRect(rects) {
  const x = Math.min(...rects.map(r => r.x)), y = Math.min(...rects.map(r => r.y));
  return { x, y, w: Math.max(...rects.map(r => r.x + r.w)) - x, h: Math.max(...rects.map(r => r.y + r.h)) - y };
}

// what part of the selection the pointer is over: the corner handle scales, inside moves
function pickZone(p) {
  if (!S.pick || S.playing || !S.pick.items.some(it => it.path)) return null;
  const r = S.pick.rect, tol = 14 / S.scale;
  if (Math.abs(p.x - (r.x + r.w)) < tol && Math.abs(p.y - (r.y + r.h)) < tol) return "scale";
  if (p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h) return "move";
  return null;
}

$("pickLayer").addEventListener("pointermove", e => {
  $("pickLayer").classList.toggle("out", S.tool === "zoom" && e.altKey);
  if (S.drag || S.tool !== "move") return;
  const z = pickZone(stagePoint(e));
  $("pickLayer").classList.toggle("over-pick", z === "move");
  $("pickLayer").classList.toggle("over-handle", z === "scale");
});

$("pickLayer").addEventListener("pointerdown", e => {
  if (e.button !== 0) return;
  // preventDefault below keeps focus where it was; a script box keeping it would swallow shortcuts
  if (document.activeElement?.matches?.("textarea, input, select")) document.activeElement.blur();
  if (S.playing) return pause();
  e.preventDefault();
  if (S.tool === "zoom") return setView(S.scale * (e.altKey ? 1 / 1.5 : 1.5), stagePoint(e));
  if (S.tool === "text") return textEditAt(stagePoint(e));
  if (S.tool === "hand") {
    const wrap = $("stageWrap"), sx = e.clientX, sy = e.clientY, l0 = wrap.scrollLeft, t0 = wrap.scrollTop;
    $("pickLayer").classList.add("grabbing");
    const mv = ev => { wrap.scrollLeft = l0 - (ev.clientX - sx); wrap.scrollTop = t0 - (ev.clientY - sy); };
    const done = () => { $("pickLayer").classList.remove("grabbing"); window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", done); };
    window.addEventListener("pointermove", mv);
    window.addEventListener("pointerup", done);
    return;
  }
  const p0 = stagePoint(e), zone = e.shiftKey || S.tool === "marquee" ? null : pickZone(p0);
  $("pickLayer").setPointerCapture(e.pointerId);
  let moved = false, move, up;
  if (zone) {
    // move or resize everything selected; resizing scales each part and spreads their
    // positions from the selection's top-left corner, so the group grows as one
    const items = S.pick.items.filter(it => it.path);
    const start = items.map(it => ({ ...it.tweak, c: { x: it.rect.x + it.rect.w / 2, y: it.rect.y + it.rect.h / 2 } }));
    const g = { ...S.pick.rect };
    S.drag = true;
    move = ev => {
      const p = stagePoint(ev);
      let dx = p.x - p0.x, dy = p.y - p0.y;
      if (!moved && Math.hypot(dx, dy) < 3) return;
      moved = true;
      S.guides = [];
      if (zone === "move") {
        // Shift: only along the axis dragged further
        if (ev.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
        // snap the selection's centre or edges to the frame's centre and edges (Alt: no snapping)
        if (!ev.altKey) {
          const tol = 10 / S.scale * 0.5 + 6;
          const xs = [[g.x + g.w / 2, W / 2], [g.x, 0], [g.x + g.w, W]], ys = [[g.y + g.h / 2, H / 2], [g.y, 0], [g.y + g.h, H]];
          const sx = xs.find(([a, t]) => Math.abs(a + dx - t) < tol);
          const sy = ys.find(([a, t]) => Math.abs(a + dy - t) < tol);
          if (sx) { dx = sx[1] - sx[0]; S.guides.push({ x: sx[1] }); }
          if (sy) { dy = sy[1] - sy[0]; S.guides.push({ y: sy[1] }); }
        }
      }
      const f = Math.max(0.2, Math.min(5, (g.w + dx) / (g.w || 1)));
      items.forEach((it, k) => {
        const b = start[k];
        if (zone === "move") {
          it.tweak.x = b.x + dx / it.unit;
          it.tweak.y = b.y + dy / it.unit;
        } else {
          it.tweak.s = Math.max(0.2, Math.min(5, b.s * f));
          it.tweak.x = b.x + (g.x + (b.c.x - g.x) * f - b.c.x) / it.unit;
          it.tweak.y = b.y + (g.y + (b.c.y - g.y) * f - b.c.y) / it.unit;
        }
        // inline !important outranks the template's own rule for this part while dragging
        it.node.style.setProperty("translate", `${it.tweak.x}px ${it.tweak.y}px`, "important");
        it.node.style.setProperty("scale", String(it.tweak.s), "important");
        it.rect = rectOf(it.node);
      });
      S.pick.rect = unionRect(S.pick.items.map(it => it.rect));
      drawMarks();
    };
    up = async ev => {
      S.drag = false;
      S.guides = [];
      drawMarks();
      if (!moved) return pickAt(stagePoint(ev), false);
      await saveTweaks(items);
    };
  } else {
    // box selection over empty space; a click without dragging points at one part
    move = ev => {
      const p = stagePoint(ev);
      if (!moved && Math.hypot(p.x - p0.x, p.y - p0.y) < 6) return;
      moved = true;
      S.marquee = { x0: p0.x, y0: p0.y, x1: p.x, y1: p.y };
      drawMarks();
    };
    up = ev => {
      const m = S.marquee;
      S.marquee = null;
      if (!moved) return pickAt(stagePoint(ev), ev.shiftKey);
      boxSelect({ x: Math.min(m.x0, m.x1), y: Math.min(m.y0, m.y1), w: Math.abs(m.x1 - m.x0), h: Math.abs(m.y1 - m.y0) }, ev.shiftKey);
    };
  }
  const end = ev => {
    $("pickLayer").removeEventListener("pointermove", move);
    $("pickLayer").removeEventListener("pointerup", end);
    up(ev);
  };
  $("pickLayer").addEventListener("pointermove", move);
  $("pickLayer").addEventListener("pointerup", end);
});

async function saveTweaks(items) {
  try {
    await api(`/api/p/${S.slug}/tweak`, { method: "POST", body: { items: items.map(it => ({ i: it.line, path: it.path, ...it.tweak })), fmt: S.info?.size } });
    const st = await api(`/api/p/${S.slug}`);
    S.state = st; S.stamp = st.stamp;
    renderPickChip(); renderPartsBar();
    status(`บันทึกตำแหน่ง ${items.length} ชิ้นแล้ว (ย้อนกลับได้)`);
    if (items.some(it => it.tweak.h)) await refreshPreview();
  } catch (err) { status(err.message, true); }
}

// the element a hand adjustment applies to: a whole drawing rather than one stroke inside it
function movable(el) {
  let n = el;
  while (n.ownerSVGElement) n = n.ownerSVGElement;
  return n;
}

// words and place of a part, for the chip and for Claude
function describe(target) {
  const owner = target.closest("[id]");
  const tag = target.tagName.toLowerCase();
  const words = target.textContent.trim().replace(/\s+/g, " ").slice(0, 40);
  const where = `${tag}${owner && owner.id && !owner.id.startsWith("camera") ? "#" + owner.id : ""}${target.getAttribute("class") ? "." + String(target.getAttribute("class")).split(" ")[0] : ""}`;
  // the nearest group with words in it tells Claude which bar, card or player this part belongs to
  let ctx = "";
  for (let p = target.parentElement; p && !p.classList.contains("scene"); p = p.parentElement) {
    const t = p.textContent.trim().replace(/\s+/g, " ");
    if (t && t !== words) { ctx = ` อยู่ในส่วน "${t.slice(0, 40)}"`; break; }
  }
  const r = rectOf(target);
  return { label: words ? `"${words}"` : `ชิ้นส่วนภาพ (${tag})`,
           desc: `${words ? `"${words}" ` : ""}(${where})${ctx} ตำแหน่ง x${Math.round(r.x + r.w / 2)} y${Math.round(r.y + r.h / 2)} ของจอ 1080x1920` };
}

// a selected part: what it looks like to Claude, and where it sits in its scene so a drag can
// be saved and replayed by the template
// styles exported in both 9:16 and 16:9 (the preview shows 9:16 first, with a size switch)
const MULTI = style => style === "documentary" || style === "editorial";
// a scene's hand adjustments for the size on screen (a documentary keeps one set per size)
function tweaksOf(sc) {
  if (!sc) return {};
  return (MULTI(S.state?.style) ? sc["tweaks@" + S.info?.size] : sc.tweaks) || {};
}

function makeItem(target) {
  const item = { ...describe(target), node: target, rect: rectOf(target) };
  const node = movable(target), sceneEl = node.closest(".scene");
  if (sceneEl && node !== sceneEl) {
    const path = [];
    for (let n = node; n !== sceneEl; n = n.parentElement) path.unshift([...n.parentElement.children].indexOf(n));
    const line = [...frameWin().document.querySelectorAll("#camera > .scene")].indexOf(sceneEl);
    const saved = tweaksOf(S.state.script.lines[line]?.scene)[path.join("/")] || {};
    const nr = node.getBoundingClientRect();
    // screen pixels per local pixel (the camera and scene animate their own scale)
    const unit = (node instanceof frameWin().SVGElement ? nr.width / (node.clientWidth || nr.width) : nr.width / (node.offsetWidth || nr.width)) / (saved.s || 1);
    Object.assign(item, { node, line, path: path.join("/"), unit: unit || 1, rect: rectOf(node),
      tweak: { x: saved.x || 0, y: saved.y || 0, s: saved.s || 1, ...(saved.h ? { h: 1 } : {}) } });
  }
  return item;
}

function setPick(items, quiet) {
  if (!items.length) return clearPick();
  const one = items.length === 1;
  S.pick = { items, rect: unionRect(items.map(it => it.rect)),
    label: one ? items[0].label : `${items.length} ชิ้น`,
    desc: one ? items[0].desc : items.map((it, k) => `${k + 1}) ${it.desc}`).join("; ") };
  renderPickChip();
  drawMarks();
  if (!quiet) setTab("chat");
}

function pickAt({ x, y }, additive) {
  const target = hitTest(x, y);
  if (!target) return additive ? null : clearPick();
  const group = withGroups([makeItem(target)]);
  if (!additive || !S.pick) return setPick(group);
  const nodes = new Set(group.map(it => it.node));
  const items = S.pick.items.filter(it => !nodes.has(it.node));
  setPick(items.length < S.pick.items.length ? items : [...items, ...group]);
}

// Ctrl+A: every top-level part of the scene on screen that is not locked or hidden
function selectAll() {
  const sceneEl = sceneEls()[S.cur];
  if (!sceneEl) return;
  const parts = [...sceneEl.children].filter(el => !el.classList.contains("backdrop") && !isLocked(el)
    && el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && rectOf(el).w > 2);
  setPick(withGroups(parts.map(makeItem)), true);
}

// arrow keys move the selection 1 px (Shift: 10 px); saved a moment after the last press
function nudge(dx, dy) {
  const items = S.pick.items.filter(it => it.path);
  for (const it of items) {
    it.tweak.x += dx / it.unit; it.tweak.y += dy / it.unit;
    it.node.style.setProperty("translate", `${it.tweak.x}px ${it.tweak.y}px`, "important");
    it.rect = rectOf(it.node);
  }
  S.pick.rect = unionRect(S.pick.items.map(it => it.rect));
  drawMarks();
  clearTimeout(S.nudgeTimer);
  S.nudgeTimer = setTimeout(() => saveTweaks(items), 600);
}

async function partsOp(kind) {
  if (!S.pick) return;
  const items = S.pick.items.filter(it => it.path);
  if (!items.length) return;
  const line = items[0].line, sc = sceneData(line);
  const paths = [...new Set(items.filter(it => it.line === line).map(it => it.path))];
  let body, label, msg;
  if (kind === "group") {
    if (paths.length < 2) return status("เลือกอย่างน้อย 2 ชิ้นก่อนจัดกลุ่ม");
    const groups = (sc.part_groups || []).map(g => g.filter(p => !paths.includes(p))).filter(g => g.length > 1);
    body = { groups: [...groups, paths] }; label = "จัดกลุ่ม"; msg = `จัดกลุ่ม ${paths.length} ชิ้นแล้ว คลิกชิ้นไหนก็เลือกทั้งกลุ่ม`;
  } else if (kind === "ungroup") {
    body = { groups: (sc.part_groups || []).filter(g => !g.some(p => paths.includes(p))) }; label = "แยกกลุ่ม"; msg = "แยกกลุ่มแล้ว";
  } else if (kind === "lock") {
    body = { locked: [...new Set([...(sc.part_locked || []), ...paths])] }; label = "ล็อก"; msg = `ล็อก ${paths.length} ชิ้นแล้ว คลิกหรือลากคลุมจะไม่โดนชิ้นนี้`;
  } else if (kind === "hide") {
    for (const it of items) it.tweak.h = 1;
    await saveTweaks(items);
    clearPick();
    return status(`ซ่อน ${items.length} ชิ้นแล้ว (แสดงกลับได้ที่แถบเหนือพรีวิว)`);
  }
  await api(`/api/p/${S.slug}/parts`, { method: "POST", body: { i: line, label, ...body } });
  await loadState();
  if (kind === "lock") clearPick(); else renderPickChip();
  renderPartsBar();
  status(msg);
}

// what is locked or hidden in the scene on screen, with a way to undo each
function renderPartsBar() {
  const sc = S.state && sceneData(S.cur);
  const locked = sc?.part_locked?.length || 0;
  const hidden = Object.entries(tweaksOf(sc)).filter(([, t]) => t.h);
  const groups = sc?.part_groups?.length || 0;
  const bar = $("partsBar");
  bar.hidden = !(locked || hidden.length || groups);
  if (bar.hidden) return;
  bar.innerHTML = [
    locked ? `<span>${icon("lock")}ล็อก ${locked} ชิ้น <button type="button" data-a="unlock">ปลดล็อกทั้งหมด</button></span>` : "",
    hidden.length ? `<span>${icon("eye-off")}ซ่อน ${hidden.length} ชิ้น <button type="button" data-a="show">แสดงทั้งหมด</button></span>` : "",
    groups ? `<span>${icon("group")}${groups} กลุ่ม</span>` : "",
  ].join("");
  bar.onclick = async e => {
    const a = e.target.closest("button")?.dataset.a;
    if (a === "unlock") {
      await api(`/api/p/${S.slug}/parts`, { method: "POST", body: { i: S.cur, locked: [], label: "ปลดล็อก" } });
      status("ปลดล็อกแล้ว");
    }
    if (a === "show") {
      await api(`/api/p/${S.slug}/tweak`, { method: "POST", body: { items: hidden.map(([path, t]) => ({ i: S.cur, path, ...t, h: 0 })), fmt: S.info?.size } });
      status("แสดงทุกชิ้นแล้ว");
    }
    await loadState(); renderPartsBar();
  };
}

function showKeys() {
  const rows = [
    ["", "เล่นและเลื่อนเวลา"], ["Space", "เล่น / หยุด"], ["← →", "เลื่อน 1 เฟรม (Shift: 1 วินาที) ตอนไม่ได้เลือกชิ้น"], ["Home / End", "ไปต้นคลิป / ท้ายคลิป"],
    ["", "เลือกชิ้นในภาพ (หยุดพรีวิวก่อน)"], ["คลิก", "เลือกชิ้น"], ["Shift + คลิก", "เพิ่ม / เอาออกจากที่เลือก"], ["ลากที่ว่าง", "ลากคลุมเลือกหลายชิ้น"],
    ["Ctrl + A", "เลือกทุกชิ้นในฉากนี้"], ["Esc", "ยกเลิกการเลือก"],
    ["", "จัดชิ้น"], ["ลากในกรอบ", "ย้าย (Shift: แนวเดียว, Alt: ไม่ดูดเข้าเส้นกลาง)"], ["ลากมุมขวาล่าง", "ย่อ / ขยาย"],
    ["← ↑ → ↓", "ขยับ 1 px (Shift: 10 px)"], ["Ctrl + G", "จัดกลุ่ม"], ["Ctrl + Shift + G", "แยกกลุ่ม"],
    ["Alt + Shift + L", "ล็อก (คลิกหรือลากคลุมไม่โดน)"], ["Delete", "ซ่อน"],
    ["", "เครื่องมือ (แถบซ้ายของพรีวิว)"], ["V", "เลือก / ย้าย"], ["M", "ลากคลุม"], ["T", "แก้ข้อความ: คลิกตัวหนังสือแล้วพิมพ์ Enter"],
    ["H", "มือ: ลากเลื่อนดูตอนซูม"], ["Z", "ซูม: คลิกขยาย Alt+คลิกย่อ"], ["Ctrl + + / -", "ซูมเข้า / ออก"], ["Ctrl + 0", "พอดีจอ"], ["Ctrl + Alt + 0", "100%"],
    ["S", "ตัดประโยคตรงหัวอ่าน"], ["G", "เส้นพื้นที่ปลอดภัย"], ["Shift + G", "เส้นแบ่งสามส่วน"], ["F", "เต็มจอ (Esc ออก)"], ["P", "แยกพรีวิวไปอีกหน้าต่าง"],
    ["", "ไทม์ไลน์"], ["ดับเบิลคลิก", "แก้ซับ / คำบนจอ"], ["Enter", "แก้ซับของฉากที่เลือก"], ["คลิกขวา", "แยก รวม เพิ่ม ทำซ้ำ ย้าย ลบ"],
    ["", "ทั่วไป"], ["Alt + N", "สร้างคลิปใหม่ (Ctrl + N ใช้ได้ถ้าเบราว์เซอร์ไม่แย่งไป)"], ["Ctrl + Z", "ย้อนกลับ"], ["?", "เปิดหน้านี้"],
  ];
  ask({ title: "คีย์ลัด", icon: "keyboard", actions: [{ label: "ปิด", primary: true }],
    body: `<div class="keys">${rows.map(([k, v]) => k ? `<span><kbd>${esc(k)}</kbd></span><span>${esc(v)}</span>` : `<div class="grp">${esc(v)}</div>`).join("")}</div>` });
}
$("keysBtn").onclick = showKeys;

// editing keys for the preview, like a design tool
document.addEventListener("keydown", e => {
  if (!S.slug || $("dialog").open || ["TEXTAREA", "INPUT", "SELECT"].includes(e.target.tagName)) return;
  const k = keyOf(e), ctrl = e.ctrlKey || e.metaKey;
  if (e.key === "?" || e.shiftKey && e.code === "Slash") { e.preventDefault(); return showKeys(); }
  const tools = { v: "move", m: "marquee", t: "text", h: "hand", z: "zoom" };
  if (!ctrl && !e.altKey && tools[k]) { e.preventDefault(); return setTool(tools[k]); }
  if (!ctrl && !e.altKey && k === "s") { e.preventDefault(); return splitAtPlayhead(); }
  if (!ctrl && !e.altKey && k === "g") { e.preventDefault(); return toggleGuide(e.shiftKey ? "grid" : "safe"); }
  if (!ctrl && !e.altKey && k === "f") { e.preventDefault(); return toggleFullscreen(); }
  if (!ctrl && !e.altKey && k === "p") { e.preventDefault(); return popOut(); }
  if (ctrl && (k === "=" || k === "+" || e.code === "NumpadAdd")) { e.preventDefault(); return setView(S.scale * 1.25); }
  if (ctrl && (k === "-" || e.code === "NumpadSubtract")) { e.preventDefault(); return setView(S.scale / 1.25); }
  if (ctrl && e.altKey && k === "0") { e.preventDefault(); return setView(1); }  // 100%, as in Photoshop
  if (ctrl && k === "0") { e.preventDefault(); return setView(0); }
  if (ctrl && k === "1") { e.preventDefault(); return setView(1); }
  if (e.key === "Escape" && S.pick) { e.preventDefault(); return clearPick(); }
  if (ctrl && k === "a") { e.preventDefault(); pause(); return selectAll(); }
  if (!S.pick) return;
  if (ctrl && k === "g") { e.preventDefault(); return partsOp(e.shiftKey ? "ungroup" : "group"); }
  if ((e.altKey && e.shiftKey || ctrl && e.shiftKey) && k === "l") { e.preventDefault(); return partsOp("lock"); }
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); return partsOp("hide"); }
  const step = e.shiftKey ? 10 : 1;
  const arrows = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
  if (arrows[e.key]) { e.preventDefault(); e.stopImmediatePropagation(); nudge(...arrows[e.key]); }
}, true);

// ------------------------------------------------------------------ locks and groups
const sceneEls = () => frameWin().document.querySelectorAll("#camera > .scene");
const sceneData = line => S.state.script.lines[line]?.scene || {};
function pathOf(node, sceneEl) {
  const path = [];
  for (let n = node; n && n !== sceneEl; n = n.parentElement) path.unshift([...n.parentElement.children].indexOf(n));
  return path.join("/");
}
function nodeAt(line, path) {
  let node = sceneEls()[line];
  for (const k of path.split("/")) node = node && node.children[+k];
  return node;
}
// a part is locked when it, or a part containing it, was locked
function isLocked(el) {
  const sceneEl = el.closest(".scene");
  if (!sceneEl) return false;
  const locked = sceneData([...sceneEls()].indexOf(sceneEl)).part_locked || [];
  if (!locked.length) return false;
  const path = pathOf(movable(el), sceneEl);
  return locked.some(l => path === l || path.startsWith(l + "/"));
}
// clicking one member of a group selects the whole group
function withGroups(items) {
  const out = [...items], have = new Set(items.map(it => it.node));
  for (const it of items) {
    if (!it.path) continue;
    for (const grp of sceneData(it.line).part_groups || []) {
      if (!grp.includes(it.path)) continue;
      for (const p of grp) {
        const n = nodeAt(it.line, p);
        if (n && !have.has(n)) { have.add(n); out.push(makeItem(n)); }
      }
    }
  }
  return out;
}

// every visible part of the scene on screen lying wholly inside the box, outermost first
function boxSelect(box, additive) {
  const w = frameWin(), sceneEl = w.document.querySelectorAll("#camera > .scene")[S.cur];
  if (!sceneEl) return;
  const inside = r => r.w > 2 && r.h > 2 && r.x >= box.x && r.y >= box.y && r.x + r.w <= box.x + box.w && r.y + r.h <= box.y + box.h;
  const picked = [];
  for (const el of sceneEl.querySelectorAll("*")) {
    if (el.ownerSVGElement || el.classList.contains("backdrop") || el.closest(".backdrop")) continue;
    if (picked.some(p => p.contains(el)) || isLocked(el)) continue;
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || !inside(rectOf(el))) continue;
    picked.push(el);
  }
  const items = withGroups(picked.map(makeItem));
  if (additive && S.pick) {
    const have = new Set(S.pick.items.map(it => it.node));
    return setPick([...S.pick.items, ...items.filter(it => !have.has(it.node))]);
  }
  setPick(items);
}

// the preview was rebuilt: find the selected parts again in the new page by their place
function reattachPick() {
  if (!S.pick) return;
  const scenes = frameWin().document.querySelectorAll("#camera > .scene");
  const items = [];
  for (const it of S.pick.items) {
    if (!it.path) continue;
    let node = scenes[it.line];
    for (const k of it.path.split("/")) node = node && node.children[+k];
    if (node) items.push(makeItem(node));
  }
  items.length ? setPick(items, true) : clearPick();
}

function renderPickChip() {
  if (!S.pick) return;
  const movedAny = S.pick.items.some(it => it.tweak && (it.tweak.x || it.tweak.y || it.tweak.s !== 1));
  const canMove = S.pick.items.some(it => it.path);
  $("pickChip").hidden = false;
  const grouped = S.pick.items.some(it => (sceneData(it.line).part_groups || []).some(g => g.includes(it.path)));
  const tools = canMove ? `<span class="tools">
    ${S.pick.items.length > 1 ? `<button data-op="group" title="จัดกลุ่ม (Ctrl+G)">${icon("group")}</button>` : ""}
    ${grouped ? `<button data-op="ungroup" title="แยกกลุ่ม (Ctrl+Shift+G)">${icon("ungroup")}</button>` : ""}
    <button data-op="lock" title="ล็อก (Alt+Shift+L)">${icon("lock")}</button>
    <button data-op="hide" title="ซ่อน (Delete)">${icon("eye-off")}</button></span>` : "";
  $("pickChip").innerHTML = `${icon("target")}<span title="${esc(S.pick.desc)}">ชี้ที่ ${esc(S.pick.label)}${canMove ? " · ลากย้าย ลากมุมย่อขยาย" : ""}</span>${tools}${movedAny ? '<button class="reset" title="กลับไปตำแหน่งเดิม">รีเซ็ต</button>' : ""}<button class="close" title="ยกเลิก (Esc)">${icon("x")}</button>`;
  $("pickChip").querySelector(".close").onclick = clearPick;
  for (const b of $("pickChip").querySelectorAll("[data-op]")) b.onclick = () => partsOp(b.dataset.op);
  const reset = $("pickChip").querySelector(".reset");
  if (reset) reset.onclick = async () => {
    const items = S.pick.items.filter(it => it.path);
    for (const it of items) {
      Object.assign(it.tweak, { x: 0, y: 0, s: 1 });
      it.node.style.setProperty("translate", "0px 0px", "important");
      it.node.style.setProperty("scale", "1", "important");
      it.rect = rectOf(it.node);
    }
    S.pick.rect = unionRect(S.pick.items.map(it => it.rect));
    drawMarks();
    await saveTweaks(items);
  };
}

// The template turns pointer events off, so elementFromPoint only finds the backdrop. Instead,
// look through what is visible: words under the point win, then the smallest drawing part.
function hitTest(x, y) {
  const w = frameWin(), doc = w.document;
  const inside = r => r && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  let best = null, bestArea = Infinity;
  for (const el of doc.querySelectorAll("#camera *")) {
    if (el.classList.contains("scene") || el.classList.contains("backdrop") || isLocked(el)) continue;
    const isText = hasOwnText(el);
    const r = isText && !(el instanceof w.SVGElement) ? textRect(el, doc) : el.getBoundingClientRect();
    if (!inside(r) || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const area = r.width * r.height * (isText ? 0.01 : 1);
    if (area > 0 && area < W * H * 0.5 && area < bestArea) { best = el; bestArea = area; }
  }
  return best;
}
function clearPick() { S.pick = null; $("pickChip").hidden = true; drawMarks(); }

// ------------------------------------------------------------------ lines: edited in the timeline
// The script cards are gone: each line lives as a block in the ซับ (spoken words) and จอ
// (on-screen words) lanes. Double-click a block (or press Enter) to edit it in place.
function renderScenes() { renderLen(); if (S.info) renderTimeline(); }
function renderSceneTimes() {}
function renderSceneIssues() {}

const LANE_KEY = { trkSubs: "say", trkCaps: "caption" };
const laneIndexAt = ev => {
  const b = ev.target.closest(".blk[data-i]");
  if (b) return +b.dataset.i;
  return sceneAt((ev.clientX - $("tlInner").getBoundingClientRect().left) / pps());
};

function closeLaneEdit() {
  const ed = $("laneEdit");
  if (!ed) return;
  ed.remove();
  document.querySelectorAll(".lane .blk.editing").forEach(b => b.classList.remove("editing"));
}

function openLaneEdit(i, key, opts = {}) {
  if (!S.state || !S.info) return;
  closeLaneEdit(); closeMenu();
  const line = S.state.script.lines[i];
  if (!line) return;
  pause();
  if (S.cur !== i) { selectScene(i, false); seek(S.info.lines[i].start + 0.05); }
  const lane = key === "say" ? $("trkSubs") : $("trkCaps");
  const blk = lane.querySelector(`.blk[data-i="${i}"]`);
  const box = (blk || lane).getBoundingClientRect();
  const x = blk ? box.left : $("tlInner").getBoundingClientRect().left + S.info.lines[i].start * pps();
  const old = line[key] || "";
  const rv = S.state.realVoice;
  const ed = document.createElement("div");
  ed.id = "laneEdit";
  ed.innerHTML = `<textarea rows="2" placeholder="${key === "say" ? "คำที่เสียงพากย์อ่าน" : "คำบนจอ ใส่ [คำ] เพื่อเน้นสี (เว้นว่างได้)"}"></textarea>
    <div class="sayTools" hidden></div>
    <div class="hint"><span>${key === "say" ? "ซับ" : "จอ"} ฉาก ${i + 1} · Enter บันทึก · Shift+Enter ขึ้นบรรทัด · Esc ยกเลิก</span>
      ${key === "say" ? `<button type="button" class="ghost sm" data-a="split" title="แยกเป็น 2 ประโยคตรงเคอร์เซอร์ (Ctrl+Enter)">${icon("copy")}แยกตรงนี้</button>` : ""}</div>
    ${key === "say" && (rv.current || rv.stale?.length) ? `<div class="hint">แก้ซับแล้ว ประโยคนี้จะใช้เสียงฟรีในพรีวิว กดพากย์เสียงจริงเมื่อพร้อม</div>` : ""}`;
  document.body.appendChild(ed);
  const ta = ed.querySelector("textarea");
  ta.value = old;
  const w = Math.max(280, Math.min(560, box.width));
  const left = Math.max(8, Math.min(x, innerWidth - w - 8));
  ed.style.left = left + "px"; ed.style.width = w + "px";
  ed.style.bottom = (innerHeight - box.top + 6) + "px";
  blk?.classList.add("editing");
  ta.focus();
  if (opts.caret != null) ta.setSelectionRange(opts.caret, opts.caret); else ta.select();

  let done = false;
  const commit = () => {
    if (done) return;
    const val = ta.value.replace(/\s+\n/g, "\n").trim();
    if (key === "say" && !val) { status("ซับว่างไม่ได้ ถ้าไม่ต้องการประโยคนี้ คลิกขวาแล้วเลือกลบฉาก", true); ta.focus(); return; }
    done = true;
    closeLaneEdit();
    if (val === old) return;
    line[key] = val;
    renderTimeline();
    queueSave(i, key, val);
  };
  const cancel = () => { done = true; closeLaneEdit(); };
  const split = () => {
    const at = ta.selectionStart, a = ta.value.slice(0, at).trim(), b = ta.value.slice(at).trim();
    if (!a || !b) return status("วางเคอร์เซอร์ไว้กลางประโยคตรงที่จะแยก", true);
    done = true; closeLaneEdit();
    splitLine(i, a, b);
  };
  ta.addEventListener("keydown", e => {
    e.stopPropagation();
    if (e.key === "Escape") { e.preventDefault(); cancel(); }
    else if (e.key === "Enter" && e.ctrlKey && key === "say") { e.preventDefault(); split(); }
    else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commit(); }
  });
  ta.addEventListener("blur", () => setTimeout(() => {
    if (!done && !$("dialog").open && !ed.contains(document.activeElement)) commit();
  }, 150));
  ed.querySelector('[data-a="split"]')?.addEventListener("click", split);
  ed.addEventListener("mousedown", e => { if (e.target.closest("button")) e.preventDefault(); });
  if (key === "say") {
    const onSel = () => setTimeout(() => sayTools(ed, i, ta), 0);
    ta.addEventListener("mouseup", onSel);
    ta.addEventListener("keyup", onSel);
  }
}

// flush typing that is still waiting to be saved before the scene list changes shape
async function flushSaves() {
  if (!Object.keys(S.pending).length) return;
  clearTimeout(S.saving);
  await saveNow();
}

async function splitLine(i, a, b) {
  try {
    pause();
    await flushSaves();
    status("กำลังแยกประโยค…");
    await api(`/api/p/${S.slug}/scenes`, { method: "POST", body: { op: "split", i, parts: [a, b] } });
    await loadState(); renderScenes(); await refreshPreview();
    selectScene(i + 1, true); seek(S.info.lines[i + 1].start + 0.05);
    status("แยกเป็น 2 ประโยคแล้ว ประโยคใหม่ใช้ภาพฉากเดิม สั่ง Claude เปลี่ยนภาพได้");
  } catch (e) { status(e.message, true); }
}

async function mergeNext(i) {
  const L = S.state.script.lines;
  if (i >= L.length - 1) return;
  try {
    pause();
    await flushSaves();
    status("กำลังรวมประโยค…");
    await api(`/api/p/${S.slug}/scenes`, { method: "POST", body: { op: "merge", i } });
    await loadState(); renderScenes(); await refreshPreview();
    selectScene(i, true); seek(S.info.lines[i].start + 0.05);
    status("รวมประโยคแล้ว ใช้ภาพของฉากแรก");
  } catch (e) { status(e.message, true); }
}

// right-click menu on any timeline block
function closeMenu() { $("ctxMenu")?.remove(); }
function openMenu(ev, i) {
  ev.preventDefault();
  closeMenu(); closeLaneEdit();
  const n = S.state.script.lines.length;
  const half = Math.floor((S.state.script.lines[i].say || "").length / 2);
  const docu = S.state.style === "documentary";
  const items = [
    ["text", `แก้ซับ ฉาก ${i + 1}`, () => openLaneEdit(i, "say")],
    ...(docu ? [["film", "เปลี่ยนภาพ (ภาพอื่นที่ Claude หาไว้)", () => pickCandidate(i)],
                ["folder", "ใส่ภาพหรือคลิปจากเครื่อง", () => chooseMedia(i)]]
             : [["text", "แก้คำบนจอ", () => openLaneEdit(i, "caption")]]),
    ["copy", "แยกประโยค (เลือกจุดแยก)", () => openLaneEdit(i, "say", { caret: half })],
    ["plus", "รวมกับประโยคถัดไป", () => mergeNext(i), i >= n - 1],
    "-",
    ["plus", "เพิ่มฉากต่อจากนี้", () => sceneOp("add", i)],
    ["copy", "ทำซ้ำฉากนี้", () => sceneOp("duplicate", i)],
    ["frame-back", "ย้ายไปก่อนหน้า", () => sceneOp("move", i, i - 1), i === 0],
    ["frame-fwd", "ย้ายไปถัดไป", () => sceneOp("move", i, i + 1), i >= n - 1],
    "-",
    ["trash", "ลบฉากนี้", () => sceneOp("delete", i), n <= 1, "del"],
  ];
  const m = document.createElement("div");
  m.id = "ctxMenu";
  m.innerHTML = items.map((it, k) => it === "-" ? "<hr>"
    : `<button type="button" data-k="${k}" class="${it[4] || ""}" ${it[3] === true ? "disabled" : ""}>${icon(it[0])}${esc(it[1])}</button>`).join("");
  document.body.appendChild(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(ev.clientX, innerWidth - r.width - 6) + "px";
  m.style.top = Math.max(6, Math.min(ev.clientY, innerHeight - r.height - 6)) + "px";
  m.onclick = e => {
    const b = e.target.closest("button[data-k]");
    if (!b || b.disabled) return;
    closeMenu();
    items[+b.dataset.k][2]();
  };
}
window.addEventListener("pointerdown", e => { if (!e.target.closest("#ctxMenu")) closeMenu(); }, true);
window.addEventListener("blur", closeMenu);
$("tlScroll").addEventListener("scroll", () => { closeMenu(); closeLaneEdit(); });

for (const id of ["trkSubs", "trkCaps", "trkScenes"]) {
  $(id).addEventListener("dblclick", e => {
    if (!S.info) return;
    openLaneEdit(laneIndexAt(e), LANE_KEY[id] || "say");
  });
  $(id).addEventListener("contextmenu", e => {
    if (!S.info) return;
    const i = laneIndexAt(e);
    selectScene(i, false);
    openMenu(e, i);
  });
}

// ------------------------------------------------------------------ hearing words
const speakAudio = new Audio();
async function hear(text, real) {
  try {
    status(real ? "กำลังพากย์ด้วยเสียงจริง…" : "กำลังสร้างเสียง…");
    const r = await api("/api/speak", { method: "POST", body: { text, real } });
    status("");
    speakAudio.src = r.audio;
    speakAudio.play();
  } catch (e) { status(e.message, true); }
}

// a small bar in the sub editor when words are selected: hear them, or fix how they are read
function sayTools(ed, i, ta) {
  const bar = ed.querySelector(".sayTools");
  const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd).trim();
  if (!sel) { bar.hidden = true; return; }
  bar.hidden = false;
  bar.innerHTML = `<span class="sel" title="${esc(sel)}">"${esc(sel)}"</span>
    <button type="button" data-a="free">${icon("play")}ฟัง</button>
    <button type="button" data-a="real" title="ใช้เครดิตประมาณ ${sel.length}">${icon("mic")}เสียงจริง (~${sel.length})</button>
    <button type="button" data-a="fix">${icon("text")}แก้คำอ่าน</button>`;
  const start = ta.selectionStart, end = ta.selectionEnd;
  bar.onclick = e => {
    const a = e.target.closest("button")?.dataset.a;
    if (a === "free") hear(sel, false);
    if (a === "real") hear(sel, true);
    if (a === "fix") fixReading(i, ta, sel, start, end);
  };
}

async function fixReading(i, ta, word, start, end) {
  const body = `
    <p>คำที่เลือก: <b>${esc(word)}</b></p>
    <label class="fine">ให้อ่านว่า (เขียนเป็นภาษาไทยตามเสียงที่ต้องการ)</label>
    <div class="line" style="display:flex;gap:8px"><input id="fixRead" value="${esc(word)}" style="flex:1"><button type="button" id="fixHear">${icon("play")}ฟัง</button></div>
    <label class="fine"><input type="checkbox" id="fixAll" checked> เปลี่ยนทุกฉากที่มีคำนี้</label>
    <label class="fine"><input type="checkbox" id="fixSpell" checked> สะกดผิด: แก้คำบนจอและชื่อเฉพาะด้วย และเตือนถ้าคลิปต่อไปสะกดแบบเดิม (เอาติ๊กออกถ้าแค่เขียนให้เสียงอ่านถูก แต่บนจอสะกดแบบเดิม)</label>
    <label class="fine">ถ้าคำนี้มาจากคำภาษาอังกฤษ ใส่ไว้ด้วย คลิปต่อไปจะอ่านแบบนี้เอง (say_glossary)</label>
    <input id="fixEn" placeholder="เช่น Ballon d&#39;Or (เว้นว่างได้)">`;
  const go = ask({ title: "แก้คำอ่าน", icon: "text", body, actions: [{ label: "ยกเลิก" }, { label: "ใช้คำอ่านนี้", primary: true, value: true }] });
  for (const inp of $("dialogBody").querySelectorAll("input:not([type=checkbox])")) {
    Object.assign(inp.style, { background: "var(--raised)", border: "1px solid var(--line)", borderRadius: "6px", padding: "6px 9px" });
  }
  $("fixHear").onclick = () => hear($("fixRead").value.trim(), false);
  $("fixRead").select();
  const ok = await go;
  const read = $("fixRead").value.trim(), all = $("fixAll").checked, spelling = $("fixSpell").checked, en = $("fixEn").value.trim();
  if (ta.isConnected) ta.focus();
  if (!ok || !read || read === word && !en) return;
  if (read !== word) {
    // the open editor holds this line's newest words: save them first, then the server swaps the
    // word in say and in every cue that waits for it (and on screen, when it was misspelled)
    if (ta.isConnected) {
      ta.value = all ? ta.value.split(word).join(read) : ta.value.slice(0, start) + read + ta.value.slice(end);
      queueSave(i, "say", ta.value);
    }
    clearTimeout(S.saving);
    try {
      await saveNow();
      status("กำลังแก้คำอ่าน…");
      const r = await api(`/api/p/${S.slug}/reading`, { method: "POST", body: { word, read, spelling, lines: all ? null : [i] } });
      const st = await api(`/api/p/${S.slug}`);
      S.state = st; S.stamp = st.stamp;
      renderTop(); renderIssues(); renderLen(); renderFacts(); renderTimeline();
      await refreshPreview();
      status(`แก้ "${word}" เป็น "${read}" แล้ว ${r.lines.length} ฉาก` + (spelling ? " · คลิปต่อไปจะเตือนถ้าสะกดแบบเดิม" : ""));
    } catch (e) { status("แก้คำอ่านไม่สำเร็จ: " + e.message, true); return; }
  }
  if (en) {
    await api("/api/glossary", { method: "POST", body: { word: en, reading: read } });
    status(`บันทึกแล้ว: "${en}" อ่านว่า "${read}" ในคลิปต่อไป`);
  }
}

async function sceneOp(op, i, to) {
  if (op === "delete") {
    const l = S.state.script.lines[i];
    const ok = await ask({ title: `ลบฉาก ${i + 1}?`, icon: "trash",
      body: `<p>${esc(l.say).slice(0, 120)}</p><p class="fine">ย้อนกลับได้ด้วยปุ่มย้อนกลับ</p>`,
      actions: [{ label: "ยกเลิก" }, { label: "ลบฉาก", primary: true, icon: "trash", value: true }] });
    if (!ok) return;
  }
  try {
    pause();
    status("กำลังแก้ลำดับฉาก…");
    await api(`/api/p/${S.slug}/scenes`, { method: "POST", body: { op, i, to } });
    const next = op === "add" || op === "duplicate" ? i + 1 : op === "move" ? to : Math.max(0, i - 1);
    await loadState(); S.cur = Math.min(next, S.state.script.lines.length - 1);
    renderScenes(); await refreshPreview();
    seek(S.info.lines[S.cur].start + 0.05);
    selectScene(S.cur, true);
    status("");
    if (op === "add") openLaneEdit(S.cur, "say");
  } catch (e) { status(e.message, true); }
}

// words the picture waits for that are no longer in the spoken line
const missingCues = i => (S.state.cues[i] || []).filter(c => !(S.state.script.lines[i]?.say || "").includes(c));

function renderLen() {
  const chars = S.state.script.lines.reduce((n, l) => n + l.say.length, 0);
  const target = S.state.script.duration_sec;
  $("lenInfo").textContent = `${S.state.script.lines.length} ฉาก · ${chars} ตัวอักษร${S.info ? ` · ${fmt(S.info.total)}` : ""}${target ? ` (เป้า ${fmt(target)})` : ""}`;
}

function autosize(ta) { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + 2 + "px"; }

function selectScene(i, scroll) {
  S.cur = i;
  for (const b of document.querySelectorAll("#tlInner .lane .blk[data-i]")) b.classList.toggle("on", +b.dataset.i === i);
  if (scroll && S.info?.lines[i]) keepInView(S.info.lines[i].start);
  const l = S.state?.script.lines[i];
  $("sceneName").textContent = l ? `ฉาก ${i + 1} · ${l.scene?.type || ""}` : "";
  renderPartsBar();
  $("sceneChip").innerHTML = l ? `${icon("film")}คำสั่งจะใช้กับฉาก ${i + 1}` : "";
  drawMarks();
}

// edits are saved a moment after typing stops; a caption change only rebuilds the scenes,
// a spoken change re-voices that line with the free voice
function queueSave(i, k, v) {
  (S.pending[i] ||= { i })[k] = v;
  clearTimeout(S.saving);
  status("กำลังพิมพ์…");
  S.saving = setTimeout(saveNow, 900);
}
async function saveNow() {
  const edits = Object.values(S.pending);
  if (!edits.length) return;
  S.pending = {};
  try {
    status("บันทึกแล้ว · กำลังอัปเดตพรีวิว…");
    await api(`/api/p/${S.slug}/lines`, { method: "PUT", body: { edits } });
    const st = await api(`/api/p/${S.slug}`);
    S.state = st; S.stamp = st.stamp;
    // typing that arrived while saving stays on top of what the server sent back
    for (const p of Object.values(S.pending)) Object.assign(st.script.lines[p.i] || {}, p);
    renderTop(); renderIssues(); renderLen(); renderFacts();
    await refreshPreview();
    status("");
  } catch (e) { status("บันทึกไม่สำเร็จ: " + e.message, true); }
}

// ------------------------------------------------------------------ issues
function allIssues() {
  if (!S.state) return [];
  return [...S.layout, ...S.state.check, ...S.state.names];
}
function renderIssues() {
  const list = allIssues();
  const errs = list.filter(x => x.level === "error").length;
  $("issueCount").hidden = !list.length;
  $("issueCount").textContent = list.length;
  $("issueCount").classList.toggle("warn", !errs);
  $("issues").innerHTML = list.length ? list.map((x, k) =>
    `<div class="issue ${x.level}" data-k="${k}">${icon(x.level === "error" ? "alert" : "alert")}<div><small>${x.line ? "ฉาก " + x.line : "ทั้งคลิป"} · ${x.level === "error" ? "ต้องแก้ก่อนส่งออก" : "ควรดู"}</small>${esc(x.text)}${x.line && x.text.includes("ยังไม่มีภาพ") ? `<div class="fix"><button type="button" class="sm" data-media="${x.line - 1}">${icon("folder")}ใส่ภาพ</button></div>` : ""}</div></div>`).join("")
    : `<div class="allClear">${icon("check")}ไม่พบปัญหา</div>`;
  for (const b of $("issues").querySelectorAll("[data-media]")) b.onclick = e => { e.stopPropagation(); chooseMedia(+b.dataset.media); };
  for (const d of $("issues").children) {
    const x = list[+d.dataset.k];
    if (x && x.line) d.onclick = () => { pause(); selectScene(x.line - 1, true); seek(x.t ?? S.info.lines[x.line - 1].start + 0.05); };
  }
  $("renderBtn").disabled = errs > 0;
  $("renderBtn").title = errs ? `ยังมี ${errs} จุดที่ต้องแก้ (ดูแท็บตรวจงาน)` : "สร้างไฟล์ MP4 (เลือกเสียงจริงหรือเสียงฟรีได้)";
}

// ------------------------------------------------------------------ facts and names
function renderFacts() {
  const st = S.state.studio || {};
  const facts = st.facts || [];
  $("facts").innerHTML = facts.length ? facts.map(f => `
    <div class="fact">
      <div class="meta"><span>ฉาก ${esc(f.line ?? "?")}</span><span class="st ${f.checked ? "ok" : "no"}">${f.checked ? "ตรวจแหล่งแล้ว" : "ยังไม่ยืนยัน"}</span></div>
      <div>${esc(f.claim)}</div>
      ${f.source ? `<a href="${esc(f.source)}" target="_blank" rel="noreferrer">${icon("link")}${esc(f.source)}</a>` : ""}
    </div>`).join("")
    : '<div class="muted">ยังไม่มีรายการ สั่งในแชทได้ว่า "ตรวจข้อมูลทุกฉากแล้วใส่แหล่งที่มา"</div>';
  if (document.activeElement !== $("namesBox")) $("namesBox").value = (st.names || []).join("\n");
}
$("namesSave").onclick = async () => {
  const names = $("namesBox").value.split("\n").map(s => s.trim()).filter(Boolean);
  await api(`/api/p/${S.slug}/studio`, { method: "PUT", body: { names } });
  await loadState(); renderSceneIssues();
};

// ------------------------------------------------------------------ top bar: voice and export
function renderTop() {
  if (!S.state) return;
  const rv = S.state.realVoice;
  const silent = S.info ? S.info.lines.filter(l => l.silent).length : 0;
  const pill = $("voicePill");
  if (S.info?.voice === "real") { pill.className = "pill real"; pill.textContent = "เสียงจริง"; }
  else { pill.className = "pill preview"; pill.textContent = silent ? `เสียงพรีวิว (ฟรี) · ${silent} ฉากยังเงียบ` : "เสียงพรีวิว (ฟรี)"; }
  $("voiceBtn").querySelector("span").textContent = rv.current ? "เสียงจริงล่าสุดแล้ว" : `พากย์เสียงจริง (~${rv.chars} เครดิต)`;
  $("voiceBtn").disabled = rv.current;
  const outs = MULTI(S.state.style) ? (S.state.outputs || []).filter(o => o.url)
    : S.state.mp4 ? [{ url: S.state.mp4 }] : [];
  ["mp4Link", "mp4Link2"].forEach((id, k) => {
    const o = outs[k];
    $(id).hidden = !o;
    if (!o) return;
    $(id).href = o.url;
    $(id).querySelector("span").textContent = o.size ? `ดูวิดีโอ ${sizeName(o.size)}` : "ดูวิดีโอ";
  });
  $("draftLink").hidden = !S.state.draft;
  if (S.state.draft) $("draftLink").href = S.state.draft;
  $("postBtn").hidden = !outs.length;
}

// ------------------------------------------------------------------ post to YouTube / Facebook
// One dialog: which file goes where (YouTube channel, a Facebook Page as video or Reel), the text
// (Claude drafts it from the script), now or at a time. Nothing is posted until "โพสต์" is pressed.
// "2026-12-04T02:00" -> "วันพฤหัสบดีที่ 4 ธันวาคม 2569 เวลา 02:00 น."
function thaiWhen(at) {
  const w = new Date(at), p = n => String(n).padStart(2, "0");
  const M = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"];
  const D = ["อาทิตย์", "จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์"];
  return `วัน${D[w.getDay()]}ที่ ${w.getDate()} ${M[w.getMonth()]} ${w.getFullYear() + 543} เวลา ${p(w.getHours())}:${p(w.getMinutes())} น.`;
}
async function postDialog() {
  pause();
  let info;
  try { info = await api(`/api/p/${S.slug}/publish`); } catch (e) { return status(e.message, true); }
  if (!info.files.length) return status("ส่งออก MP4 ก่อน แล้วค่อยโพสต์", true);
  const yt = info.youtube, fb = info.facebook, pr = info.prefs || {}, d = info.draft || {};
  const vert = f => f.height > f.width;
  const pick = want => (info.files.find(f => (want === "v") === vert(f)) || info.files[0]).name;
  const mmss = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
  const fileOpts = sel => info.files.map(f => `<option value="${esc(f.name)}" ${f.name === sel ? "selected" : ""}>${vert(f) ? "แนวตั้ง" : "แนวนอน"} · ${mmss(f.seconds)} นาที — ${esc(f.name)}</option>`).join("");
  // Reels: vertical and at least 3 s. The API docs still say 90 s at most, but a 125 s Reel went
  // through on 2026-12-04, so longer clips are allowed.
  const reelOk = f => vert(f) && f.seconds >= 3;
  const fbFile = pick("v"), ytFile = pick(info.files.some(f => !vert(f)) ? "h" : "v");
  const pages = fb.connected ? fb.pages : [];
  // the page for this video: the one whose name is the video's channel ("@BehindThePitch" is the
  // page "Behind The Pitch"), else the one this style posted to last time, else the first
  const norm = t => String(t || "").toLowerCase().replace(/[^a-z0-9฀-๿]/g, "");
  const byChannel = pages.find(p => info.channel && norm(p.name) === norm(info.channel))?.id;
  const page = byChannel || (pages.some(p => p.id === pr.page) ? pr.page : fb.default);
  // the YouTube channel, picked the same way: a name match ("@BEHIND THE PITCH" is in
  // "BEHIND THE PITCH STORY"), else this style's last choice, else the default
  const ytChans = (yt.channels || (yt.channel_id ? [{ id: yt.channel_id, title: yt.channel }] : [])).filter(c => !c.error);
  const ytByName = ytChans.find(c => info.channel && norm(c.title).startsWith(norm(info.channel)))?.id;
  const ytChan = ytByName || (ytChans.some(c => c.id === pr.yt_channel) ? pr.yt_channel : (ytChans.find(c => c.id === yt.default) || ytChans[0])?.id);
  const ytName = id => ytChans.find(c => c.id === id)?.title || "";
  const ytDead = (yt.channels || []).filter(c => c.error);
  // a row of radio buttons drawn as one segmented control
  const seg = (name, opts, on) => `<div class="pSeg">${opts.map(([v, n]) =>
    `<label><input type="radio" name="${name}" value="${v}" ${v === on ? "checked" : ""}><span>${n}</span></label>`).join("")}</div>`;
  const field = (label, html, extra = "") => `<div class="pField"><div class="pLab">${label}${extra}</div>${html}</div>`;
  const tag = t => `<em class="pTag ${t === "YouTube" ? "yt" : "fb"}">${t}</em>`;
  const switchHtml = (id, on, ok) => `<label class="pSwitch"><input type="checkbox" id="${id}" ${ok && on ? "checked" : ""} ${ok ? "" : "disabled"}><i></i></label>`;
  // Thai date and time for scheduling: day, month, Buddhist-era year, 24-hour time
  const TH_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"];
  const TH_DAYS = ["อาทิตย์", "จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์"];
  const t0 = new Date(Date.now() + 90 * 60e3); t0.setMinutes(0, 0, 0);  // the next full hour at least 30 min away
  const num = (a, b, on, fmt = String) => Array.from({ length: b - a + 1 }, (_, k) => a + k)
    .map(n => `<option value="${n}" ${n === on ? "selected" : ""}>${fmt(n)}</option>`).join("");
  const pad2 = n => String(n).padStart(2, "0");
  const y0 = new Date().getFullYear();

  const body = `<div class="postDlg">
    <div class="pDest">
      <section class="pCard" id="pYtCard">
        <header>
          ${switchHtml("pYt", pr.youtube !== false, yt.connected)}
          <div class="pWho"><b class="pBrand yt">YouTube</b>
            ${yt.connected ? `<span>${ytChans.length} ช่อง</span>` : `<span class="warnTxt">${esc(yt.error || "ยังไม่ได้เชื่อม")}</span>`}</div>
          <button type="button" id="pYtLogin" class="ghost pSm" title="เลือกช่องในหน้าเข้าสู่ระบบของ Google: ช่องใหม่จะถูกเพิ่ม ช่องเดิมจะต่ออายุ">${yt.connected ? "เพิ่ม/เชื่อมช่องใหม่" : "เชื่อม YouTube"}</button>
        </header>
        <div class="pBody">
          ${yt.connected ? field("ช่อง", `<select id="pYtChan">${ytChans.map(c => `<option value="${esc(c.id)}" ${c.id === ytChan ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select>`) : ""}
          ${ytDead.length ? `<p class="fine warnTxt">หมดอายุ ต้องเชื่อมใหม่: ${ytDead.map(c => esc(c.title)).join(", ")}</p>` : ""}
          ${field("ไฟล์", `<select id="pYtFile">${fileOpts(ytFile)}</select>`)}
          ${field("ปก", `<div class="pCover" id="pCover"></div>`)}
          ${field("การมองเห็น", seg("pYtPriv", [["private", "ส่วนตัว"], ["unlisted", "ไม่แสดง"], ["public", "สาธารณะ"]], pr.privacy || "private"))}
          <p class="fine">แอปยังไม่ผ่านการตรวจของ YouTube คลิปจะขึ้นเป็นส่วนตัวเสมอ · แนวตั้งไม่เกิน 3 นาทีเป็น Shorts</p>
        </div>
      </section>
      <section class="pCard" id="pFbCard">
        <header>
          ${switchHtml("pFb", pr.facebook !== false, fb.connected)}
          <div class="pWho"><b class="pBrand fb">Facebook</b>
            ${fb.connected ? `<span>${pages.length} เพจ</span>` : `<span class="warnTxt">${esc(fb.error || "ยังไม่ได้เชื่อม")}</span>`}</div>
        </header>
        <div class="pBody">
          ${fb.connected ? field("เพจ", `<select id="pFbPage">${pages.map(p => `<option value="${p.id}" ${p.id === page ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select>`) : ""}
          ${field("ไฟล์", `<select id="pFbFile">${fileOpts(fbFile)}</select>`)}
          ${field("ลงเป็น", seg("pFbKind", [["reel", "Reels"], ["video", "วิดีโอ"]], "reel"))}
          <p class="fine" id="pFbNote"></p>
        </div>
      </section>
    </div>

    <section class="pText">
      <header>
        <h4>ข้อความ</h4>
        <span class="pDraftMsg" id="pDraftMsg"></span>
        <button type="button" id="pDraft" class="pDraftBtn">${icon("sparkle")}<span>${d.title ? "ให้ Claude ร่างใหม่" : "ให้ Claude ร่างข้อความ"}</span></button>
      </header>
      ${field("ชื่อคลิป", `<input id="pTitle" maxlength="100" value="${esc(d.title || "")}">`, tag("YouTube") + `<small class="pCount" id="pTitleN"></small>`)}
      ${field("คำอธิบาย", `<textarea id="pDesc" rows="4">${esc(d.description || "")}</textarea>`, tag("YouTube"))}
      ${field("แท็ก", `<input id="pTags" placeholder="คั่นด้วยจุลภาค ," value="${esc((d.tags || []).join(", "))}">`, tag("YouTube"))}
      ${field("แคปชัน", `<textarea id="pCap" rows="3">${esc(d.fb_caption || "")}</textarea>`, tag("Facebook"))}
    </section>

    <section class="pWhen">
      <div class="pWhenHead">${icon("clock")}<b>เวลาโพสต์</b>${seg("pWhen", [["now", "โพสต์ทันที"], ["later", "ตั้งเวลา"]], "now")}</div>
      <div class="pWhenPick" id="pWhenPick" hidden>
        <div class="pDate">
          <select id="pDay" aria-label="วันที่">${num(1, 31, t0.getDate())}</select>
          <select id="pMon" aria-label="เดือน">${TH_MONTHS.map((m, k) => `<option value="${k}" ${k === t0.getMonth() ? "selected" : ""}>${m}</option>`).join("")}</select>
          <select id="pYear" aria-label="ปี พ.ศ.">${num(y0, y0 + 1, t0.getFullYear(), y => "พ.ศ. " + (y + 543))}</select>
        </div>
        <div class="pTime"><span>เวลา</span>
          <select id="pHour" aria-label="ชั่วโมง">${num(0, 23, t0.getHours(), pad2)}</select><b>:</b>
          <select id="pMin" aria-label="นาที">${num(0, 11, 0, n => pad2(n * 5)).replace(/value="(\d+)"/g, (_, n) => `value="${n * 5}"`)}</select><span>น.</span>
        </div>
        <p class="pWhenTxt" id="pWhenTxt"></p>
      </div>
    </section>
    ${info.posts.length ? `<details class="pHist"><summary class="fine">โพสต์ก่อนหน้า (${info.posts.length})</summary>${info.posts.slice().reverse().map(p =>
      `<div class="fine">${p.error ? "✗" : "✓"} ${esc(p.platform)}${p.kind ? " " + esc(p.kind) : ""} · ${esc(p.file || "")} ${p.url ? `· <a href="${esc(p.url)}" target="_blank">เปิด</a>` : `· ${esc(p.error || "")}`}</div>`).join("")}</details>` : ""}
  </div>`;
  const radio = name => $("dialogBody").querySelector(`input[name="${name}"]:checked`)?.value;
  const whenDate = () => new Date(+q("pYear").value, +q("pMon").value, +q("pDay").value, +q("pHour").value, +q("pMin").value);
  // read every field as the dialog closes; registered before ask() so it runs before ask's
  // promise resumes (the code after `await go` runs between the two close listeners otherwise)
  let form = null;
  $("dialog").addEventListener("close", () => {
    const w = whenDate();
    form = {
      yt: q("pYt").checked, fb: q("pFb").checked, ytFile: q("pYtFile").value, priv: radio("pYtPriv"),
      ytChan: yt.connected ? q("pYtChan").value : null, thumb: !!q("pThumb")?.checked,
      page: fb.connected ? q("pFbPage").value : null, fbFile: q("pFbFile").value, kind: radio("pFbKind"),
      title: q("pTitle").value.trim(), desc: q("pDesc").value, tags: q("pTags").value.split(",").map(s => s.trim()).filter(Boolean),
      cap: q("pCap").value, later: radio("pWhen") === "later",
      at: `${w.getFullYear()}-${pad2(w.getMonth() + 1)}-${pad2(w.getDate())}T${pad2(w.getHours())}:${pad2(w.getMinutes())}`,
    };
  }, { once: true });
  const go = ask({ title: "โพสต์คลิป", icon: "export", body, actions: [{ label: "ยกเลิก" }, { label: "โพสต์ทันที", primary: true, icon: "export", value: true }] });
  $("dialog").classList.add("wide");
  const q = id => $("dialogBody").querySelector("#" + id);
  const fileOf = name => info.files.find(f => f.name === name);
  const syncFb = () => {
    const f = fileOf(q("pFbFile").value), reel = $("dialogBody").querySelector('input[name="pFbKind"][value="reel"]');
    reel.disabled = !reelOk(f);
    if (reel.disabled && reel.checked) $("dialogBody").querySelector('input[name="pFbKind"][value="video"]').checked = true;
    q("pFbNote").textContent = reelOk(f) ? "Reels รับคลิปแนวตั้ง ยาว 3 วินาทีขึ้นไป" : `ไฟล์นี้ลง Reels ไม่ได้ (ต้องเป็นแนวตั้ง) จะลงเป็นวิดีโอแทน`;
  };
  const syncOn = () => {
    q("pYtCard").classList.toggle("off", !q("pYt").checked);
    q("pFbCard").classList.toggle("off", !q("pFb").checked);
  };
  // the day list follows the month's length; the line under it reads the time back in Thai
  const syncWhen = () => {
    const later = radio("pWhen") === "later";
    q("pWhenPick").hidden = !later;
    const dim = new Date(+q("pYear").value, +q("pMon").value + 1, 0).getDate(), day = Math.min(+q("pDay").value, dim);
    q("pDay").innerHTML = num(1, dim, day);
    const w = whenDate(), soon = w <= new Date(Date.now() + 10 * 60e3);
    q("pWhenTxt").textContent = soon ? "ต้องช้ากว่าตอนนี้อย่างน้อย 10 นาที"
      : `วัน${TH_DAYS[w.getDay()]}ที่ ${w.getDate()} ${TH_MONTHS[w.getMonth()]} ${w.getFullYear() + 543} เวลา ${pad2(w.getHours())}:${pad2(w.getMinutes())} น.`;
    q("pWhenTxt").classList.toggle("bad", soon);
    const btn = $("dialogActions").querySelector("button.primary");
    btn.innerHTML = icon(later ? "clock" : "export") + (later ? "ตั้งเวลาโพสต์" : "โพสต์ทันที");
  };
  // the cover: a still of the name card (or a frame the user picks), sent as the YouTube thumbnail
  let covers = info.covers || [], coverBusy = false, coverErr = "";
  const playT = currentTime();
  const drawCover = () => {
    const f = fileOf(q("pYtFile").value), size = MULTI(info.style) ? `${f.width}x${f.height}` : "";
    const c = covers.find(c => c.size === size);
    const keep = q("pThumb") ? q("pThumb").checked : true;
    q("pCover").innerHTML = `<div class="pCoverImg ${f.height > f.width ? "v" : "h"}">${coverBusy ? `<span class="spinner"></span>`
        : c ? `<a href="${esc(c.url)}" target="_blank" title="เปิดดูขนาดเต็ม"><img src="${esc(c.url)}" alt=""></a>` : `<span class="fine">ยังไม่มีปก</span>`}</div>
      <div class="pCoverSide">
        <label class="pCheck"><input type="checkbox" id="pThumb" ${keep ? "checked" : ""} ${c ? "" : "disabled"}> แนบเป็นปก YouTube</label>
        <button type="button" class="ghost pSm" id="pCoverAuto" ${coverBusy ? "disabled" : ""}>${icon("sparkle")}ใช้ฉากชื่อเป็นปก</button>
        <button type="button" class="ghost pSm" id="pCoverHere" ${coverBusy ? "disabled" : ""} title="เฟรมที่หัวอ่านอยู่ตอนเปิดหน้าต่างนี้">${icon("target")}ใช้เฟรมตรงหัวอ่าน (${playT.toFixed(1)} วิ)</button>
        ${coverErr ? `<p class="fine warnTxt">${esc(coverErr)}</p>` : `<p class="fine">ช่องต้องยืนยันเบอร์โทรก่อน YouTube ถึงรับปกเอง</p>`}
      </div>`;
    q("pCoverAuto").onclick = () => makeCover("auto");
    q("pCoverHere").onclick = () => makeCover(playT);
  };
  const makeCover = async t => {
    coverBusy = true; coverErr = ""; drawCover();
    try { covers = (await api(`/api/p/${S.slug}/cover`, { method: "POST", body: t == null ? {} : { t } })).covers; }
    catch (e) { coverErr = e.message; }
    coverBusy = false;
    if ($("dialog").open && q("pCover")) drawCover();
  };
  q("pYtFile").addEventListener("change", drawCover);
  drawCover();
  if (!covers.length) makeCover();  // first time: make it from the name card

  const syncCount = () => { q("pTitleN").textContent = `${q("pTitle").value.length}/100`; };
  if (fb.connected) { q("pFbFile").onchange = syncFb; syncFb(); }
  q("pYt").onchange = q("pFb").onchange = syncOn; syncOn();
  $("dialogBody").querySelectorAll('input[name="pWhen"]').forEach(r => { r.onchange = syncWhen; });
  ["pDay", "pMon", "pYear", "pHour", "pMin"].forEach(id => { q(id).onchange = syncWhen; });
  syncWhen();
  q("pTitle").oninput = syncCount; syncCount();
  q("pYtLogin").onclick = async () => {
    try { await api("/api/publish/youtube-login", { method: "POST" }); status("เปิดหน้าเข้าสู่ระบบ Google ในเบราว์เซอร์แล้ว อนุญาตเสร็จแล้วเปิดหน้าต่างโพสต์ใหม่"); }
    catch (e) { status(e.message, true); }
  };
  q("pDraft").onclick = async () => {
    const btn = q("pDraft"), msg = q("pDraftMsg"), text = $("dialogBody").querySelector(".pText");
    btn.disabled = true; btn.classList.add("busy"); text.classList.add("drafting");
    btn.innerHTML = `<span class="spinner"></span><span>Claude กำลังร่าง…</span>`;
    msg.className = "pDraftMsg"; msg.textContent = "";
    try {
      let job = await api(`/api/p/${S.slug}/post-draft`, { method: "POST" });
      while (!job.done) { await new Promise(r => setTimeout(r, 1000)); job = await api(`/api/jobs/${job.id}?since=0`); }
      const line = job.log.map(l => l.text).reverse().find(t => t.trim().startsWith("{"));
      if (!job.ok || !line) throw new Error(job.log.slice(-2).map(l => l.text).join(" ") || "ร่างไม่สำเร็จ");
      const nd = JSON.parse(line);
      q("pTitle").value = nd.title; q("pDesc").value = nd.description; q("pTags").value = (nd.tags || []).join(", "); q("pCap").value = nd.fb_caption;
      syncCount();
      msg.className = "pDraftMsg ok"; msg.innerHTML = `${icon("check")}ร่างเสร็จ แก้ได้ก่อนโพสต์`;
    } catch (e) { msg.className = "pDraftMsg bad"; msg.textContent = e.message; }
    btn.disabled = false; btn.classList.remove("busy"); text.classList.remove("drafting");
    btn.innerHTML = `${icon("sparkle")}<span>ให้ Claude ร่างใหม่</span>`;
  };

  const ok = await go;
  $("dialog").classList.remove("wide");
  if (!ok || !form) return;
  const targets = [];
  if (form.yt) targets.push({ platform: "youtube", file: form.ytFile, privacy: form.priv, channel: form.ytChan, thumb: form.thumb });
  if (form.fb) targets.push({ platform: "facebook", file: form.fbFile, page: form.page, reel: form.kind === "reel" });
  if (!targets.length) return status("ยังไม่ได้เลือก YouTube หรือ Facebook", true);
  if (form.yt && !form.title) return status("ใส่ชื่อคลิปก่อน", true);
  let publishAt = null;
  if (form.later) {
    const when = new Date(form.at);
    if (!(when > new Date(Date.now() + 10 * 60e3))) return status("เวลาโพสต์ต้องช้ากว่าตอนนี้อย่างน้อย 10 นาที", true);
    const off = -when.getTimezoneOffset(), sign = off >= 0 ? "+" : "-", pad = n => String(Math.abs(n)).padStart(2, "0");
    publishAt = `${form.at}:00${sign}${pad(Math.trunc(off / 60))}:${pad(off % 60)}`;
  }
  const where = targets.map(t => t.platform === "youtube" ? `YouTube (${ytName(t.channel)})` : `Facebook ${t.reel ? "Reels" : "วิดีโอ"} (${pages.find(p => p.id === t.page)?.name})`).join(" และ ");
  const sure = await ask({ title: "ยืนยันการโพสต์", icon: "export",
    body: `<p>${publishAt ? `ตั้งเวลาโพสต์ ${esc(thaiWhen(form.at))}` : "โพสต์ทันที"} ไปที่ <b>${esc(where)}</b></p>${form.fb && !publishAt ? "<p class=\"fine\">Facebook จะเผยแพร่ให้ทุกคนเห็นทันที</p>" : ""}`,
    actions: [{ label: "ยกเลิก" }, { label: "ยืนยันโพสต์", primary: true, value: true }] });
  if (!sure) return;
  try {
    let job = await api(`/api/p/${S.slug}/publish`, { method: "POST", body: {
      targets, title: form.title, desc: form.desc, tags: form.tags, fb_title: form.title, fb_desc: form.cap, publish_at: publishAt,
      prefs: { youtube: form.yt, facebook: form.fb, yt_channel: form.ytChan, page: form.page, privacy: form.priv } } });
    $("statusStop").hidden = false;
    $("statusStop").onclick = () => api(`/api/jobs/${job.id}/stop`, { method: "POST" });
    while (!job.done) {
      await new Promise(r => setTimeout(r, 1000));
      job = await api(`/api/jobs/${job.id}?since=0`);
      const last = job.log.length ? job.log[job.log.length - 1].text : "";
      status(last.startsWith("RESULT") ? "กำลังโพสต์…" : `กำลังโพสต์… ${last}`);
    }
    $("statusStop").hidden = true;
    const res = job.log.map(l => l.text).filter(t => t.startsWith("RESULT ")).map(t => JSON.parse(t.slice(7)));
    await ask({ title: job.ok ? "โพสต์แล้ว" : "โพสต์ไม่ครบ", icon: job.ok ? "check" : "alert",
      body: res.map(r => r.error ? `<p>✗ ${esc(r.platform)}: ${esc(r.error)}</p>`
        : `<p>✓ ${esc(r.platform === "youtube" ? "YouTube" : "Facebook " + (r.kind === "reel" ? "Reels" : "วิดีโอ"))}${r.page || r.channel ? " · " + esc(r.page || r.channel) : ""}${r.publish_at ? " · ตั้งเวลาแล้ว" : ""}${r.privacy ? " · " + esc(r.privacy) : ""}${r.thumbnail ? " · ใส่ปกแล้ว" : ""} <a href="${esc(r.url)}" target="_blank">เปิด</a></p>`
        + (r.thumbnail_error ? `<p class="fine warnTxt">ใส่ปกไม่สำเร็จ: ${esc(r.thumbnail_error)}${/verif|permission|403/i.test(r.thumbnail_error) ? " (ช่องต้องยืนยันเบอร์โทรที่ youtube.com/verify)" : ""}</p>` : "")).join("")
        || `<p>${esc(job.log.slice(-3).map(l => l.text).join(" "))}</p>`,
      actions: [{ label: "ปิด", primary: true }] });
    status(job.ok ? "โพสต์เสร็จแล้ว" : "โพสต์ไม่ครบ ดูรายละเอียดในหน้าต่าง", !job.ok);
  } catch (e) { $("statusStop").hidden = true; status(e.message, true); }
}
$("postBtn").onclick = postDialog;

$("voiceBtn").onclick = async () => {
  const rv = S.state.realVoice;
  const st = await api("/api/settings").catch(() => null);
  const el = st?.eleven;
  if (rv.provider === "elevenlabs" && !el?.set) {
    if (await ask({ title: "ยังไม่ได้ใส่คีย์ ElevenLabs", icon: "key", body: "<p>ต้องใส่ API key ก่อนพากย์เสียงจริง</p>",
      actions: [{ label: "ยกเลิก" }, { label: "ไปที่ตั้งค่า", primary: true, value: true }] })) openSettings();
    return;
  }
  const left = el?.usage?.left;
  const enough = left == null || left >= rv.chars;
  const ok = await ask({
    title: "พากย์เสียงจริง", icon: "mic",
    body: `<p>ใช้เสียง ${esc(st?.voice?.name || "")} (${rv.provider === "elevenlabs" ? "ElevenLabs" : esc(rv.provider)}) ประมาณ <b>${rv.chars.toLocaleString()}</b> เครดิต</p>`
      + (left != null ? `<p style="color:${enough ? "var(--muted)" : "var(--warn)"}">เครดิตคงเหลือ ${left.toLocaleString()}${enough ? "" : " ไม่พอสำหรับคลิปนี้"}</p>` : ""),
    actions: [{ label: "ยกเลิก" }, { label: "พากย์เลย", primary: true, icon: "mic", value: true }],
  });
  if (ok) runJob("voice", "กำลังพากย์เสียงจริง…", "พากย์เสร็จแล้ว");
};
// export with the real voice (ElevenLabs, made with "พากย์เสียงจริง") or the free preview voice
$("renderBtn").onclick = async () => {
  const real = S.state.realVoice.current;
  const freeName = S.info?.voice === "real" ? "เสียงฟรี" : "เสียงที่ได้ยินในพรีวิวตอนนี้";
  // a documentary or editorial clip has several sizes; each one is a full render of its own
  const sizes = MULTI(S.info?.style) ? S.info.formats || [] : [];
  const picked = JSON.parse(localStorage.getItem("exportSizes") || "null");
  const sizeBox = sizes.length > 1 ? `<p>ขนาด <span class="fine">(แต่ละขนาดเรนเดอร์แยกกัน เลือกขนาดเดียวเร็วกว่าเกือบครึ่ง)</span></p>
      <p class="sizePick">${sizes.map(z => `<label><input type="checkbox" data-size="${z}" ${!picked || picked.includes(z) ? "checked" : ""}> ${sizeName(z)} <span class="fine">${z.replace("x", "×")}</span></label>`).join("")}</p>` : "";
  const voice = await ask({
    title: "ส่งออก MP4", icon: "export",
    body: sizeBox + `<p>ใช้เสียงไหน</p>
      <p class="fine"><b>เสียงจริง</b>: เสียง ElevenLabs ${real ? "ที่พากย์ไว้แล้ว" : "(ยังไม่ได้พากย์ หรือบทเปลี่ยนหลังพากย์ กด \"พากย์เสียงจริง\" ก่อน)"}</p>
      <p class="fine"><b>เสียงฟรี</b>: ${freeName} (Gemini หรือ Edge) ไม่ใช้เครดิต ได้ไฟล์ขนาดเต็มเหมือนกัน</p>`,
    actions: [{ label: "ยกเลิก" }, { label: "เสียงฟรี", icon: "wave", value: "free", primary: !real },
              ...(real ? [{ label: "เสียงจริง", icon: "mic", value: "real", primary: true }] : [])],
  });
  if (!voice) return;
  let chosen = [];
  if (sizeBox) {
    chosen = [...$("dialogBody").querySelectorAll("[data-size]:checked")].map(c => c.dataset.size);
    if (!chosen.length) return status("ยังไม่ได้เลือกขนาดที่จะส่งออก", true);
    localStorage.setItem("exportSizes", JSON.stringify(chosen));
  }
  const what = chosen.length ? chosen.map(sizeName).join(" + ") : "MP4";
  runJob("render", `กำลังส่งออก`, `ส่งออก ${what} เสร็จแล้ว (${voice === "real" ? "เสียงจริง" : "เสียงฟรี"})`,
         { voice, ...(chosen.length ? { sizes: chosen } : {}) });
};
$("draftBtn").onclick = () => runJob("draft", "กำลังส่งออกร่าง", "ส่งออกร่างเสร็จแล้ว");

// ------------------------------------------------------------------ export queue
async function enqueue(slug, kind) {
  try {
    await api(`/api/p/${slug}/${kind}`, { method: "POST" });
    status(`เพิ่ม${kind === "draft" ? "ร่าง" : "การส่งออก"}เข้าคิวแล้ว`, false, slug);
    pollQueue();
  } catch (e) { status(e.message, true); }
}

async function pollQueue() {
  try {
    const q = await api("/api/queue");
    const active = q.filter(j => !j.done).length;
    $("queueCount").hidden = !active;
    $("queueCount").textContent = active;
    S.queue = q;
    if ($("dialog").open && $("dialog").dataset.kind === "queue") drawQueue();
  } catch {}
}

function drawQueue() {
  const q = S.queue || [];
  $("dialogBody").innerHTML = q.length ? `<div class="hist">${q.map(j => {
    const last = j.done ? (j.ok ? "" : j.log.slice(-1)[0]?.text || "") : jobProgress(j, j.kind === "draft" ? "ร่าง" : "ส่งออก");
    const st = j.done ? (j.ok ? '<span class="st ok">เสร็จแล้ว</span>' : '<span class="st bad">ไม่สำเร็จ</span>')
      : j.queued ? `<span class="st">รอคิว${j.ahead ? ` (${j.ahead} งานก่อน)` : ""}</span>` : '<span class="st run">กำลังทำ</span>';
    return `<div class="qitem"><div class="what"><b>${esc(j.slug)}</b> · ${j.kind === "draft" ? "ร่าง" : "ส่งออก"}<small>${esc(last)}</small></div>${st}
      ${j.done ? "" : `<button type="button" data-stop="${j.id}" class="ghost">${icon("stop")}หยุด</button>`}</div>`;
  }).join("")}</div>` : '<p class="muted">ยังไม่มีงานส่งออก กด "ร่าง" หรือ "ส่งออก" ที่คลิปไหนก็ได้ งานจะทำทีละคลิปตามลำดับ</p>';
  for (const b of $("dialogBody").querySelectorAll("[data-stop]")) b.onclick = () => api(`/api/jobs/${b.dataset.stop}/stop`, { method: "POST" }).then(pollQueue);
}

$("queueBtn").onclick = async () => {
  await pollQueue();
  $("dialog").dataset.kind = "queue";
  const done = ask({ title: "คิวส่งออก", icon: "queue", body: "", actions: [{ label: "ปิด", primary: true }] });
  drawQueue();
  await done;
  $("dialog").dataset.kind = "";
};
setInterval(pollQueue, 2000);

// An export job's progress as one short line: "กำลังส่งออก 9:16 · 42%" instead of the raw tool output
function jobProgress(job, label) {
  if (job.queued) return `รอคิว${job.ahead ? ` (มี ${job.ahead} งานก่อนหน้า)` : ""}`;
  let i = 1, n = 1, size = "", a = 0, b = 0, sawFrame = false, muxing = false;
  for (const { text } of job.log) {
    let m;
    if ((m = /^size (\d+)\/(\d+)\s*(\S*)/.exec(text))) { i = +m[1]; n = +m[2]; size = m[3]; a = b = 0; muxing = false; }
    else if ((m = /^frame (\d+)\/(\d+)/.exec(text))) { a = +m[1]; b = +m[2]; sawFrame = true; }
    else if (/^rendered \d+ frames/.test(text)) { a = b = 1; muxing = true; }
  }
  const sz = size ? ` ${sizeName(size)}${n > 1 ? ` (${i}/${n})` : ""}` : "";
  if (!sawFrame && !muxing) return `${label}${sz} · กำลังเตรียม…`;
  const pct = Math.min(99, Math.floor(((i - 1) + (b ? a / b : 0)) / n * 100));
  return `${label}${sz} · ${pct}%`;
}

async function runJob(kind, busyText, doneText, body) {
  try {
    pause();
    const clip = S.slug;
    let job = await api(`/api/p/${clip}/${kind}`, { method: "POST", ...(body ? { body } : {}) });
    $("voiceBtn").disabled = $("renderBtn").disabled = $("draftBtn").disabled = true;
    status(busyText, false, clip);
    $("statusStop").hidden = false;
    $("statusStop").onclick = () => api(`/api/jobs/${job.id}/stop`, { method: "POST" });
    while (!job.done) {
      await new Promise(r => setTimeout(r, 800));
      job = await api(`/api/jobs/${job.id}?since=0`);
      status(kind === "voice" ? busyText : jobProgress(job, busyText), false, clip);
    }
    $("statusStop").hidden = true;
    if (!job.ok) status(`${kind === "voice" ? "พากย์" : kind === "draft" ? "ส่งออกร่าง" : "ส่งออก"}ไม่สำเร็จ: ${job.log.slice(-3).map(l => l.text).join(" · ")}`, true, clip);
    else status(doneText, false, clip);
    $("draftBtn").disabled = false;
    await loadState(); renderScenes(); await refreshPreview();
    const firstOut = MULTI(S.state.style) ? (S.state.outputs || []).find(o => o.url)?.url : S.state.mp4;
    if (job.ok && kind === "render" && firstOut) window.open(firstOut, "_blank");
    if (job.ok && kind === "draft" && S.state.draft) window.open(S.state.draft, "_blank");
  } catch (e) { $("statusStop").hidden = true; status(e.message, true); renderTop(); renderIssues(); }
}

// ------------------------------------------------------------------ timeline
// pixels per second: zoom 0 fits the whole video, 100 is about 6 seconds across
function pps() {
  if (!S.info) return 1;
  const view = $("tlScroll").clientWidth - 40;
  const fit = view / S.info.total;
  return fit * Math.pow(Math.max(1, (S.info.total / 6) * 1), S.zoom / 100);
}

function setZoom(z, anchorT) {
  const scroll = $("tlScroll");
  const t = anchorT ?? currentTime();
  const offset = t * pps() - scroll.scrollLeft;
  S.zoom = Math.max(0, Math.min(100, z));
  $("zoomRange").value = S.zoom;
  renderTimeline();
  scroll.scrollLeft = t * pps() - offset;
}

function keepInView(t) {
  const scroll = $("tlScroll"), x = t * pps();
  if (x < scroll.scrollLeft || x > scroll.scrollLeft + scroll.clientWidth - 60) scroll.scrollLeft = x - 60;
}

function renderTimeline() {
  if (!S.info || !S.state) return;
  const L = S.info.lines, total = S.info.total, lines = S.state.script.lines, k = pps();
  const width = total * k;
  $("tlInner").style.width = width + 40 + "px";
  const bad = new Set(allIssues().filter(x => x.level === "error").map(x => x.line));
  const px = t => t * k + "px";
  $("trkScenes").innerHTML = L.map((l, i) => {
    const s = lines[i]?.scene || {};
    const th = S.thumbs && i < S.thumbs.count ? `background-image:url('/files/${encodeURIComponent(S.slug)}/build/thumbs/${i}.jpg?v=${S.thumbs.version}');` : "";
    return `<div class="blk${i === S.cur ? " on" : ""}${bad.has(i + 1) ? " bad" : ""}${th ? " thumb" : ""}" data-i="${i}" style="${th}left:${px(l.start)};width:calc(${px(l.end - l.start)} - 2px)" title="ฉาก ${i + 1} · ${esc(s.type || "")}${s.label ? " · " + esc(s.label) : ""}"><b>${i + 1} ${esc(s.type || "")}</b><small>${esc(s.label || "")}</small></div>`;
  }).join("");
  const stale = new Set(S.state.realVoice.stale || []);
  const pos = l => `left:${px(l.start)};width:calc(${px(l.end - l.start)} - 2px)`;
  $("trkSubs").innerHTML = L.map((l, i) => {
    const say = lines[i]?.say || "", miss = missingCues(i);
    const tip = [say, stale.has(i) ? "เสียงจริงยังไม่ตรงกับซับนี้ กดพากย์เสียงจริงใหม่" : "",
      miss.length ? `ภาพรอคำที่หายไป: ${miss.join(", ")} (ให้ Claude ปรับฉาก)` : "", "ดับเบิลคลิกเพื่อแก้ · คลิกขวาดูคำสั่ง"].filter(Boolean).join("\n");
    return `<div class="blk${i === S.cur ? " on" : ""}${bad.has(i + 1) || miss.length ? " bad" : ""}${stale.has(i) ? " stale" : ""}" data-i="${i}" style="${pos(l)}" title="${esc(tip)}">${esc(say)}</div>`;
  }).join("");
  $("trkCaps").innerHTML = L.map((l, i) => lines[i]?.caption
    ? `<div class="blk${i === S.cur ? " on" : ""}" data-i="${i}" style="${pos(l)}" title="${esc(lines[i].caption)}\nดับเบิลคลิกเพื่อแก้">${esc(lines[i].caption.replace(/[\[\]]/g, ""))}</div>` : "").join("");
  // silent lines (free voice refused) show as striped gaps over the waveform
  const silent = L.map((l, i) => {
    if (!l.silent) return "";
    const end = i + 1 < L.length ? L[i + 1].start : total - 1.2;
    return `<div class="silentv" style="left:${px(l.charT0)};width:${px(Math.max(0.1, end - l.charT0))}">ยังไม่มีเสียง</div>`;
  }).join("");
  $("trkVoice").querySelectorAll(".silentv").forEach(n => n.remove());
  $("trkVoice").insertAdjacentHTML("beforeend", silent);
  drawWave(width);
  // ruler: a labelled tick at least every ~90px, four small ticks between
  const steps = [1, 2, 5, 10, 15, 30, 60];
  const major = steps.find(s => s * k >= 90) || 60;
  let ticks = "";
  for (let t = 0; t <= total + 0.001; t += major / 5) {
    const isMajor = Math.abs(t / major - Math.round(t / major)) < 1e-6;
    ticks += `<div class="tick${isMajor ? " major" : ""}" style="left:${px(t)}">${isMajor ? `<span>${fmt(t)}</span>` : ""}</div>`;
  }
  $("ruler").innerHTML = ticks;
  $("playhead").style.left = currentTime() * k + "px";
}

// waveform of the voice actually playing, decoded once per audio file
async function loadPeaks(url) {
  S.peaks = null;
  try {
    const buf = await (await fetch(url)).arrayBuffer();
    const ctx = new OfflineAudioContext(1, 1, 48000);
    const audio = await ctx.decodeAudioData(buf);
    const data = audio.getChannelData(0), per = Math.floor(audio.sampleRate / 100);  // 100 peaks per second
    const peaks = new Float32Array(Math.ceil(data.length / per));
    for (let i = 0; i < peaks.length; i++) {
      let m = 0;
      for (let j = i * per, e = Math.min(data.length, j + per); j < e; j++) m = Math.max(m, Math.abs(data[j]));
      peaks[i] = m;
    }
    if ($("audio").dataset.src === url) { S.peaks = peaks; drawWave(S.info.total * pps()); }
  } catch {}
}

function drawWave(width) {
  const c = $("waveCanvas"), h = $("trkVoice").clientHeight;
  const dpr = window.devicePixelRatio || 1;
  c.width = Math.min(32000, Math.round(width * dpr)); c.height = h * dpr;
  c.style.width = width + "px";
  const g = c.getContext("2d");
  g.scale(c.width / width, dpr);
  g.fillStyle = "rgba(47, 138, 85, .22)";
  g.fillRect(0, 0, width, h);
  if (!S.peaks || !S.info) return;
  g.fillStyle = "#4cc27e";
  const perPx = S.peaks.length / width, mid = h / 2;
  for (let x = 0; x < width; x++) {
    let m = 0;
    for (let i = Math.floor(x * perPx), e = Math.floor((x + 1) * perPx); i <= e && i < S.peaks.length; i++) m = Math.max(m, S.peaks[i]);
    const a = Math.max(0.5, m * mid * 0.95);
    g.fillRect(x, mid - a, 1, a * 2);
  }
}

$("tlInner").addEventListener("pointerdown", e => {
  if (!S.info || e.button !== 0) return;
  e.preventDefault();  // dragging the playhead must not start a text selection
  if (document.activeElement?.matches?.("textarea, input, select")) document.activeElement.blur();
  const go = ev => seek((ev.clientX - $("tlInner").getBoundingClientRect().left) / pps());
  clearPick(); go(e);
  const move = ev => go(ev);
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", () => window.removeEventListener("pointermove", move), { once: true });
});
$("tlScroll").addEventListener("wheel", e => {
  if (!S.info) return;
  if (e.ctrlKey) {
    e.preventDefault();
    const t = (e.clientX - $("tlInner").getBoundingClientRect().left) / pps();
    setZoom(S.zoom - Math.sign(e.deltaY) * 8, t);
  } else if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
    e.preventDefault();
    $("tlScroll").scrollLeft += e.deltaY;
  }
}, { passive: false });
$("zoomRange").oninput = () => setZoom(+$("zoomRange").value);
$("zoomIn").onclick = () => setZoom(S.zoom + 15);
$("zoomOut").onclick = () => setZoom(S.zoom - 15);
$("zoomFit").onclick = () => setZoom(0);

// ------------------------------------------------------------------ chat
async function checkClaude() {
  const c = await api("/api/claude");
  const note = $("loginNote");
  if (c.loggedIn) { note.hidden = true; return true; }
  note.hidden = false;
  note.innerHTML = c.found
    ? `แชทยังใช้ไม่ได้: ยังไม่ได้เชื่อมบัญชี Claude <button type="button" class="ghost" id="noteSettings">${icon("gear")}เปิดตั้งค่า</button>`
    : `แชทยังใช้ไม่ได้: ไม่พบ Claude Code ติดตั้งด้วย <code>irm https://claude.ai/install.ps1 | iex</code> แล้วเปิดตั้งค่าเพื่อเชื่อมบัญชี`;
  $("noteSettings")?.addEventListener("click", openSettings);
  return false;
}

function addMsg(kind, html) {
  $("msgs").querySelector(".empty")?.remove();
  const d = document.createElement("div");
  d.className = "msg " + kind;
  d.innerHTML = html;
  $("msgs").appendChild(d);
  $("msgs").scrollTop = $("msgs").scrollHeight;
  return d;
}

// streams a Claude job's messages into a list, before the "working" line. When the list is the
// project chat and the user opens another project (which clears the chat), it stops following:
// the job keeps running on the server, and attachChat() picks it up again when they come back.
async function followJob(job, box, wait, slug = null) {
  let seen = 0;
  for (;;) {
    if (slug && (S.slug !== slug || !box.contains(wait))) return { ...job, detached: true };
    for (const l of job.log.slice(seen)) {
      const d = document.createElement("div");
      d.className = "msg " + (l.kind === "text" ? "ai" : l.kind);
      d.textContent = l.text;
      box.insertBefore(d, box.contains(wait) ? wait : null);
    }
    seen = job.log.length;
    box.scrollTop = box.scrollHeight;
    if (job.done) return job;
    await new Promise(r => setTimeout(r, 1000));
    job = await api(`/api/jobs/${job.id}?since=0`);
  }
}

// show and follow a Claude job of this project that is already running (started before the
// project was reopened or the page reloaded)
async function attachChat() {
  const slug = S.slug;
  if (!slug || S.chatJob) return false;
  const st = await api(`/api/p/${slug}/stamp`).catch(() => null);
  const running = (st?.jobs || []).find(j => j.kind === "chat");
  if (!running || S.slug !== slug || S.chatJob) return false;
  const job = await api(`/api/jobs/${running.id}?since=0`);
  await runChat(job, slug);
  return true;
}

async function runChat(job, slug) {
  const wait = addMsg("thinking", '<span class="spinner"></span>Claude กำลังทำงาน…');
  S.chatJob = job.id;
  setSendStop(true);
  let end;
  try { end = await followJob(job, $("msgs"), wait, slug); }
  finally {
    wait.remove();
    if (S.chatJob === job.id) { S.chatJob = null; setSendStop(false); }
  }
  // stopped halfway (a usage limit, a crash): one click carries on in the same Claude session
  if (end && end.done && end.ok === false && !end.detached && S.slug === slug) resumeButton($("msgs"), () => sendChat(RESUME));
}

const RESUME = "ทำต่อจากที่ค้างไว้ให้เสร็จ";
function resumeButton(box, go) {
  const d = document.createElement("div");
  d.className = "msg resume";
  d.innerHTML = `<button type="button" class="primary">${icon("play")}ทำต่อ</button> <span class="fine">ให้ Claude ทำต่อจากที่ค้าง (ถ้าโควตาหมด รอถึงเวลารีเซ็ตก่อน)</span>`;
  d.querySelector("button").onclick = () => { d.remove(); go(); };
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
}

async function sendChat(text) {
  if (!(await checkClaude())) return;
  const prefix = `[ฉาก ${S.cur + 1}] ${S.pick ? `[ชี้ที่: ${S.pick.desc}] ` : ""}`;
  addMsg("user", esc(text));
  clearPick();
  const slug = S.slug;
  let job;
  try {
    job = await api("/api/chat", { method: "POST", body: { slug, text: prefix + text } });
  } catch (e) {
    // the previous request is still running: show it (with a stop button) instead of failing
    if (/กำลังทำงานอยู่/.test(e.message) && await attachChat()) return addMsg("error", "ข้อความนี้ยังไม่ได้ส่ง เพราะ Claude ทำงานก่อนหน้าอยู่ รอให้เสร็จหรือกดหยุด แล้วส่งใหม่");
    return addMsg("error", esc(e.message));
  }
  try { await runChat(job, slug); }
  catch (e) { addMsg("error", esc(e.message)); }
}

// ---- new clip: one form on the start page. Topic, then style and channel; an explainer also picks
// its size (documentary and editorial clips always come out in both 9:16 and 16:9).
const PRESETS = [
  { name: "9:16", use: "TikTok · Reels · Shorts", w: 1080, h: 1920 },
  { name: "16:9", use: "YouTube · Facebook", w: 1920, h: 1080 },
  { name: "1:1", use: "โพสต์ IG · Facebook", w: 1080, h: 1080 },
  { name: "4:5", use: "ฟีด Instagram", w: 1080, h: 1350 },
  { name: "3:4", use: "ฟีด · Pinterest", w: 1080, h: 1440 },
  { name: "4:3", use: "สไลด์ · จอเก่า", w: 1440, h: 1080 },
];
const shapeOf = (w, h, max = 46) => { const k = max / Math.max(w, h); return `<span class="shape" style="width:${Math.round(w * k)}px;height:${Math.round(h * k)}px"></span>`; };
const NEW_STYLES = [
  ["editorial", "นิตยสาร", "ประวัติศิลปิน/เพลง คอลลาจ ใส่ท่อนฮุกเพลงจริง"],
  ["documentary", "สารคดี", "ภาพและคลิปจริง ข่าว กีฬา บุคคล"],
  ["explainer", "อธิบาย", "กราฟิกวาดเคลื่อนไหว เลือกขนาดได้"],
];
const NF = { style: localStorage.getItem("newStyle") || "editorial", size: 0, ch: null };  // ch null: the style's default
function drawNewForm() {
  const defs = S.chanDefaults || {};
  $("ncStyle").innerHTML = NEW_STYLES.map(([k, n, d]) =>
    `<button type="button" data-s="${k}" class="${k === NF.style ? "on" : ""}"><b>${n}</b><small>${d}</small><i class="both">${k === "explainer" ? "ขนาดเดียว" : "9:16 + 16:9"}</i></button>`).join("");
  for (const b of $("ncStyle").children) b.onclick = () => {
    NF.style = b.dataset.s; NF.ch = null; NF.typing = false; localStorage.setItem("newStyle", NF.style); drawNewForm();
  };
  // channels: every style's default plus every channel a clip has used, the same channel once
  const seen = new Map();
  for (const c of [defs[NF.style], ...Object.values(defs), ...(S.projects || []).map(p => p.channel)])
    if (c && typeof c === "string" && !seen.has(chanKey(c))) seen.set(chanKey(c), c);
  const ch = NF.ch ?? (defs[NF.style] || "");
  const custom = NF.ch != null && NF.ch !== "" && !seen.has(chanKey(NF.ch));
  $("ncChans").innerHTML = [...seen.values()].map(c =>
      `<button type="button" class="chip${!custom && !NF.typing && chanKey(c) === chanKey(ch) ? " on" : ""}" data-c="${esc(c)}">${esc(c)}${c === defs[NF.style] ? "<small>ค่าเริ่มต้น</small>" : ""}</button>`).join("")
    + `<button type="button" class="chip${ch === "" && !custom && !NF.typing ? " on" : ""}" data-c="">ไม่ใส่ชื่อช่อง</button>`
    + `<button type="button" class="chip${custom || NF.typing ? " on" : ""}" data-new="1">${icon("plus")}ช่องอื่น</button>`;
  for (const b of $("ncChans").children) b.onclick = () => {
    NF.typing = !!b.dataset.new;
    if (!NF.typing) NF.ch = b.dataset.c;
    drawNewForm();
    if (NF.typing) $("ncCh").focus();
  };
  if (custom) NF.typing = true;
  $("ncCh").hidden = !NF.typing;
  if (custom) $("ncCh").value = NF.ch;
  $("ncCh").oninput = () => { NF.ch = $("ncCh").value.trim(); };
  $("ncSizeBox").hidden = NF.style !== "explainer";
  $("ncSizes").innerHTML = PRESETS.map((p, k) =>
    `<button type="button" class="chip size${k === NF.size ? " on" : ""}" data-k="${k}" title="${p.use} · ${p.w}×${p.h}">${shapeOf(p.w, p.h, 16)}${p.name}</button>`).join("");
  for (const b of $("ncSizes").children) b.onclick = () => { NF.size = +b.dataset.k; drawNewForm(); };
  if (!$("ncLen").options.length) $("ncLen").innerHTML = `<option value="">ตามค่าเริ่มต้น</option>` + [30, 45, 60, 90, 120, 150, 180].map(v =>
    `<option value="${v}">${v < 60 ? v + " วินาที" : v % 60 ? `${Math.floor(v / 60)} นาที ${v % 60} วินาที` : `${v / 60} นาที`}</option>`).join("");
}
async function newClipFromForm() {
  if ($("newBtn").disabled) return;
  const topic = $("ncTopic").value.trim();
  if (!topic) { $("ncTopic").focus(); return status("ใส่หัวข้อคลิปก่อน", true, ""); }
  const defs = S.chanDefaults || {}, style = NF.style;
  const ch = NF.typing ? $("ncCh").value.trim() : (NF.ch ?? (defs[style] || ""));
  if (NF.typing && !ch) { $("ncCh").focus(); return status("ใส่ชื่อช่อง หรือเลือก \"ไม่ใส่ชื่อช่อง\"", true, ""); }
  // only a channel that differs from the style's default is sent; the engine fills in the default
  const chTag = ch === (defs[style] || "") ? "" : ch ? ` [ช่อง ${ch}]` : " [ไม่ใส่ชื่อช่อง]";
  const p = PRESETS[NF.size];
  await createClip(topic, $("ncLen").value, p.w, p.h, style, chTag);
}
$("newBtn").onclick = newClipFromForm;
$("ncTopic").addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); newClipFromForm(); } });
async function focusNewClip() {
  if (!$("start").open) return goHome("ncTopic");
  $("ncTopic").focus();
}

async function createClip(topic, len, w, h, style = "explainer", chTag = "") {
  const c = await api("/api/claude");
  if (!c.loggedIn) {
    if (await ask({ title: "ยังไม่ได้เชื่อมบัญชี Claude", icon: "user", body: "<p>Claude เป็นคนเขียนบทและออกแบบฉาก ต้องเชื่อมบัญชีก่อน</p>",
      actions: [{ label: "ยกเลิก" }, { label: "ไปที่ตั้งค่า", primary: true, value: true }] })) openSettings();
    return;
  }
  const log = $("createLog");
  log.hidden = false; log.innerHTML = "";
  const wait = document.createElement("div");
  wait.className = "msg thinking";
  wait.innerHTML = '<span class="spinner"></span>Claude กำลังหาข้อมูลและเขียนบท อาจใช้เวลาหลายนาที';
  log.appendChild(wait);
  $("newBtn").disabled = true;
  try {
    // a documentary always goes out in both sizes, so it carries no size of its own
    const size = style === "documentary" ? " [สไตล์ สารคดี]" : style === "editorial" ? " [สไตล์ นิตยสาร]"
      : w === 1080 && h === 1920 ? "" : ` [ขนาด ${w}x${h}]`;
    const job = await api("/api/chat", { method: "POST", body: { slug: null, topic, text: topic + (len ? ` (ความยาว ${len} วินาที)` : "") + size + chTag } });
    $("createStop").hidden = false;
    $("createStop").onclick = () => api(`/api/jobs/${job.id}/stop`, { method: "POST" });
    const done = await followJob(job, log, wait);
    if (done.result?.project) { log.hidden = true; return openProject(done.result.project); }
    if (!done.ok) {
      const part = done.result?.partial;
      const d = document.createElement("div");
      d.className = "msg error";
      d.textContent = part ? `สร้างคลิปค้างไว้ที่ ${part} ดูข้อความด้านบน` : "สร้างคลิปไม่สำเร็จ ดูข้อความด้านบน";
      log.appendChild(d);
      if (part) resumeButton(log, async () => { log.hidden = true; await openProject(part); sendChat(RESUME); });
    }
  } catch (e) {
    const d = document.createElement("div");
    d.className = "msg error"; d.textContent = e.message;
    log.appendChild(d);
  } finally { wait.remove(); $("newBtn").disabled = false; $("createStop").hidden = true; }
}
document.addEventListener("keydown", e => {
  // Ctrl+N opens a browser window in most browsers before the page sees it; Alt+N always works
  if ((e.ctrlKey || e.metaKey || e.altKey) && keyOf(e) === "n" && !$("dialog").open) { e.preventDefault(); focusNewClip(); }
});

// ------------------------------------------------------------------ settings
async function openSettings() {
  const d = $("dialog");
  const draw = st => {
    const c = st.claude, el = st.eleven, u = el.usage;
    $("dialogBody").innerHTML = `
      <div class="setRow">
        <h4>${icon("user")}บัญชี Claude</h4>
        <div class="state ${c.loggedIn ? "ok" : "bad"}">${c.loggedIn ? `เชื่อมแล้ว · ${esc(c.email || "")}${c.plan ? ` · แพ็กเกจ ${esc(c.plan)}` : ""}` : c.found ? "ยังไม่ได้เชื่อม" : "ไม่พบ Claude Code ในเครื่อง"}</div>
        <p class="fine">ใช้เขียนบท ออกแบบฉาก และแชทสั่งแก้ ผ่านแพ็กเกจ Claude ที่จ่ายรายเดือน ไม่ต้องใช้ API key</p>
        <div class="line"><label style="min-width:70px">รุ่นที่ใช้</label><select id="setModel">${[
          ["", "ค่าเริ่มต้นของบัญชี (ปกติคือ Opus)"], ["opus", "Opus · เขียนบทดีสุด กินโควตามากสุด"],
          ["sonnet", "Sonnet · ดีเกือบเท่า ประหยัดโควตากว่ามาก"], ["haiku", "Haiku · เร็วและประหยัดสุด เหมาะกับแก้เล็กๆ"]]
          .map(([v, n]) => `<option value="${v}"${v === (st.claude_model || "") ? " selected" : ""}>${n}</option>`).join("")}</select><span class="fine" id="modelMsg"></span></div>
        <p class="fine">โควตา 5 ชั่วโมงใช้ร่วมกับแอป Claude ถ้าชนบ่อย ลองเปลี่ยนเป็น Sonnet มีผลกับงานถัดไป</p>
        ${c.found ? `<div class="line"><button type="button" id="setLogin">${icon("user")}${c.loggedIn ? "เปลี่ยนบัญชี" : "เชื่อมบัญชี"}</button><button type="button" id="setRecheck" class="ghost">ตรวจอีกครั้ง</button></div>
        <p class="fine" id="loginHelp" hidden>หน้าต่างดำจะเปิดพร้อมเบราว์เซอร์ ล็อกอินแล้วคัดลอกรหัสที่ได้ไปวางในหน้าต่างดำ กด Enter แล้วกด "ตรวจอีกครั้ง"</p>` : ""}
      </div>
      <div class="setRow">
        <h4>${icon("key")}ElevenLabs (เสียงจริง)</h4>
        <div class="state ${el.set && !el.error ? "ok" : "bad"}">${el.set ? (el.error ? esc(el.error) : `ใส่คีย์แล้ว (${esc(el.masked)})`) : "ยังไม่ได้ใส่คีย์"}</div>
        ${u ? `<div class="meter"><i style="width:${u.limit ? Math.min(100, (u.used / u.limit) * 100) : 0}%"></i></div>
        <p class="fine">เหลือ ${u.left.toLocaleString()} จาก ${u.limit.toLocaleString()} เครดิต · แพ็กเกจ ${esc(u.tier || "")}${u.resets ? ` · รีเซ็ต ${new Date(u.resets * 1000).toLocaleDateString("th-TH")}` : ""}</p>` : ""}
        ${el.note ? `<p class="fine">${esc(el.note)}</p>` : ""}
        <div class="line"><input id="elKey" type="password" placeholder="${el.set ? "ใส่คีย์ใหม่เพื่อเปลี่ยน" : "วาง API key จาก elevenlabs.io"}" autocomplete="off"><button type="button" id="elSave">บันทึก</button>${el.set ? `<button type="button" id="elDel" class="ghost">ลบ</button>` : ""}</div>
        <p class="fine">หาคีย์ได้ที่ elevenlabs.io › Developers › API Keys คีย์เก็บไว้ในตัวแปรของ Windows บนเครื่องนี้เท่านั้น · เสียงที่ใช้: ${esc(st.voice.name || "")} · ${esc(st.voice.model || "")}</p>
        <p class="fine" id="elMsg"></p>
      </div>
      <div class="setRow">
        <h4>${icon("wave")}เสียงพรีวิว (ฟรี)</h4>
        <p class="fine">${st.preview?.provider === "gemini" && st.gemini?.set
          ? `ใช้ Google Gemini TTS (เสียง ${esc(st.preview.voice || "")}) อ่านทั้งบทในครั้งเดียว ถ้าโควตาฟรีวันนี้หมดจะใช้ Edge TTS (${esc(st.voice.preview || "")}) แทน`
          : `ใช้ Edge TTS (${esc(st.voice.preview || "")}) ถ้า Edge ไม่ตอบจะใช้เสียง Google แปลภาษาแทน`}</p>
        <div class="state ${st.gemini?.set ? "ok" : "bad"}">Google AI Studio: ${st.gemini?.set ? `ใส่คีย์แล้ว (${esc(st.gemini.masked)})` : "ยังไม่ได้ใส่คีย์ (ใช้เสียง Edge)"}</div>
        <div class="line"><input id="gmKey" type="password" placeholder="${st.gemini?.set ? "ใส่คีย์ใหม่เพื่อเปลี่ยน" : "วาง API key จาก aistudio.google.com"}" autocomplete="off"><button type="button" id="gmSave">บันทึก</button>${st.gemini?.set ? `<button type="button" id="gmDel" class="ghost">ลบ</button>` : ""}</div>
        <p class="fine">หาคีย์ได้ที่ aistudio.google.com › Get API key (ฟรี) คีย์เก็บไว้ในตัวแปรของ Windows บนเครื่องนี้เท่านั้น</p>
        <p class="fine" id="gmMsg"></p>
      </div>
      <div class="setRow">
        <h4>${icon("user")}ชื่อช่อง (แยกตามสไตล์)</h4>
        <p class="fine">คลิปใหม่ของแต่ละสไตล์จะใส่ชื่อนี้ให้เอง เว้นว่างได้ถ้าไม่ต้องการ และแก้เป็นชื่ออื่นได้ทีละคลิปในหน้าสร้างคลิป</p>
        ${[["explainer", "อธิบาย", "ป้ายมุมซ้ายบน เช่น BEHIND THE PITCH"], ["documentary", "สารคดี", "ป้าย @ ตรงกลางด้านล่าง เช่น @BehindThePitch"], ["editorial", "นิตยสาร", "ป้าย @ ตรงกลางด้านล่าง"]]
          .map(([k, name, ph]) => `<div class="line"><label style="min-width:70px">${name}</label><input class="chIn" data-style="${k}" value="${esc(st.channels?.[k] || "")}" placeholder="${ph}" maxlength="40"></div>`).join("")}
        <div class="line"><button type="button" id="chSave">บันทึกชื่อช่อง</button><span class="fine" id="chMsg"></span></div>
      </div>
      <p class="fine">คลิปเก็บที่ ${esc(st.output_dir)}</p>`;
    $("chSave").addEventListener("click", async () => {
      const body = Object.fromEntries([...document.querySelectorAll(".chIn")].map(i => [i.dataset.style, i.value.trim()]));
      try { await api("/api/settings/channels", { method: "POST", body }); $("chMsg").textContent = "บันทึกแล้ว"; S.channels = body; }
      catch (e) { $("chMsg").textContent = e.message; }
    });
    $("setModel").addEventListener("change", async () => {
      try { await api("/api/settings/claude-model", { method: "POST", body: { model: $("setModel").value } }); $("modelMsg").textContent = "บันทึกแล้ว"; }
      catch (e) { $("modelMsg").textContent = e.message; }
    });
    $("setLogin")?.addEventListener("click", async () => { await api("/api/settings/claude-login", { method: "POST" }); $("loginHelp").hidden = false; });
    $("setRecheck")?.addEventListener("click", reload);
    const saveKey = async key => {
      $("elMsg").style.color = "";
      $("elMsg").textContent = key ? "กำลังตรวจคีย์กับ ElevenLabs…" : "กำลังลบ…";
      try { await api("/api/settings/eleven", { method: "POST", body: { key } }); reload(); }
      catch (e) { $("elMsg").textContent = e.message; $("elMsg").style.color = "var(--err)"; }
    };
    $("elSave").addEventListener("click", () => { const k = $("elKey").value.trim(); if (k) saveKey(k); });
    $("elKey").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("elSave").click(); } });
    $("elDel")?.addEventListener("click", () => saveKey(""));
    const saveGm = async key => {
      $("gmMsg").style.color = "";
      $("gmMsg").textContent = key ? "กำลังตรวจคีย์กับ Google…" : "กำลังลบ…";
      try { await api("/api/settings/gemini", { method: "POST", body: { key } }); reload(); }
      catch (e) { $("gmMsg").textContent = e.message; $("gmMsg").style.color = "var(--err)"; }
    };
    $("gmSave").addEventListener("click", () => { const k = $("gmKey").value.trim(); if (k) saveGm(k); });
    $("gmKey").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("gmSave").click(); } });
    $("gmDel")?.addEventListener("click", () => saveGm(""));
  };
  const reload = async () => { $("dialogBody").innerHTML = '<p class="muted">กำลังโหลด…</p>'; draw(await api("/api/settings")); checkClaude(); };
  $("dialogTitle").innerHTML = icon("gear") + "ตั้งค่า";
  $("dialogActions").innerHTML = '<button value="0" class="primary">เสร็จ</button>';
  d.showModal();
  await reload();
}
// ------------------------------------------------------------------ undo and history
async function undoOnce() {
  if (!S.slug) return;
  pause();
  const r = await api(`/api/p/${S.slug}/undo`, { method: "POST" });
  if (!r.restored) return status("ไม่มีอะไรให้ย้อนแล้ว");
  status(`ย้อนกลับไปก่อน "${r.restored.label}" แล้ว`);
  await afterRestore();
}

async function afterRestore() {
  await loadState(); renderScenes(); await refreshPreview();
}

async function openHistory() {
  pause();
  const list = await api(`/api/p/${S.slug}/history`);
  const when = t => new Date(t * 1000).toLocaleString("th-TH", { dateStyle: "short", timeStyle: "medium" });
  const body = list.length ? `<p class="fine">ระบบเก็บสำเนาไว้ก่อนทุกครั้งที่พิมพ์แก้หรือสั่ง Claude (${list.length} จุด) กดย้อนแล้วจะเก็บสถานะตอนนี้ไว้ด้วย ย้อนกลับมาได้อีก</p>
    <div class="hist">${list.map(x => `
      <div class="item${x.current ? " now" : ""}">
        <div class="what"><b>${esc(x.label)}</b><small>${when(x.time)}</small></div>
        ${x.current ? '<span class="here">ตรงกับตอนนี้</span>' : `<button type="button" data-id="${esc(x.id)}">${icon("undo")}ย้อนไปจุดนี้</button>`}
      </div>`).join("")}</div>` : '<p class="muted">ยังไม่มีประวัติ ระบบจะเริ่มเก็บเมื่อแก้บทหรือสั่ง Claude ครั้งแรก</p>';
  const pick = ask({ title: "ประวัติการแก้", icon: "history", body, actions: [{ label: "ปิด", primary: true }] });
  for (const b of $("dialogBody").querySelectorAll("button[data-id]")) {
    b.onclick = async () => {
      $("dialog").close();
      await api(`/api/p/${S.slug}/restore`, { method: "POST", body: { id: b.dataset.id } });
      status("ย้อนกลับแล้ว");
      await afterRestore();
    };
  }
  await pick;
}
$("undoBtn").onclick = undoOnce;
$("historyBtn").onclick = openHistory;
document.addEventListener("keydown", e => {
  if (e.ctrlKey && !e.shiftKey && keyOf(e) === "z" && S.slug && !$("dialog").open
      && !["TEXTAREA", "INPUT"].includes(e.target.tagName)) { e.preventDefault(); undoOnce(); }
});
$("settingsBtn").onclick = openSettings;
$("homeBtn").onclick = goHome;

function setSendStop(on) {
  $("sendBtn").classList.toggle("stop", on);
  $("sendBtn").classList.toggle("primary", !on);
  $("sendBtn").title = on ? "หยุด Claude" : "ส่ง";
  $("sendBtn").querySelector("use").setAttribute("href", on ? "#i-stop" : "#i-send");
}

$("chatForm").addEventListener("submit", e => {
  e.preventDefault();
  if (S.chatJob) return api(`/api/jobs/${S.chatJob}/stop`, { method: "POST" });
  const text = $("chatInput").value.trim();
  if (!text) return;
  $("chatInput").value = "";
  sendChat(text);
});
$("chatInput").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("chatForm").requestSubmit(); }
});
// ------------------------------------------------------------------ files changed by Claude or by hand
async function watch() {
  if (S.slug && !S.refreshing && !Object.keys(S.pending).length) {
    try {
      const { stamp } = await api(`/api/p/${S.slug}/stamp`);
      if (stamp > S.stamp) {
        S.stamp = stamp;
        await loadState();
        if (!$("laneEdit")) renderScenes();
        if (!S.playing) await refreshPreview();
      }
    } catch {}
  }
  setTimeout(watch, 1500);
}

// ------------------------------------------------------------------ wiring
function setTab(name) {
  for (const b of document.querySelectorAll("#tabs button")) b.classList.toggle("on", b.dataset.tab === name);
  for (const t of document.querySelectorAll(".tab")) t.classList.toggle("on", t.id === "tab-" + name);
}
for (const b of document.querySelectorAll("#tabs button")) b.onclick = () => setTab(b.dataset.tab);
$("playBtn").onclick = () => (S.playing ? pause() : play());
$("prevBtn").onclick = () => { const i = Math.max(0, S.cur - (currentTime() - S.info.lines[S.cur].start > 1 ? 0 : 1)); seek(S.info.lines[i].start + 0.05); };
$("nextBtn").onclick = () => { const i = Math.min(S.info.lines.length - 1, S.cur + 1); seek(S.info.lines[i].start + 0.05); };
$("backBtn").onclick = () => { pause(); seek(currentTime() - 1 / FPS); };
$("fwdBtn").onclick = () => { pause(); seek(currentTime() + 1 / FPS); };
$("muteBtn").onclick = () => {
  const a = $("audio");
  a.muted = !a.muted;
  $("muteBtn").querySelector("use").setAttribute("href", a.muted ? "#i-mute" : "#i-volume");
};
$("scanBtn").onclick = async () => { pause(); status("กำลังตรวจภาพทุกฉาก…"); await scanLayout(); status(""); setTab("issues"); };
document.addEventListener("keydown", e => {
  if (!S.slug || $("dialog").open || $("start").open || ["TEXTAREA", "INPUT", "SELECT"].includes(e.target.tagName)) return;
  if (e.code === "Space") { e.preventDefault(); S.playing ? pause() : play(); }
  if (e.key === "Enter" && !e.ctrlKey && !e.altKey && S.info) { e.preventDefault(); openLaneEdit(S.cur, "say"); }
  if (e.key === "Escape") closeMenu();
  if (e.key === "ArrowLeft") { pause(); seek(currentTime() - (e.shiftKey ? 1 : 1 / FPS)); }
  if (e.key === "ArrowRight") { pause(); seek(currentTime() + (e.shiftKey ? 1 : 1 / FPS)); }
  if (e.key === "Home") seek(0);
  if (e.key === "End" && S.info) seek(S.info.total);
});
new ResizeObserver(fitStage).observe($("stageWrap"));
new ResizeObserver(() => renderTimeline()).observe($("tlScroll"));

checkClaude();
// ?p=<project> (from the launcher app) opens that project straight away; else the start modal
const startSlug = new URLSearchParams(location.search).get("p");
(startSlug ? openProject(startSlug).catch(() => { S.slug = null; return goHome(); }) : goHome())
  .then(watch).catch(e => status(e.message, true));

// ------------------------------------------------------------------ documentary: sizes and pictures
const sizeName = z => ({ "1080x1920": "9:16", "1920x1080": "16:9" }[z] || z.replace("x", "×"));
function renderFmtSwitch() {
  const box = $("fmtSwitch");
  const sizes = MULTI(S.info?.style) ? S.info.formats || [] : [];
  box.hidden = sizes.length < 2;
  box.innerHTML = sizes.map(z => `<button type="button" class="ghost sm${z === S.info.size ? " on" : ""}" data-z="${z}" title="ดูและจัดชิ้นส่วนในขนาด ${z.replace("x", "×")}">${sizeName(z)}</button>`).join("");
  for (const b of box.children) b.onclick = async () => {
    if (b.dataset.z === S.info.size) return;
    pause();
    try {
      await api(`/api/p/${S.slug}/format`, { method: "POST", body: { fmt: b.dataset.z } });
      S.thumbs = null;
      await refreshPreview();
      status(`แสดงขนาด ${sizeName(b.dataset.z)} · การลากจัดชิ้นส่วนแยกกันในแต่ละขนาด`);
    } catch (e) { status(e.message, true); }
  };
}

function chooseMedia(i) {
  const input = $("mediaFile");
  input.value = "";
  input.onchange = () => input.files[0] && uploadMedia(i, input.files[0]);
  input.click();
}

async function uploadMedia(i, file) {
  if (file.size > 200 * 1024 * 1024) return status("ไฟล์ใหญ่เกิน 200 MB", true);
  status(`กำลังใส่ ${file.name} ในฉาก ${i + 1}…`);
  try {
    const data = await new Promise((res, rej) => {
      const r = new FileReader();
      r.onload = () => res(String(r.result).split(",")[1]);
      r.onerror = () => rej(new Error("อ่านไฟล์ไม่ได้"));
      r.readAsDataURL(file);
    });
    await api(`/api/p/${S.slug}/media`, { method: "POST", body: { i, name: file.name, data } });
    await loadState(); renderScenes(); await refreshPreview();
    status(`ใส่ภาพในฉาก ${i + 1} แล้ว (ย้อนกลับได้)`);
  } catch (e) { status(e.message, true); }
}

async function pickCandidate(i) {
  let list;
  try { list = await api(`/api/p/${S.slug}/candidates`); } catch (e) { return status(e.message, true); }
  if (!list.length) return status("ยังไม่มีภาพอื่นที่ Claude หาไว้ ลองสั่งในแชทให้หาเพิ่ม หรือใส่ภาพจากเครื่อง", true);
  list.sort((a, b) => (b.scene === i + 1) - (a.scene === i + 1));
  const body = `<p class="muted">เลือกภาพสำหรับฉาก ${i + 1} (ภาพเดิมจะไม่หาย ย้อนกลับได้)</p>
    <div class="cands">${list.map((c, k) => `<button type="button" data-k="${k}" title="${esc(c.page || c.file)}"><img src="${c.url}" loading="lazy" alt=""></button>`).join("")}</div>`;
  let chosen = null;
  const go = ask({ title: "เปลี่ยนภาพ", icon: "film", body, actions: [{ label: "ยกเลิก" }] });
  for (const b of $("dialogBody").querySelectorAll(".cands button")) b.onclick = () => { chosen = list[+b.dataset.k]; $("dialog").close(); };
  await go;
  if (!chosen) return;
  try {
    await api(`/api/p/${S.slug}/swap`, { method: "POST", body: { i, file: chosen.file } });
    await loadState(); renderScenes(); await refreshPreview();
    status(`เปลี่ยนภาพฉาก ${i + 1} แล้ว (ย้อนกลับได้)`);
  } catch (e) { status(e.message, true); }
}

// drop a picture or clip on the preview: it goes into the scene on screen
$("stageWrap").addEventListener("dragover", e => {
  if (!MULTI(S.state?.style) || ![...e.dataTransfer.types].includes("Files")) return;
  e.preventDefault();
  $("stageWrap").classList.add("dropping");
});
$("stageWrap").addEventListener("dragleave", () => $("stageWrap").classList.remove("dropping"));
$("stageWrap").addEventListener("drop", e => {
  $("stageWrap").classList.remove("dropping");
  if (!MULTI(S.state?.style) || !e.dataTransfer.files.length) return;
  e.preventDefault();
  uploadMedia(S.cur, e.dataTransfer.files[0]);
});
