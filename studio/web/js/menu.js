// The menu bar (ไฟล์ แก้ไข มุมมอง เครื่องมือ ตั้งค่า) and the workspace layout: panels that can be
// resized by dragging their edge and shown or hidden from มุมมอง, kept between visits.
// Every menu item runs the same code as the button or key it names; items that cannot run right
// now (no clip open, nothing selected) are greyed out, never dead.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ layout
const LAYOUT_KEY = "studioLayout";
// rw/th null: sized to the screen (a share of it) until the user drags an edge
const LAYOUT_DEFAULT = { mid: true, right: true, tl: true, rw: null, th: null };
const LAYOUT = Object.assign({ ...LAYOUT_DEFAULT }, JSON.parse(localStorage.getItem(LAYOUT_KEY) || "{}"));
const PANEL_NAME = { mid: "พรีวิว", right: "แชทและแผงขวา", tl: "ไทม์ไลน์" };

function applyLayout() {
  const main = $("workspace"), box = main.getBoundingClientRect();
  // keep each panel a usable size on any screen, 1366x768 up
  const rw = Math.round(Math.max(300, Math.min(LAYOUT.rw ?? Math.min(460, box.width * 0.26), box.width * 0.5)));
  // never taller than its lanes: no empty band under the last track
  const sc = $("tlScroll"), need = sc && $("tlRow") ? $("tlRow").offsetHeight + (sc.offsetHeight - sc.clientHeight) + $("timeline").querySelector(".panelHead").offsetHeight + 2 : Infinity;
  const th = Math.round(Math.max(140, Math.min(LAYOUT.th ?? box.height * 0.4, box.height - 260, need)));
  const row1 = [LAYOUT.mid && "mid", LAYOUT.right && "right"].filter(Boolean);
  const cols = row1.length === 2 ? `minmax(0, 1fr) ${rw}px` : "minmax(0, 1fr)";
  let rows, areas;
  if (row1.length && LAYOUT.tl) { rows = `minmax(0, 1fr) ${th}px`; areas = `"${row1.join(" ")}" "${row1.map(() => "tl").join(" ")}"`; }
  else if (row1.length) { rows = "minmax(0, 1fr)"; areas = `"${row1.join(" ")}"`; }
  else { rows = "minmax(0, 1fr)"; areas = `"tl"`; }
  Object.assign(main.style, { gridTemplateColumns: cols, gridTemplateRows: rows, gridTemplateAreas: areas });
  $("mid").hidden = !LAYOUT.mid; $("right").hidden = !LAYOUT.right; $("timeline").hidden = !LAYOUT.tl;
  $("sizeRight").hidden = row1.length < 2;
  $("sizeTl").hidden = !(row1.length && LAYOUT.tl);
  $("timeline").classList.toggle("tall", !row1.length);
}
function saveLayout() { localStorage.setItem(LAYOUT_KEY, JSON.stringify(LAYOUT)); }
function togglePanel(k) {
  const shown = ["mid", "right", "tl"].filter(x => LAYOUT[x]);
  if (LAYOUT[k] && shown.length === 1) return status("ต้องเปิดไว้อย่างน้อยหนึ่งแผง", true);
  LAYOUT[k] = !LAYOUT[k];
  applyLayout(); saveLayout();
  status(`${LAYOUT[k] ? "แสดง" : "ซ่อน"}${PANEL_NAME[k]}แล้ว`);
}
function resetLayout() {
  Object.assign(LAYOUT, LAYOUT_DEFAULT);
  applyLayout(); saveLayout();
  status("คืนเลย์เอาต์เริ่มต้นแล้ว");
}
// drag the left edge of the right panel, or the top edge of the timeline
function sizer(el, onMove) {
  el.addEventListener("pointerdown", e => {
    if (e.button) return;
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    document.body.classList.add("sizing");
    const move = ev => { onMove(ev); applyLayout(); };
    const up = () => {
      el.removeEventListener("pointermove", move);
      document.body.classList.remove("sizing");
      saveLayout();
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up, { once: true });
    el.addEventListener("pointercancel", up, { once: true });
  });
}
sizer($("sizeRight"), ev => { LAYOUT.rw = $("workspace").getBoundingClientRect().right - ev.clientX - 4; });
sizer($("sizeTl"), ev => { LAYOUT.th = $("workspace").getBoundingClientRect().bottom - ev.clientY - 4; });
$("sizeRight").ondblclick = () => { LAYOUT.rw = null; applyLayout(); saveLayout(); };
$("sizeTl").ondblclick = () => { LAYOUT.th = null; applyLayout(); saveLayout(); };
window.addEventListener("resize", applyLayout);
applyLayout();

