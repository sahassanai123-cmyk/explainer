// The live preview: building it, fitting the stage, tool strip, guides, full screen, the
// pop-out viewer, editing text on the picture, and playback (show, seek, play, pause).
// One of the Studio page's scripts (see index.html for the order); globals are shared.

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
  const was = S.playing;
  S.playing = false;
  $("audio").pause();
  if (was) rememberPreview();
  setPlayIcon(false);
  drawMarks();
}
