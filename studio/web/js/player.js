// Watching a finished video inside the Studio, and picking up where it was left.
// One of the Studio page's scripts (see index.html for the order); globals are shared.
//
// Every video file remembers where it was stopped (localStorage "videoPos", by its path without
// the ?v= stamp, so a re-export keeps the place). Opening it again plays on from there; "เริ่มใหม่"
// goes back to 0. Watching to the end forgets the place, so the next open starts at the top.
// The editor's preview does the same per clip ("previewPos"), with its own restart button.

const POS_MAX = 300;  // remembered places, oldest dropped first
const posKey = url => String(url || "").split("?")[0];
function readPos(store) { try { return JSON.parse(localStorage.getItem(store) || "{}"); } catch { return {}; } }
function savePos(store, key, t, total) {
  const all = readPos(store);
  if (!key) return;
  // the very start or the last moments mean "nothing to resume"
  if (!(t > 1) || (total && t > total - 1.5)) delete all[key];
  else all[key] = { t: Math.round(t * 10) / 10, at: Date.now() };
  const keys = Object.keys(all);
  if (keys.length > POS_MAX) keys.sort((a, b) => all[a].at - all[b].at).slice(0, keys.length - POS_MAX).forEach(k => delete all[k]);
  localStorage.setItem(store, JSON.stringify(all));
}
const getPos = (store, key) => readPos(store)[key]?.t || 0;

// ---- the finished video: a player dialog of its own (it never takes over the ask() dialog)
function playVideo(url, title = "", others = []) {
  const d = $("player"), v = $("plVideo"), key = posKey(url);
  $("plTitle").textContent = title;
  $("plFiles").innerHTML = others.length > 1 ? others.map(o =>
    `<button type="button" class="ghost sm${posKey(o.url) === key ? " on" : ""}" data-url="${esc(o.url)}">${esc(o.label)}</button>`).join("") : "";
  for (const b of $("plFiles").children) b.onclick = () => { keep(); playVideo(b.dataset.url, title, others); };
  let from = getPos("videoPos", key);
  const keep = () => { if (v.dataset.key) savePos("videoPos", v.dataset.key, v.currentTime, v.duration); };
  v.dataset.key = key;
  v.src = url;
  $("plResume").textContent = from ? `เล่นต่อจาก ${fmt(from)}` : "";
  v.addEventListener("loadedmetadata", () => {
    if (from && from < v.duration - 1.5) v.currentTime = from;
    v.play().catch(() => {});
  }, { once: true });
  let last = 0;
  v.ontimeupdate = () => { if (Date.now() - last > 1000) { last = Date.now(); keep(); } };
  v.onpause = keep;
  v.onended = () => { savePos("videoPos", key, 0); $("plResume").textContent = ""; };
  $("plRestart").onclick = () => { from = 0; v.currentTime = 0; v.play().catch(() => {}); $("plResume").textContent = ""; };
  $("plClose").onclick = () => d.close();
  d.onclose = () => { keep(); v.pause(); v.removeAttribute("src"); v.load(); delete v.dataset.key; };
  if (!d.open) d.showModal();
}

// a clip's video from the start page: its finished files (both sizes for a two-size clip)
async function playClipVideo(slug) {
  const p = (S.projects || []).find(x => x.slug === slug) || {};
  const vids = p.videos || [];
  if (!vids.length) return status("คลิปนี้ยังไม่มีวิดีโอ", true, slug);
  playVideo(vids[0].url, p.topic || p.title || slug, vids);
}

// the editor's "ดูวิดีโอ" / "ดูร่าง" links open the player instead of a new browser tab
for (const id of ["mp4Link", "mp4Link2", "draftLink"]) {
  $(id).addEventListener("click", e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;  // still a link when asked for a tab
    e.preventDefault();
    const outs = ["mp4Link", "mp4Link2"].map($).filter(a => !a.hidden).map(a => ({ url: a.href, label: a.textContent.trim() }));
    playVideo($(id).href, S.slug || "", id === "draftLink" ? [] : outs);
  });
}

// ---- the editor's preview: each clip opens where it was left
function rememberPreview() {
  if (S.slug && S.info) savePos("previewPos", S.slug, currentTime(), S.info.total);
}
async function resumePreview() {
  const t = getPos("previewPos", S.slug);
  if (!t || !S.info) return;
  const a = $("audio");
  if (a.readyState < 1) await new Promise(r => a.addEventListener("loadedmetadata", r, { once: true }));
  seek(Math.min(t, S.info.total - 0.05));
  status(`เล่นต่อจาก ${fmt(t)} · กด "เริ่มใหม่" เพื่อดูจากต้น`, false);
}
$("restartBtn").onclick = () => { seek(0); savePos("previewPos", S.slug, 0); };
addEventListener("beforeunload", rememberPreview);
setInterval(() => { if (S.playing) rememberPreview(); }, 2000);
