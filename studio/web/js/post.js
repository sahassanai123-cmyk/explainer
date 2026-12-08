// The post dialog: YouTube and Facebook.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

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
// Reels: vertical and at least 3 s. The API docs still say 90 s at most, but a 125 s Reel went
// through on 2026-12-04, so longer clips are allowed.
const isVert = f => f.height > f.width;
const reelOk = f => !!f && isVert(f) && f.seconds >= 3;
// Where a clip goes unless the user picks otherwise (the post dialog and the start page's batch
// post share this). Facebook: the page whose name is the clip's channel ("@BehindThePitch" is the
// page "Behind The Pitch"), else the one this style posted to last time, else the default.
// YouTube: the channel picked the same way, by a name match ("@BEHIND THE PITCH" is in "BEHIND
// THE PITCH STORY"). Files: vertical for Facebook, horizontal (when there is one) for YouTube.
function postPicks(clip, yt, fb) {
  const pr = clip.prefs || {}, files = clip.files || [];
  const pick = want => (files.find(f => (want === "v") === isVert(f)) || files[0])?.name;
  const norm = t => String(t || "").toLowerCase().replace(/[^a-z0-9฀-๿]/g, "");
  const pages = fb.connected ? fb.pages : [];
  const byChannel = pages.find(p => clip.channel && norm(p.name) === norm(clip.channel))?.id;
  const page = byChannel || (pages.some(p => p.id === pr.page) ? pr.page : fb.default);
  const ytChans = (yt.channels || (yt.channel_id ? [{ id: yt.channel_id, title: yt.channel }] : [])).filter(c => !c.error);
  const ytByName = ytChans.find(c => clip.channel && norm(c.title).startsWith(norm(clip.channel)))?.id;
  const ytChan = ytByName || (ytChans.some(c => c.id === pr.yt_channel) ? pr.yt_channel : (ytChans.find(c => c.id === yt.default) || ytChans[0])?.id);
  return { pages, page, ytChans, ytChan, fbFile: pick("v"), ytFile: pick(files.some(f => !isVert(f)) ? "h" : "v") };
}
// A running post job as one status line: waiting its turn (posts go out one at a time), or
// publish.py's last progress line ("YouTube: อัปโหลด 40%")
function postJobLine(job) {
  if (job.queued) return `รอคิวโพสต์${job.ahead ? ` (${job.ahead} งานก่อน)` : ""}`;
  const last = job.log.length ? job.log[job.log.length - 1].text : "";
  return last.startsWith("RESULT") || !last ? "กำลังโพสต์…" : `กำลังโพสต์… ${last}`;
}
// publish.py prints "RESULT {json}" per target
const postJobResults = job => job.log.map(l => l.text).filter(t => t.startsWith("RESULT ")).map(t => JSON.parse(t.slice(7)));
// One posted target as a line of the result dialog (single post and batch post).
function postResultHtml(r) {
  if (r.error) return `<p>✗ ${esc(r.platform)}: ${esc(r.error)}</p>`;
  const yt = r.platform === "youtube";
  // YouTube takes a custom thumbnail only from a phone-verified channel; Facebook's cover call
  // needs the Page token to carry pages_manage_engagement
  const hint = !/verif|permission|#200|403/i.test(r.thumbnail_error || "") ? ""
    : yt ? " (ช่องต้องยืนยันเบอร์โทรที่ youtube.com/verify)" : " (โทเค็นเพจต้องมีสิทธิ์ pages_manage_engagement: สร้างโทเค็นใหม่แล้วเชื่อม Facebook อีกครั้ง)";
  return `<p>✓ ${esc(yt ? "YouTube" : "Facebook " + (r.kind === "reel" ? "Reels" : "วิดีโอ"))}${r.page || r.channel ? " · " + esc(r.page || r.channel) : ""}${r.publish_at ? " · ตั้งเวลาแล้ว" : ""}${r.privacy ? " · " + esc(r.privacy) : ""}${r.thumbnail ? " · ใส่ปกแล้ว" : ""} <a href="${esc(r.url)}" target="_blank">เปิด</a></p>`
    + (r.thumbnail_error ? `<p class="fine warnTxt">ใส่ปกไม่สำเร็จ: ${esc(r.thumbnail_error)}${hint}</p>` : "");
}
async function postDialog() {
  pause();
  let info;
  try { info = await api(`/api/p/${S.slug}/publish`); } catch (e) { return status(e.message, true); }
  if (!info.files.length) return status("ส่งออก MP4 ก่อน แล้วค่อยโพสต์", true);
  const yt = info.youtube, fb = info.facebook, pr = info.prefs || {}, d = info.draft || {};
  const vert = isVert;
  const mmss = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
  const fileOpts = sel => info.files.map(f => `<option value="${esc(f.name)}" ${f.name === sel ? "selected" : ""}>${vert(f) ? "แนวตั้ง" : "แนวนอน"} · ${mmss(f.seconds)} นาที — ${esc(f.name)}</option>`).join("");
  const { pages, page, ytChans, ytChan, fbFile, ytFile } = postPicks(info, yt, fb);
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

  const noThumb = info.posts.filter(p => p.thumbnail_error && !p.thumbnail).length;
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
          ${field("ปก", `<div class="pCover" id="pFbCover"></div>`)}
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
      `<div class="fine">${p.error ? "✗" : "✓"} ${esc(p.platform)}${p.kind ? " " + esc(p.kind) : ""} · ${esc(p.channel || p.page || "")} · ${esc(p.file || "")}${p.at ? " · " + esc(shortStamp(new Date(p.at * 1000))) : ""}${p.publish_at ? " · ตั้งเวลา " + esc(shortStamp(new Date(p.publish_at))) : ""} ${p.url ? `· <a href="${esc(p.url)}" target="_blank">เปิด</a>` : `· ${esc(p.error || "")}`}${p.thumbnail_error && !p.thumbnail ? ` <span class="warnTxt">· ปกไม่ขึ้น</span>` : ""}</div>`).join("")}
      ${noThumb ? `<p class="fine"><button type="button" class="ghost pSm" id="pRetryThumbs">${icon("undo")}ลองใส่ปกอีกครั้ง (${noThumb} โพสต์)</button> <span id="pRetryMsg"></span></p>` : ""}</details>` : ""}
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
      ytChan: yt.connected ? q("pYtChan").value : null, thumb: !!q("pThumb")?.checked, fbThumb: !!q("pFbThumb")?.checked,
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
  // and as the Facebook cover, each in the size of the file that card posts. Both cards can
  // remake it, so a Facebook-only post does not need the YouTube card switched on.
  let covers = info.covers || [], coverBusy = false, coverErr = "";
  const playT = currentTime();
  const drawCover = () => {
    for (const [box, sel, id, who, note] of [
      ["pCover", "pYtFile", "pThumb", "YouTube", "ช่องต้องยืนยันเบอร์โทรก่อน YouTube ถึงรับปกเอง"],
      ["pFbCover", "pFbFile", "pFbThumb", "Facebook", "ใส่ให้หลังอัปโหลดเสร็จ ภาพเดียวกับปก YouTube ในขนาดของไฟล์นี้"]]) {
      const f = fileOf(q(sel).value), size = MULTI(info.style) ? `${f.width}x${f.height}` : "";
      const c = covers.find(c => c.size === size);
      const keep = q(id) ? q(id).checked : true;
      q(box).innerHTML = `<div class="pCoverImg ${f.height > f.width ? "v" : "h"}">${coverBusy ? `<span class="spinner"></span>`
          : c ? `<a href="${esc(c.url)}" target="_blank" title="เปิดดูขนาดเต็ม"><img src="${esc(c.url)}" alt=""></a>` : `<span class="fine">ยังไม่มีปก</span>`}</div>
        <div class="pCoverSide">
          <label class="pCheck"><input type="checkbox" id="${id}" ${keep ? "checked" : ""} ${c ? "" : "disabled"}> แนบเป็นปก ${who}</label>
          <button type="button" class="ghost pSm" id="${box}Auto" ${coverBusy ? "disabled" : ""}>${icon("sparkle")}ใช้ฉากชื่อเป็นปก</button>
          <button type="button" class="ghost pSm" id="${box}Here" ${coverBusy ? "disabled" : ""} title="เฟรมที่หัวอ่านอยู่ตอนเปิดหน้าต่างนี้">${icon("target")}ใช้เฟรมตรงหัวอ่าน (${playT.toFixed(1)} วิ)</button>
          <button type="button" class="ghost pSm" id="${box}Up" ${coverBusy ? "disabled" : ""} title="เลือกรูปจากเครื่อง (JPG/PNG/WebP) ตัดให้พอดีขนาดคลิปเอง">${icon("folder")}ใช้รูปจากเครื่อง</button>
          ${coverErr ? `<p class="fine warnTxt">${esc(coverErr)}</p>` : who === "YouTube" && ytNoThumb() ? `<p class="fine warnTxt">ช่องนี้ยังใส่ปกไม่ได้ ยืนยันเบอร์โทรที่ youtube.com/verify ก่อน (จะลองให้อีกครั้งตอนโพสต์)</p>` : `<p class="fine">${note}</p>`}
        </div>`;
      q(box + "Auto").onclick = () => makeCover("auto");
      q(box + "Here").onclick = () => makeCover(playT);
      q(box + "Up").onclick = () => pickCoverFile();
    }
  };
  // the picked YouTube channel refused a custom cover before (not phone-verified yet)
  const ytNoThumb = () => yt.connected && (yt.channels || []).find(c => c.id === q("pYtChan")?.value)?.thumbs === false;
  const pickCoverFile = () => {
    const inp = document.createElement("input");
    inp.type = "file"; inp.accept = "image/jpeg,image/png,image/webp";
    inp.onchange = () => {
      const file = inp.files[0];
      if (!file) return;
      const fr = new FileReader();
      fr.onload = () => makeCover(null, fr.result);
      fr.readAsDataURL(file);
    };
    inp.click();
  };
  const makeCover = async (t, image = null) => {
    coverBusy = true; coverErr = ""; drawCover();
    try { covers = (image ? await api(`/api/p/${S.slug}/cover-upload`, { method: "POST", body: { data: image } })
      : await api(`/api/p/${S.slug}/cover`, { method: "POST", body: t == null ? {} : { t } })).covers; }
    catch (e) { coverErr = e.message; }
    coverBusy = false;
    if ($("dialog").open && q("pCover")) drawCover();
  };
  q("pYtFile").addEventListener("change", drawCover);
  q("pYtChan")?.addEventListener("change", drawCover);
  q("pFbFile").addEventListener("change", drawCover);
  drawCover();
  if (!covers.length) makeCover();  // first time: make it from the name card

  const syncCount = () => { q("pTitleN").textContent = `${q("pTitle").value.length}/100`; };
  if (fb.connected) { q("pFbFile").onchange = syncFb; syncFb(); }
  q("pYt").onchange = q("pFb").onchange = syncOn; syncOn();
  $("dialogBody").querySelectorAll('input[name="pWhen"]').forEach(r => { r.onchange = syncWhen; });
  ["pDay", "pMon", "pYear", "pHour", "pMin"].forEach(id => { q(id).onchange = syncWhen; });
  syncWhen();
  q("pTitle").oninput = syncCount; syncCount();
  // posts whose cover did not go on (the channel was not verified then): try them again
  if (q("pRetryThumbs")) q("pRetryThumbs").onclick = async () => {
    const b = q("pRetryThumbs"), msg = q("pRetryMsg");
    b.disabled = true; msg.innerHTML = `<span class="spinner"></span>`;
    try {
      const { results } = await api(`/api/p/${S.slug}/retry-thumbs`, { method: "POST" });
      const ok = results.filter(r => r.ok).length;
      msg.innerHTML = results.map(r => r.ok ? `✓ ${esc(r.where || r.platform)} ใส่ปกแล้ว` : `<span class="warnTxt">✗ ${esc(r.where || r.platform)}: ${esc(r.error)}</span>`).join("<br>");
      status(ok === results.length ? `ใส่ปกเสร็จแล้ว ${ok} โพสต์` : `ใส่ปกไม่สำเร็จ ${results.length - ok} โพสต์`, ok !== results.length);
    } catch (e) { msg.innerHTML = `<span class="warnTxt">${esc(e.message)}</span>`; }
    b.disabled = false;
  };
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
      while (!job.done) { await new Promise(r => setTimeout(r, 1000)); job = await pollJob(job.id); }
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
  if (form.fb) targets.push({ platform: "facebook", file: form.fbFile, page: form.page, reel: form.kind === "reel", thumb: form.fbThumb });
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
      job = await pollJob(job.id);
      status(postJobLine(job));
    }
    $("statusStop").hidden = true;
    await ask({ title: job.ok ? "โพสต์แล้ว" : "โพสต์ไม่ครบ", icon: job.ok ? "check" : "alert",
      body: postJobResults(job).map(postResultHtml).join("") || `<p>${esc(job.log.slice(-3).map(l => l.text).join(" "))}</p>`,
      actions: [{ label: "ปิด", primary: true }] });
    status(job.ok ? "โพสต์เสร็จแล้ว" : "โพสต์ไม่ครบ ดูรายละเอียดในหน้าต่าง", !job.ok);
  } catch (e) { $("statusStop").hidden = true; status(e.message, true); }
}
$("postBtn").onclick = postDialog;
