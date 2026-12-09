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

// ---- the recent clips: two-column cards (cover, type, channel, title, what is done), grouped by day.
// Filters combine: a period (today / this week / this month), a channel, a type (the clip's style,
// never a channel), a state (exported, scheduled, posted) and the search box. Kept across visits.
const STYLE_NAME = { explainer: "อธิบาย", documentary: "สารคดี", editorial: "นิตยสาร", viral: "ไวรัล", town: "เมือง 3D" };
const chanKey = c => String(c || "").toLowerCase().replace(/[^a-z0-9฀-๿]/g, "");
const PF = Object.assign({ period: "", chan: "", type: "", state: "" }, JSON.parse(localStorage.getItem("projFilters") || "{}"));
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

// delete a clip for good: its working folder goes; its exported videos stay in the library
// (<output_dir>/videos/<type>/), so a posted clip can be cleared and its video kept
async function deleteClip(slug) {
  const p = (S.projects || []).find(x => x.slug === slug) || {};
  const name = p.topic || p.title || p.hook || slug;
  const posted = (p.posts || []).length;
  const vids = (p.videos || []).length;
  const ok = await ask({ title: "ลบคลิปนี้ถาวร?", icon: "trash",
    body: `<p><b>${esc(name)}</b><br><small class="muted">${esc(slug)} · ${STYLE_NAME[p.style] || esc(p.style || "")}</small></p>
      <p>${posted ? `${icon("check")}โพสต์แล้ว ${posted} ที่` : `${icon("alert")}ยังไม่ได้โพสต์`}</p>
      <p>${vids ? `วิดีโอที่ส่งออกแล้ว ${vids} ไฟล์ <b>ยังเก็บไว้</b> ที่โฟลเดอร์ videos/${esc(p.style || "explainer")}`
                : `<b class="warnText">คลิปนี้ยังไม่มีวิดีโอที่ส่งออก ลบแล้วจะไม่เหลืออะไรเลย</b>`}</p>
      <p class="fine">บท เสียง ภาพ ไฟล์งาน และประวัติการแก้ทั้งหมดจะถูกลบ <b>ย้อนกลับไม่ได้</b></p>`,
    actions: [{ label: "ยกเลิก" }, { label: "ลบถาวร", primary: true, icon: "trash", value: true }] });
  if (!ok) return;
  try {
    const r = await api(`/api/p/${slug}/delete`, { method: "POST" });
    status(`ลบคลิป ${slug} แล้ว${r.kept.length ? ` · เก็บวิดีโอไว้ ${r.kept.length} ไฟล์ในคลัง` : ""}`, false, slug);
    if (S.slug === slug) { S.slug = null; S.state = null; S.info = null; $("crumb").hidden = true; $("projectTools").hidden = true; }
    S.projects = S.projects.filter(x => x.slug !== slug);
    drawProjects();
  } catch (e) { status(`ลบ ${slug} ไม่สำเร็จ: ${e.message}`, true, slug); }
}

const PERIODS = [["", "ทั้งหมด"], ["day", "วันนี้"], ["week", "สัปดาห์นี้"], ["month", "เดือนนี้"]];
const STATES = [["", "ทุกสถานะ"], ["new", "ยังไม่ส่งออก"], ["ready", "ส่งออกแล้ว ยังไม่โพสต์"], ["voice", "ยังไม่พากย์เสียงจริง"],
  ["scheduled", "ตั้งเวลาโพสต์ไว้"], ["published", "โพสต์แล้ว"]];
