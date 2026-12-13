"use strict";
let cid = null;
let voice = false;
const thread = document.getElementById("thread");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rupee = (v) => {
  const neg = v < 0; v = Math.abs(v);
  const [w, f] = String(Math.round(v * 100) / 100).split(".");
  const t = w.length > 3 ? w.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + w.slice(-3) : w;
  return (neg ? "−" : "") + "₹" + t + (f ? "." + f : "");
};
const fmt = (f) => (f.unit === "rs" ? rupee(f.value) : f.unit === "rs_per_qtl" ? rupee(f.value) + "/qtl" : `${f.value}${f.unit && !["count", "date", "text"].includes(f.unit) ? " " + f.unit : ""}`);

function renderReply(text, checks, facts) {
  let out = "", pos = 0;
  for (const c of checks) {
    if (c.start < pos || c.kind === "entity") continue;
    out += esc(text.slice(pos, c.start));
    const seg = text.slice(c.start, c.end);
    if (c.kind === "ok") out += `<span class="n-ok" data-fact="${c.fact}" title="${esc(c.message)}">${esc(seg.replace(/\s*\[[A-Z]+\d+\]$/, ""))}</span><span class="cite">${c.fact}</span>`;
    else if (c.kind === "bare") out += `<span class="n-ok" data-fact="${c.fact}" title="${esc(facts[c.fact]?.label || "")}">${esc(c.message)}</span><span class="cite">${c.fact}</span>`;
    else if (c.kind === "uncited") out += `<span class="n-grey" title="${esc(c.message)}">${esc(seg)}</span>`;
    else if (c.kind === "cluster") out += `<span class="cite${c.message ? " n-grey" : ""}" title="${esc(c.message || "sources")}">${esc(c.fact.split(",").join(" "))}</span>`;
    else out += `<span class="n-bad" title="${esc(c.message)}">${esc(seg)}</span>`;
    pos = c.end;
  }
  return out + esc(text.slice(pos));
}

