// Top bar voice and export buttons, the export queue and running jobs.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ top bar: voice and export
function renderTop() {
  if (!S.state) return;
  const rv = S.state.realVoice;
  const silent = S.info ? S.info.lines.filter(l => l.silent).length : 0;
  const pill = $("voicePill");
  if (S.info?.voice === "real") { pill.className = "pill real"; pill.textContent = "เสียงจริง"; }
  else { pill.className = "pill preview"; pill.textContent = silent ? `เสียงพรีวิว (ฟรี) · ${silent} ฉากยังเงียบ` : "เสียงพรีวิว (ฟรี)"; }
  $("voiceBtn").querySelector("span").textContent = rv.current ? "เสียงจริงล่าสุดแล้ว" : "พากย์เสียงจริง";
  $("voiceBtn").disabled = rv.current;
  const outs = MULTI(S.state.style) ? (S.state.outputs || []).filter(o => o.url)
    : S.state.mp4 ? [{ url: S.state.mp4 }] : [];
  ["mp4Link", "mp4Link2"].forEach((id, k) => {
    const o = outs[k];
    $(id).hidden = !o;
    if (!o) return;
    $(id).href = o.url;
    $(id).querySelector("span").textContent = o.size ? `ดูวิดีโอ ${sizeName(o.size)}` : "ดูวิดีโอ";
  });
  $("draftLink").hidden = !S.state.draft;
  if (S.state.draft) $("draftLink").href = S.state.draft;
  $("postBtn").hidden = !outs.length;
}

// "วันนี้ใช้ไป 4/10" for the Gemini quota (resets at midnight Pacific time)
function geminiUsage(u) {
  const at = new Date(u.resets * 1000).toLocaleTimeString("th-TH", { hour: "2-digit", minute: "2-digit" });
  return `<span style="color:${u.out ? "var(--warn)" : "var(--muted)"}">วันนี้ใช้ไป <b>${u.used}/${u.limit}</b>${u.out ? " หมดแล้ว" : ""} (รีเซ็ต ${at} น.)</span>`;
}