// ------------------------------------------------------------------ the menus
const isOpen = () => !!S.slug && !!S.info;
const isShown = id => !$(id).hidden;
function menus() {
  const sel = S.aSel?.size || 0;
  return {
    file: [
      { label: "หน้าแรก · เปิดคลิป", icon: "home", go: () => goHome() },
      { label: "สร้างคลิปใหม่…", icon: "sparkle", go: () => goHome("ncTopic") },
      { label: "เปลี่ยนชื่อคลิป…", icon: "text", off: !S.slug, go: () => renameClip(S.slug) },
      "-",
      { label: "เพิ่มไฟล์เสียง…", icon: "folder", off: !isOpen() || !S.audio, go: addAudioFromMenu },
      "-",
      { label: "พากย์เสียงจริง", icon: "mic", off: !S.slug || $("voiceBtn").disabled, go: () => $("voiceBtn").click() },
      { label: "ส่งออกร่าง (เร็ว ไม่ใช้เครดิต)", icon: "draft", off: !S.slug || $("draftBtn").disabled, go: () => $("draftBtn").click() },
      { label: "ส่งออก MP4", icon: "export", off: !S.slug || $("renderBtn").disabled, go: () => $("renderBtn").click() },
      { label: "ดูวิดีโอที่ส่งออก", icon: "film", off: !S.slug || !isShown("mp4Link"), go: () => $("mp4Link").click() },
      { label: "โพสต์…", icon: "send", off: !S.slug || !isShown("postBtn"), go: () => $("postBtn").click() },
      "-",
      { label: "คิวส่งออกและโพสต์", icon: "queue", go: () => $("queueBtn").click() },
    ],
    edit: [
      { label: "ย้อนกลับ", icon: "undo", key: "Ctrl+Z", off: !S.slug, go: undoOnce },
      { label: "ทำซ้ำ", icon: "redo", key: "Ctrl+Shift+Z", off: !S.slug, go: redoOnce },
      { label: "ประวัติการแก้…", icon: "history", off: !S.slug, go: openHistory },
      "-",
      { label: sel ? `ตัด ${sel} คลิปเสียงที่หัวอ่าน` : "ตัดประโยคที่หัวอ่าน", icon: "scissors", key: "S", off: !isOpen(), go: splitHere },
      { label: sel ? `ลบ ${sel} คลิปเสียงที่เลือก` : "ลบคลิปเสียงที่เลือก", icon: "trash", key: "Delete", off: !sel, go: deleteSelectedAudio },
      { label: "เลือกคลิปเสียงทั้งหมด", icon: "marquee", key: "Ctrl+A", off: !S.audio?.clips.length, go: () => { S.aSel = new Set(S.audio.clips.map(c => c.id)); renderTracks(); } },
      { label: "ยกเลิกการเลือก", icon: "x", key: "Esc", off: !sel, go: () => { S.aSel.clear(); renderTracks(); } },
      "-",
      { label: `แม่เหล็ก (ดูดเข้าขอบ) ${S.snap ? "· เปิดอยู่" : "· ปิดอยู่"}`, icon: "magnet", go: () => $("snapBtn").click() },
    ],
    view: [
      { label: `${LAYOUT.mid ? "ซ่อน" : "แสดง"}พรีวิว`, icon: LAYOUT.mid ? "eye-off" : "eye", go: () => togglePanel("mid") },
      { label: `${LAYOUT.right ? "ซ่อน" : "แสดง"}แชทและแผงขวา`, icon: LAYOUT.right ? "eye-off" : "eye", go: () => togglePanel("right") },
      { label: `${LAYOUT.tl ? "ซ่อน" : "แสดง"}ไทม์ไลน์`, icon: LAYOUT.tl ? "eye-off" : "eye", go: () => togglePanel("tl") },
      { label: "คืนเลย์เอาต์เริ่มต้น", icon: "grid", go: resetLayout },
      "-",
      { label: "ขยายไทม์ไลน์", icon: "zoom-in", off: !isOpen(), go: () => setZoom(S.zoom + 15) },
      { label: "ย่อไทม์ไลน์", icon: "zoom-out", off: !isOpen(), go: () => setZoom(S.zoom - 15) },
      { label: "ไทม์ไลน์พอดีหน้าจอ", icon: "fit", off: !isOpen(), go: () => setZoom(0) },
      "-",
      { label: "พรีวิวพอดีจอ", icon: "fit", key: "Ctrl+0", off: !isOpen(), go: () => setView(0) },
      { label: "พรีวิวเต็มจอ", icon: "full", key: "F", off: !isOpen(), go: toggleFullscreen },
      { label: "แยกพรีวิวไปอีกหน้าต่าง", icon: "popout", key: "P", off: !isOpen(), go: popOut },
      { label: "เส้นพื้นที่ปลอดภัย", icon: "safe", key: "G", off: !isOpen(), go: () => toggleGuide("safe") },
      { label: "เส้นแบ่งสามส่วน", icon: "grid", key: "Shift+G", off: !isOpen(), go: () => toggleGuide("grid") },
    ],
    tools: [
      { label: "ตรวจภาพทุกฉาก", icon: "scan", off: !isOpen(), go: () => $("scanBtn").click() },
      { label: "สิ่งที่ควรแก้", icon: "alert", off: !S.slug, go: () => { showRight(); setTab("issues"); } },
      { label: "บันทึกการทำงาน", icon: "clock", go: () => { showRight(); setTab("log"); } },
      "-",
      { label: "เพิ่มแทร็กเสียง", icon: "plus", off: !S.audio, go: () => addTrack() },
      { label: "ไปต้นคลิป", icon: "to-start", key: "Home", off: !isOpen(), go: goStart },
      { label: "จุดตัดก่อนหน้า", icon: "edit-prev", key: "Ctrl+←", off: !isOpen(), go: () => goEdit(-1) },
      { label: "จุดตัดถัดไป", icon: "edit-next", key: "Ctrl+→", off: !isOpen(), go: () => goEdit(1) },
      { label: "ไปท้ายคลิป", icon: "to-end", key: "End", off: !isOpen(), go: goEnd },
      "-",
      { label: "คีย์ลัดทั้งหมด", icon: "keyboard", key: "?", go: showKeys },
    ],
    settings: [
      { label: "บัญชี คีย์ และช่องที่เชื่อมไว้…", icon: "gear", go: () => $("settingsBtn").click() },
      { label: "คืนเลย์เอาต์เริ่มต้น", icon: "grid", go: resetLayout },
    ],
  };
}
function showRight() { if (!LAYOUT.right) togglePanel("right"); }

