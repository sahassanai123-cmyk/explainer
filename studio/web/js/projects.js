// Start page and projects: the clip list, renaming, opening a clip, loading its state.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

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
  attachViralBatch();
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
const STYLE_NAME = { explainer: "อธิบาย", documentary: "สารคดี", editorial: "นิตยสาร", viral: "ไวรัล" };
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
    // picking clips to post together (batch.js): only exported clips can be picked; the
    // number is the order they will be posted in
    const n = S.batch ? S.batch.indexOf(p.slug) + 1 : 0;
    const can = S.batchMode === "render" || p.mp4;
    const pickCls = !S.batch ? "" : !can ? " unpickable" : n ? " pickable picked" : " pickable";
    html += `<div class="pCard${pickCls}" role="button" tabindex="0" data-slug="${esc(p.slug)}" title="${S.batch ? (can ? "เลือก/ไม่เลือก" : "ยังไม่ส่งออก โพสต์ไม่ได้") : "เปิด"} ${esc(p.slug)}">
      <div class="pThumb" ${p.thumb ? `style="background-image:url('${esc(p.thumb)}')"` : ""}>${p.thumb ? "" : icon("film")}${S.batch && can ? `<i class="pPick">${n || ""}</i>` : ""}</div>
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
      if (S.batch) return batchToggle(c.dataset.slug);
      if (e.target.closest("button[data-r]")) return renameClip(c.dataset.slug);
      const b = e.target.closest("button[data-q]");
      if (b) return enqueue(c.dataset.slug, b.dataset.q);
      openProject(c.dataset.slug);
    };
    c.onkeydown = e => { if (e.key === "Enter") S.batch ? batchToggle(c.dataset.slug) : openProject(c.dataset.slug); };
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

$("homeBtn").onclick = goHome;
