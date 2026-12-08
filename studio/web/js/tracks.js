// Audio tracks on the timeline: a lane per track (voice, sound effects, music, any added), clips
// that can be moved, trimmed, split, deleted, faded and given a volume envelope, picked one by
// one or many at once, with snapping. Every change goes to the server (script.json "audio"),
// which remixes the preview with engine/mix.py, the same mixer the export runs.
// One of the Studio page's scripts (see index.html for the order); globals are shared.
//
// The engine's own sounds (@voice, @sfx, @songs, @music) are tied to the picture: their clips can
// be split, trimmed, deleted, faded and leveled, but never moved off their time.

S.audio = null;          // {tracks, clips, made}
S.aSel = new Set();      // selected clip ids
S.aPeaks = {};           // src -> {per_second, seconds, peaks}
S.snap = localStorage.getItem("tlSnap") !== "0";
const MADE_SRC = ["@voice", "@sfx", "@songs", "@music"];
const MADE_NAME = { "@voice": "เสียงพากย์", "@sfx": "เอฟเฟกต์", "@songs": "ฮุกเพลง", "@music": "เพลงประกอบ" };
const TRACK_KIND = { voice: "เสียงพากย์", sfx: "เอฟเฟกต์", music: "เพลง", extra: "เสียงอื่น" };
const DB_TOP = 6, DB_BOTTOM = -36;   // the envelope's range, top to bottom of a clip
const isMade = c => MADE_SRC.includes(c.src);
const srcName = src => MADE_NAME[src] || src.split("/").pop();
const clipById = id => S.audio?.clips.find(c => c.id === id);
const trackById = id => S.audio?.tracks.find(t => t.id === id);
const newId = p => p + Math.random().toString(36).slice(2, 8);
const fmtDb = v => (v > 0 ? "+" : "") + (Math.round(v * 10) / 10) + " dB";

// how long a clip plays: its own length, else the rest of its source
function srcLen(src) {
  const p = S.aPeaks[src];
  if (p) return p.seconds;
  return S.info ? S.info.total : 0;
}
const clipDur = c => Math.max(0.01, c.dur ?? (srcLen(c.src) - c.in));
const clipEnd = c => c.start + clipDur(c);

// ------------------------------------------------------------------ loading and saving
async function loadAudio() {
  if (!S.slug) return;
  const slug = S.slug;
  try {
    const a = await api(`/api/p/${slug}/audio`);
    if (S.slug !== slug) return;
    S.audio = a;
    for (const id of [...S.aSel]) if (!clipById(id)) S.aSel.delete(id);
    renderTracks();
    loadAllPeaks();
  } catch (e) { status("โหลดแทร็กเสียงไม่ได้: " + e.message, true); }
}

// waveforms: once per user file, again for the engine's sources whenever the preview is rebuilt
async function loadAllPeaks(force = false) {
  const slug = S.slug, v = S.info?.version;
  for (const src of new Set((S.audio?.clips || []).map(c => c.src))) {
    const p = S.aPeaks[src];
    if (p && !force && (!isMade({ src }) || p.v === v)) continue;
    try {
      const r = await api(`/api/p/${slug}/peaks?src=${encodeURIComponent(src)}`);
      if (S.slug !== slug) return;
      S.aPeaks[src] = { ...r, v };
      renderTracks();
    } catch {}
  }
}

// one save per finished gesture; the server keeps an undo step for it and sends the new mix
let saveChain = Promise.resolve();
function saveAudio(label) {
  const slug = S.slug, body = { tracks: S.audio.tracks, clips: S.audio.clips, label };
  renderTracks();
  saveChain = saveChain.then(async () => {
    try {
      const r = await api(`/api/p/${slug}/audio`, { method: "POST", body });
      if (S.slug !== slug) return;
      S.stamp = Math.max(S.stamp, r.stamp);  // our own change: no full reload of the preview
      await useMix(r.audio);
      status(`${label} แล้ว`, false);
    } catch (e) { status(`${label} ไม่สำเร็จ: ${e.message}`, true); await loadAudio(); }
  });
  return saveChain;
}

// after an undo, a redo or a change from outside: the tracks and the mix as the server has them
// now (fast; the full preview rebuild that follows may take a while)
async function reloadAudio() {
  if (!S.slug) return;
  const slug = S.slug;
  await loadAudio();
  try {
    const r = await api(`/api/p/${slug}/mix`, { method: "POST", body: {} });
    if (S.slug === slug) await useMix(r.audio);
  } catch (e) { status("ผสมเสียงพรีวิวไม่สำเร็จ: " + e.message, true); }
}

// swap the preview's sound for a new mix without losing the place or stopping playback
async function useMix(url) {
  const a = $("audio");
  if (!url || a.dataset.src === url) return;
  const t = a.currentTime, playing = S.playing;
  a.src = url; a.dataset.src = url;
  await new Promise(r => a.addEventListener("loadedmetadata", r, { once: true }));
  a.currentTime = t;
  if (playing) a.play();
}