function formula(call) {
  const a = call.envelope?.inputs || call.args;
  const parts = Object.entries(a).filter(([k, v]) => v !== null && v !== undefined && v !== "" && k !== "commodity")
    .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`);
  return `${call.tool}(${a.commodity ? a.commodity + (a.variety ? " · " + a.variety : "") + ", " : ""}${parts.join(", ")})`;
}

function receipt(call) {
  const e = call.envelope || {};
  const facts = (e.facts || []).map((f) => `<tr id="f-${call.letter}${f.id}"><td>${call.letter}${f.id}</td><td>${esc(f.label)}</td><td class="num">${esc(fmt(f))}</td><td class="lines">${(f.lines || []).slice(0, 12).join(" ")}${(f.lines || []).length > 12 ? " …" : ""}</td></tr>`).join("");
  const lines = e.lines_used || [];
  const sed = lines.length ? `sed -n '1p;${lines.slice(0, 40).join("p;")}p' data/prices.csv` : "";
  const ag = call.agreement?.status && call.agreement.status !== "unavailable" ? `<span class="agree">${esc(call.agreement.status === "agree" ? "recomputed independently: 2 of 2 agree" : "the two implementations " + call.agreement.status)}</span>` : "";
  const exc = (e.excluded || []).slice(0, 20).map((x) => `<li>${esc(x.mandi || "line " + x.line)}: ${esc(x.reason)}</li>`).join("");
  const assum = (e.assumptions || []).map((x) => `<li>${esc(x.about)}: ${esc(x.chose)}${x.other ? ` <i>(${esc(x.other)})</i>` : ""}</li>`).join("");
  return `<details><summary>Receipt ${call.letter}: ${call.tool} · ${call.latency_ms} ms${ag}</summary>
    <div class="formula">${esc(formula(call))}</div>
    ${call.diff ? `<div class="diff">${esc(call.diff)}</div>` : ""}
    ${e.rule ? `<p><b>Rule:</b> ${esc(e.rule)}</p>` : ""}${e.reason ? `<p><b>Why no answer:</b> ${esc(e.reason)}</p>` : ""}
    ${assum ? `<p><b>Read as:</b></p><ul>${assum}</ul>` : ""}
    <p class="lines">${esc(e.coverage || "")}</p>
    <table><tr><th>id</th><th>fact</th><th>value</th><th>CSV lines</th></tr>${facts}</table>
    ${exc ? `<p><b>Excluded:</b></p><ul>${exc}</ul>` : ""}
    ${sed ? `<p class="lines">Check the rows yourself: <code>${esc(sed)}</code></p>` : ""}
    ${e.facts ? `<p><a href="/api/export/${cid}/${call.letter}">Download as Excel (live formulas)</a> · <a href="/api/trace/${cid}" target="_blank">trace</a></p>` : ""}
  </details>`;
}

async function ask(q) {
  thread.insertAdjacentHTML("beforeend", `<div class="msg user"><span class="bubble">${esc(q)}</span></div>`);
  const holder = document.createElement("div");
  holder.className = "msg";
  holder.innerHTML = `<div class="reply"><div class="status">Reading the data…</div></div>`;
  thread.appendChild(holder);
  holder.scrollIntoView({ behavior: "smooth" });
  const btn = document.getElementById("send"); btn.disabled = true;
  try {
    const r = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: q, conversation_id: cid }) });
    const d = await r.json();
    cid = d.conversation_id;
    const counts = d.check_counts || {};
    const bad = (counts.mismatch || 0) + (counts.stray || 0) + (counts.entity || 0) + (counts.unknown || 0);
    holder.innerHTML = `<div class="reply">
      ${d.status?.length ? `<div class="status">${esc(d.status.join(" · "))}</div>` : ""}
      <div>${renderReply(d.reply, d.checks || [], d.facts || {})}</div>
      ${(d.checks || []).filter((c) => c.kind === "entity").map((c) => `<div class="checks n-bad">${esc(c.message)} (${c.fact})</div>`).join("")}
      <div class="checks">${counts.ok || 0} numbers checked against the data${counts.bare ? `, ${counts.bare} filled in` : ""}${bad ? ` · <b class="n-bad">${bad} flagged</b>` : ""}${counts.uncited ? ` · ${counts.uncited} not cited` : ""} · ${d.latency_ms} ms · ₹${(d.cost_rs || 0).toFixed(3)}</div>
      ${voice && d.reply ? `<button type="button" class="listen">▶ Listen</button>` : ""}
      ${(d.calls || []).map(receipt).join("")}
    </div>`;
    const lb = holder.querySelector(".listen");
    if (lb) listen(lb, d.reply);
    holder.querySelectorAll(".n-ok").forEach((el) => el.addEventListener("click", () => {
      const row = document.getElementById("f-" + el.dataset.fact);
      if (row) { row.closest("details").open = true; row.classList.add("hl"); row.scrollIntoView({ behavior: "smooth", block: "center" }); setTimeout(() => row.classList.remove("hl"), 1800); }
    }));
  } catch (e) {
    holder.innerHTML = `<div class="reply n-bad">The service did not answer (${esc(e.message)}).</div>`;
  } finally { btn.disabled = false; }
}

document.getElementById("ask").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const q = document.getElementById("q").value.trim();
  if (q) { document.getElementById("q").value = ""; ask(q); }
});
document.getElementById("q").addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); document.getElementById("ask").requestSubmit(); } });
fetch("/api/health").then((r) => r.json()).then((h) => {
  document.getElementById("model").textContent = h.model;
  voice = !!h.voice;
  if (voice && navigator.mediaDevices) mic.hidden = false;
});

// Voice. Listening costs Rs 2 per 1,000 characters, so the button shows the price first and plays only on a click.
async function listen(btn, reply) {
  const est = await (await fetch("/api/tts/estimate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: reply }) })).json();
  btn.textContent = `▶ Listen (₹${est.cost_rs.toFixed(2)})`;
  let url = null;
  btn.addEventListener("click", async () => {
    if (!url) {
      btn.disabled = true; btn.textContent = "Preparing audio…";
      const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: reply }) });
      btn.disabled = false;
      if (!r.ok) { btn.textContent = "Audio failed"; return; }
      url = URL.createObjectURL(await r.blob());
      btn.textContent = "▶ Play again";
    }
    new Audio(url).play();
  });
}

// Speaking the question: the transcript goes into the box for the manager to check before asking, because a
// misheard quantity ("160" heard as "116") would change the answer.
const mic = document.getElementById("mic");
let rec = null, chunks = [], started = 0, timer = null;
mic.addEventListener("click", async () => {
  if (rec) { rec.stop(); return; }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
  catch (e) { document.getElementById("heard").textContent = "microphone not allowed"; return; }
  const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
  rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  chunks = []; started = Date.now();
  rec.ondataavailable = (ev) => chunks.push(ev.data);
  rec.onstop = async () => {
    clearTimeout(timer); stream.getTracks().forEach((tr) => tr.stop());
    const secs = (Date.now() - started) / 1000, blob = new Blob(chunks, { type: rec.mimeType });
    rec = null; mic.textContent = "🎤"; mic.classList.remove("on");
    document.getElementById("heard").textContent = "transcribing…";
    const fd = new FormData();
    fd.append("file", blob, blob.type.includes("mp4") ? "question.m4a" : "question.webm");
    fd.append("seconds", String(secs));
    const r = await fetch("/api/stt", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok) { document.getElementById("heard").textContent = d.detail || "could not transcribe"; return; }
    const q = document.getElementById("q");
    q.value = d.transcript; q.focus();
    document.getElementById("heard").textContent = `heard (${d.language_code || "?"}${d.cost_rs ? `, ₹${d.cost_rs.toFixed(3)}` : ""}): check it, then Ask`;
  };
  rec.start(); mic.textContent = "■"; mic.classList.add("on");
  timer = setTimeout(() => rec && rec.stop(), 29000);    // Saaras REST takes up to 30 s
});