// the file menu's "add a sound file": onto the first track made for extra sounds, else a new one
function addAudioFromMenu() {
  const t = S.audio.tracks.find(x => x.kind === "extra") || addTrack();
  pickAudioFile(t.id, currentTime());
}

let menuOpen = null;
function openMenuBar(name, btn) {
  closeMenu();
  const items = menus()[name];
  const r = btn.getBoundingClientRect();
  popMenu({ preventDefault() {}, stopPropagation() {}, clientX: r.left, clientY: r.bottom + 2 }, items);
  $("ctxMenu").classList.add("bar");
  menuOpen = name;
  for (const b of $("menubar").querySelectorAll("button")) b.classList.toggle("on", b === btn);
  new MutationObserver((_, o) => { if (!$("ctxMenu")) { o.disconnect(); menuOpen = null; for (const b of $("menubar").querySelectorAll("button")) b.classList.remove("on"); } })
    .observe(document.body, { childList: true });
}
for (const b of $("menubar").querySelectorAll("button")) {
  b.addEventListener("pointerdown", e => {
    e.stopPropagation();  // the window's own pointerdown would close the menu we are opening
    if (menuOpen === b.dataset.menu) return closeMenu();
    openMenuBar(b.dataset.menu, b);
  });
  b.addEventListener("pointerenter", () => { if (menuOpen && menuOpen !== b.dataset.menu) openMenuBar(b.dataset.menu, b); });
  b.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") { e.preventDefault(); openMenuBar(b.dataset.menu, b); $("ctxMenu").querySelector("button:not(:disabled)")?.focus(); } });
}
