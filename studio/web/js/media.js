// Documentary sizes and pictures: the size switch, choosing, uploading and swapping media.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ documentary: sizes and pictures
const sizeName = z => ({ "1080x1920": "9:16", "1920x1080": "16:9" }[z] || z.replace("x", "×"));
function renderFmtSwitch() {
  const box = $("fmtSwitch");
  const sizes = MULTI(S.info?.style) ? S.info.formats || [] : [];
  box.hidden = sizes.length < 2;
  box.innerHTML = sizes.map(z => `<button type="button" class="ghost sm${z === S.info.size ? " on" : ""}" data-z="${z}" title="ดูและจัดชิ้นส่วนในขนาด ${z.replace("x", "×")}">${sizeName(z)}</button>`).join("");
  for (const b of box.children) b.onclick = async () => {
    if (b.dataset.z === S.info.size) return;
    pause();
    try {
      await api(`/api/p/${S.slug}/format`, { method: "POST", body: { fmt: b.dataset.z } });
      S.thumbs = null;
      await refreshPreview();
      status(`แสดงขนาด ${sizeName(b.dataset.z)} · การลากจัดชิ้นส่วนแยกกันในแต่ละขนาด`);
    } catch (e) { status(e.message, true); }
  };
}

function chooseMedia(i) {
  const input = $("mediaFile");
  input.value = "";
  input.onchange = () => input.files[0] && uploadMedia(i, input.files[0]);
  input.click();
}

async function uploadMedia(i, file) {
  if (file.size > 200 * 1024 * 1024) return status("ไฟล์ใหญ่เกิน 200 MB", true);
  status(`กำลังใส่ ${file.name} ในฉาก ${i + 1}…`);
  try {
    const data = await new Promise((res, rej) => {
      const r = new FileReader();
      r.onload = () => res(String(r.result).split(",")[1]);
      r.onerror = () => rej(new Error("อ่านไฟล์ไม่ได้"));
      r.readAsDataURL(file);
    });
    await api(`/api/p/${S.slug}/media`, { method: "POST", body: { i, name: file.name, data } });
    await loadState(); renderScenes(); await refreshPreview();
    status(`ใส่ภาพในฉาก ${i + 1} แล้ว (ย้อนกลับได้)`);
  } catch (e) { status(e.message, true); }
}

async function pickCandidate(i) {
  let list;
  try { list = await api(`/api/p/${S.slug}/candidates`); } catch (e) { return status(e.message, true); }
  if (!list.length) return status("ยังไม่มีภาพอื่นที่ Claude หาไว้ ลองสั่งในแชทให้หาเพิ่ม หรือใส่ภาพจากเครื่อง", true);
  list.sort((a, b) => (b.scene === i + 1) - (a.scene === i + 1));
  const body = `<p class="muted">เลือกภาพสำหรับฉาก ${i + 1} (ภาพเดิมจะไม่หาย ย้อนกลับได้)</p>
    <div class="cands">${list.map((c, k) => `<button type="button" data-k="${k}" title="${esc(c.page || c.file)}"><img src="${c.url}" loading="lazy" alt=""></button>`).join("")}</div>`;
  let chosen = null;
  const go = ask({ title: "เปลี่ยนภาพ", icon: "film", body, actions: [{ label: "ยกเลิก" }] });
  for (const b of $("dialogBody").querySelectorAll(".cands button")) b.onclick = () => { chosen = list[+b.dataset.k]; $("dialog").close(); };
  await go;
  if (!chosen) return;
  try {
    await api(`/api/p/${S.slug}/swap`, { method: "POST", body: { i, file: chosen.file } });
    await loadState(); renderScenes(); await refreshPreview();
    status(`เปลี่ยนภาพฉาก ${i + 1} แล้ว (ย้อนกลับได้)`);
  } catch (e) { status(e.message, true); }
}

// drop a picture or clip on the preview: it goes into the scene on screen
$("stageWrap").addEventListener("dragover", e => {
  if (!MULTI(S.state?.style) || ![...e.dataTransfer.types].includes("Files")) return;
  e.preventDefault();
  $("stageWrap").classList.add("dropping");
});
$("stageWrap").addEventListener("dragleave", () => $("stageWrap").classList.remove("dropping"));
$("stageWrap").addEventListener("drop", e => {
  $("stageWrap").classList.remove("dropping");
  if (!MULTI(S.state?.style) || !e.dataTransfer.files.length) return;
  e.preventDefault();
  uploadMedia(S.cur, e.dataTransfer.files[0]);
});
