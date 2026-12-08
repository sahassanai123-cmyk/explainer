// Explainer Studio page: script on the left, the real template as a live preview in the
// middle, chat with Claude on the right, timeline below.
//
// The page's code is split by area into the classic scripts under js/, loaded in order by
// index.html before this file; they share one global scope (no modules). This file wires the
// remaining buttons and starts the page, so it must stay last.

// ------------------------------------------------------------------ wiring
function setTab(name) {
  for (const b of document.querySelectorAll("#tabs button")) b.classList.toggle("on", b.dataset.tab === name);
  for (const t of document.querySelectorAll(".tab")) t.classList.toggle("on", t.id === "tab-" + name);
  if (name === "log") { $("logBadge").hidden = true; $("logBadge").textContent = ""; const l = $("logList"); l.scrollTop = l.scrollHeight; }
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
  if (!S.slug || $("dialog").open || $("start").open || $("player").open || ["TEXTAREA", "INPUT", "SELECT"].includes(e.target.tagName)) return;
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
