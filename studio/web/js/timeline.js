// The timeline: lanes edited in place, the context menu, scene operations, saving typed edits,
// zoom, drawing the lanes and the waveform.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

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