// ------------------------------------------------------------------ drawing
function renderTracks() {
  const heads = $("audioHeads"), lanes = $("audioLanes");
  if (!heads || !lanes) return;
  if (!S.audio || !S.info) { heads.innerHTML = lanes.innerHTML = ""; return; }
  const k = pps();
  // clips may run past the video's end (the mix cuts them there): keep them reachable
  const far = Math.max(S.info.total, ...S.audio.clips.map(clipEnd));
  $("tlInner").style.width = far * k + TL_PAD + "px";
  heads.innerHTML = S.audio.tracks.map((t, i) => `
    <div class="th au k-${t.kind}${t.hidden ? " folded" : ""}" data-t="${esc(t.id)}">
      <div class="thRow"><button type="button" class="icon xs" data-a="fold" title="${t.hidden ? "แสดงแทร็ก" : "ย่อแทร็ก"}">${icon(t.hidden ? "eye-off" : "eye")}</button>
        <span class="tName" title="${esc(TRACK_KIND[t.kind] || "")} · ดับเบิลคลิกเพื่อเปลี่ยนชื่อ">${esc(t.name)}</span>
        <button type="button" class="tBtn${t.mute ? " on m" : ""}" data-a="mute" title="ปิดเสียงแทร็กนี้ (M)">M</button>
        <button type="button" class="tBtn${t.solo ? " on s" : ""}" data-a="solo" title="ฟังแทร็กนี้อย่างเดียว (Solo)">S</button>
        <button type="button" class="icon xs" data-a="menu" title="เมนูแทร็ก">${icon("more")}</button></div>
      ${t.hidden ? "" : `<div class="thRow vol"><input type="range" min="-30" max="12" step="0.5" value="${t.gain}" data-a="gain" title="ระดับเสียงแทร็ก ${fmtDb(t.gain)} · ดับเบิลคลิกคืน 0 dB"><small>${fmtDb(t.gain)}</small></div>`}
    </div>`).join("") + `<button type="button" id="addTrack" class="addTrack" title="เพิ่มแทร็กเสียง">${icon("plus")}เพิ่มแทร็ก</button>`;
  lanes.innerHTML = S.audio.tracks.map(t => {
    const clips = S.audio.clips.filter(c => c.track === t.id);
    return `<div class="lane au k-${t.kind}${t.hidden ? " folded" : ""}${t.mute || (S.audio.tracks.some(x => x.solo) && !t.solo) ? " quiet" : ""}" data-t="${esc(t.id)}">${clips.map(c => clipHtml(c, k, t)).join("")}</div>`;
  }).join("") + `<div class="lane addPad"></div>`;
  // lines the free voice could not say show as striped gaps on the voice track
  const vl = lanes.querySelector(".lane.au.k-voice:not(.folded)"), L = S.info.lines;
  if (vl) vl.insertAdjacentHTML("afterbegin", L.map((l, i) => {
    if (!l.silent) return "";
    const end = i + 1 < L.length ? L[i + 1].start : S.info.total - 1.2;
    return `<div class="silentv" style="left:${l.charT0 * k}px;width:${Math.max(0.1, end - l.charT0) * k}px">ยังไม่มีเสียง</div>`;
  }).join(""));
  for (const c of lanes.querySelectorAll(".aclip:not(.mini)")) drawClipWave(c);
  wireHeads();
  drawInspector();
  if (typeof applyLayout === "function") applyLayout();  // the timeline panel is no taller than its lanes
}

// redraw only the given clips (while dragging: a long clip list is not rebuilt on every move)
function renderClips(ids) {
  const k = pps(), lanes = $("audioLanes");
  for (const id of ids) {
    const c = clipById(id), old = lanes.querySelector(`.aclip[data-c="${CSS.escape(id)}"]`);
    const lane = c && lanes.querySelector(`.lane.au[data-t="${CSS.escape(c.track)}"]`);
    if (!c || !lane) { old?.remove(); continue; }
    const tmp = document.createElement("div");
    tmp.innerHTML = clipHtml(c, k, trackById(c.track));
    const el = tmp.firstElementChild;
    if (old && old.parentElement === lane) old.replaceWith(el); else { old?.remove(); lane.appendChild(el); }
    if (!el.classList.contains("mini")) drawClipWave(el);
  }
}

function clipHtml(c, k, t) {
  const d = clipDur(c), w = Math.max(2, d * k), sel = S.aSel.has(c.id);
  const title = `${srcName(c.src)} · ${fmt(c.start)}-${fmt(c.start + d)} · ${fmtDb(c.gain)}${c.fade_in ? ` · เฟดเข้า ${c.fade_in}s` : ""}${c.fade_out ? ` · เฟดออก ${c.fade_out}s` : ""}`
    + (isMade(c) ? "\nเสียงที่ระบบทำ ผูกกับภาพ: ตัด/ลบ/เฟด/ปรับเสียงได้ ย้ายไม่ได้" : "\nลากเพื่อย้าย · ลากขอบเพื่อตัด");
  if (t.hidden) return `<div class="aclip mini${sel ? " sel" : ""}" data-c="${esc(c.id)}" style="left:${c.start * k}px;width:${w}px" title="${esc(title)}"></div>`;
  // the envelope and the fades as one line: y from DB_TOP (top) to DB_BOTTOM (bottom)
  const y = v => (DB_TOP - Math.max(DB_BOTTOM, Math.min(DB_TOP, v))) / (DB_TOP - DB_BOTTOM) * 100;
  const env = c.env?.length ? [...c.env].sort((a, b) => a[0] - b[0]) : [[0, 0]];
  const pts = [[0, env[0][1]], ...env, [d, env[env.length - 1][1]]].map(([tt, v]) => `${Math.max(0, Math.min(d, tt)) * k},${y(v + c.gain)}`);
  const fi = Math.min(c.fade_in, d) * k, fo = Math.min(c.fade_out, d) * k;
  return `<div class="aclip${sel ? " sel" : ""}${isMade(c) ? " made" : ""}" data-c="${esc(c.id)}" style="left:${c.start * k}px;width:${w}px" title="${esc(title)}">
    <canvas></canvas>
    <svg class="env" viewBox="0 0 ${w} 100" preserveAspectRatio="none">
      ${fi > 0 ? `<path class="fade" d="M0,100 L${fi},0 L0,0 Z"/>` : ""}${fo > 0 ? `<path class="fade" d="M${w},100 L${w - fo},0 L${w},0 Z"/>` : ""}
      <polyline points="${pts.join(" ")}"/></svg>
    ${(c.env || []).map((p, i) => `<i class="kf" data-k="${i}" style="left:${p[0] * k}px;top:${y(p[1] + c.gain)}%" title="${fmtDb(p[1])} ที่ ${p[0].toFixed(2)} วิ · ลากเพื่อปรับ · ดับเบิลคลิกลบ"></i>`).join("")}
    <span class="cName">${esc(srcName(c.src))}${c.gain ? ` <em>${fmtDb(c.gain)}</em>` : ""}</span>
    <i class="fh in" style="left:${fi}px" title="ลากเพื่อเฟดเข้า"></i><i class="fh out" style="right:${fo}px" title="ลากเพื่อเฟดออก"></i>
    <i class="trim l" title="ลากเพื่อตัดหัว"></i><i class="trim r" title="ลากเพื่อตัดท้าย"></i>
  </div>`;
}

