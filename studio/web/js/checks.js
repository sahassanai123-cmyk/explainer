// Layout checks in the preview (scanLayout, restRect, boxOf, drawMarks), the issues list and
// the facts and names panel.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ layout checks in the preview
// Every scene is shown at the moment just before it hands over; visible text is measured for
// running off the screen, spilling out of its box, a Thai word split across lines, and a word
// left alone on its own line.
async function scanLayout() {
  const w = frameWin(), doc = w.document;
  if (!w.seekTo) return;
  const keep = currentTime();
  const seg = new Intl.Segmenter("th", { granularity: "word" });
  const found = [];
  for (let i = 0; i < S.info.lines.length; i++) {
    const l = S.info.lines[i];
    const t = Math.max(l.start + 0.2, l.end - 0.35);
    await w.seekTo(t, Math.round(t * FPS));
    const seen = new Set();
    for (const el of doc.querySelectorAll("#stage *")) {
      if (!hasOwnText(el) || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      // measure the letters, not the element: a full-width block is fine while its words fit
      const r = el instanceof w.SVGElement ? el.getBoundingClientRect() : textRect(el, doc);
      if (!r || r.width < 2 || r.height < 2) continue;
      const text = el.textContent.trim().slice(0, 30);
      const add = (level, msg, rect = r) => {
        const key = msg + text;
        if (seen.has(key)) return;
        seen.add(key);
        found.push({ line: i + 1, level, text: `ภาพ: "${text}" ${msg}`, t, rect: { x: rect.left, y: rect.top, w: rect.width, h: rect.height } });
      };
      const svg = el instanceof w.SVGElement;
      // a decoration made only of punctuation (the big “ on a quote card) hangs outside its box
      // on purpose, and its line box is far taller than the glyph: only the screen edge counts
      const decor = !/[\p{L}\p{N}]/u.test(el.textContent);
      const box = svg || decor ? null : boxOf(el, w);
      // a reveal mask (a box that clips) slides its words in and out of view during the scene's
      // entrance and exit: measure them where they rest, not mid-slide. The slide can sit on a
      // wrapper (a big Thai word is a span inside the sliding span), so every element up to the
      // mask is put back where it rests.
      const rest = box && clips(box, w) ? restRect(el, doc, box) : null;
      const rr = rest || r;
      if (rr.left < -4 || rr.right > W + 4 || rr.top < -4 || rr.bottom > H + 4) { add("error", "ล้นออกนอกจอ", rr); continue; }
      if (box) {
        const b = box.getBoundingClientRect();
        if (rr.left < b.left - 4 || rr.right > b.right + 4 || rr.top < b.top - 4 || rr.bottom > b.bottom + 4) add("error", "ใหญ่เกินกรอบ", rr);
        // still sliding in this close to the cut: the word lands in the line's last moment
        else if (rest && Math.abs(r.top - rest.top) + Math.abs(r.left - rest.left) > rest.height * 0.25) {
          add("warn", "ขึ้นช้าไป ยังเลื่อนเข้าไม่สุดตอนตัดฉาก: ให้คำนี้มาก่อนท้ายประโยค หรือเติมคำหลังมันในบทพูด", r);
        }
      }
      // letters on a turned part (the label of a spinning record) step down the screen one by
      // one, which reads as a new line: rows are measured with the turn taken off for a moment
      const turned = turnedAncestors(el, w);
      const saved = turned.map(a => a.getAttribute("style"));
      for (const a of turned) { a.style.setProperty("transform", "none", "important"); a.style.setProperty("rotate", "none", "important"); }
      for (const node of el.childNodes) {
        if (node.nodeType !== 3 || !node.textContent.trim()) continue;
        const rows = lineRows(node, doc);
        if (rows.length < 2) continue;
        const bounds = new Set([...seg.segment(node.textContent)].map(s => s.index));
        for (const row of rows.slice(1)) {
          const k = row.start;
          if (!bounds.has(k) && /[฀-๿]/.test(node.textContent[k - 1] || "") && /[฀-๿]/.test(node.textContent[k] || "")) {
            add("error", `ตัดคำกลางคำ ("${node.textContent.slice(Math.max(0, k - 4), k)}|${node.textContent.slice(k, k + 4)}")`);
          }
        }
        const last = rows[rows.length - 1];
        const lastText = node.textContent.slice(last.start).trim();
        const widest = Math.max(...rows.map(x => x.width));
        if ([...seg.segment(lastText)].filter(s => s.isWordLike).length <= 1 && last.width < widest * 0.3) {
          add("warn", `คำเดียวตกบรรทัด ("${lastText}")`);
        }
      }
      turned.forEach((a, k) => saved[k] == null ? a.removeAttribute("style") : a.setAttribute("style", saved[k]));
    }
  }
  await w.seekTo(keep, Math.round(keep * FPS));
  S.layout = found;
  renderIssues(); renderSceneIssues(); renderTimeline();
}

const clips = (box, w) => w.getComputedStyle(box).overflow !== "visible";
// the text's rectangle with the animated shifts taken out (scale and rotation stay): its own and
// every wrapper's up to the box that clips it
function restRect(el, doc, box) {
  const w = doc.defaultView, moved = [];
  for (let p = el; p && p !== box; p = p.parentElement) {
    const m = w.getComputedStyle(p).transform;
    if (!m || m === "none") continue;
    const t = new w.DOMMatrix(m);
    if (!t.m41 && !t.m42) continue;
    moved.push([p, p.style.getPropertyValue("transform"), p.style.getPropertyPriority("transform")]);
    t.m41 = 0; t.m42 = 0;
    p.style.setProperty("transform", t.toString(), "important");
  }
  if (!moved.length) return null;
  const r = textRect(el, doc);
  for (const [p, keep, prio] of moved) p.style.setProperty("transform", keep, prio);
  return r;
}
const hasOwnText = el =>[...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());

// the area the element's own words cover
function textRect(el, doc) {
  const range = doc.createRange();
  let box = null;
  for (const node of el.childNodes) {
    if (node.nodeType !== 3 || !node.textContent.trim()) continue;
    range.selectNodeContents(node);
    const r = range.getBoundingClientRect();
    if (!r.width) continue;
    box = box ? { left: Math.min(box.left, r.left), top: Math.min(box.top, r.top), right: Math.max(box.right, r.right), bottom: Math.max(box.bottom, r.bottom) } : { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
  }
  return box && { ...box, width: box.right - box.left, height: box.bottom - box.top };
}

// the nearest ancestor drawn as a box (background, border or clipped), which text should stay inside
function boxOf(el, w) {
  for (let p = el.parentElement; p && p.id !== "camera" && p.id !== "stage"; p = p.parentElement) {
    if (p.classList.contains("scene")) return null;
    const cs = w.getComputedStyle(p);
    const painted = cs.backgroundColor !== "rgba(0, 0, 0, 0)" || cs.backgroundImage !== "none" || parseFloat(cs.borderTopWidth) > 0;
    if (painted || cs.overflow !== "visible") return p;
  }
  return null;
}

// lines a text node wraps onto: where each starts (character index) and how wide it is
// el and the elements around it that are turned (rotated or skewed), nearest first
function turnedAncestors(el, w) {
  const out = [];
  for (let a = el; a && a.id !== "stage"; a = a.parentElement) {
    const cs = w.getComputedStyle(a), m = cs.transform;
    const rot = cs.rotate && cs.rotate !== "none" && parseFloat(cs.rotate.split(" ").pop()) !== 0;
    if (rot || (m && m !== "none" && /^matrix\(/.test(m) && m.slice(7, -1).split(",").slice(1, 3).some(v => Math.abs(parseFloat(v)) > 1e-4))) out.push(a);
  }
  return out;
}
function lineRows(node, doc) {
  const range = doc.createRange();
  const rows = [];
  for (let i = 0; i < node.textContent.length; i++) {
    range.setStart(node, i); range.setEnd(node, i + 1);
    const rect = range.getClientRects()[0];
    if (!rect || !rect.width) continue;
    const row = rows[rows.length - 1];
    if (!row || rect.top > row.top + rect.height * 0.6) rows.push({ start: i, top: rect.top, left: rect.left, right: rect.right });
    else { row.left = Math.min(row.left, rect.left); row.right = Math.max(row.right, rect.right); }
  }
  return rows.map(r => ({ ...r, width: r.right - r.left }));
}

// red boxes over problems in the scene on screen; blue boxes over the picked parts, with one
// box around all of them carrying the resize handle
function drawMarks() {
  const s = S.scale || 1;
  const box = (r, cls, inner = "") =>
    `<div class="mark ${cls}" style="left:${r.x * s - 3}px;top:${r.y * s - 3}px;width:${r.w * s + 6}px;height:${r.h * s + 6}px">${inner}</div>`;
  let html = S.playing ? "" : S.layout.filter(m => m.line === S.cur + 1).map(m => box(m.rect, "")).join("");
  if (S.pick && !S.playing) {
    const items = S.pick.items;
    if (items.length > 1) html += items.map(it => box(it.rect, "part")).join("");
    html += box(S.pick.rect, "pick", items.some(it => it.path) ? '<span class="handle"></span>' : "");
  }
  for (const g of (S.drag && S.guides) || []) {
    html += g.x != null ? `<div class="guide v" style="left:${g.x * s}px"></div>` : `<div class="guide h" style="top:${g.y * s}px"></div>`;
  }
  if (S.marquee) {
    const m = S.marquee;
    html += `<div class="marquee" style="left:${Math.min(m.x0, m.x1) * s}px;top:${Math.min(m.y0, m.y1) * s}px;width:${Math.abs(m.x1 - m.x0) * s}px;height:${Math.abs(m.y1 - m.y0) * s}px"></div>`;
  }
  $("marks").innerHTML = html;
}

// ------------------------------------------------------------------ issues
function allIssues() {
  if (!S.state) return [];
  return [...S.layout, ...S.state.check, ...S.state.names];
}
function renderIssues() {
  const list = allIssues();
  const errs = list.filter(x => x.level === "error").length;
  $("issueCount").hidden = !list.length;
  $("issueCount").textContent = list.length;
  $("issueCount").classList.toggle("warn", !errs);
  $("issues").innerHTML = list.length ? list.map((x, k) =>
    `<div class="issue ${x.level}" data-k="${k}">${icon(x.level === "error" ? "alert" : "alert")}<div><small>${x.line ? "ฉาก " + x.line : "ทั้งคลิป"} · ${x.level === "error" ? "ต้องแก้ก่อนส่งออก" : "ควรดู"}</small>${esc(x.text)}${x.line && x.text.includes("ยังไม่มีภาพ") ? `<div class="fix"><button type="button" class="sm" data-media="${x.line - 1}">${icon("folder")}ใส่ภาพ</button></div>` : ""}</div></div>`).join("")
    : `<div class="allClear">${icon("check")}ไม่พบปัญหา</div>`;
  for (const b of $("issues").querySelectorAll("[data-media]")) b.onclick = e => { e.stopPropagation(); chooseMedia(+b.dataset.media); };
  for (const d of $("issues").children) {
    const x = list[+d.dataset.k];
    if (x && x.line) d.onclick = () => { pause(); selectScene(x.line - 1, true); seek(x.t ?? S.info.lines[x.line - 1].start + 0.05); };
  }
  $("renderBtn").disabled = errs > 0;
  $("renderBtn").title = errs ? `ยังมี ${errs} จุดที่ต้องแก้ (ดูแท็บตรวจงาน)` : "สร้างไฟล์ MP4 (เลือกเสียงจริงหรือเสียงฟรีได้)";
}

// ------------------------------------------------------------------ facts and names
function renderFacts() {
  const st = S.state.studio || {};
  const facts = st.facts || [];
  $("facts").innerHTML = facts.length ? facts.map(f => `
    <div class="fact">
      <div class="meta"><span>ฉาก ${esc(f.line ?? "?")}</span><span class="st ${f.checked ? "ok" : "no"}">${f.checked ? "ตรวจแหล่งแล้ว" : "ยังไม่ยืนยัน"}</span></div>
      <div>${esc(f.claim)}</div>
      ${f.source ? `<a href="${esc(f.source)}" target="_blank" rel="noreferrer">${icon("link")}${esc(f.source)}</a>` : ""}
    </div>`).join("")
    : '<div class="muted">ยังไม่มีรายการ สั่งในแชทได้ว่า "ตรวจข้อมูลทุกฉากแล้วใส่แหล่งที่มา"</div>';
  if (document.activeElement !== $("namesBox")) $("namesBox").value = (st.names || []).join("\n");
}
$("namesSave").onclick = async () => {
  const names = $("namesBox").value.split("\n").map(s => s.trim()).filter(Boolean);
  try {
    // saving also puts the right spelling into the script where a line has a near-miss
    const r = await api(`/api/p/${S.slug}/studio`, { method: "PUT", body: { names, fix: true } });
    await loadState(); renderSceneIssues();
    const fixed = r.fixed || [];
    if (fixed.length) {
      await refreshPreview();
      status(`บันทึกชื่อแล้ว · แก้ในบท ${fixed.length} จุด: ` + fixed.map(f => `ฉาก ${f.line} "${f.old}" → "${f.new}"`).join(", ") + " (Ctrl+Z ย้อนได้)");
    } else status("บันทึกชื่อแล้ว · ในบทไม่มีชื่อที่สะกดเพี้ยน");
  } catch (e) { status("บันทึกชื่อไม่สำเร็จ: " + e.message, true); }
};
