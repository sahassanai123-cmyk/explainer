// Explainer Studio: bulk actions on the start page: export, voice or post several clips in one go.
//
// Each action turns the clip cards into a pick list; the progress window then follows every
// clip's job on its own (state, progress, log). Posting:
// "โพสต์หลายคลิป" turns the clip cards into a pick list (S.batch: slugs in the order picked, which
// is the order they are posted in). The batch dialog then shows every picked clip with its own
// draft text (editable, or drafted by Claude when missing) and where it goes, by the same defaults
// the single post dialog uses (postPicks: per clip and style). Times are optional: post now, or
// from a first time with a gap between clips. After a confirm, each clip goes to the server's
// post line (POST /api/p/<slug>/publish), which posts one clip after another.
// Loaded after app.js and uses its helpers (api, ask, esc, icon, status, postPicks, ...).
(() => {
  S.batch = null;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const pad2 = n => String(n).padStart(2, "0");
  const MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"];
  const MON_S = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."];
  const DAY_S = ["อา.", "จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส."];
  const shortWhen = d => `${DAY_S[d.getDay()]} ${d.getDate()} ${MON_S[d.getMonth()]} ${d.getFullYear() + 543} · ${pad2(d.getHours())}:${pad2(d.getMinutes())} น.`;
  // the time as publish.py wants it: local time with its UTC offset (2026-12-05T19:00:00+07:00)
  const isoAt = d => {
    const off = -d.getTimezoneOffset(), a = Math.abs(off);
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}:00`
      + `${off >= 0 ? "+" : "-"}${pad2(Math.trunc(a / 60))}:${pad2(a % 60)}`;
  };
  const GAPS = [[30, "30 นาที"], [60, "1 ชั่วโมง"], [120, "2 ชั่วโมง"], [180, "3 ชั่วโมง"], [360, "6 ชั่วโมง"], [720, "12 ชั่วโมง"], [1440, "1 วัน"], [2880, "2 วัน"]];
  const FB_MAX_AHEAD = 29 * 864e5;  // Facebook schedules up to 30 days ahead; keep a day to spare

  // ---- picking on the start page
  // S.batchMode: "render" (any clip, into the export queue), "voice" (clips whose real voice is not
  // up to date, into the voice queue) or "post" (exported clips only)
  const MODES = {
    render: { verb: "ส่งออก", pickHint: "เลือกคลิปที่จะส่งออก", icon: "export" },
    voice: { verb: "พากย์เสียง", pickHint: "เลือกคลิปที่จะพากย์เสียงจริง", icon: "mic" },
    post: { verb: "โพสต์", pickHint: "เลือกคลิปที่ส่งออกแล้ว", icon: "send" },
  };
  window.batchCan = p => S.batchMode === "post" ? !!p.mp4 : S.batchMode === "voice" ? !p.voiced : true;
  window.batchWhyNot = p => S.batchMode === "post" ? "ยังไม่ส่งออก โพสต์ไม่ได้" : S.batchMode === "voice" ? "เสียงจริงล่าสุดแล้ว" : "";
  function draw() {
    const on = !!S.batch, m = MODES[S.batchMode] || MODES.post;
    $("batchBar").hidden = !on;
    $("bulkBtns").hidden = on;
    $("projectGrid").classList.toggle("picking", on);
    if (on) {
      $("batchN").innerHTML = `<b>${m.verb}หลายคลิป</b> · ` + (S.batch.length ? `เลือกแล้ว ${S.batch.length} คลิป ทำตามลำดับที่เลือก` : m.pickHint);
      $("batchGo").disabled = !S.batch.length;
      $("batchGo").innerHTML = `${icon(m.icon)}<span>${m.verb} ${S.batch.length || ""} คลิป</span>`;
    }
    drawProjects();
  }
  window.batchToggle = slug => {
    const p = (S.projects || []).find(x => x.slug === slug);
    if (!p || !batchCan(p)) return;
    const i = S.batch.indexOf(slug);
    if (i >= 0) S.batch.splice(i, 1); else S.batch.push(slug);
    draw();
  };
  for (const b of $("bulkBtns").querySelectorAll("button[data-mode]")) b.onclick = () => { S.batch = []; S.batchMode = b.dataset.mode; draw(); };
  // every clip the filters show that this action can take
  $("batchAll").onclick = () => {
    const shown = new Set(S.shownSlugs || []);
    const can = (S.projects || []).filter(p => shown.has(p.slug) && batchCan(p)).map(p => p.slug);
    const all = can.every(s => S.batch.includes(s));
    S.batch = all ? [] : [...S.batch, ...can.filter(s => !S.batch.includes(s))];
    draw();
  };
  $("batchCancel").onclick = () => { S.batch = null; draw(); };
  $("batchGo").onclick = () => {
    const picked = S.batch.slice();
    return S.batchMode === "render" ? batchRender(picked) : S.batchMode === "voice" ? batchVoice(picked) : batchPostDialog(picked);
  };
  const title = slug => { const p = (S.projects || []).find(x => x.slug === slug) || {}; return p.topic || p.title || p.hook || slug; };

  // every picked clip into the export queue (one render at a time, in the order picked): the real
  // voice when it is up to date, else the free one, the same as a card's "ส่งออก" button
  async function batchRender(slugs) {
    const voiced = slugs.filter(s => (S.projects || []).find(p => p.slug === s)?.voiced).length;
    const ok = await ask({ title: `ส่งออก ${slugs.length} คลิป`, icon: "export",
      body: `<p>เข้าคิวทีละคลิปตามลำดับที่เลือก</p><p class="fine">เสียงจริง ${voiced} คลิป · เสียงฟรี ${slugs.length - voiced} คลิป (คลิปที่ยังไม่ได้พากย์เสียงจริง)</p>`,
      actions: [{ label: "ยกเลิก" }, { label: `ส่งออก ${slugs.length} คลิป`, primary: true, icon: "export", value: true }] });
    if (!ok) return;
    const runs = [];
    for (const slug of slugs) {
      try { runs.push({ slug, title: title(slug), job: await api(`/api/p/${slug}/render`, { method: "POST" }) }); }
      catch (e) { runs.push({ slug, title: title(slug), error: e.message }); }
    }
    S.batch = null; draw(); pollQueue();
    watchJobs("ส่งออก", runs, j => jobProgress(j, "กำลังส่งออก"));
  }

  // the real voice for every picked clip, one clip at a time (the server's voice line). Shows what
  // it costs first: ElevenLabs credits per clip, or Gemini's free daily quota.
  async function batchVoice(slugs) {
    let cost, st;
    try { [cost, st] = await Promise.all([api("/api/voice-cost?" + slugs.map(s => "slug=" + encodeURIComponent(s)).join("&")), api("/api/settings").catch(() => null)]); }
    catch (e) { return status(e.message, true, ""); }
    const todo = cost.filter(c => !c.error && !c.current);
    const skip = cost.filter(c => c.error || c.current);
    if (!todo.length) return status("คลิปที่เลือกมีเสียงจริงล่าสุดแล้วทั้งหมด", false, "");
    const total = todo.reduce((n, c) => n + c.elevenChars, 0);
    const left = st?.eleven?.usage?.left, cast = todo.some(c => c.cast);
    const last = localStorage.getItem("realVoice") === "gemini" && !cast ? "gemini" : "elevenlabs";
    const opt = (v, t, note) => `<label class="voicePick"><input type="radio" name="bVoice" value="${v}" ${v === last ? "checked" : ""}> <b>${t}</b><br><span class="fine">${note}</span></label>`;
    let provider = null;
    $("dialog").addEventListener("close", () => { provider = $("dialogBody").querySelector('input[name="bVoice"]:checked')?.value || null; }, { once: true });
    const ok = await ask({ title: `พากย์เสียงจริง ${todo.length} คลิป`, icon: "mic",
      body: opt("elevenlabs", "ElevenLabs", `รวมประมาณ <b>${total.toLocaleString()}</b> เครดิต`
          + (left != null ? ` · เหลือ ${left.toLocaleString()}${left < total ? ' <span class="warnTxt">ไม่พอ</span>' : ""}` : "")
          + (st?.eleven?.set ? "" : ' · <span class="warnTxt">ยังไม่ได้ใส่คีย์</span>'))
        + (cast ? `<p class="fine">มีคลิปหลายเสียง ใช้ Gemini ไม่ได้</p>` : opt("gemini", "Google Gemini", "ฟรีตามโควตารายวัน" + (st?.gemini?.set ? "" : ' · <span class="warnTxt">ยังไม่ได้ใส่คีย์</span>')))
        + `<ol class="bSure">${todo.map(c => `<li><b>${esc(title(c.slug))}</b><span class="fine">${c.elevenChars.toLocaleString()} ตัวอักษร</span></li>`).join("")}</ol>`
        + (skip.length ? `<p class="fine">ข้าม ${skip.length} คลิป (เสียงจริงล่าสุดแล้ว หรือไม่พบ)</p>` : ""),
      actions: [{ label: "ยกเลิก" }, { label: `พากย์ ${todo.length} คลิป`, primary: true, icon: "mic", value: true }] });
    if (!ok || !provider) return;
    if (!(provider === "gemini" ? st?.gemini?.set : st?.eleven?.set)) return status(`ยังไม่ได้ใส่คีย์ ${provider === "gemini" ? "Gemini" : "ElevenLabs"} (ตั้งค่า)`, true, "");
    localStorage.setItem("realVoice", provider);
    const runs = [];
    for (const c of todo) {
      try { runs.push({ slug: c.slug, title: title(c.slug), job: await api(`/api/p/${c.slug}/voice`, { method: "POST", body: { provider } }) }); }
      catch (e) { runs.push({ slug: c.slug, title: title(c.slug), error: e.message }); }
    }
    S.batch = null; draw(); pollQueue();
    watchJobs("พากย์เสียง", runs, j => j.queued ? `รอคิว${j.ahead ? ` (${j.ahead} คลิปก่อน)` : ""}` : `กำลังพากย์… ${j.log.slice(-1)[0]?.text || ""}`);
  }

  // One progress window for a bulk action: a row per clip with its state (waiting, working, done,
  // failed), its progress line, its own log (open the row) and a stop button. It can be closed:
  // the jobs go on in the server, and the queue button and the log keep following them.
  async function watchJobs(verb, runs, line, resultHtml = null) {
    const LOG_SHOW = 300;
    const stateOf = x => x.error ? ["bad", "ผิดพลาด"] : !x.job.done ? (x.job.queued ? ["wait", "รอคิว"] : ["run", "กำลังทำ"])
      : x.job.ok ? ["ok", "สำเร็จ"] : ["bad", "ไม่สำเร็จ"];
    const openLogs = new Set();
    const prog = () => runs.map((x, i) => {
      const [cls, word] = stateOf(x);
      const head = `<div class="bProgHead"><span class="bNum">${i + 1}</span><b>${esc(x.title || x.slug)}</b><span class="st ${cls}">${word}</span>`
        + (x.job && !x.job.done ? `<button type="button" class="ghost sm" data-stop="${x.job.id}">${icon("stop")}หยุด</button>` : "") + `</div>`;
      if (x.error) return `<div class="bProg bad">${head}<p class="fine warnTxt">${esc(x.error)}</p></div>`;
      const body = !x.job.done ? `<p class="fine">${cls === "run" ? '<span class="spinner"></span> ' : ""}${esc(line(x.job))}</p>`
        : resultHtml ? resultHtml(x.job) : x.job.ok ? "" : `<p class="fine warnTxt">${esc(x.job.log.slice(-1)[0]?.text || "ไม่สำเร็จ")}</p>`;
      const log = x.job.log.slice(-LOG_SHOW).map(l => `<div class="${l.kind === "error" ? "err" : ""}">${esc(l.text)}</div>`).join("");
      return `<div class="bProg ${cls}">${head}${body}<details class="bLog" data-id="${x.job.id}" ${openLogs.has(x.job.id) ? "open" : ""}><summary class="fine">ดู log (${x.job.log.length} บรรทัด)</summary><div class="bLogBox">${log}</div></details></div>`;
    }).join("");
    const draw = () => {
      const box = $("bProgList");
      if (!box) return;
      // keep each open log where the reader left it
      const scroll = new Map([...box.querySelectorAll(".bLog[open] .bLogBox")].map(b => [b.closest(".bLog").dataset.id, [b.scrollTop, atBottom(b)]]));
      box.innerHTML = prog();
      for (const d of box.querySelectorAll(".bLog")) {
        d.ontoggle = () => { d.open ? openLogs.add(d.dataset.id) : openLogs.delete(d.dataset.id); };
        const b = d.querySelector(".bLogBox"), sv = scroll.get(d.dataset.id);
        if (d.open) b.scrollTop = !sv || sv[1] ? b.scrollHeight : sv[0];
      }
      for (const b of box.querySelectorAll("[data-stop]")) b.onclick = () => api(`/api/jobs/${b.dataset.stop}/stop`, { method: "POST" });
      const done = runs.filter(x => x.error || x.job.done).length, ok = runs.filter(x => x.job?.ok).length;
      $("bProgSum").textContent = done < runs.length ? `เสร็จ ${done}/${runs.length} คลิป` : `สำเร็จ ${ok} · ไม่สำเร็จ ${runs.length - ok}`;
    };
    $("dialog").dataset.kind = "batch";
    let open = true;
    ask({ title: `${verb} ${runs.length} คลิป`, icon: "queue", body: `<div class="postDlg"><p class="fine" id="bProgSum"></p><div class="bProgList" id="bProgList"></div></div>`,
      actions: [{ label: "ปิด (งานยังทำต่อ)", primary: true }] }).then(() => { open = false; $("dialog").dataset.kind = ""; $("dialog").classList.remove("wide"); });
    $("dialog").classList.add("wide");
    draw();
    while (runs.some(x => x.job && !x.job.done)) {
      await sleep(1500);
      for (const x of runs.filter(x => x.job && !x.job.done)) {
        const j = await api(`/api/jobs/${x.job.id}?since=0`).catch(() => null);
        // a restarted server forgets its jobs: stop following instead of waiting forever
        x.job = j && !j.error ? j : { ...x.job, done: true, ok: false, log: [...(x.job.log || []), { kind: "error", text: "ติดตามงานไม่ได้ (เซิร์ฟเวอร์เริ่มใหม่?)" }] };
        if (x.job.done) status(x.job.ok ? `${verb}เสร็จแล้ว` : `${verb}ไม่สำเร็จ: ${x.job.log.slice(-1)[0]?.text || ""}`, !x.job.ok, x.slug);
      }
      if (open && $("dialog").dataset.kind === "batch") draw();
    }
    for (const x of runs.filter(x => x.error)) status(`${verb}ไม่ได้: ${x.error}`, true, x.slug);
    const allOk = runs.every(x => x.job?.ok);
    if (open && $("dialog").dataset.kind === "batch") {
      draw();
      $("dialogTitle").innerHTML = icon(allOk ? "check" : "alert") + esc(allOk ? `${verb}ครบ ${runs.length} คลิปแล้ว` : `${verb}ไม่ครบ`);
    }
    status(allOk ? `${verb}หลายคลิปเสร็จแล้ว (${runs.length} คลิป)` : `${verb}หลายคลิปไม่ครบ ดูรายคลิปในหน้าต่าง`, !allOk, "");
    if ($("start").open) { S.projects = await api("/api/projects").catch(() => S.projects); drawProjects(); }
  }

  // Claude's title/description/tags/caption for one clip (the same job as the post dialog's button)
  async function draftFor(slug) {
    let job = await api(`/api/p/${slug}/post-draft`, { method: "POST" });
    while (!job.done) { await sleep(1000); job = await api(`/api/jobs/${job.id}?since=0`); }
    const line = job.log.map(l => l.text).reverse().find(t => t.trim().startsWith("{"));
    if (!job.ok || !line) throw new Error(job.log.slice(-2).map(l => l.text).join(" ") || "ร่างไม่สำเร็จ");
    return JSON.parse(line);
  }

  // ---- the batch dialog
  async function batchPostDialog(slugs) {
    let info;
    try { info = await api("/api/publish/batch-info?" + slugs.map(s => "slug=" + encodeURIComponent(s)).join("&")); }
    catch (e) { return status(e.message, true); }
    const yt = info.youtube, fb = info.facebook;
    const proj = slug => (S.projects || []).find(p => p.slug === slug) || {};
    const clips = info.clips.map(c => {
      if (c.error || !(c.files || []).length) return { ...c, error: c.error || "ยังไม่มีไฟล์ MP4" };
      const picks = postPicks(c, yt, fb), pr = c.prefs || {}, d = c.draft || {}, p = proj(c.slug);
      const file = name => c.files.find(f => f.name === name);
      return { ...c, picks, d, ytF: file(picks.ytFile), fbF: file(picks.fbFile),
        title: d.title || p.topic || p.title || p.hook || c.slug,
        yt: pr.youtube !== false && !!yt.connected && picks.ytChans.length > 0,
        fb: pr.facebook !== false && !!fb.connected && picks.pages.length > 0 };
    });
    const first = clips.find(c => !c.error) || {};
    const seg = (name, opts, on) => `<div class="pSeg">${opts.map(([v, n]) =>
      `<label><input type="radio" name="${name}" value="${v}" ${v === on ? "checked" : ""}><span>${n}</span></label>`).join("")}</div>`;
    const opts = (list, on, id, name) => list.map(x => `<option value="${esc(x[id])}" ${x[id] === on ? "selected" : ""}>${esc(x[name])}</option>`).join("");
    const num = (a, b, on, fmt = String) => Array.from({ length: b - a + 1 }, (_, k) => a + k)
      .map(n => `<option value="${n}" ${n === on ? "selected" : ""}>${fmt(n)}</option>`).join("");
    const t0 = new Date(Date.now() + 90 * 60e3); t0.setMinutes(0, 0, 0);
    const y0 = new Date().getFullYear();
    const sizeTxt = f => `${isVert(f) ? "แนวตั้ง" : "แนวนอน"} ${Math.floor(f.seconds / 60)}:${pad2(Math.round(f.seconds % 60))}`;

    const row = (c, i) => c.error ? `<div class="bRow bad" data-i="${i}"><span class="bNum">${i + 1}</span>
        <div class="bMain"><b>${esc(proj(c.slug).topic || c.slug)}</b><p class="fine warnTxt">${esc(c.error)} · ข้ามคลิปนี้</p></div></div>`
      : `<div class="bRow" data-i="${i}">
        <span class="bNum">${i + 1}</span>
        <div class="bCoverBox">
          <div class="bCover ${isVert(c.fbF || c.ytF) ? "v" : "h"}"></div>
          <label class="pCheck fine"><input type="checkbox" class="bThumbOn" checked> แนบปก</label>
          <div class="bCoverActs"><button type="button" class="ghost pSm bCovAuto" title="ใช้ภาพจากฉากชื่อเป็นปกใหม่">${icon("sparkle")}ฉากชื่อ</button>
            <button type="button" class="ghost pSm bCovUp" title="เลือกรูปจากเครื่อง (JPG/PNG/WebP) ตัดให้พอดีขนาดคลิปเอง">${icon("folder")}รูปใหม่</button>
            <input type="file" class="bCovFile" accept="image/jpeg,image/png,image/webp" hidden></div>
        </div>
        <div class="bMain">
          <div class="bHead"><input class="bTitle" maxlength="100" value="${esc(c.title)}" placeholder="ชื่อคลิป (YouTube)" aria-label="ชื่อคลิป">
            <button type="button" class="ghost pSm bDraft" title="ให้ Claude ร่างชื่อ คำอธิบาย แท็ก และแคปชันของคลิปนี้">${icon("sparkle")}${c.draft ? "ร่างใหม่" : "ร่าง"}</button></div>
          <div class="bWhere">
            <label class="pCheck"><input type="checkbox" class="bYt" ${c.yt ? "checked" : ""} ${yt.connected ? "" : "disabled"}><em class="pTag yt">YouTube</em></label>
            ${yt.connected ? `<select class="bYtChan" aria-label="ช่อง YouTube">${opts(c.picks.ytChans, c.picks.ytChan, "id", "title")}</select>` : ""}
            <label class="pCheck"><input type="checkbox" class="bFb" ${c.fb ? "checked" : ""} ${fb.connected ? "" : "disabled"}><em class="pTag fb">Facebook</em></label>
            ${fb.connected ? `<select class="bFbPage" aria-label="เพจ Facebook">${opts(c.picks.pages, c.picks.page, "id", "name")}</select>` : ""}
          </div>
          <p class="fine bNote"></p><p class="fine warnTxt bWarn"></p>
          <details class="bText"><summary class="fine">ข้อความ${c.draft ? "" : ` <span class="warnTxt">ยังไม่มีร่าง</span>`}</summary>
            <div class="pField"><div class="pLab">คำอธิบาย <em class="pTag yt">YouTube</em></div><textarea class="bDesc" rows="3">${esc(c.d.description || "")}</textarea></div>
            <div class="pField"><div class="pLab">แท็ก <em class="pTag yt">YouTube</em></div><input class="bTags" placeholder="คั่นด้วยจุลภาค ," value="${esc((c.d.tags || []).join(", "))}"></div>
            <div class="pField"><div class="pLab">แคปชัน <em class="pTag fb">Facebook</em></div><textarea class="bCap" rows="2">${esc(c.d.fb_caption || "")}</textarea></div>
          </details>
        </div>
      </div>`;
    const missing = clips.filter(c => !c.error && !c.draft).length;
    const body = `<div class="postDlg batchDlg">
      <div class="bAll">
        <div class="pField"><div class="pLab">การมองเห็น <em class="pTag yt">YouTube</em></div>
          ${seg("bPriv", [["private", "ส่วนตัว"], ["unlisted", "ไม่แสดง"], ["public", "สาธารณะ"]], first.prefs?.privacy || "private")}</div>
        <div class="pField"><div class="pLab">ลงเป็น <em class="pTag fb">Facebook</em></div>
          ${seg("bKind", [["reel", "Reels"], ["video", "วิดีโอ"]], "reel")}</div>
        <div class="bAllSide">
          <label class="pCheck"><input type="checkbox" id="bThumb" checked> แนบปกทุกคลิป</label>
          <button type="button" id="bYtLogin" class="pDraftBtn" title="เลือกช่องในหน้าเข้าสู่ระบบของ Google: ช่องใหม่จะถูกเพิ่ม ช่องเดิมจะต่ออายุ">${icon("plus")}<span>เพิ่ม/เชื่อมช่อง YouTube</span></button>
          ${missing ? `<button type="button" class="pDraftBtn" id="bDraftAll">${icon("sparkle")}<span>ให้ Claude ร่างข้อความที่ยังไม่มี (${missing})</span></button>` : ""}
        </div>
      </div>
      <div class="bList">${clips.map(row).join("")}</div>
      <p class="fine">แอปยังไม่ผ่านการตรวจของ YouTube คลิปจะขึ้นเป็นส่วนตัวเสมอ · Reels ต้องเป็นไฟล์แนวตั้ง คลิปที่ไม่มีจะลงเป็นวิดีโอ</p>
      <section class="pWhen">
        <div class="pWhenHead">${icon("clock")}<b>เวลาโพสต์</b>${seg("bWhen", [["now", "โพสต์ทันที"], ["later", "ตั้งเวลา"]], "now")}</div>
        <div class="pWhenPick" id="bWhenPick" hidden>
          <div class="pDate"><select id="bDay" aria-label="วันที่">${num(1, 31, t0.getDate())}</select>
            <select id="bMon" aria-label="เดือน">${MONTHS.map((m, k) => `<option value="${k}" ${k === t0.getMonth() ? "selected" : ""}>${m}</option>`).join("")}</select>
            <select id="bYear" aria-label="ปี พ.ศ.">${num(y0, y0 + 1, t0.getFullYear(), y => "พ.ศ. " + (y + 543))}</select></div>
          <div class="pTime"><span>เวลา</span><select id="bHour" aria-label="ชั่วโมง">${num(0, 23, t0.getHours(), pad2)}</select><b>:</b>
            <select id="bMin" aria-label="นาที">${num(0, 11, 0, n => pad2(n * 5)).replace(/value="(\d+)"/g, (_, n) => `value="${n * 5}"`)}</select><span>น.</span></div>
          <div class="pTime"><span>คลิปถัดไปห่างกัน</span><select id="bGap" aria-label="ระยะห่างระหว่างคลิป">${GAPS.map(([m, n]) => `<option value="${m}" ${m === 1440 ? "selected" : ""}>${n}</option>`).join("")}</select></div>
          <p class="pWhenTxt" id="bWhenTxt"></p>
        </div>
      </section>
    </div>`;

    const root = () => $("dialogBody");
    const q = id => root().querySelector("#" + id);
    const radio = name => root().querySelector(`input[name="${name}"]:checked`)?.value;
    const rows = () => [...root().querySelectorAll(".bRow:not(.bad)")];
    const clipOf = r => clips[+r.dataset.i];
    const startAt = () => new Date(+q("bYear").value, +q("bMon").value, +q("bDay").value, +q("bHour").value, +q("bMin").value);
    // every going clip's time: the first time, then one gap later each, in list order
    const times = () => {
      const t = startAt(), gap = +q("bGap").value * 60e3;
      let k = 0;
      return new Map(rows().filter(r => r.querySelector(".bYt")?.checked || r.querySelector(".bFb")?.checked)
        .map(r => [r, new Date(t.getTime() + gap * k++)]));
    };
    // read every field as the dialog closes (registered before ask(), as in postDialog)
    let form = null;
    $("dialog").addEventListener("close", () => {
      const later = radio("bWhen") === "later", at = later ? times() : new Map();
      form = { priv: radio("bPriv"), kind: radio("bKind"), later,
        rows: rows().map(r => ({ clip: clipOf(r), at: at.get(r) || null, thumb: r.querySelector(".bThumbOn").checked,
          yt: !!r.querySelector(".bYt")?.checked, fb: !!r.querySelector(".bFb")?.checked,
          ytChan: r.querySelector(".bYtChan")?.value || null, page: r.querySelector(".bFbPage")?.value || null,
          title: r.querySelector(".bTitle").value.trim(), desc: r.querySelector(".bDesc").value,
          tags: r.querySelector(".bTags").value.split(",").map(s => s.trim()).filter(Boolean), cap: r.querySelector(".bCap").value })) };
    }, { once: true });
    const go = ask({ title: `โพสต์ ${slugs.length} คลิป`, icon: "export", body,
      actions: [{ label: "ยกเลิก" }, { label: "โพสต์", primary: true, icon: "export", value: true }] });
    $("dialog").classList.add("wide");

    // each clip's own cover: the one it has, or a new one (the name card, or a picture of the
    // user's) made for this clip only; both sizes of a two-size clip follow
    const coverUrl = (c, f) => {
      if (!f) return null;
      if (!c.covers) return f.cover;
      const size = (c.covers.length > 1 || c.covers[0]?.size) ? `${f.width}x${f.height}` : "";
      return c.covers.find(x => x.size === size)?.url || null;
    };
    const drawCover = r => {
      const c = clipOf(r), url = coverUrl(c, c.fbF || c.ytF), box = r.querySelector(".bCover");
      if (box.classList.contains("busy")) return;
      box.style.backgroundImage = url ? `url('${url}')` : "";
      box.innerHTML = url ? "" : `<span class="fine">ไม่มีปก</span>`;
      const on = r.querySelector(".bThumbOn");
      on.disabled = !url;
      if (!url) on.checked = false;
      if (c.ytF) c.ytF.cover = coverUrl(c, c.ytF);
      if (c.fbF) c.fbF.cover = coverUrl(c, c.fbF);
    };
    const newCover = async (r, { path, body }) => {
      const c = clipOf(r), box = r.querySelector(".bCover");
      box.classList.add("busy"); box.innerHTML = `<span class="spinner"></span>`;
      r.querySelectorAll(".bCoverActs button").forEach(b => { b.disabled = true; });
      try {
        c.covers = (await api(`/api/p/${c.slug}/${path}`, { method: "POST", body })).covers;
        r.querySelector(".bThumbOn").checked = true;
        c.coverErr = "";
      } catch (e) { c.coverErr = e.message; }
      box.classList.remove("busy");
      r.querySelectorAll(".bCoverActs button").forEach(b => { b.disabled = false; });
      sync();
    };
    // the line under each clip: which files go where, the cover, the time
    const sync = () => {
      const later = radio("bWhen") === "later", at = later ? times() : new Map();
      let going = 0, soon = false, far = false;
      for (const r of rows()) {
        const c = clipOf(r), y = r.querySelector(".bYt")?.checked, f = r.querySelector(".bFb")?.checked;
        const thumb = r.querySelector(".bThumbOn").checked;
        drawCover(r);
        // a YouTube channel that refused a cover before (not phone-verified): say so before posting
        const chan = (yt.channels || []).find(x => x.id === r.querySelector(".bYtChan")?.value);
        const ytBlocked = y && thumb && chan && chan.thumbs === false;
        r.classList.toggle("off", !y && !f);
        if (r.querySelector(".bYtChan")) r.querySelector(".bYtChan").disabled = !y;
        if (r.querySelector(".bFbPage")) r.querySelector(".bFbPage").disabled = !f;
        const reel = radio("bKind") === "reel" && reelOk(c.fbF);
        const bits = [];
        if (y) bits.push(`YouTube ${sizeTxt(c.ytF)}${thumb ? (c.ytF.cover ? " + ปก" : " (ไม่มีปก)") : ""}`);
        if (f) bits.push(`Facebook ${reel ? "Reels" : "วิดีโอ"} ${sizeTxt(c.fbF)}${thumb ? (c.fbF.cover ? " + ปก" : " (ไม่มีปก)") : ""}`);
        const when = at.get(r);
        if (when) {
          going++;
          soon ||= when <= new Date(Date.now() + 10 * 60e3);
          far ||= f && when > new Date(Date.now() + FB_MAX_AHEAD);
        } else if (y || f) going++;
        r.querySelector(".bNote").textContent = !y && !f ? "ไม่โพสต์คลิปนี้"
          : bits.join(" · ") + (when ? ` · ${shortWhen(when)}` : "");
        r.querySelector(".bWarn").textContent = c.coverErr ? `เปลี่ยนปกไม่สำเร็จ: ${c.coverErr}` : ytBlocked ? `ช่อง ${chan.title} ยังใส่ปก YouTube ไม่ได้ (ยืนยันเบอร์ที่ youtube.com/verify) จะลองให้อีกครั้ง ถ้าไม่ผ่าน คลิปยังขึ้นตามปกติแต่ไม่มีปก` : "";
      }
      q("bWhenPick").hidden = !later;
      if (later) {
        const dim = new Date(+q("bYear").value, +q("bMon").value + 1, 0).getDate();
        q("bDay").innerHTML = num(1, dim, Math.min(+q("bDay").value, dim));
        q("bWhenTxt").textContent = soon ? "เวลาแรกต้องช้ากว่าตอนนี้อย่างน้อย 10 นาที"
          : far ? "Facebook ตั้งเวลาได้ไม่เกิน 30 วัน ลดระยะห่างหรือเลื่อนเวลาแรก" : `เริ่ม ${thaiWhen(startAt())}`;
        q("bWhenTxt").classList.toggle("bad", soon || far);
      }
      const btn = $("dialogActions").querySelector("button.primary");
      btn.innerHTML = icon(later ? "clock" : "export") + (later ? `ตั้งเวลา ${going} คลิป` : `โพสต์ ${going} คลิป`);
      btn.disabled = !going;
    };
    const fill = (r, nd) => {
      r.querySelector(".bTitle").value = nd.title || r.querySelector(".bTitle").value;
      r.querySelector(".bDesc").value = nd.description || "";
      r.querySelector(".bTags").value = (nd.tags || []).join(", ");
      r.querySelector(".bCap").value = nd.fb_caption || "";
      r.querySelector(".bText summary").innerHTML = "ข้อความ";
    };
    const draftRow = async r => {
      const btn = r.querySelector(".bDraft"), c = clipOf(r);
      btn.disabled = true; btn.innerHTML = `<span class="spinner"></span>กำลังร่าง…`;
      try { const nd = await draftFor(c.slug); c.draft = c.d = nd; fill(r, nd); btn.innerHTML = `${icon("check")}ร่างแล้ว`; }
      catch (e) { btn.innerHTML = `${icon("alert")}ลองใหม่`; r.querySelector(".bNote").textContent = e.message; }
      btn.disabled = false;
    };
    for (const r of rows()) {
      r.querySelector(".bDraft").onclick = () => draftRow(r);
      for (const el of r.querySelectorAll("input[type=checkbox], select")) el.onchange = sync;
      r.querySelector(".bCovAuto").onclick = () => newCover(r, { method: "POST", path: "cover", body: { t: "auto" } });
      r.querySelector(".bCovUp").onclick = () => r.querySelector(".bCovFile").click();
      r.querySelector(".bCovFile").onchange = e => {
        const file = e.target.files[0];
        if (!file) return;
        const fr = new FileReader();
        fr.onload = () => newCover(r, { method: "POST", path: "cover-upload", body: { data: fr.result } });
        fr.readAsDataURL(file);
        e.target.value = "";
      };
    }
    q("bDraftAll")?.addEventListener("click", async () => {
      const b = q("bDraftAll");
      b.disabled = true;
      for (const r of rows().filter(r => !clipOf(r).draft)) await draftRow(r);  // one at a time: each runs Claude
      b.hidden = true;
    });
    root().querySelectorAll('input[name="bWhen"], input[name="bKind"]').forEach(el => { el.onchange = sync; });
    // a channel made after the last sign-in: sign in again and pick it on Google's page
    q("bYtLogin").onclick = async () => {
      try { await api("/api/publish/youtube-login", { method: "POST" }); status("เปิดหน้าเข้าสู่ระบบ Google ในเบราว์เซอร์แล้ว เลือกช่องที่จะเพิ่ม อนุญาตเสร็จแล้วปิดแล้วเปิดหน้าต่างโพสต์ใหม่"); }
      catch (e) { status(e.message, true); }
    };
    q("bThumb").onchange = () => { for (const r of rows()) r.querySelector(".bThumbOn").checked = q("bThumb").checked; sync(); };
    ["bDay", "bMon", "bYear", "bHour", "bMin", "bGap"].forEach(id => { q(id).onchange = sync; });
    sync();

    const ok = await go;
    $("dialog").classList.remove("wide");
    if (!ok || !form) return;
    const going = form.rows.filter(r => r.yt || r.fb);
    if (!going.length) return status("ยังไม่ได้เลือก YouTube หรือ Facebook ให้คลิปไหนเลย", true);
    const noTitle = going.find(r => r.yt && !r.title);
    if (noTitle) return status(`ใส่ชื่อคลิปก่อน: ${noTitle.clip.slug}`, true);
    if (form.later) {
      if (!(going[0].at > new Date(Date.now() + 10 * 60e3))) return status("เวลาโพสต์ต้องช้ากว่าตอนนี้อย่างน้อย 10 นาที", true);
      if (going.some(r => r.fb && r.at > new Date(Date.now() + FB_MAX_AHEAD))) return status("Facebook ตั้งเวลาได้ไม่เกิน 30 วัน", true);
    }
    const ytName = id => yt.channels?.find(c => c.id === id)?.title || yt.channel || "";
    const pageName = id => fb.pages?.find(p => p.id === id)?.name || "";
    const reelFor = r => form.kind === "reel" && reelOk(r.clip.fbF);
    const where = r => [r.yt && `YouTube (${ytName(r.ytChan)})`, r.fb && `Facebook ${reelFor(r) ? "Reels" : "วิดีโอ"} (${pageName(r.page)})`].filter(Boolean).join(" และ ");
    const sure = await ask({ title: `ยืนยันการโพสต์ ${going.length} คลิป`, icon: "export",
      body: `<ol class="bSure">${going.map(r => `<li><b>${esc(r.title || r.clip.slug)}</b><span class="fine">${esc(where(r))} · ${r.at ? esc(shortWhen(r.at)) : "ทันที"}</span></li>`).join("")}</ol>
        ${going.some(r => r.fb) && !form.later ? `<p class="fine">Facebook จะเผยแพร่ให้ทุกคนเห็นทันที</p>` : ""}
        <p class="fine">โพสต์ทีละคลิปตามลำดับ ปิดหน้าต่างได้ งานยังทำต่อ ดูได้ที่ปุ่มคิว</p>`,
      actions: [{ label: "ยกเลิก" }, { label: `ยืนยันโพสต์ ${going.length} คลิป`, primary: true, value: true }] });
    if (!sure) return;

    // hand every clip to the server's post line, in order; it posts them one after another
    const runs = [];
    for (const r of going) {
      const targets = [];
      if (r.yt) targets.push({ platform: "youtube", file: r.clip.picks.ytFile, privacy: form.priv, channel: r.ytChan, thumb: r.thumb });
      if (r.fb) targets.push({ platform: "facebook", file: r.clip.picks.fbFile, page: r.page, reel: reelFor(r), thumb: r.thumb });
      try {
        const job = await api(`/api/p/${r.clip.slug}/publish`, { method: "POST", body: {
          targets, title: r.title, desc: r.desc, tags: r.tags, fb_title: r.title, fb_desc: r.cap, publish_at: r.at ? isoAt(r.at) : null,
          prefs: { youtube: r.yt, facebook: r.fb, yt_channel: r.ytChan, page: r.page, privacy: form.priv } } });
        runs.push({ r, job });
      } catch (e) { runs.push({ r, error: e.message }); }
    }
    S.batch = null;
    draw();
    watchJobs("โพสต์", runs.map(({ r, job, error }) => ({ slug: r.clip.slug, title: r.title || r.clip.slug, job, error })), postJobLine,
      job => postJobResults(job).map(postResultHtml).join("") || (job.ok ? "" : `<p class="fine warnTxt">${esc(job.log.slice(-1)[0]?.text || "ไม่สำเร็จ")}</p>`));
  }

  window.batchPostDialog = batchPostDialog;
})();