function drawClipWave(el) {
  const c = clipById(el.dataset.c), p = c && S.aPeaks[c.src], cv = el.querySelector("canvas");
  if (!cv) return;
  const w = el.clientWidth, h = el.clientHeight, dpr = devicePixelRatio || 1;
  const cw = Math.min(8000, w);  // a very long clip is drawn at most 8000 px wide and stretched
  cv.width = Math.max(1, Math.round(cw * dpr)); cv.height = Math.max(1, h * dpr);
  const g = cv.getContext("2d");
  g.scale(dpr * cw / w, dpr);
  if (!p) return;
  const k = w / clipDur(c), mid = h / 2;
  g.fillStyle = getComputedStyle(el).getPropertyValue("--wave") || "#6fd39a";
  for (let x = 0; x < w; x += 1) {
    const a = Math.floor((c.in + x / k) * p.per_second), b = Math.floor((c.in + (x + 1) / k) * p.per_second);
    let m = 0;
    for (let i = a; i <= b && i < p.peaks.length; i++) m = Math.max(m, p.peaks[i]);
    const amp = Math.max(0.4, m * mid * 0.92);
    g.fillRect(x, mid - amp, 1, amp * 2);
  }
}

// ------------------------------------------------------------------ track headers
function wireHeads() {
  for (const h of $("audioHeads").querySelectorAll(".th.au")) {
    const t = trackById(h.dataset.t);
    h.querySelector('[data-a="fold"]').onclick = () => { t.hidden = !t.hidden; saveAudio(t.hidden ? `ย่อแทร็ก ${t.name}` : `แสดงแทร็ก ${t.name}`); };
    h.querySelector('[data-a="mute"]').onclick = () => { t.mute = !t.mute; saveAudio(`${t.mute ? "ปิด" : "เปิด"}เสียงแทร็ก ${t.name}`); };
    h.querySelector('[data-a="solo"]').onclick = () => { t.solo = !t.solo; saveAudio(`${t.solo ? "" : "เลิก "}Solo แทร็ก ${t.name}`); };
    h.querySelector('[data-a="menu"]').onclick = e => trackMenu(e, t);
    const g = h.querySelector('[data-a="gain"]');
    if (g) {
      g.oninput = () => { g.nextElementSibling.textContent = fmtDb(+g.value); };
      g.onchange = () => { t.gain = +g.value; saveAudio(`ระดับเสียงแทร็ก ${t.name} ${fmtDb(t.gain)}`); };
      g.ondblclick = () => { t.gain = 0; saveAudio(`ระดับเสียงแทร็ก ${t.name} 0 dB`); };
    }
    h.querySelector(".tName").ondblclick = () => renameTrack(t);
  }
  $("addTrack").onclick = () => addTrack();
}

function addTrack(kind = "extra") {
  const n = S.audio.tracks.filter(t => t.kind === kind).length + 1;
  const t = { id: newId("t"), kind, name: `${TRACK_KIND[kind]} ${n}`, gain: 0, mute: false, solo: false, hidden: false };
  S.audio.tracks.push(t);
  saveAudio(`เพิ่มแทร็ก ${t.name}`);
  return t;
}

async function renameTrack(t) {
  const go = ask({ title: "ชื่อแทร็ก", icon: "text", body: `<input id="trkName" maxlength="40" value="${esc(t.name)}" style="width:100%">`,
    actions: [{ label: "ยกเลิก" }, { label: "บันทึก", primary: true, value: true }] });
  $("trkName").select();
  $("trkName").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); $("dialog").querySelector("button.primary").click(); } };
  let name = "";
  $("dialog").addEventListener("close", () => { name = $("trkName")?.value.trim() || ""; }, { once: true });
  if (!(await go) || !name || name === t.name) return;
  t.name = name;
  saveAudio(`เปลี่ยนชื่อแทร็กเป็น ${name}`);
}