const MON_SHORT = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."];
// "8 ธ.ค. 22:51" (the year only when it is not this year)
function shortStamp(d) {
  const p = n => String(n).padStart(2, "0");
  return `${d.getDate()} ${MON_SHORT[d.getMonth()]}${d.getFullYear() !== new Date().getFullYear() ? " " + (d.getFullYear() + 543) : ""} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
// a post is scheduled while its publish time is still ahead; after that (or with none) it is published
function postState(x) {
  const at = x.publish_at ? new Date(x.publish_at) : null;
  return at && at > new Date() ? { scheduled: true, when: at } : { scheduled: false, when: at || new Date((x.at || 0) * 1000) };
}
function periodStart(period) {
  const d = new Date(); d.setHours(0, 0, 0, 0);
  if (period === "week") d.setDate(d.getDate() - ((d.getDay() + 6) % 7));  // the week starts on Monday
  if (period === "month") d.setDate(1);
  return period ? d.getTime() / 1000 : 0;
}
function clipStates(p) {
  const ps = (p.posts || []).map(postState);
  return { scheduled: ps.some(x => x.scheduled), published: ps.some(x => !x.scheduled) };
}
function drawProjects() {
  const all = S.projects || [];
  const q = $("projSearch").value.trim().toLowerCase();
  localStorage.setItem("projFilters", JSON.stringify(PF));
  // channel and type lists: only what the clips have, with counts
  const chans = new Map(), types = new Map();
  for (const p of all) {
    const k = chanKey(p.channel) || "-";
    const c = chans.get(k) || { name: p.channel || "ไม่มีช่อง", n: 0 }; c.n++; chans.set(k, c);
    types.set(p.style, (types.get(p.style) || 0) + 1);
  }
  if (PF.chan && !chans.has(PF.chan)) PF.chan = "";
  if (PF.type && !types.has(PF.type)) PF.type = "";
  $("fPeriod").innerHTML = PERIODS.map(([v, n]) => `<label><input type="radio" name="fPeriod" value="${v}" ${v === PF.period ? "checked" : ""}><span>${n}</span></label>`).join("");
  for (const r of $("fPeriod").querySelectorAll("input")) r.onchange = () => { PF.period = r.value; drawProjects(); };
  $("fChan").innerHTML = `<option value="">ทุกช่อง</option>` + [...chans].sort((a, b) => b[1].n - a[1].n)
    .map(([k, c]) => `<option value="${esc(k)}">${esc(c.name)} (${c.n})</option>`).join("");
  $("fType").innerHTML = `<option value="">ทุกประเภท</option>` + [...types].sort((a, b) => b[1] - a[1])
    .map(([t, n]) => `<option value="${esc(t)}">${STYLE_NAME[t] || esc(t)} (${n})</option>`).join("");
  $("fState").innerHTML = STATES.map(([v, n]) => `<option value="${v}">${n}</option>`).join("");
  $("fChan").value = PF.chan; $("fType").value = PF.type; $("fState").value = PF.state;
  $("fChan").onchange = () => { PF.chan = $("fChan").value; drawProjects(); };
  $("fType").onchange = () => { PF.type = $("fType").value; drawProjects(); };
  $("fState").onchange = () => { PF.state = $("fState").value; drawProjects(); };
  const any = PF.period || PF.chan || PF.type || PF.state;
  $("fReset").hidden = !any;
  $("fReset").onclick = () => { Object.assign(PF, { period: "", chan: "", type: "", state: "" }); drawProjects(); };

  const since = periodStart(PF.period);
  const list = all.filter(p => {
    if (since && p.modified < since) return false;
    if (PF.chan && (chanKey(p.channel) || "-") !== PF.chan) return false;
    if (PF.type && p.style !== PF.type) return false;
    if (PF.state) {
      const st = clipStates(p);
      if (PF.state === "new" && p.mp4) return false;
      if (PF.state === "ready" && (!p.mp4 || (p.posts || []).length)) return false;
      if (PF.state === "voice" && p.voiced) return false;
      if (PF.state === "scheduled" && !st.scheduled) return false;
      if (PF.state === "published" && !st.published) return false;
    }
    return !q || [p.slug, p.topic, p.title, p.hook].some(t => String(t || "").toLowerCase().includes(q));
  });
  S.shownSlugs = list.map(p => p.slug);
  $("fCount").textContent = list.length === all.length ? "" : `${list.length} จาก ${all.length} คลิป`;
  const day = t => { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); return d; };
  const today = day(Date.now() / 1000);
  const group = t => { const n = Math.round((today - day(t)) / 864e5); return n <= 0 ? "วันนี้" : n === 1 ? "เมื่อวาน" : n < 7 ? "7 วันที่ผ่านมา" : "ก่อนหน้านั้น"; };
  const when = t => { const d = new Date(t * 1000), n = Math.round((today - day(t)) / 864e5);
    return n <= 0 ? `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")} น.` : n === 1 ? "เมื่อวาน" : `${n} วันก่อน`; };
  let html = "", last = "";
  for (const p of list) {
    const g = group(p.modified);
    if (g !== last) { html += `<h3 class="pGroup">${g}</h3>`; last = g; }
    // each post with its real time: when it went up, or when it is set to go public
    const posts = (p.posts || []).map(x => {
      const s = postState(x), yt = x.platform === "youtube", where = x.channel || x.page || "";
      const name = yt ? "YouTube" : x.kind === "reel" ? "FB Reels" : "Facebook";
      return `<a class="bdg ${yt ? "yt" : "fb"}${s.scheduled ? " sched" : ""}" href="${esc(x.url)}" target="_blank" title="${esc(where)}${x.privacy ? " · " + esc(x.privacy) : ""}">`
        + `${icon(s.scheduled ? "clock" : "check")}${name} · ${s.scheduled ? "ตั้งเวลา" : "โพสต์"} ${shortStamp(s.when)}</a>`;
    });
    const badges = [
      p.mp4 ? `<i class="bdg vid">${icon("film")}วิดีโอ</i>` : `<i class="bdg none">ยังไม่ส่งออก</i>`,
      ...(p.voiced ? [`<i class="bdg vo">${icon("mic")}เสียงจริง</i>`] : []),
      ...posts,
      ...(p.mp4 && !posts.length ? [`<i class="bdg none">ยังไม่โพสต์</i>`] : []),
      ...(p.thumb_errors ? [`<i class="bdg warn" title="ใส่ปกไม่สำเร็จ ${p.thumb_errors} โพสต์ เปิดคลิปแล้วกดโพสต์เพื่อลองใหม่">${icon("alert")}ปกไม่ขึ้น</i>`] : []),
    ].join("");
    // picking clips for a bulk action (batch.js): the number is the order they run in
    const n = S.batch ? S.batch.indexOf(p.slug) + 1 : 0;
    const can = S.batch ? batchCan(p) : true;
    const pickCls = !S.batch ? "" : !can ? " unpickable" : n ? " pickable picked" : " pickable";
    html += `<div class="pCard${pickCls}" role="button" tabindex="0" data-slug="${esc(p.slug)}" title="${S.batch ? (can ? "เลือก/ไม่เลือก" : esc(batchWhyNot(p))) : "เปิด"} ${esc(p.slug)}">
      <div class="pThumb" ${p.thumb ? `style="background-image:url('${esc(p.thumb)}')"` : ""}>${p.thumb ? "" : icon("film")}${S.batch && can ? `<i class="pPick">${n || ""}</i>` : ""}${!S.batch && p.mp4 ? `<button type="button" class="pPlay" data-play="1" title="เล่นวิดีโอ (ต่อจากที่ดูค้าง)">${icon("play")}</button>` : ""}</div>
      <div class="pInfo">
        <div class="pTop"><span class="sTag ${esc(p.style)}">${STYLE_NAME[p.style] || esc(p.style)}</span><span class="pCh">${esc(p.channel || "")}</span><span class="pWhen">${when(p.modified)}</span></div>
        <b class="pTitle"${p.topic && p.title ? ` title="ชื่อโพสต์: ${esc(p.title)}"` : ""}>${esc(p.topic || p.title || p.hook || p.slug)}</b>
        <small class="pSlug">${esc(p.slug)} · ${p.lines} ฉาก${p.seconds ? ` · ${fmt(p.seconds)}` : ""}</small>
        <div class="pFoot"><span class="pBadges">${badges}</span>
          <span class="acts"><button type="button" class="ghost" data-r="1" title="เปลี่ยนชื่อคลิป">${icon("text")}</button><button type="button" class="ghost" data-q="draft" title="ส่งออกร่างเข้าคิว">${icon("draft")}ร่าง</button><button type="button" class="ghost" data-q="render" title="ส่งออกเข้าคิว">${icon("export")}ส่งออก</button><button type="button" class="ghost del" data-del="1" title="ลบคลิปนี้ (วิดีโอที่ส่งออกแล้วยังเก็บไว้ในคลัง)">${icon("trash")}</button></span></div>
      </div>
    </div>`;
  }
  $("projectGrid").innerHTML = html || `<p class="muted">${q || any ? "ไม่พบคลิปที่ตรงกัน" : "ยังไม่มีคลิป"}</p>`;
  for (const c of $("projectGrid").querySelectorAll(".pCard")) {
    c.onclick = e => {
      if (e.target.closest("a")) return;  // a post badge opens the post
      if (S.batch) return batchToggle(c.dataset.slug);
      if (e.target.closest("button[data-r]")) return renameClip(c.dataset.slug);
      if (e.target.closest("button[data-del]")) return deleteClip(c.dataset.slug);
      if (e.target.closest("button[data-play]")) return playClipVideo(c.dataset.slug);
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
  rememberPreview();  // the clip being left keeps its place
  // and its playhead must not carry over to the next clip (that one opens at its own place)
  pause();
  if (S.slug !== slug) { try { $("audio").currentTime = 0; } catch {} }
  S.slug = slug; S.cur = 0; S.layout = []; S.pick = null; S.thumbs = null;
  S.audio = null; S.aSel.clear(); S.aPeaks = {};
  if ($("start").open) $("start").close();
  $("crumb").hidden = false; $("projectTools").hidden = false;
  $("projectName").textContent = slug;
  pause();
  $("msgs").innerHTML = "";
  // a chat job belongs to its project: leaving the project hands the stop button back
  S.chatJob = null; setSendStop(false);
  await loadState();
  attachChat().catch(() => {});
  renderScenes();
  fitStage();
  await refreshPreview();
  await resumePreview();
}

async function loadState() {
  S.state = await api(`/api/p/${S.slug}`);
  S.stamp = S.state.stamp;
  renderTop(); renderFacts(); renderIssues();
}

$("homeBtn").onclick = goHome;
