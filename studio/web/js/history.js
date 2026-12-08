// Undo and history, and watching files changed by Claude or by hand.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ undo and history
async function undoOnce() {
  if (!S.slug) return;
  pause();
  const r = await api(`/api/p/${S.slug}/undo`, { method: "POST" });
  if (!r.restored) return status("ไม่มีอะไรให้ย้อนแล้ว");
  status(`ย้อนกลับไปก่อน "${r.restored.label}" แล้ว`);
  await afterRestore();
}

async function redoOnce() {
  if (!S.slug) return;
  pause();
  const r = await api(`/api/p/${S.slug}/redo`, { method: "POST" });
  if (!r.restored) return status("ไม่มีอะไรให้ทำซ้ำแล้ว");
  status("ทำซ้ำแล้ว");
  await afterRestore();
}

async function afterRestore() {
  await loadState(); renderScenes(); reloadAudio(); await refreshPreview();
}

async function openHistory() {
  pause();
  const list = await api(`/api/p/${S.slug}/history`);
  const when = t => new Date(t * 1000).toLocaleString("th-TH", { dateStyle: "short", timeStyle: "medium" });
  const body = list.length ? `<p class="fine">ระบบเก็บสำเนาไว้ก่อนทุกครั้งที่พิมพ์แก้หรือสั่ง Claude (${list.length} จุด) กดย้อนแล้วจะเก็บสถานะตอนนี้ไว้ด้วย ย้อนกลับมาได้อีก</p>
    <div class="hist">${list.map(x => `
      <div class="item${x.current ? " now" : ""}">
        <div class="what"><b>${esc(x.label)}</b><small>${when(x.time)}</small></div>
        ${x.current ? '<span class="here">ตรงกับตอนนี้</span>' : `<button type="button" data-id="${esc(x.id)}">${icon("undo")}ย้อนไปจุดนี้</button>`}
      </div>`).join("")}</div>` : '<p class="muted">ยังไม่มีประวัติ ระบบจะเริ่มเก็บเมื่อแก้บทหรือสั่ง Claude ครั้งแรก</p>';
  const pick = ask({ title: "ประวัติการแก้", icon: "history", body, actions: [{ label: "ปิด", primary: true }] });
  for (const b of $("dialogBody").querySelectorAll("button[data-id]")) {
    b.onclick = async () => {
      $("dialog").close();
      await api(`/api/p/${S.slug}/restore`, { method: "POST", body: { id: b.dataset.id } });
      status("ย้อนกลับแล้ว");
      await afterRestore();
    };
  }
  await pick;
}
$("undoBtn").onclick = undoOnce;
$("redoBtn").onclick = redoOnce;
$("historyBtn").onclick = openHistory;
document.addEventListener("keydown", e => {
  if (!e.ctrlKey || !S.slug || $("dialog").open || ["TEXTAREA", "INPUT"].includes(e.target.tagName)) return;
  const k = keyOf(e);
  if (k === "z" && !e.shiftKey) { e.preventDefault(); undoOnce(); }
  else if (k === "z" && e.shiftKey || k === "y") { e.preventDefault(); redoOnce(); }
});
// ------------------------------------------------------------------ files changed by Claude or by hand
async function watch() {
  if (S.slug && !S.refreshing && !Object.keys(S.pending).length) {
    try {
      const { stamp } = await api(`/api/p/${S.slug}/stamp`);
      if (stamp > S.stamp) {
        S.stamp = stamp;
        await loadState();
        if (!$("laneEdit")) renderScenes();
        reloadAudio();
        if (!S.playing) await refreshPreview();
      }
    } catch {}
  }
  setTimeout(watch, 1500);
}