function trackMenu(ev, t) {
  const i = S.audio.tracks.indexOf(t), clips = S.audio.clips.filter(c => c.track === t.id);
  const missing = MADE_SRC.filter(s => (S.audio.made || []).includes(s) && !S.audio.clips.some(c => c.src === s));
  popMenu(ev, [
    { label: "เพิ่มไฟล์เสียง…", icon: "folder", go: () => pickAudioFile(t.id, currentTime()) },
    { label: "เปลี่ยนชื่อ…", icon: "text", go: () => renameTrack(t) },
    { label: "เลือกทุกคลิปในแทร็ก", icon: "marquee", off: !clips.length, go: () => { S.aSel = new Set(clips.map(c => c.id)); renderTracks(); } },
    ...missing.map(s => ({ label: `ใส่ ${MADE_NAME[s]} กลับมาทั้งเส้น`, icon: "undo", go: () => {
      S.audio.clips.push({ id: newId("c"), track: t.id, src: s, start: 0, in: 0, dur: null, gain: 0, fade_in: 0, fade_out: 0, env: [] });
      saveAudio(`ใส่ ${MADE_NAME[s]} กลับมา`); loadAllPeaks(); } })),
    "-",
    { label: "ย้ายขึ้น", icon: "frame-back", off: i === 0, go: () => { S.audio.tracks.splice(i - 1, 0, S.audio.tracks.splice(i, 1)[0]); saveAudio(`ย้ายแทร็ก ${t.name} ขึ้น`); } },
    { label: "ย้ายลง", icon: "frame-fwd", off: i === S.audio.tracks.length - 1, go: () => { S.audio.tracks.splice(i + 1, 0, S.audio.tracks.splice(i, 1)[0]); saveAudio(`ย้ายแทร็ก ${t.name} ลง`); } },
    "-",
    { label: clips.length ? `ลบแทร็ก (และ ${clips.length} คลิปในนั้น)` : "ลบแทร็ก", icon: "trash", danger: true, off: S.audio.tracks.length < 2, go: () => {
      S.audio.tracks.splice(i, 1);
      S.audio.clips = S.audio.clips.filter(c => c.track !== t.id);
      saveAudio(`ลบแทร็ก ${t.name}`); } },
  ]);
}

