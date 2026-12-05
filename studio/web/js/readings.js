// Hearing words and fixing how they are read (hear, sayTools, fixReading).
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ hearing words
const speakAudio = new Audio();
async function hear(text, real) {
  try {
    status(real ? "กำลังพากย์ด้วยเสียงจริง…" : "กำลังสร้างเสียง…");
    const r = await api("/api/speak", { method: "POST", body: { text, real } });
    status("");
    speakAudio.src = r.audio;
    speakAudio.play();
  } catch (e) { status(e.message, true); }
}

// a small bar in the sub editor when words are selected: hear them, or fix how they are read
function sayTools(ed, i, ta) {
  const bar = ed.querySelector(".sayTools");
  const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd).trim();
  if (!sel) { bar.hidden = true; return; }
  bar.hidden = false;
  bar.innerHTML = `<span class="sel" title="${esc(sel)}">"${esc(sel)}"</span>
    <button type="button" data-a="free">${icon("play")}ฟัง</button>
    <button type="button" data-a="real" title="ใช้เครดิตประมาณ ${sel.length}">${icon("mic")}เสียงจริง (~${sel.length})</button>
    <button type="button" data-a="fix">${icon("text")}แก้คำอ่าน</button>`;
  const start = ta.selectionStart, end = ta.selectionEnd;
  bar.onclick = e => {
    const a = e.target.closest("button")?.dataset.a;
    if (a === "free") hear(sel, false);
    if (a === "real") hear(sel, true);
    if (a === "fix") fixReading(i, ta, sel, start, end);
  };
}

async function fixReading(i, ta, word, start, end) {
  const body = `
    <p>คำที่เลือก: <b>${esc(word)}</b></p>
    <label class="fine">ให้อ่านว่า (เขียนเป็นภาษาไทยตามเสียงที่ต้องการ)</label>
    <div class="line" style="display:flex;gap:8px"><input id="fixRead" value="${esc(word)}" style="flex:1"><button type="button" id="fixHear">${icon("play")}ฟัง</button></div>
    <label class="fine"><input type="checkbox" id="fixAll" checked> เปลี่ยนทุกฉากที่มีคำนี้</label>
    <label class="fine"><input type="checkbox" id="fixSpell" checked> สะกดผิด: แก้คำบนจอและชื่อเฉพาะด้วย และเตือนถ้าคลิปต่อไปสะกดแบบเดิม (เอาติ๊กออกถ้าแค่เขียนให้เสียงอ่านถูก แต่บนจอสะกดแบบเดิม)</label>
    <label class="fine">ถ้าคำนี้มาจากคำภาษาอังกฤษ ใส่ไว้ด้วย คลิปต่อไปจะอ่านแบบนี้เอง (say_glossary)</label>
    <input id="fixEn" placeholder="เช่น Ballon d&#39;Or (เว้นว่างได้)">`;
  const go = ask({ title: "แก้คำอ่าน", icon: "text", body, actions: [{ label: "ยกเลิก" }, { label: "ใช้คำอ่านนี้", primary: true, value: true }] });
  for (const inp of $("dialogBody").querySelectorAll("input:not([type=checkbox])")) {
    Object.assign(inp.style, { background: "var(--raised)", border: "1px solid var(--line)", borderRadius: "6px", padding: "6px 9px" });
  }
  $("fixHear").onclick = () => hear($("fixRead").value.trim(), false);
  $("fixRead").select();
  const ok = await go;
  const read = $("fixRead").value.trim(), all = $("fixAll").checked, spelling = $("fixSpell").checked, en = $("fixEn").value.trim();
  if (ta.isConnected) ta.focus();
  if (!ok || !read || read === word && !en) return;
  if (read !== word) {
    // the open editor holds this line's newest words: save them first, then the server swaps the
    // word in say and in every cue that waits for it (and on screen, when it was misspelled)
    if (ta.isConnected) {
      ta.value = all ? ta.value.split(word).join(read) : ta.value.slice(0, start) + read + ta.value.slice(end);
      queueSave(i, "say", ta.value);
    }
    clearTimeout(S.saving);
    try {
      await saveNow();
      status("กำลังแก้คำอ่าน…");
      const r = await api(`/api/p/${S.slug}/reading`, { method: "POST", body: { word, read, spelling, lines: all ? null : [i] } });
      const st = await api(`/api/p/${S.slug}`);
      S.state = st; S.stamp = st.stamp;
      renderTop(); renderIssues(); renderLen(); renderFacts(); renderTimeline();
      await refreshPreview();
      status(`แก้ "${word}" เป็น "${read}" แล้ว ${r.lines.length} ฉาก` + (spelling ? " · คลิปต่อไปจะเตือนถ้าสะกดแบบเดิม" : ""));
    } catch (e) { status("แก้คำอ่านไม่สำเร็จ: " + e.message, true); return; }
  }
  if (en) {
    await api("/api/glossary", { method: "POST", body: { word: en, reading: read } });
    status(`บันทึกแล้ว: "${en}" อ่านว่า "${read}" ในคลิปต่อไป`);
  }
}
