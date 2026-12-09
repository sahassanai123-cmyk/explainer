// The chat with Claude (runChat, resumeButton) and the new-clip form (createClip).
// One of the Studio page's scripts (see index.html for the order); globals are shared.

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
  const stick = atBottom($("msgs"));
  $("msgs").appendChild(d);
  // the user's own message always shows; the rest only while they are at the bottom
  followBottom($("msgs"), stick || kind === "user");
  return d;
}

// streams a Claude job's messages into a list, before the "working" line. When the list is the
// project chat and the user opens another project (which clears the chat), it stops following:
// the job keeps running on the server, and attachChat() picks it up again when they come back.
async function followJob(job, box, wait, slug = null) {
  let seen = 0;
  for (;;) {
    if (slug && (S.slug !== slug || !box.contains(wait))) return { ...job, detached: true };
    // scroll down only when there is something new and the reader has not scrolled up to read
    const stick = atBottom(box), fresh = job.log.slice(seen);
    for (const l of fresh) {
      const d = document.createElement("div");
      d.className = "msg " + (l.kind === "text" ? "ai" : l.kind);
      d.textContent = l.text;
      box.insertBefore(d, box.contains(wait) ? wait : null);
    }
    seen = job.log.length;
    if (fresh.length) followBottom(box, stick);
    if (job.done) return job;
    await new Promise(r => setTimeout(r, 1000));
    job = await pollJob(job.id);
  }
}
// one dropped request ("Failed to fetch": the server busy or the connection reset) must not end a
// long Claude job on the page: the job goes on in the server, so keep asking for up to 2 minutes
async function pollJob(id) {
  for (let k = 0; ; k++) {
    try { return await api(`/api/jobs/${id}?since=0`); }
    catch (e) {
      if (k >= 60 || !/fetch|network|Failed/i.test(e.message)) throw e;
      await new Promise(r => setTimeout(r, 2000));
    }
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
  const stick = atBottom(box);
  box.appendChild(d);
  followBottom(box, stick);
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
  ["town", "เมือง 3D"],
  ["viral", "ไวรัล"],
  ["editorial", "นิตยสาร"],
  ["documentary", "สารคดี"],
  ["explainer", "อธิบาย"],
];
const NF = { style: localStorage.getItem("newStyle") || "editorial", size: 0, ch: null };  // ch null: the style's default
// every channel the studio knows: each style's default plus every channel a clip has used, the same channel once
function knownChannels() {
  const defs = S.chanDefaults || {}, seen = new Map();
  for (const c of [...Object.values(defs), ...(S.projects || []).map(p => p.channel)])
    if (c && typeof c === "string" && !seen.has(chanKey(c))) seen.set(chanKey(c), c);
  return [...seen.values()];
}
function drawNewForm() {
  const defs = S.chanDefaults || {};
  // the clip's type (category): what kind of clip is made; the channel is a separate choice below
  $("ncStyle").innerHTML = NEW_STYLES.map(([k, n]) =>
    `<button type="button" data-s="${k}" class="${k === NF.style ? "on" : ""}"><b>${n}</b><i class="both">${k === "explainer" ? "ขนาดเดียว" : k === "viral" || k === "town" ? "9:16" : "9:16 + 16:9"}</i></button>`).join("");
  for (const b of $("ncStyle").children) b.onclick = () => {
    NF.style = b.dataset.s; NF.ch = null; NF.typing = false; localStorage.setItem("newStyle", NF.style); drawNewForm();
  };
  // the channel: a dropdown of the known channels, "ไม่ใส่ชื่อช่อง", or a new one typed in
  const chans = knownChannels(), def = defs[NF.style] || "";
  const ch = NF.ch ?? def;
  const custom = NF.typing || (NF.ch != null && NF.ch !== "" && !chans.some(c => chanKey(c) === chanKey(NF.ch)));
  const val = custom ? "__new" : ch === "" ? "__none" : chans.find(c => chanKey(c) === chanKey(ch)) || "__none";
  $("ncChan").innerHTML = chans.map(c => `<option value="${esc(c)}">${esc(c)}${chanKey(c) === chanKey(def) ? " (ค่าเริ่มต้น)" : ""}</option>`).join("")
    + `<option value="__none">ไม่ใส่ชื่อช่อง</option><option value="__new">+ ช่องใหม่…</option>`;
  $("ncChan").value = val;
  $("ncChan").onchange = () => {
    const v = $("ncChan").value;
    NF.typing = v === "__new";
    if (!NF.typing) NF.ch = v === "__none" ? "" : v;
    drawNewForm();
    if (NF.typing) $("ncCh").focus();
  };
  if (custom) NF.typing = true;
  $("ncCh").hidden = !NF.typing;
  if (custom && NF.ch) $("ncCh").value = NF.ch;
  $("ncCh").oninput = () => { NF.ch = $("ncCh").value.trim(); };
  $("ncSizeBox").hidden = NF.style !== "explainer";
  // a viral clip picks its own story when no topic is given, and is always at most 40 s
  $("ncTopic").placeholder = NF.style === "viral" ? "ว่างไว้ได้ หรือใส่หมวด เช่น สัตว์ ตลก"
    : NF.style === "town" ? "ในเมืองนี้... เช่น ในเมืองนี้ เงาฆ่าเจ้าของได้" : "หัวข้อ";
  $("ncLen").closest(".nField").hidden = NF.style === "viral";
  $("viralBatchBtn").hidden = NF.style !== "viral";
  $("ncSizes").innerHTML = PRESETS.map((p, k) =>
    `<button type="button" class="chip size${k === NF.size ? " on" : ""}" data-k="${k}" title="${p.use} · ${p.w}×${p.h}">${shapeOf(p.w, p.h, 16)}${p.name}</button>`).join("");
  for (const b of $("ncSizes").children) b.onclick = () => { NF.size = +b.dataset.k; drawNewForm(); };
  if (!$("ncLen").options.length) $("ncLen").innerHTML = `<option value="">ตามค่าเริ่มต้น</option>` + [30, 45, 60, 90, 120, 150, 180].map(v =>
    `<option value="${v}">${v < 60 ? v + " วินาที" : v % 60 ? `${Math.floor(v / 60)} นาที ${v % 60} วินาที` : `${v / 60} นาที`}</option>`).join("");
}
async function newClipFromForm() {
  if ($("newBtn").disabled) return;
  const style = NF.style;
  const topic = $("ncTopic").value.trim() || (style === "viral" ? "เลือกเรื่องไวรัลเอง หมวดไหนก็ได้ ที่ยังไม่เคยทำ" : "");
  if (!topic) { $("ncTopic").focus(); return status("ใส่หัวข้อคลิปก่อน", true, ""); }
  const defs = S.chanDefaults || {};
  const ch = NF.typing ? $("ncCh").value.trim() : (NF.ch ?? (defs[style] || ""));
  if (NF.typing && !ch) { $("ncCh").focus(); return status("ใส่ชื่อช่อง หรือเลือก \"ไม่ใส่ชื่อช่อง\"", true, ""); }
  // only a channel that differs from the style's default is sent; the engine fills in the default
  const chTag = ch === (defs[style] || "") ? "" : ch ? ` [ช่อง ${ch}]` : " [ไม่ใส่ชื่อช่อง]";
  const p = PRESETS[NF.size];
  await createClip(topic, style === "viral" ? "" : $("ncLen").value, p.w, p.h, style, chTag);
}
$("newBtn").onclick = newClipFromForm;

// "สร้าง 5 คลิปรวด" (viral only): the server makes the clips one after another, each with its cover
// and post text; this only shows the progress and refreshes the clip list as each one lands.
// The batch runs on the server, so closing the page does not stop it (the queue button shows it).
$("viralBatchBtn").onclick = async () => {
  const c = await api("/api/claude");
  if (!c.loggedIn) return status("ยังไม่ได้เชื่อมบัญชี Claude", true, "");
  const defs = S.chanDefaults || {};
  const ch = NF.typing ? $("ncCh").value.trim() : (NF.ch ?? (defs.viral || ""));
  const chTag = ch === (defs.viral || "") ? "" : ch ? ` [ช่อง ${ch}]` : " [ไม่ใส่ชื่อช่อง]";
  const topic = $("ncTopic").value.trim();
  const ok = await ask({ title: "สร้างคลิปไวรัล 5 คลิปรวด", icon: "sparkle",
    body: `<p>Claude จะเลือกเรื่อง${topic ? ` ในหมวด "${esc(topic)}"` : "ไวรัลเองทุกหมวด"} ที่ยังไม่เคยทำ แล้วสร้างทีละคลิปจนครบ 5 คลิป แต่ละคลิปทำปกและร่างข้อความโพสต์ให้ด้วย</p>
      <p class="fine">ยังไม่พากย์เสียงจริงและยังไม่ส่งออก ใช้เวลาประมาณคลิปละ 5-15 นาที ปิดหน้านี้ได้ งานยังทำต่อ (ดูได้ที่ปุ่มคิว)</p>`,
    actions: [{ label: "ยกเลิก" }, { label: "เริ่มสร้าง", primary: true, icon: "sparkle", value: true }] });
  if (!ok) return;
  try { followViralBatch(await api("/api/viral-batch", { method: "POST", body: { count: 5, topic, chTag } })); }
  catch (e) { status(e.message, true, ""); }
};
async function followViralBatch(job) {
  if (S.viralBatch === job.id) return;
  S.viralBatch = job.id;
  const log = $("createLog");
  log.hidden = false; log.innerHTML = "";
  const head = document.createElement("div");
  head.className = "msg thinking";
  log.appendChild(head);
  $("viralBatchBtn").disabled = $("newBtn").disabled = true;
  $("createStop").hidden = false;
  $("createStop").onclick = () => api(`/api/jobs/${job.id}/stop`, { method: "POST" });
  let next = 0;
  try {
    while (true) {
      const j = await api(`/api/jobs/${job.id}?since=${next}`);
      if (j.error) break;
      next = j.next;
      let landed = false;
      const stick = atBottom(log);
      for (const l of j.log) {
        if (l.kind === "step") { head.innerHTML = `<span class="spinner"></span>${esc(l.text)}`; continue; }
        const d = document.createElement("div");
        d.className = "msg" + (l.kind === "error" ? " error" : "");
        d.textContent = (l.kind === "clip" ? "✓ " : "") + l.text;
        log.insertBefore(d, head);
        landed ||= l.kind === "clip";
      }
      if (j.log.length) followBottom(log, stick);
      if (landed && $("start").open) { S.projects = await api("/api/projects"); drawProjects(); }
      if (j.done) {
        const made = j.result?.made?.length || 0;
        head.className = "msg"; head.textContent = `สร้างเสร็จ ${made}/${j.result?.count || 5} คลิป เปิดเช็กแต่ละคลิป แล้วพากย์และส่งออกได้เลย`;
        break;
      }
      await new Promise(r => setTimeout(r, 3000));
    }
  } finally {
    S.viralBatch = null;
    $("viralBatchBtn").disabled = $("newBtn").disabled = false;
    $("createStop").hidden = true;
  }
}
// a batch started earlier (or before a reload) shows its progress again on the start page
async function attachViralBatch() {
  const q = await api("/api/queue").catch(() => []);
  const j = q.find(x => x.kind === "viralbatch" && !x.done);
  if (j) followViralBatch(j);
}
$("ncTopic").addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); newClipFromForm(); } });
async function focusNewClip() {
  if (!$("start").open) return goHome("ncTopic");
  $("ncTopic").focus();
}

async function createClip(topic, len, w, h, style = "explainer", chTag = "", resume = null) {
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
    const size = style === "documentary" ? " [สไตล์ สารคดี]" : style === "editorial" ? " [สไตล์ นิตยสาร]" : style === "viral" ? " [สไตล์ ไวรัล]" : style === "town" ? " [สไตล์ เมือง3D]"
      : w === 1080 && h === 1920 ? "" : ` [ขนาด ${w}x${h}]`;
    const job = await api("/api/chat", { method: "POST", body: resume ? { slug: null, topic, resume, text: RESUME }
      : { slug: null, topic, text: topic + (len ? ` (ความยาว ${len} วินาที)` : "") + size + chTag } });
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
      // stopped before the script was written (a network drop, a usage limit): carry on in the same session
      const sid = done.result?.resume;
      if (sid) {
        d.textContent = "สร้างคลิปค้างไว้ก่อนเขียนบท (เช่น เน็ตหลุด) กดทำต่อได้ งานที่ทำไปแล้วไม่หาย";
        resumeButton(log, () => createClip(topic, len, w, h, style, chTag, sid));
      }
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