$("voiceBtn").onclick = async () => {
  const rv = S.state.realVoice;
  const st = await api("/api/settings").catch(() => null);
  const el = st?.eleven, gm = st?.gemini;
  const left = el?.usage?.left;
  const enough = left == null || left >= rv.elevenChars;
  const last = localStorage.getItem("realVoice") || rv.provider;
  const pick = rv.cast ? "elevenlabs" : last === "gemini" ? "gemini" : "elevenlabs";
  const opt = (v, title, note) => `<label class="voicePick"><input type="radio" name="realVoice" value="${v}" ${pick === v ? "checked" : ""}> <b>${title}</b><br><span class="fine">${note}</span></label>`;
  const provider = await ask({
    title: "พากย์เสียงจริง", icon: "mic",
    body: `<p>ใช้เสียงไหน</p>`
      + opt("elevenlabs", "ElevenLabs", `เสียง ${esc(st?.voice?.name || "")} ประมาณ <b>${rv.elevenChars.toLocaleString()}</b> เครดิต`
        + (left != null ? ` · <span style="color:${enough ? "var(--muted)" : "var(--warn)"}">เหลือ ${left.toLocaleString()}${enough ? "" : " ไม่พอ"}</span>` : "")
        + (el?.set ? "" : " · <span style=\"color:var(--warn)\">ยังไม่ได้ใส่คีย์</span>"))
      + (rv.cast ? `<p class="fine">Gemini อ่านได้แค่ผู้บรรยายคนเดียว คลิปนี้มีหลายเสียง</p>`
        : opt("gemini", "Google Gemini", `เสียง ${esc(st?.preview?.voice || "")} อ่านทั้งบทในครั้งเดียว ฟรีตามโควตารายวัน`
          + (gm?.usage ? ` · ${geminiUsage(gm.usage)}` : "")
          + (gm?.set ? "" : " · <span style=\"color:var(--warn)\">ยังไม่ได้ใส่คีย์</span>"))),
    actions: [{ label: "ยกเลิก" }, { label: "พากย์เลย", primary: true, icon: "mic", value: true }],
  }) && ($("dialogBody").querySelector('input[name="realVoice"]:checked')?.value || "elevenlabs");
  if (!provider) return;
  if (!(provider === "gemini" ? gm?.set : el?.set)) {
    if (await ask({ title: `ยังไม่ได้ใส่คีย์ ${provider === "gemini" ? "Google AI Studio" : "ElevenLabs"}`, icon: "key",
      body: "<p>ต้องใส่ API key ก่อนพากย์เสียงจริง</p>",
      actions: [{ label: "ยกเลิก" }, { label: "ไปที่ตั้งค่า", primary: true, value: true }] })) openSettings();
    return;
  }
  localStorage.setItem("realVoice", provider);
  runJob("voice", `กำลังพากย์เสียงจริง (${provider === "gemini" ? "Gemini" : "ElevenLabs"})…`, "พากย์เสร็จแล้ว", { provider });
};
// export with the real voice (ElevenLabs, made with "พากย์เสียงจริง") or the free preview voice
$("renderBtn").onclick = async () => {
  const real = S.state.realVoice.current;
  const freeName = S.info?.voice === "real" ? "เสียงฟรี" : "เสียงที่ได้ยินในพรีวิวตอนนี้";
  // a documentary or editorial clip has several sizes; each one is a full render of its own
  const sizes = MULTI(S.info?.style) ? S.info.formats || [] : [];
  const picked = JSON.parse(localStorage.getItem("exportSizes") || "null");
  const sizeBox = sizes.length > 1 ? `<p>ขนาด <span class="fine">(แต่ละขนาดเรนเดอร์แยกกัน เลือกขนาดเดียวเร็วกว่าเกือบครึ่ง)</span></p>
      <p class="sizePick">${sizes.map(z => `<label><input type="checkbox" data-size="${z}" ${!picked || picked.includes(z) ? "checked" : ""}> ${sizeName(z)} <span class="fine">${z.replace("x", "×")}</span></label>`).join("")}</p>` : "";
  const voice = await ask({
    title: "ส่งออก MP4", icon: "export",
    body: sizeBox + `<p>ใช้เสียงไหน</p>
      <p class="fine"><b>เสียงจริง</b>: เสียง ${S.state.realVoice.provider === "gemini" ? "Gemini" : "ElevenLabs"} ${real ? "ที่พากย์ไว้แล้ว" : "(ยังไม่ได้พากย์ หรือบทเปลี่ยนหลังพากย์ กด \"พากย์เสียงจริง\" ก่อน)"}</p>
      <p class="fine"><b>เสียงฟรี</b>: ${freeName} (Edge) ไม่ใช้เครดิต ได้ไฟล์ขนาดเต็มเหมือนกัน</p>`,
    actions: [{ label: "ยกเลิก" }, { label: "เสียงฟรี", icon: "wave", value: "free", primary: !real },
              ...(real ? [{ label: "เสียงจริง", icon: "mic", value: "real", primary: true }] : [])],
  });
  if (!voice) return;
  let chosen = [];
  if (sizeBox) {
    chosen = [...$("dialogBody").querySelectorAll("[data-size]:checked")].map(c => c.dataset.size);
    if (!chosen.length) return status("ยังไม่ได้เลือกขนาดที่จะส่งออก", true);
    localStorage.setItem("exportSizes", JSON.stringify(chosen));
  }
  const what = chosen.length ? chosen.map(sizeName).join(" + ") : "MP4";
  runJob("render", `กำลังส่งออก`, `ส่งออก ${what} เสร็จแล้ว (${voice === "real" ? "เสียงจริง" : "เสียงฟรี"})`,
         { voice, ...(chosen.length ? { sizes: chosen } : {}) });
};
$("draftBtn").onclick = () => runJob("draft", "กำลังส่งออกร่าง", "ส่งออกร่างเสร็จแล้ว");

// ------------------------------------------------------------------ export queue
async function enqueue(slug, kind) {
  try {
    await api(`/api/p/${slug}/${kind}`, { method: "POST" });
    status(`เพิ่ม${kind === "draft" ? "ร่าง" : "การส่งออก"}เข้าคิวแล้ว`, false, slug);
    pollQueue();
  } catch (e) { status(e.message, true); }
}

async function pollQueue() {
  try {
    const q = await api("/api/queue");
    const active = q.filter(j => !j.done).length;
    $("queueCount").hidden = !active;
    $("queueCount").textContent = active;
    S.queue = q;
    if ($("dialog").open && $("dialog").dataset.kind === "queue") drawQueue();
  } catch {}
}

