// Pointing at the preview: picking, moving and nudging items, tweaks, parts, locks and groups.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ pointing at the preview
// Click a part to point at it (Shift+click adds or removes parts), drag across empty space to
// box-select several, drag the selection to move it, drag its corner to resize it.

// stage coordinates (1080x1920) of a pointer event
function stagePoint(e) {
  const b = $("stage").getBoundingClientRect();
  return { x: (e.clientX - b.left) / S.scale, y: (e.clientY - b.top) / S.scale };
}

const rectOf = n => { const r = n.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
function unionRect(rects) {
  const x = Math.min(...rects.map(r => r.x)), y = Math.min(...rects.map(r => r.y));
  return { x, y, w: Math.max(...rects.map(r => r.x + r.w)) - x, h: Math.max(...rects.map(r => r.y + r.h)) - y };
}

// what part of the selection the pointer is over: the corner handle scales, inside moves
function pickZone(p) {
  if (!S.pick || S.playing || !S.pick.items.some(it => it.path)) return null;
  const r = S.pick.rect, tol = 14 / S.scale;
  if (Math.abs(p.x - (r.x + r.w)) < tol && Math.abs(p.y - (r.y + r.h)) < tol) return "scale";
  if (p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h) return "move";
  return null;
}

$("pickLayer").addEventListener("pointermove", e => {
  $("pickLayer").classList.toggle("out", S.tool === "zoom" && e.altKey);
  if (S.drag || S.tool !== "move") return;
  const z = pickZone(stagePoint(e));
  $("pickLayer").classList.toggle("over-pick", z === "move");
  $("pickLayer").classList.toggle("over-handle", z === "scale");
});

$("pickLayer").addEventListener("pointerdown", e => {
  if (e.button !== 0) return;
  // preventDefault below keeps focus where it was; a script box keeping it would swallow shortcuts
  if (document.activeElement?.matches?.("textarea, input, select")) document.activeElement.blur();
  if (S.playing) return pause();
  e.preventDefault();
  if (S.tool === "zoom") return setView(S.scale * (e.altKey ? 1 / 1.5 : 1.5), stagePoint(e));
  if (S.tool === "text") return textEditAt(stagePoint(e));
  if (S.tool === "hand") {
    const wrap = $("stageWrap"), sx = e.clientX, sy = e.clientY, l0 = wrap.scrollLeft, t0 = wrap.scrollTop;
    $("pickLayer").classList.add("grabbing");
    const mv = ev => { wrap.scrollLeft = l0 - (ev.clientX - sx); wrap.scrollTop = t0 - (ev.clientY - sy); };
    const done = () => { $("pickLayer").classList.remove("grabbing"); window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", done); };
    window.addEventListener("pointermove", mv);
    window.addEventListener("pointerup", done);
    return;
  }
  const p0 = stagePoint(e), zone = e.shiftKey || S.tool === "marquee" ? null : pickZone(p0);
  $("pickLayer").setPointerCapture(e.pointerId);
  let moved = false, move, up;
  if (zone) {
    // move or resize everything selected; resizing scales each part and spreads their
    // positions from the selection's top-left corner, so the group grows as one
    const items = S.pick.items.filter(it => it.path);
    const start = items.map(it => ({ ...it.tweak, c: { x: it.rect.x + it.rect.w / 2, y: it.rect.y + it.rect.h / 2 } }));
    const g = { ...S.pick.rect };
    S.drag = true;
    move = ev => {
      const p = stagePoint(ev);
      let dx = p.x - p0.x, dy = p.y - p0.y;
      if (!moved && Math.hypot(dx, dy) < 3) return;
      moved = true;
      S.guides = [];
      if (zone === "move") {
        // Shift: only along the axis dragged further
        if (ev.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
        // snap the selection's centre or edges to the frame's centre and edges (Alt: no snapping)
        if (!ev.altKey) {
          const tol = 10 / S.scale * 0.5 + 6;
          const xs = [[g.x + g.w / 2, W / 2], [g.x, 0], [g.x + g.w, W]], ys = [[g.y + g.h / 2, H / 2], [g.y, 0], [g.y + g.h, H]];
          const sx = xs.find(([a, t]) => Math.abs(a + dx - t) < tol);
          const sy = ys.find(([a, t]) => Math.abs(a + dy - t) < tol);
          if (sx) { dx = sx[1] - sx[0]; S.guides.push({ x: sx[1] }); }
          if (sy) { dy = sy[1] - sy[0]; S.guides.push({ y: sy[1] }); }
        }
      }
      const f = Math.max(0.2, Math.min(5, (g.w + dx) / (g.w || 1)));
      items.forEach((it, k) => {
        const b = start[k];
        if (zone === "move") {
          it.tweak.x = b.x + dx / it.unit;
          it.tweak.y = b.y + dy / it.unit;
        } else {
          it.tweak.s = Math.max(0.2, Math.min(5, b.s * f));
          it.tweak.x = b.x + (g.x + (b.c.x - g.x) * f - b.c.x) / it.unit;
          it.tweak.y = b.y + (g.y + (b.c.y - g.y) * f - b.c.y) / it.unit;
        }
        // inline !important outranks the template's own rule for this part while dragging
        it.node.style.setProperty("translate", `${it.tweak.x}px ${it.tweak.y}px`, "important");
        it.node.style.setProperty("scale", String(it.tweak.s), "important");
        it.rect = rectOf(it.node);
      });
      S.pick.rect = unionRect(S.pick.items.map(it => it.rect));
      drawMarks();
    };
    up = async ev => {
      S.drag = false;
      S.guides = [];
      drawMarks();
      if (!moved) return pickAt(stagePoint(ev), false);
      await saveTweaks(items);
    };
  } else {
    // box selection over empty space; a click without dragging points at one part
    move = ev => {
      const p = stagePoint(ev);
      if (!moved && Math.hypot(p.x - p0.x, p.y - p0.y) < 6) return;
      moved = true;
      S.marquee = { x0: p0.x, y0: p0.y, x1: p.x, y1: p.y };
      drawMarks();
    };
    up = ev => {
      const m = S.marquee;
      S.marquee = null;
      if (!moved) return pickAt(stagePoint(ev), ev.shiftKey);
      boxSelect({ x: Math.min(m.x0, m.x1), y: Math.min(m.y0, m.y1), w: Math.abs(m.x1 - m.x0), h: Math.abs(m.y1 - m.y0) }, ev.shiftKey);
    };
  }
  const end = ev => {
    $("pickLayer").removeEventListener("pointermove", move);
    $("pickLayer").removeEventListener("pointerup", end);
    up(ev);
  };
  $("pickLayer").addEventListener("pointermove", move);
  $("pickLayer").addEventListener("pointerup", end);
});

async function saveTweaks(items) {
  try {
    await api(`/api/p/${S.slug}/tweak`, { method: "POST", body: { items: items.map(it => ({ i: it.line, path: it.path, ...it.tweak })), fmt: S.info?.size } });
    const st = await api(`/api/p/${S.slug}`);
    S.state = st; S.stamp = st.stamp;
    renderPickChip(); renderPartsBar();
    status(`บันทึกตำแหน่ง ${items.length} ชิ้นแล้ว (ย้อนกลับได้)`);
    if (items.some(it => it.tweak.h)) await refreshPreview();
  } catch (err) { status(err.message, true); }
}

// the element a hand adjustment applies to: a whole drawing rather than one stroke inside it
function movable(el) {
  let n = el;
  while (n.ownerSVGElement) n = n.ownerSVGElement;
  return n;
}

// words and place of a part, for the chip and for Claude
function describe(target) {
  const owner = target.closest("[id]");
  const tag = target.tagName.toLowerCase();
  const words = target.textContent.trim().replace(/\s+/g, " ").slice(0, 40);
  const where = `${tag}${owner && owner.id && !owner.id.startsWith("camera") ? "#" + owner.id : ""}${target.getAttribute("class") ? "." + String(target.getAttribute("class")).split(" ")[0] : ""}`;
  // the nearest group with words in it tells Claude which bar, card or player this part belongs to
  let ctx = "";
  for (let p = target.parentElement; p && !p.classList.contains("scene"); p = p.parentElement) {
    const t = p.textContent.trim().replace(/\s+/g, " ");
    if (t && t !== words) { ctx = ` อยู่ในส่วน "${t.slice(0, 40)}"`; break; }
  }
  const r = rectOf(target);
  return { label: words ? `"${words}"` : `ชิ้นส่วนภาพ (${tag})`,
           desc: `${words ? `"${words}" ` : ""}(${where})${ctx} ตำแหน่ง x${Math.round(r.x + r.w / 2)} y${Math.round(r.y + r.h / 2)} ของจอ 1080x1920` };
}

// a selected part: what it looks like to Claude, and where it sits in its scene so a drag can
// be saved and replayed by the template
// styles exported in both 9:16 and 16:9 (the preview shows 9:16 first, with a size switch)
const MULTI = style => style === "documentary" || style === "editorial";
// a scene's hand adjustments for the size on screen (a documentary keeps one set per size)
function tweaksOf(sc) {
  if (!sc) return {};
  return (MULTI(S.state?.style) ? sc["tweaks@" + S.info?.size] : sc.tweaks) || {};
}

function makeItem(target) {
  const item = { ...describe(target), node: target, rect: rectOf(target) };
  const node = movable(target), sceneEl = node.closest(".scene");
  if (sceneEl && node !== sceneEl) {
    const path = [];
    for (let n = node; n !== sceneEl; n = n.parentElement) path.unshift([...n.parentElement.children].indexOf(n));
    const line = [...frameWin().document.querySelectorAll("#camera > .scene")].indexOf(sceneEl);
    const saved = tweaksOf(S.state.script.lines[line]?.scene)[path.join("/")] || {};
    const nr = node.getBoundingClientRect();
    // screen pixels per local pixel (the camera and scene animate their own scale)
    const unit = (node instanceof frameWin().SVGElement ? nr.width / (node.clientWidth || nr.width) : nr.width / (node.offsetWidth || nr.width)) / (saved.s || 1);
    Object.assign(item, { node, line, path: path.join("/"), unit: unit || 1, rect: rectOf(node),
      tweak: { x: saved.x || 0, y: saved.y || 0, s: saved.s || 1, ...(saved.h ? { h: 1 } : {}) } });
  }
  return item;
}

function setPick(items, quiet) {
  if (!items.length) return clearPick();
  const one = items.length === 1;
  S.pick = { items, rect: unionRect(items.map(it => it.rect)),
    label: one ? items[0].label : `${items.length} ชิ้น`,
    desc: one ? items[0].desc : items.map((it, k) => `${k + 1}) ${it.desc}`).join("; ") };
  renderPickChip();
  drawMarks();
  if (!quiet) setTab("chat");
}

function pickAt({ x, y }, additive) {
  const target = hitTest(x, y);
  if (!target) return additive ? null : clearPick();
  const group = withGroups([makeItem(target)]);
  if (!additive || !S.pick) return setPick(group);
  const nodes = new Set(group.map(it => it.node));
  const items = S.pick.items.filter(it => !nodes.has(it.node));
  setPick(items.length < S.pick.items.length ? items : [...items, ...group]);
}

// Ctrl+A: every top-level part of the scene on screen that is not locked or hidden
function selectAll() {
  const sceneEl = sceneEls()[S.cur];
  if (!sceneEl) return;
  const parts = [...sceneEl.children].filter(el => !el.classList.contains("backdrop") && !isLocked(el)
    && el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && rectOf(el).w > 2);
  setPick(withGroups(parts.map(makeItem)), true);
}

// arrow keys move the selection 1 px (Shift: 10 px); saved a moment after the last press
function nudge(dx, dy) {
  const items = S.pick.items.filter(it => it.path);
  for (const it of items) {
    it.tweak.x += dx / it.unit; it.tweak.y += dy / it.unit;
    it.node.style.setProperty("translate", `${it.tweak.x}px ${it.tweak.y}px`, "important");
    it.rect = rectOf(it.node);
  }
  S.pick.rect = unionRect(S.pick.items.map(it => it.rect));
  drawMarks();
  clearTimeout(S.nudgeTimer);
  S.nudgeTimer = setTimeout(() => saveTweaks(items), 600);
}

async function partsOp(kind) {
  if (!S.pick) return;
  const items = S.pick.items.filter(it => it.path);
  if (!items.length) return;
  const line = items[0].line, sc = sceneData(line);
  const paths = [...new Set(items.filter(it => it.line === line).map(it => it.path))];
  let body, label, msg;
  if (kind === "group") {
    if (paths.length < 2) return status("เลือกอย่างน้อย 2 ชิ้นก่อนจัดกลุ่ม");
    const groups = (sc.part_groups || []).map(g => g.filter(p => !paths.includes(p))).filter(g => g.length > 1);
    body = { groups: [...groups, paths] }; label = "จัดกลุ่ม"; msg = `จัดกลุ่ม ${paths.length} ชิ้นแล้ว คลิกชิ้นไหนก็เลือกทั้งกลุ่ม`;
  } else if (kind === "ungroup") {
    body = { groups: (sc.part_groups || []).filter(g => !g.some(p => paths.includes(p))) }; label = "แยกกลุ่ม"; msg = "แยกกลุ่มแล้ว";
  } else if (kind === "lock") {
    body = { locked: [...new Set([...(sc.part_locked || []), ...paths])] }; label = "ล็อก"; msg = `ล็อก ${paths.length} ชิ้นแล้ว คลิกหรือลากคลุมจะไม่โดนชิ้นนี้`;
  } else if (kind === "hide") {
    for (const it of items) it.tweak.h = 1;
    await saveTweaks(items);
    clearPick();
    return status(`ซ่อน ${items.length} ชิ้นแล้ว (แสดงกลับได้ที่แถบเหนือพรีวิว)`);
  }
  await api(`/api/p/${S.slug}/parts`, { method: "POST", body: { i: line, label, ...body } });
  await loadState();
  if (kind === "lock") clearPick(); else renderPickChip();
  renderPartsBar();
  status(msg);
}

// what is locked or hidden in the scene on screen, with a way to undo each
function renderPartsBar() {
  const sc = S.state && sceneData(S.cur);
  const locked = sc?.part_locked?.length || 0;
  const hidden = Object.entries(tweaksOf(sc)).filter(([, t]) => t.h);
  const groups = sc?.part_groups?.length || 0;
  const bar = $("partsBar");
  bar.hidden = !(locked || hidden.length || groups);
  if (bar.hidden) return;
  bar.innerHTML = [
    locked ? `<span>${icon("lock")}ล็อก ${locked} ชิ้น <button type="button" data-a="unlock">ปลดล็อกทั้งหมด</button></span>` : "",
    hidden.length ? `<span>${icon("eye-off")}ซ่อน ${hidden.length} ชิ้น <button type="button" data-a="show">แสดงทั้งหมด</button></span>` : "",
    groups ? `<span>${icon("group")}${groups} กลุ่ม</span>` : "",
  ].join("");
  bar.onclick = async e => {
    const a = e.target.closest("button")?.dataset.a;
    if (a === "unlock") {
      await api(`/api/p/${S.slug}/parts`, { method: "POST", body: { i: S.cur, locked: [], label: "ปลดล็อก" } });
      status("ปลดล็อกแล้ว");
    }
    if (a === "show") {
      await api(`/api/p/${S.slug}/tweak`, { method: "POST", body: { items: hidden.map(([path, t]) => ({ i: S.cur, path, ...t, h: 0 })), fmt: S.info?.size } });
      status("แสดงทุกชิ้นแล้ว");
    }
    await loadState(); renderPartsBar();
  };
}

function showKeys() {
  const rows = [
    ["", "เล่นและเลื่อนเวลา"], ["Space", "เล่น / หยุด"], ["← →", "เลื่อน 1 เฟรม (Shift: 1 วินาที) ตอนไม่ได้เลือกชิ้น"], ["Home / End", "ไปต้นคลิป / ท้ายคลิป"],
    ["", "เลือกชิ้นในภาพ (หยุดพรีวิวก่อน)"], ["คลิก", "เลือกชิ้น"], ["Shift + คลิก", "เพิ่ม / เอาออกจากที่เลือก"], ["ลากที่ว่าง", "ลากคลุมเลือกหลายชิ้น"],
    ["Ctrl + A", "เลือกทุกชิ้นในฉากนี้"], ["Esc", "ยกเลิกการเลือก"],
    ["", "จัดชิ้น"], ["ลากในกรอบ", "ย้าย (Shift: แนวเดียว, Alt: ไม่ดูดเข้าเส้นกลาง)"], ["ลากมุมขวาล่าง", "ย่อ / ขยาย"],
    ["← ↑ → ↓", "ขยับ 1 px (Shift: 10 px)"], ["Ctrl + G", "จัดกลุ่ม"], ["Ctrl + Shift + G", "แยกกลุ่ม"],
    ["Alt + Shift + L", "ล็อก (คลิกหรือลากคลุมไม่โดน)"], ["Delete", "ซ่อน"],
    ["", "เครื่องมือ (แถบซ้ายของพรีวิว)"], ["V", "เลือก / ย้าย"], ["M", "ลากคลุม"], ["T", "แก้ข้อความ: คลิกตัวหนังสือแล้วพิมพ์ Enter"],
    ["H", "มือ: ลากเลื่อนดูตอนซูม"], ["Z", "ซูม: คลิกขยาย Alt+คลิกย่อ"], ["Ctrl + + / -", "ซูมเข้า / ออก"], ["Ctrl + 0", "พอดีจอ"], ["Ctrl + Alt + 0", "100%"],
    ["S", "ตัดประโยคตรงหัวอ่าน"], ["G", "เส้นพื้นที่ปลอดภัย"], ["Shift + G", "เส้นแบ่งสามส่วน"], ["F", "เต็มจอ (Esc ออก)"], ["P", "แยกพรีวิวไปอีกหน้าต่าง"],
    ["", "ไทม์ไลน์"], ["ดับเบิลคลิก", "แก้ซับ / คำบนจอ"], ["Enter", "แก้ซับของฉากที่เลือก"], ["คลิกขวา", "แยก รวม เพิ่ม ทำซ้ำ ย้าย ลบ"],
    ["", "ทั่วไป"], ["Alt + N", "สร้างคลิปใหม่ (Ctrl + N ใช้ได้ถ้าเบราว์เซอร์ไม่แย่งไป)"], ["Ctrl + Z", "ย้อนกลับ"], ["?", "เปิดหน้านี้"],
  ];
  ask({ title: "คีย์ลัด", icon: "keyboard", actions: [{ label: "ปิด", primary: true }],
    body: `<div class="keys">${rows.map(([k, v]) => k ? `<span><kbd>${esc(k)}</kbd></span><span>${esc(v)}</span>` : `<div class="grp">${esc(v)}</div>`).join("")}</div>` });
}
$("keysBtn").onclick = showKeys;

// editing keys for the preview, like a design tool
document.addEventListener("keydown", e => {
  if (!S.slug || $("dialog").open || ["TEXTAREA", "INPUT", "SELECT"].includes(e.target.tagName)) return;
  const k = keyOf(e), ctrl = e.ctrlKey || e.metaKey;
  if (e.key === "?" || e.shiftKey && e.code === "Slash") { e.preventDefault(); return showKeys(); }
  const tools = { v: "move", m: "marquee", t: "text", h: "hand", z: "zoom" };
  if (!ctrl && !e.altKey && tools[k]) { e.preventDefault(); return setTool(tools[k]); }
  if (!ctrl && !e.altKey && k === "s") { e.preventDefault(); return splitAtPlayhead(); }
  if (!ctrl && !e.altKey && k === "g") { e.preventDefault(); return toggleGuide(e.shiftKey ? "grid" : "safe"); }
  if (!ctrl && !e.altKey && k === "f") { e.preventDefault(); return toggleFullscreen(); }
  if (!ctrl && !e.altKey && k === "p") { e.preventDefault(); return popOut(); }
  if (ctrl && (k === "=" || k === "+" || e.code === "NumpadAdd")) { e.preventDefault(); return setView(S.scale * 1.25); }
  if (ctrl && (k === "-" || e.code === "NumpadSubtract")) { e.preventDefault(); return setView(S.scale / 1.25); }
  if (ctrl && e.altKey && k === "0") { e.preventDefault(); return setView(1); }  // 100%, as in Photoshop
  if (ctrl && k === "0") { e.preventDefault(); return setView(0); }
  if (ctrl && k === "1") { e.preventDefault(); return setView(1); }
  if (e.key === "Escape" && S.pick) { e.preventDefault(); return clearPick(); }
  if (ctrl && k === "a") { e.preventDefault(); pause(); return selectAll(); }
  if (!S.pick) return;
  if (ctrl && k === "g") { e.preventDefault(); return partsOp(e.shiftKey ? "ungroup" : "group"); }
  if ((e.altKey && e.shiftKey || ctrl && e.shiftKey) && k === "l") { e.preventDefault(); return partsOp("lock"); }
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); return partsOp("hide"); }
  const step = e.shiftKey ? 10 : 1;
  const arrows = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
  if (arrows[e.key]) { e.preventDefault(); e.stopImmediatePropagation(); nudge(...arrows[e.key]); }
}, true);

// ------------------------------------------------------------------ locks and groups
const sceneEls = () => frameWin().document.querySelectorAll("#camera > .scene");
const sceneData = line => S.state.script.lines[line]?.scene || {};
function pathOf(node, sceneEl) {
  const path = [];
  for (let n = node; n && n !== sceneEl; n = n.parentElement) path.unshift([...n.parentElement.children].indexOf(n));
  return path.join("/");
}
function nodeAt(line, path) {
  let node = sceneEls()[line];
  for (const k of path.split("/")) node = node && node.children[+k];
  return node;
}
// a part is locked when it, or a part containing it, was locked
function isLocked(el) {
  const sceneEl = el.closest(".scene");
  if (!sceneEl) return false;
  const locked = sceneData([...sceneEls()].indexOf(sceneEl)).part_locked || [];
  if (!locked.length) return false;
  const path = pathOf(movable(el), sceneEl);
  return locked.some(l => path === l || path.startsWith(l + "/"));
}
// clicking one member of a group selects the whole group
function withGroups(items) {
  const out = [...items], have = new Set(items.map(it => it.node));
  for (const it of items) {
    if (!it.path) continue;
    for (const grp of sceneData(it.line).part_groups || []) {
      if (!grp.includes(it.path)) continue;
      for (const p of grp) {
        const n = nodeAt(it.line, p);
        if (n && !have.has(n)) { have.add(n); out.push(makeItem(n)); }
      }
    }
  }
  return out;
}

// every visible part of the scene on screen lying wholly inside the box, outermost first
function boxSelect(box, additive) {
  const w = frameWin(), sceneEl = w.document.querySelectorAll("#camera > .scene")[S.cur];
  if (!sceneEl) return;
  const inside = r => r.w > 2 && r.h > 2 && r.x >= box.x && r.y >= box.y && r.x + r.w <= box.x + box.w && r.y + r.h <= box.y + box.h;
  const picked = [];
  for (const el of sceneEl.querySelectorAll("*")) {
    if (el.ownerSVGElement || el.classList.contains("backdrop") || el.closest(".backdrop")) continue;
    if (picked.some(p => p.contains(el)) || isLocked(el)) continue;
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || !inside(rectOf(el))) continue;
    picked.push(el);
  }
  const items = withGroups(picked.map(makeItem));
  if (additive && S.pick) {
    const have = new Set(S.pick.items.map(it => it.node));
    return setPick([...S.pick.items, ...items.filter(it => !have.has(it.node))]);
  }
  setPick(items);
}

