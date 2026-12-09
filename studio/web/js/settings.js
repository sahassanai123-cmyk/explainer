// The settings dialog.
// One of the Studio page's scripts (see index.html for the order); globals are shared.

// ------------------------------------------------------------------ settings
async function openSettings() {
  const d = $("dialog");
  const draw = st => {
    const c = st.claude, el = st.eleven, u = el.usage;
    $("dialogBody").innerHTML = `
      <div class="setRow">
        <h4>${icon("user")}บัญชี Claude</h4>
        <div class="state ${c.loggedIn ? "ok" : "bad"}">${c.loggedIn ? `เชื่อมแล้ว · ${esc(c.email || "")}${c.plan ? ` · แพ็กเกจ ${esc(c.plan)}` : ""}` : c.found ? "ยังไม่ได้เชื่อม" : "ไม่พบ Claude Code ในเครื่อง"}</div>
        <p class="fine">ใช้เขียนบท ออกแบบฉาก และแชทสั่งแก้ ผ่านแพ็กเกจ Claude ที่จ่ายรายเดือน ไม่ต้องใช้ API key</p>
        <div class="line"><label style="min-width:70px">รุ่นที่ใช้</label><select id="setModel">${[
          ["", "ค่าเริ่มต้นของบัญชี (ปกติคือ Opus)"], ["opus", "Opus · เขียนบทดีสุด กินโควตามากสุด"],
          ["sonnet", "Sonnet · ดีเกือบเท่า ประหยัดโควตากว่ามาก"], ["haiku", "Haiku · เร็วและประหยัดสุด เหมาะกับแก้เล็กๆ"]]
          .map(([v, n]) => `<option value="${v}"${v === (st.claude_model || "") ? " selected" : ""}>${n}</option>`).join("")}</select><span class="fine" id="modelMsg"></span></div>
        <p class="fine">โควตา 5 ชั่วโมงใช้ร่วมกับแอป Claude ถ้าชนบ่อย ลองเปลี่ยนเป็น Sonnet มีผลกับงานถัดไป</p>
        ${c.found ? `<div class="line"><button type="button" id="setLogin">${icon("user")}${c.loggedIn ? "เปลี่ยนบัญชี" : "เชื่อมบัญชี"}</button><button type="button" id="setRecheck" class="ghost">ตรวจอีกครั้ง</button></div>
        <p class="fine" id="loginHelp" hidden>หน้าต่างดำจะเปิดพร้อมเบราว์เซอร์ ล็อกอินแล้วคัดลอกรหัสที่ได้ไปวางในหน้าต่างดำ กด Enter แล้วกด "ตรวจอีกครั้ง"</p>` : ""}
      </div>
      <div class="setRow">
        <h4>${icon("key")}ElevenLabs (เสียงจริง)</h4>
        <div class="state ${el.set && !el.error ? "ok" : "bad"}">${el.set ? (el.error ? esc(el.error) : `ใส่คีย์แล้ว (${esc(el.masked)})`) : "ยังไม่ได้ใส่คีย์"}</div>
        ${u ? `<div class="meter"><i style="width:${u.limit ? Math.min(100, (u.used / u.limit) * 100) : 0}%"></i></div>
        <p class="fine">เหลือ ${u.left.toLocaleString()} จาก ${u.limit.toLocaleString()} เครดิต · แพ็กเกจ ${esc(u.tier || "")}${u.resets ? ` · รีเซ็ต ${new Date(u.resets * 1000).toLocaleDateString("th-TH")}` : ""}</p>` : ""}
        ${el.note ? `<p class="fine">${esc(el.note)}</p>` : ""}
        <div class="line"><input id="elKey" type="password" placeholder="${el.set ? "ใส่คีย์ใหม่เพื่อเปลี่ยน" : "วาง API key จาก elevenlabs.io"}" autocomplete="off"><button type="button" id="elSave">บันทึก</button>${el.set ? `<button type="button" id="elDel" class="ghost">ลบ</button>` : ""}</div>
        <p class="fine">หาคีย์ได้ที่ elevenlabs.io › Developers › API Keys คีย์เก็บไว้ในตัวแปรของ Windows บนเครื่องนี้เท่านั้น · เสียงที่ใช้: ${esc(st.voice.name || "")} · ${esc(st.voice.model || "")}</p>
        <p class="fine" id="elMsg"></p>
      </div>
      <div class="setRow">
        <h4>${icon("wave")}เสียงพรีวิว และ Google Gemini</h4>
        <p class="fine">${st.preview?.provider === "gemini" && st.gemini?.set
          ? `พรีวิวใช้ Google Gemini TTS (เสียง ${esc(st.preview.voice || "")}) ถ้าโควตาฟรีวันนี้หมดจะใช้ Edge TTS (${esc(st.voice.preview || "")}) แทน`
          : `พรีวิวใช้ Edge TTS (${esc(st.voice.preview || "")}) ฟรี ถ้า Edge ไม่ตอบจะใช้เสียง Google แปลภาษาแทน`}</p>
        <p class="fine">ตอนกด "พากย์เสียงจริง" เลือกได้ว่าจะใช้ ElevenLabs (ใช้เครดิต) หรือ Gemini (เสียง ${esc(st.preview?.voice || "")} ฟรีตามโควตารายวัน ต้องใส่คีย์ด้านล่าง)</p>
        <div class="state ${st.gemini?.set ? "ok" : "bad"}">Google AI Studio: ${st.gemini?.set ? `ใส่คีย์แล้ว (${esc(st.gemini.masked)})` : "ยังไม่ได้ใส่คีย์ (ใช้เสียง Edge)"}</div>
        ${st.gemini?.set && st.gemini.usage ? `<p class="fine">Gemini ${geminiUsage(st.gemini.usage)} นับทุกครั้งที่ขอเสียงจาก Gemini (พรีวิวด้วย เพราะใช้โควตาเดียวกัน)</p>` : ""}
        <div class="line"><input id="gmKey" type="password" placeholder="${st.gemini?.set ? "ใส่คีย์ใหม่เพื่อเปลี่ยน" : "วาง API key จาก aistudio.google.com"}" autocomplete="off"><button type="button" id="gmSave">บันทึก</button>${st.gemini?.set ? `<button type="button" id="gmDel" class="ghost">ลบ</button>` : ""}</div>
        <p class="fine">หาคีย์ได้ที่ aistudio.google.com › Get API key (ฟรี) คีย์เก็บไว้ในตัวแปรของ Windows บนเครื่องนี้เท่านั้น</p>
        <p class="fine" id="gmMsg"></p>
      </div>
      <div class="setRow">
        <h4>${icon("user")}ชื่อช่อง (แยกตามสไตล์)</h4>
        <p class="fine">คลิปใหม่ของแต่ละสไตล์จะใส่ชื่อนี้ให้เอง เว้นว่างได้ถ้าไม่ต้องการ และแก้เป็นชื่ออื่นได้ทีละคลิปในหน้าสร้างคลิป</p>
        ${[["explainer", "อธิบาย", "ป้ายมุมซ้ายบน เช่น BEHIND THE PITCH"], ["documentary", "สารคดี", "ป้าย @ ตรงกลางด้านล่าง เช่น @BehindThePitch"], ["editorial", "นิตยสาร", "ป้าย @ ตรงกลางด้านล่าง"], ["viral", "ไวรัล", "ป้าย @ ตรงกลางด้านล่าง"], ["town", "เมือง 3D", "ป้าย @ ตรงกลางด้านล่าง"]]
          .map(([k, name, ph]) => `<div class="line"><label style="min-width:70px">${name}</label><input class="chIn" data-style="${k}" value="${esc(st.channels?.[k] || "")}" placeholder="${ph}" maxlength="40"></div>`).join("")}
        <div class="line"><button type="button" id="chSave">บันทึกชื่อช่อง</button><span class="fine" id="chMsg"></span></div>
      </div>
      <p class="fine">คลิปเก็บที่ ${esc(st.output_dir)}</p>`;
    $("chSave").addEventListener("click", async () => {
      const body = Object.fromEntries([...document.querySelectorAll(".chIn")].map(i => [i.dataset.style, i.value.trim()]));
      try { await api("/api/settings/channels", { method: "POST", body }); $("chMsg").textContent = "บันทึกแล้ว"; S.channels = body; }
      catch (e) { $("chMsg").textContent = e.message; }
    });
    $("setModel").addEventListener("change", async () => {
      try { await api("/api/settings/claude-model", { method: "POST", body: { model: $("setModel").value } }); $("modelMsg").textContent = "บันทึกแล้ว"; }
      catch (e) { $("modelMsg").textContent = e.message; }
    });
    $("setLogin")?.addEventListener("click", async () => { await api("/api/settings/claude-login", { method: "POST" }); $("loginHelp").hidden = false; });
    $("setRecheck")?.addEventListener("click", reload);
    const saveKey = async key => {
      $("elMsg").style.color = "";
      $("elMsg").textContent = key ? "กำลังตรวจคีย์กับ ElevenLabs…" : "กำลังลบ…";
      try { await api("/api/settings/eleven", { method: "POST", body: { key } }); reload(); }
      catch (e) { $("elMsg").textContent = e.message; $("elMsg").style.color = "var(--err)"; }
    };
    $("elSave").addEventListener("click", () => { const k = $("elKey").value.trim(); if (k) saveKey(k); });
    $("elKey").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("elSave").click(); } });
    $("elDel")?.addEventListener("click", () => saveKey(""));
    const saveGm = async key => {
      $("gmMsg").style.color = "";
      $("gmMsg").textContent = key ? "กำลังตรวจคีย์กับ Google…" : "กำลังลบ…";
      try { await api("/api/settings/gemini", { method: "POST", body: { key } }); reload(); }
      catch (e) { $("gmMsg").textContent = e.message; $("gmMsg").style.color = "var(--err)"; }
    };
    $("gmSave").addEventListener("click", () => { const k = $("gmKey").value.trim(); if (k) saveGm(k); });
    $("gmKey").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("gmSave").click(); } });
    $("gmDel")?.addEventListener("click", () => saveGm(""));
  };
  const reload = async () => { $("dialogBody").innerHTML = '<p class="muted">กำลังโหลด…</p>'; draw(await api("/api/settings")); checkClaude(); };
  $("dialogTitle").innerHTML = icon("gear") + "ตั้งค่า";
  $("dialogActions").innerHTML = '<button value="0" class="primary">เสร็จ</button>';
  d.showModal();
  await reload();
}
$("settingsBtn").onclick = openSettings;