function drawQueue() {
  const q = S.queue || [];
  $("dialogBody").innerHTML = q.length ? `<div class="hist">${q.map(j => {
    const what = { draft: "ร่าง", publish: "โพสต์", viralbatch: "สร้างไวรัล", voice: "พากย์เสียง" }[j.kind] || "ส่งออก";
    const last = j.kind === "viralbatch" || j.kind === "voice" && !j.queued ? (j.log.slice(-1)[0]?.text || "")
      : j.done ? (j.ok ? "" : j.log.slice(-1)[0]?.text || "") : j.kind === "publish" ? postJobLine(j) : jobProgress(j, what);
    const st = j.done ? (j.ok ? '<span class="st ok">เสร็จแล้ว</span>' : '<span class="st bad">ไม่สำเร็จ</span>')
      : j.queued ? `<span class="st">รอคิว${j.ahead ? ` (${j.ahead} งานก่อน)` : ""}</span>` : '<span class="st run">กำลังทำ</span>';
    return `<div class="qitem"><div class="what"><b>${esc(j.slug || (j.result?.count ? `${j.result.count} คลิป` : ""))}</b> · ${what}<small>${esc(last)}</small></div>${st}
      ${j.done ? "" : `<button type="button" data-stop="${j.id}" class="ghost">${icon("stop")}หยุด</button>`}</div>`;
  }).join("")}</div>` : '<p class="muted">ยังไม่มีงาน กด "ร่าง" หรือ "ส่งออก" ที่คลิปไหนก็ได้ งานจะทำทีละคลิปตามลำดับ โพสต์ก็เข้าคิวของมันทีละคลิปเหมือนกัน</p>';
  for (const b of $("dialogBody").querySelectorAll("[data-stop]")) b.onclick = () => api(`/api/jobs/${b.dataset.stop}/stop`, { method: "POST" }).then(pollQueue);
}

$("queueBtn").onclick = async () => {
  await pollQueue();
  $("dialog").dataset.kind = "queue";
  const done = ask({ title: "คิวส่งออกและโพสต์", icon: "queue", body: "", actions: [{ label: "ปิด", primary: true }] });
  drawQueue();
  await done;
  $("dialog").dataset.kind = "";
};
setInterval(pollQueue, 2000);

// An export job's progress as one short line: "กำลังส่งออก 9:16 · 42%" instead of the raw tool output
function jobProgress(job, label) {
  if (job.queued) return `รอคิว${job.ahead ? ` (มี ${job.ahead} งานก่อนหน้า)` : ""}`;
  let i = 1, n = 1, size = "", a = 0, b = 0, sawFrame = false, muxing = false;
  for (const { text } of job.log) {
    let m;
    if ((m = /^size (\d+)\/(\d+)\s*(\S*)/.exec(text))) { i = +m[1]; n = +m[2]; size = m[3]; a = b = 0; muxing = false; }
    else if ((m = /^frame (\d+)\/(\d+)/.exec(text))) { a = +m[1]; b = +m[2]; sawFrame = true; }
    else if (/^rendered \d+ frames/.test(text)) { a = b = 1; muxing = true; }
  }
  const sz = size ? ` ${sizeName(size)}${n > 1 ? ` (${i}/${n})` : ""}` : "";
  if (!sawFrame && !muxing) return `${label}${sz} · กำลังเตรียม…`;
  const pct = Math.min(99, Math.floor(((i - 1) + (b ? a / b : 0)) / n * 100));
  return `${label}${sz} · ${pct}%`;
}

async function runJob(kind, busyText, doneText, body) {
  try {
    pause();
    const clip = S.slug;
    let job = await api(`/api/p/${clip}/${kind}`, { method: "POST", ...(body ? { body } : {}) });
    $("voiceBtn").disabled = $("renderBtn").disabled = $("draftBtn").disabled = true;
    status(busyText, false, clip);
    $("statusStop").hidden = false;
    $("statusStop").onclick = () => api(`/api/jobs/${job.id}/stop`, { method: "POST" });
    while (!job.done) {
      await new Promise(r => setTimeout(r, 800));
      job = await pollJob(job.id);
      status(kind === "voice" ? (job.queued ? `รอคิวพากย์เสียง${job.ahead ? ` (${job.ahead} คลิปก่อน)` : ""}…` : busyText) : jobProgress(job, busyText), false, clip);
    }
    $("statusStop").hidden = true;
    if (!job.ok) status(`${kind === "voice" ? "พากย์" : kind === "draft" ? "ส่งออกร่าง" : "ส่งออก"}ไม่สำเร็จ: ${job.log.slice(-3).map(l => l.text).join(" · ")}`, true, clip);
    else status(doneText, false, clip);
    $("draftBtn").disabled = false;
    await loadState(); renderScenes(); await refreshPreview();
    const firstOut = MULTI(S.state.style) ? (S.state.outputs || []).find(o => o.url)?.url : S.state.mp4;
    if (job.ok && kind === "render" && firstOut) playVideo(firstOut, clip);
    if (job.ok && kind === "draft" && S.state.draft) playVideo(S.state.draft, clip + " (ร่าง)");
  } catch (e) { $("statusStop").hidden = true; status(e.message, true); renderTop(); renderIssues(); }
}