// the preview was rebuilt: find the selected parts again in the new page by their place
function reattachPick() {
  if (!S.pick) return;
  const scenes = frameWin().document.querySelectorAll("#camera > .scene");
  const items = [];
  for (const it of S.pick.items) {
    if (!it.path) continue;
    let node = scenes[it.line];
    for (const k of it.path.split("/")) node = node && node.children[+k];
    if (node) items.push(makeItem(node));
  }
  items.length ? setPick(items, true) : clearPick();
}

function renderPickChip() {
  if (!S.pick) return;
  const movedAny = S.pick.items.some(it => it.tweak && (it.tweak.x || it.tweak.y || it.tweak.s !== 1));
  const canMove = S.pick.items.some(it => it.path);
  $("pickChip").hidden = false;
  const grouped = S.pick.items.some(it => (sceneData(it.line).part_groups || []).some(g => g.includes(it.path)));
  const tools = canMove ? `<span class="tools">
    ${S.pick.items.length > 1 ? `<button data-op="group" title="จัดกลุ่ม (Ctrl+G)">${icon("group")}</button>` : ""}
    ${grouped ? `<button data-op="ungroup" title="แยกกลุ่ม (Ctrl+Shift+G)">${icon("ungroup")}</button>` : ""}
    <button data-op="lock" title="ล็อก (Alt+Shift+L)">${icon("lock")}</button>
    <button data-op="hide" title="ซ่อน (Delete)">${icon("eye-off")}</button></span>` : "";
  $("pickChip").innerHTML = `${icon("target")}<span title="${esc(S.pick.desc)}">ชี้ที่ ${esc(S.pick.label)}${canMove ? " · ลากย้าย ลากมุมย่อขยาย" : ""}</span>${tools}${movedAny ? '<button class="reset" title="กลับไปตำแหน่งเดิม">รีเซ็ต</button>' : ""}<button class="close" title="ยกเลิก (Esc)">${icon("x")}</button>`;
  $("pickChip").querySelector(".close").onclick = clearPick;
  for (const b of $("pickChip").querySelectorAll("[data-op]")) b.onclick = () => partsOp(b.dataset.op);
  const reset = $("pickChip").querySelector(".reset");
  if (reset) reset.onclick = async () => {
    const items = S.pick.items.filter(it => it.path);
    for (const it of items) {
      Object.assign(it.tweak, { x: 0, y: 0, s: 1 });
      it.node.style.setProperty("translate", "0px 0px", "important");
      it.node.style.setProperty("scale", "1", "important");
      it.rect = rectOf(it.node);
    }
    S.pick.rect = unionRect(S.pick.items.map(it => it.rect));
    drawMarks();
    await saveTweaks(items);
  };
}

// The template turns pointer events off, so elementFromPoint only finds the backdrop. Instead,
// look through what is visible: words under the point win, then the smallest drawing part.
function hitTest(x, y) {
  const w = frameWin(), doc = w.document;
  const inside = r => r && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  let best = null, bestArea = Infinity;
  for (const el of doc.querySelectorAll("#camera *")) {
    if (el.classList.contains("scene") || el.classList.contains("backdrop") || isLocked(el)) continue;
    const isText = hasOwnText(el);
    const r = isText && !(el instanceof w.SVGElement) ? textRect(el, doc) : el.getBoundingClientRect();
    if (!inside(r) || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const area = r.width * r.height * (isText ? 0.01 : 1);
    if (area > 0 && area < W * H * 0.5 && area < bestArea) { best = el; bestArea = area; }
  }
  return best;
}
function clearPick() { S.pick = null; $("pickChip").hidden = true; drawMarks(); }