// a small menu at the pointer (shared by tracks and clips)
function popMenu(ev, items) {
  ev.preventDefault(); ev.stopPropagation();
  closeMenu();
  const m = document.createElement("div");
  m.id = "ctxMenu";
  m.innerHTML = items.map((it, k) => it === "-" ? `<hr>` : `<button type="button" data-k="${k}" ${it.off ? "disabled" : ""} class="${it.danger ? "danger" : ""}">${it.icon ? icon(it.icon) : ""}${esc(it.label)}${it.key ? `<kbd>${esc(it.key)}</kbd>` : ""}</button>`).join("");
  document.body.appendChild(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(ev.clientX, innerWidth - r.width - 8) + "px";
  m.style.top = Math.min(ev.clientY, innerHeight - r.height - 8) + "px";
  for (const b of m.querySelectorAll("button")) b.onclick = () => { closeMenu(); items[+b.dataset.k].go(); };
}

// ------------------------------------------------------------------ the selection inspector
// one bar for the selected clips: level, fades, and what can be done to all of them at once
function drawInspector() {
  const box = $("aInspector");
  if (!box) return;
  const sel = [...S.aSel].map(clipById).filter(Boolean);
  box.hidden = !sel.length;
  if (!sel.length) return;
  const same = f => sel.every(c => c[f] === sel[0][f]) ? sel[0][f] : "";
  box.innerHTML = `<b>${sel.length} คลิป</b>
    <label title="ระดับเสียงของคลิป (บนระดับของแทร็ก)">เสียง <input type="number" step="0.5" min="-60" max="24" id="aiGain" value="${same("gain")}" placeholder="หลายค่า"> dB</label>
    <label title="วินาที">เฟดเข้า <input type="number" step="0.1" min="0" id="aiIn" value="${same("fade_in")}" placeholder="หลายค่า"></label>
    <label title="วินาที">เฟดออก <input type="number" step="0.1" min="0" id="aiOut" value="${same("fade_out")}" placeholder="หลายค่า"></label>
    <button type="button" class="ghost xs" id="aiSplit" title="ตัดที่หัวอ่าน (S)">${icon("scissors")}</button>
    <button type="button" class="ghost xs" id="aiClear" title="ล้าง keyframe ระดับเสียง" ${sel.some(c => c.env?.length) ? "" : "disabled"}>${icon("wave")}</button>
    <button type="button" class="ghost xs" id="aiDel" title="ลบคลิป (Delete)">${icon("trash")}</button>`;
  const num = (id, f, label) => {
    $(id).onchange = () => {
      if ($(id).value === "") return;
      const v = +$(id).value;
      for (const c of sel) c[f] = f === "gain" ? Math.max(-60, Math.min(24, v)) : Math.max(0, Math.min(v, clipDur(c)));
      saveAudio(`${label} ${sel.length} คลิป`);
    };
  };
  num("aiGain", "gain", "ปรับระดับเสียง"); num("aiIn", "fade_in", "ตั้งเฟดเข้า"); num("aiOut", "fade_out", "ตั้งเฟดออก");
  $("aiSplit").onclick = splitAudioAtPlayhead;
  $("aiClear").onclick = () => { for (const c of sel) c.env = []; saveAudio(`ล้าง keyframe ${sel.length} คลิป`); };
  $("aiDel").onclick = deleteSelectedAudio;
}

// ------------------------------------------------------------------ editing operations
function splitAudioAtPlayhead() {
  const t = currentTime(), made = [];
  for (const id of S.aSel) {
    const c = clipById(id);
    if (!c || t <= c.start + 0.02 || t >= clipEnd(c) - 0.02) continue;
    const cut = t - c.start, d = clipDur(c), env = c.env || [], at = envAt(c, cut);
    // both pieces keep the envelope's level at the cut, so the sound does not jump there
    const b = { ...c, id: newId("c"), start: +t.toFixed(4), in: +(c.in + cut).toFixed(4), dur: c.dur == null ? null : +(d - cut).toFixed(4), fade_in: 0,
      env: env.length ? [[0, at], ...env.filter(p => p[0] > cut).map(p => [+(p[0] - cut).toFixed(3), p[1]])] : [] };
    c.dur = +cut.toFixed(4); c.fade_out = 0;
    c.env = env.length ? [...env.filter(p => p[0] < cut), [+cut.toFixed(3), at]] : [];
    S.audio.clips.push(b);
    made.push(b.id);
  }
  if (!made.length) return status("เลือกคลิปเสียงที่หัวอ่านผ่าน แล้วกด S", true);
  for (const id of made) S.aSel.add(id);
  saveAudio(`ตัด ${made.length} คลิปที่ ${fmt(t)}`);
}

function deleteSelectedAudio() {
  const n = S.aSel.size;
  if (!n) return;
  S.audio.clips = S.audio.clips.filter(c => !S.aSel.has(c.id));
  S.aSel.clear();
  saveAudio(`ลบ ${n} คลิปเสียง`);
}

function clipMenu(ev, c) {
  if (!S.aSel.has(c.id)) { S.aSel = new Set([c.id]); renderTracks(); }
  const sel = [...S.aSel].map(clipById).filter(Boolean), t = currentTime();
  const canSplit = sel.some(x => t > x.start + 0.02 && t < clipEnd(x) - 0.02);
  popMenu(ev, [
    { label: "ตัดที่หัวอ่าน", icon: "scissors", key: "S", off: !canSplit, go: splitAudioAtPlayhead },
    { label: "ทำซ้ำ", icon: "copy", off: sel.every(isMade), go: () => {
      const add = sel.filter(x => !isMade(x)).map(x => ({ ...x, id: newId("c"), start: clipEnd(x), env: [...(x.env || [])] }));
      S.audio.clips.push(...add); S.aSel = new Set(add.map(x => x.id)); saveAudio(`ทำซ้ำ ${add.length} คลิป`); } },
    { label: "เพิ่ม keyframe ที่หัวอ่าน", icon: "target", off: !sel.some(x => t >= x.start && t <= clipEnd(x)), go: () => {
      for (const x of sel) if (t >= x.start && t <= clipEnd(x)) x.env = [...(x.env || []), [+(t - x.start).toFixed(3), envAt(x, t - x.start)]];
      saveAudio("เพิ่ม keyframe"); } },
    { label: "ล้าง keyframe", icon: "wave", off: !sel.some(x => x.env?.length), go: () => { for (const x of sel) x.env = []; saveAudio(`ล้าง keyframe ${sel.length} คลิป`); } },
    { label: "ระดับเสียง 0 dB", icon: "volume", go: () => { for (const x of sel) x.gain = 0; saveAudio(`ระดับเสียง 0 dB ${sel.length} คลิป`); } },
    "-",
    { label: `ลบ ${sel.length > 1 ? sel.length + " คลิป" : "คลิป"}`, icon: "trash", key: "Delete", danger: true, go: deleteSelectedAudio },
  ]);
}

// the envelope's dB at a time inside a clip (flat before the first point and after the last)
function envAt(c, tt) {
  const e = [...(c.env || [])].sort((a, b) => a[0] - b[0]);
  if (!e.length) return 0;
  if (tt <= e[0][0]) return e[0][1];
  for (let i = 1; i < e.length; i++) if (tt <= e[i][0]) {
    const [t0, v0] = e[i - 1], [t1, v1] = e[i];
    return +(v0 + (v1 - v0) * (tt - t0) / Math.max(1e-6, t1 - t0)).toFixed(2);
  }
  return e[e.length - 1][1];
}

// ------------------------------------------------------------------ snapping
// edges of the other clips, scene boundaries, the playhead and 0; within 8 px, Alt turns it off
function snapPoints(skip) {
  const pts = [0, currentTime(), S.info.total, ...S.info.lines.map(l => l.start)];
  for (const c of S.audio.clips) if (!skip.has(c.id)) pts.push(c.start, clipEnd(c));
  return pts;
}
function snapTime(t, pts, ev) {
  if (!S.snap || ev.altKey) return { t, at: null };
  const lim = 8 / pps();
  let best = null;
  for (const p of pts) if (Math.abs(p - t) <= lim && (best == null || Math.abs(p - t) < Math.abs(best - t))) best = p;
  return best == null ? { t, at: null } : { t: best, at: best };
}
function showSnap(at) {
  let g = $("snapLine");
  if (at == null) { g?.remove(); return; }
  if (!g) { g = document.createElement("div"); g.id = "snapLine"; $("tlInner").appendChild(g); }
  g.style.left = at * pps() + "px";
}

// a small label by the pointer while dragging (where, how long, how loud), instead of log lines
function dragTip(ev, text) {
  let t = $("dragTip");
  if (!ev) { t?.remove(); return; }
  if (!t) { t = document.createElement("div"); t.id = "dragTip"; document.body.appendChild(t); }
  t.textContent = text;
  t.style.left = ev.clientX + 14 + "px"; t.style.top = ev.clientY - 28 + "px";
}

// ------------------------------------------------------------------ pointer work on the lanes
const laneTrackAt = y => [...$("audioLanes").querySelectorAll(".lane.au")].find(l => { const r = l.getBoundingClientRect(); return y >= r.top && y <= r.bottom; });
const timeAt = x => (x - $("tlInner").getBoundingClientRect().left) / pps();

$("audioLanes").addEventListener("pointerdown", e => {
  if (!S.audio || e.button !== 0) return;
  e.stopPropagation();  // the timeline's own handler would move the playhead
  e.preventDefault();
  closeMenu(); clearPick?.();
  const el = e.target.closest(".aclip");
  if (!el) return marquee(e);
  const c = clipById(el.dataset.c);
  const multi = e.ctrlKey || e.metaKey || e.shiftKey;
  if (multi) { S.aSel.has(c.id) ? S.aSel.delete(c.id) : S.aSel.add(c.id); renderTracks(); return; }
  if (!S.aSel.has(c.id)) { S.aSel = new Set([c.id]); renderTracks(); }
  const kf = e.target.closest(".kf");
  if (kf) return dragKeyframe(e, c, +kf.dataset.k);
  if (e.target.closest(".fh")) return dragFade(e, e.target.closest(".fh").classList.contains("in") ? "fade_in" : "fade_out");
  if (e.target.closest(".trim")) return dragTrim(e, e.target.closest(".trim").classList.contains("l") ? "l" : "r");
  dragMove(e, c);
});
$("audioLanes").addEventListener("dblclick", e => {
  const el = e.target.closest(".aclip");
  if (!el) return;
  const c = clipById(el.dataset.c), kf = e.target.closest(".kf");
  if (kf) { c.env.splice(+kf.dataset.k, 1); return saveAudio("ลบ keyframe"); }
  // a new keyframe where the clip was double-clicked, at the height clicked
  const r = el.getBoundingClientRect();
  const tt = Math.max(0, Math.min(clipDur(c), (e.clientX - r.left) / pps()));
  const v = DB_TOP - (e.clientY - r.top) / r.height * (DB_TOP - DB_BOTTOM) - c.gain;
  c.env = [...(c.env || []), [+tt.toFixed(3), Math.round(v * 2) / 2]];
  saveAudio("เพิ่ม keyframe");
});
$("audioLanes").addEventListener("contextmenu", e => {
  const el = e.target.closest(".aclip");
  if (el) return clipMenu(e, clipById(el.dataset.c));
  const lane = e.target.closest(".lane.au");
  if (lane) {
    const t = trackById(lane.dataset.t), at = timeAt(e.clientX);
    popMenu(e, [{ label: "เพิ่มไฟล์เสียงตรงนี้…", icon: "folder", go: () => pickAudioFile(t.id, at) }]);
  }
});

// one drag helper: live preview on every move, one save at the end (nothing saved if nothing moved)
function drag(e, onMove, onEnd, ids = [...S.aSel]) {
  const x0 = e.clientX, y0 = e.clientY;
  let moved = false;
  const move = ev => { if (!moved && Math.abs(ev.clientX - x0) + Math.abs(ev.clientY - y0) < 3) return; moved = true; onMove(ev, (ev.clientX - x0) / pps(), ev.clientY - y0); renderClips(ids); };
  const up = ev => {
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    showSnap(null); dragTip(null);
    if (moved) onEnd(ev);  // a click without a move changes nothing (and keeps the element for a double-click)
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

function dragMove(e, c) {
  const sel = [...S.aSel].map(clipById).filter(x => x && !isMade(x));
  if (!sel.length) {
    // a made clip only selects; a click on it also moves the playhead there, as the lanes above do
    seek(timeAt(e.clientX));
    return;
  }
  const orig = new Map(sel.map(x => [x.id, { start: x.start, track: x.track }]));
  const pts = snapPoints(new Set(sel.map(x => x.id)));
  const lead = orig.get(c.id) ? c : sel[0], l0 = orig.get(lead.id).start;
  const trackIdx = id => S.audio.tracks.findIndex(t => t.id === id);
  drag(e, ev => {
    let d = timeAt(ev.clientX) - timeAt(e.clientX);
    // snap whichever edge of the dragged clip is nearer a point
    const a = snapTime(l0 + d, pts, ev), b = snapTime(l0 + d + clipDur(lead), pts, ev);
    const pick = a.at != null && (b.at == null || Math.abs(a.t - (l0 + d)) <= Math.abs(b.t - (l0 + d + clipDur(lead)))) ? a : b.at != null ? { t: b.t - clipDur(lead), at: b.at } : a;
    d = pick.t - l0;
    d = Math.max(d, -Math.min(...sel.map(x => orig.get(x.id).start)));
    showSnap(pick.at);
    dragTip(ev, `${fmt(l0 + d)}.${String(Math.floor((l0 + d) % 1 * 100)).padStart(2, "0")}${pick.at != null ? " · ดูดติด" : ""}`);
    // dragging up or down moves the clips to another track
    const lane = laneTrackAt(ev.clientY), shift = lane ? trackIdx(lane.dataset.t) - trackIdx(orig.get(lead.id).track) : 0;
    for (const x of sel) {
      x.start = +(orig.get(x.id).start + d).toFixed(4);
      const ti = Math.max(0, Math.min(S.audio.tracks.length - 1, trackIdx(orig.get(x.id).track) + shift));
      x.track = S.audio.tracks[ti].id;
    }
  }, () => saveAudio(`ย้าย ${sel.length} คลิปเสียง`));
}

function dragTrim(e, side) {
  const sel = [...S.aSel].map(clipById).filter(Boolean);
  const orig = new Map(sel.map(x => [x.id, { start: x.start, in: x.in, dur: clipDur(x) }]));
  const pts = snapPoints(new Set(sel.map(x => x.id)));
  const lead = clipById(e.target.closest(".aclip").dataset.c), o = orig.get(lead.id);
  drag(e, ev => {
    const raw = timeAt(ev.clientX), s = snapTime(raw, pts, ev);
    showSnap(s.at);
    const d = side === "l" ? s.t - o.start : s.t - (o.start + o.dur);
    for (const x of sel) {
      const q = orig.get(x.id), max = srcLen(x.src);
      if (side === "l") {
        // the head: later in the source and later on the timeline, never before the source starts
        const dd = Math.max(-q.in, Math.min(d, q.dur - 0.05));
        x.in = +(q.in + dd).toFixed(4); x.start = isMade(x) ? x.in : +(q.start + dd).toFixed(4); x.dur = +(q.dur - dd).toFixed(4);
      } else {
        x.dur = +Math.max(0.05, Math.min(q.dur + d, max - q.in)).toFixed(4);
      }
      x.fade_in = Math.min(x.fade_in, x.dur); x.fade_out = Math.min(x.fade_out, x.dur);
      x.env = (x.env || []).map(p => [side === "l" ? +(p[0] - (x.in - q.in)).toFixed(3) : p[0], p[1]]);
    }
    dragTip(ev, `ยาว ${clipDur(lead).toFixed(2)} วิ${s.at != null ? " · ดูดติด" : ""}`);
  }, () => saveAudio(`ตัด${side === "l" ? "หัว" : "ท้าย"} ${sel.length} คลิป`));
}

function dragFade(e, key) {
  const sel = [...S.aSel].map(clipById).filter(Boolean);
  const lead = clipById(e.target.closest(".aclip").dataset.c);
  const r = e.target.closest(".aclip").getBoundingClientRect();
  drag(e, ev => {
    const v = key === "fade_in" ? (ev.clientX - r.left) / pps() : (r.right - ev.clientX) / pps();
    const sec = Math.max(0, +v.toFixed(2));
    for (const x of sel) x[key] = Math.min(sec, clipDur(x));
    dragTip(ev, `${key === "fade_in" ? "เฟดเข้า" : "เฟดออก"} ${lead[key].toFixed(2)} วิ`);
  }, () => saveAudio(`${key === "fade_in" ? "เฟดเข้า" : "เฟดออก"} ${sel.length} คลิป`));
}

function dragKeyframe(e, c, k) {
  const el = e.target.closest(".aclip"), r = el.getBoundingClientRect();
  drag(e, ev => {
    const tt = Math.max(0, Math.min(clipDur(c), (ev.clientX - r.left) / pps()));
    const v = DB_TOP - Math.max(0, Math.min(r.height, ev.clientY - r.top)) / r.height * (DB_TOP - DB_BOTTOM) - c.gain;
    c.env[k] = [+tt.toFixed(3), Math.round(v * 2) / 2];
    dragTip(ev, `${fmtDb(c.env[k][1])} ที่ ${tt.toFixed(2)} วิ`);
  }, () => saveAudio("ปรับ keyframe"));
}

// drag on empty lane space: a box that selects every clip it touches (Ctrl/Shift adds)
function marquee(e) {
  const inner = $("tlInner"), ir = inner.getBoundingClientRect();
  const keep = e.ctrlKey || e.metaKey || e.shiftKey ? new Set(S.aSel) : new Set();
  const box = document.createElement("div");
  box.id = "tlMarquee"; inner.appendChild(box);
  const x0 = e.clientX - ir.left, y0 = e.clientY - ir.top;
  let moved = false;
  const move = ev => {
    const x1 = ev.clientX - ir.left, y1 = ev.clientY - ir.top;
    moved ||= Math.abs(x1 - x0) + Math.abs(y1 - y0) > 4;
    Object.assign(box.style, { left: Math.min(x0, x1) + "px", top: Math.min(y0, y1) + "px", width: Math.abs(x1 - x0) + "px", height: Math.abs(y1 - y0) + "px" });
    const br = box.getBoundingClientRect();
    S.aSel = new Set(keep);
    for (const c of $("audioLanes").querySelectorAll(".aclip")) {
      const cr = c.getBoundingClientRect();
      if (cr.right > br.left && cr.left < br.right && cr.bottom > br.top && cr.top < br.bottom) S.aSel.add(c.dataset.c);
    }
    for (const c of $("audioLanes").querySelectorAll(".aclip")) c.classList.toggle("sel", S.aSel.has(c.dataset.c));
  };
  const up = ev => {
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    box.remove();
    if (!moved) { S.aSel = keep; seek(timeAt(ev.clientX)); }  // a plain click moves the playhead
    renderTracks();
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

// ------------------------------------------------------------------ adding sound files
function pickAudioFile(trackId, at) {
  const inp = document.createElement("input");
  inp.type = "file"; inp.accept = "audio/*,.mp3,.wav,.m4a,.aac,.ogg,.flac,.opus"; inp.multiple = true;
  inp.onchange = () => addAudioFiles([...inp.files], trackId, at);
  inp.click();
}

async function addAudioFiles(files, trackId, at) {
  let t = at;
  for (const f of files) {
    status(`กำลังเพิ่มไฟล์เสียง ${f.name}…`, false);
    try {
      const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
      const r = await api(`/api/p/${S.slug}/audio-file`, { method: "POST", body: { name: f.name, data } });
      const c = { id: newId("c"), track: trackId, src: r.src, start: +Math.max(0, t).toFixed(3), in: 0, dur: null, gain: 0, fade_in: 0, fade_out: 0, env: [] };
      S.aPeaks[r.src] = null; delete S.aPeaks[r.src];
      S.audio.clips.push(c);
      S.aSel = new Set([c.id]);
      t += r.seconds;
      await saveAudio(`เพิ่มเสียง ${f.name}`);
      loadAllPeaks();
    } catch (e) { status(`เพิ่ม ${f.name} ไม่ได้: ${e.message}`, true); }
  }
}

// drop sound files from the computer onto a track (or below the tracks for a new one)
$("tlScroll").addEventListener("dragover", e => {
  if (!S.audio || !e.dataTransfer?.types?.includes("Files")) return;
  e.preventDefault();
  document.querySelectorAll(".lane.au.drop").forEach(l => l.classList.remove("drop"));
  laneTrackAt(e.clientY)?.classList.add("drop");
});
$("tlScroll").addEventListener("dragleave", () => document.querySelectorAll(".lane.au.drop").forEach(l => l.classList.remove("drop")));
$("tlScroll").addEventListener("drop", e => {
  if (!S.audio || !e.dataTransfer?.files?.length) return;
  e.preventDefault();
  document.querySelectorAll(".lane.au.drop").forEach(l => l.classList.remove("drop"));
  const files = [...e.dataTransfer.files].filter(f => /^audio\//.test(f.type) || /\.(mp3|wav|m4a|aac|ogg|flac|opus)$/i.test(f.name));
  if (!files.length) return status("วางได้เฉพาะไฟล์เสียง", true);
  const lane = laneTrackAt(e.clientY);
  const track = lane ? lane.dataset.t : addTrack().id;
  addAudioFiles(files, track, timeAt(e.clientX));
});

// ------------------------------------------------------------------ moving the playhead
// edit points: the start and end, every scene's start, every audio clip's two edges
function editPoints() {
  const pts = new Set([0, S.info.total, ...S.info.lines.map(l => l.start)]);
  for (const c of S.audio?.clips || []) { pts.add(+c.start.toFixed(3)); pts.add(+clipEnd(c).toFixed(3)); }
  return [...pts].filter(t => t >= 0 && t <= S.info.total).sort((a, b) => a - b);
}
function goEdit(dir) {
  if (!S.info) return;
  pause();
  const t = currentTime(), pts = editPoints();
  const to = dir > 0 ? pts.find(p => p > t + 0.02) : [...pts].reverse().find(p => p < t - 0.02);
  if (to != null) { seek(to); keepInView(to); }
}
const goStart = () => { if (!S.info) return; pause(); seek(0); keepInView(0); };
const goEnd = () => { if (!S.info) return; pause(); seek(S.info.total); keepInView(S.info.total); };
$("goStart").onclick = goStart;
$("goEnd").onclick = goEnd;
$("editPrev").onclick = () => goEdit(-1);
$("editNext").onclick = () => goEdit(1);
// split: the selected audio clips when there are any, else the sentence under the playhead
const splitHere = () => (S.aSel.size ? splitAudioAtPlayhead() : splitAtPlayhead());
$("tlSplit").onclick = splitHere;

// ------------------------------------------------------------------ keys
// on window, so they come before the preview's own keys (pick.js) for the same letters
window.addEventListener("keydown", e => {
  if (!S.slug || $("dialog").open || $("start").open || $("player").open || ["TEXTAREA", "INPUT", "SELECT"].includes(e.target.tagName)) return;
  const k = keyOf(e), ctrl = e.ctrlKey || e.metaKey;
  const stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
  if (ctrl && e.key === "ArrowLeft") { stop(); return goEdit(-1); }
  if (ctrl && e.key === "ArrowRight") { stop(); return goEdit(1); }
  if (e.key === "Home" && !S.pick) { stop(); return goStart(); }
  if (e.key === "End" && !S.pick) { stop(); return goEnd(); }
  if (!S.aSel.size || S.pick) return;
  if (e.key === "Delete" || e.key === "Backspace") { stop(); return deleteSelectedAudio(); }
  if (k === "s" && !ctrl && !e.altKey) { stop(); return splitAudioAtPlayhead(); }
  if (ctrl && k === "a") { stop(); S.aSel = new Set(S.audio.clips.map(c => c.id)); return renderTracks(); }
  if (e.key === "Escape") { stop(); S.aSel.clear(); renderTracks(); }
}, true);

$("snapBtn").onclick = () => {
  S.snap = !S.snap;
  localStorage.setItem("tlSnap", S.snap ? "1" : "0");
  $("snapBtn").classList.toggle("on", S.snap);
};
$("snapBtn").classList.toggle("on", S.snap);
