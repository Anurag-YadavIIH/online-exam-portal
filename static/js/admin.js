// Admin console: exams and questions, live monitoring and results, participants, settings.
let ADMIN = null, EXAMS = [], currentView = "exams", refreshTimer = null, selectedExam = null;
const $ = (id) => document.getElementById(id);
const fmtDate = (ts) => (ts ? new Date(ts * 1000).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "");
const secs = (n) => (n == null ? "" : `${Math.floor(n / 60)}m ${Math.round(n % 60)}s`);

function ask(message, okLabel = "Yes", danger = true) {
  return new Promise((resolve) => modal(`<h2>Please confirm</h2><p>${message}</p><div class="actions">
      <button class="btn ghost" data-no>Cancel</button><button class="btn ${danger ? "danger" : ""}" data-yes>${okLabel}</button></div>`, {
    onMount(m, close) {
      m.querySelector("[data-no]").onclick = () => { close(); resolve(false); };
      m.querySelector("[data-yes]").onclick = () => { close(); resolve(true); };
    },
  }));
}
async function run(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(okMsg); return r; }
  catch (err) { if (err.status === 401) return showLogin(); toast(err.message, true, 6000); throw err; }
}

// ------------------------------------------------------------ auth
async function init() {
  try { ADMIN = await api("/api/admin/me"); showApp(); } catch { showLogin(); }
}
function showLogin() {
  clearInterval(refreshTimer);
  $("loginView").classList.remove("hidden"); $("appView").classList.add("hidden");
  $("logoutBtn").classList.add("hidden"); $("who").textContent = "";
}
$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("loginErr").classList.add("hidden");
  try {
    await api("/api/admin/login", { method: "POST", body: { email: aEmail.value, password: aPass.value } });
    ADMIN = await api("/api/admin/me");
    showApp();
  } catch (err) { $("loginErr").textContent = err.message; $("loginErr").classList.remove("hidden"); }
});
$("logoutBtn").onclick = async () => { await api("/api/admin/logout", { method: "POST" }).catch(() => {}); showLogin(); };

function showApp() {
  $("loginView").classList.add("hidden"); $("appView").classList.remove("hidden");
  $("logoutBtn").classList.remove("hidden"); $("who").textContent = ADMIN.email;
  show(currentView);
}
document.querySelectorAll("#mainTabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

function show(view) {
  currentView = view;
  clearInterval(refreshTimer);
  document.querySelectorAll("#mainTabs button").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
  ({ exams: viewExams, results: viewResults, participants: viewParticipants, settings: viewSettings })[view]();
}

// ------------------------------------------------------------ exams list
async function viewExams() {
  EXAMS = await run(() => api("/api/admin/exams"));
  $("view").innerHTML = `
    <div class="toolbar">
      <h2 class="grow" style="margin:0">Exams</h2>
      <a class="btn ghost" href="/question_template.csv" download>Download question CSV template</a>
      <button class="btn" id="newExam">+ New exam</button>
    </div>
    ${ADMIN.smtp_configured ? "" : `<div class="notice" style="margin-bottom:14px">Email is not configured yet: result emails are being saved to the server's outbox folder instead of being sent. Set BREVO_API_KEY (or SMTP_*) before the exam.</div>`}
    <div class="table-wrap"><table class="data"><thead><tr>
      <th>Exam</th><th>Questions</th><th>Duration</th><th>Pass</th><th>Attempts</th><th>Live now</th><th>Status</th><th></th>
    </tr></thead><tbody>
    ${EXAMS.map((e) => `<tr>
      <td><b>${esc(e.title)}</b><div class="small muted">${esc(e.title_en)} · <span class="mono">${esc(e.id)}</span></div></td>
      <td>${e.question_count}</td><td>${e.duration_minutes} min</td><td>${e.pass_percent}%</td>
      <td>${e.attempt_count}</td><td>${e.live_count ? `<span class="badge amber">${e.live_count}</span>` : "0"}</td>
      <td><span class="badge ${e.is_active ? "green" : "gray"}">${e.is_active ? "Open" : "Closed"}</span></td>
      <td style="white-space:nowrap">
        <button class="btn sm secondary" data-edit="${esc(e.id)}">Edit</button>
        <button class="btn sm secondary" data-res="${esc(e.id)}">Results</button>
        <button class="btn sm ghost" data-toggle="${esc(e.id)}" data-active="${e.is_active}">${e.is_active ? "Close" : "Open"}</button>
        <button class="btn sm ghost" data-del="${esc(e.id)}" style="color:var(--red)">Delete</button>
      </td></tr>`).join("") || `<tr><td colspan="8" class="muted">No exams yet.</td></tr>`}
    </tbody></table></div>
    <p class="small muted">Only <b>Open</b> exams are visible to participants. Close an exam to stop new attempts; people already writing it can finish.</p>`;
  $("newExam").onclick = () => editExam(null);
  document.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => editExam(b.dataset.edit)));
  document.querySelectorAll("[data-res]").forEach((b) => (b.onclick = () => { selectedExam = b.dataset.res; show("results"); }));
  document.querySelectorAll("[data-toggle]").forEach((b) => (b.onclick = async () => {
    await run(() => api(`/api/admin/exams/${b.dataset.toggle}`, { method: "PATCH", body: { is_active: b.dataset.active !== "true" } }));
    viewExams();
  }));
  document.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!(await ask(`Delete exam <b>${esc(b.dataset.del)}</b> together with all its attempts and results? This cannot be undone.`, "Delete"))) return;
    await run(() => api(`/api/admin/exams/${b.dataset.del}`, { method: "DELETE" }), "Exam deleted");
    viewExams();
  }));
}

// ------------------------------------------------------------ exam editor
const blankQ = () => ({ text: "", options: ["", "", "", ""], answer: 0, topic: "General", explanation: "", text_en: "", options_en: [], explanation_en: "" });
let ED = null;

async function editExam(id) {
  ED = id ? await run(() => api(`/api/admin/exams/${id}`)) : {
    id: "", title: "", title_en: "", description: "", description_en: "", event_name: "", duration_minutes: 15,
    pass_percent: 80, marks_correct: 1, marks_wrong: 0, shuffle_questions: true, shuffle_options: false,
    max_attempts: 1, max_tab_switches: 0, is_active: false, attempt_count: 0, questions: [blankQ()],
  };
  ED.isNew = !id;
  renderEditor();
}

function field(label, key, type = "text", extra = "") {
  const v = ED[key] ?? "";
  if (type === "checkbox") return `<label class="check"><input type="checkbox" data-k="${key}" ${v ? "checked" : ""}> ${label}</label>`;
  if (type === "textarea") return `<div><label>${label}</label><textarea data-k="${key}" ${extra}>${esc(v)}</textarea></div>`;
  return `<div><label>${label}</label><input type="${type}" data-k="${key}" value="${esc(v)}" ${extra}></div>`;
}

function renderEditor() {
  const locked = ED.attempt_count > 0;
  $("view").innerHTML = `
    <div class="toolbar">
      <button class="btn ghost" id="backBtn">← Back</button>
      <h2 class="grow" style="margin:0">${ED.isNew ? "New exam" : "Edit exam"}</h2>
      <button class="btn success" id="saveExam">Save exam</button>
    </div>
    ${locked ? `<div class="notice" style="margin-bottom:14px">This exam already has ${ED.attempt_count} attempt(s). You can still fix wording, options, answers and settings; submitted results are re-graded automatically. You cannot add or remove questions.</div>` : ""}
    <div class="card">
      <div class="row">${field("Title (Marathi / main)", "title", "text", "required")}${field("Title in English (used on certificate)", "title_en")}</div>
      <div class="row">${field("Description (Marathi)", "description", "textarea")}${field("Description (English)", "description_en", "textarea")}</div>
      <div class="row">
        ${field("Exam ID (letters, numbers, dashes)", "id", "text", ED.isNew ? 'placeholder="auto from title"' : "readonly")}
        ${field("Event name (optional)", "event_name")}
      </div>
      <div class="row">
        ${field("Duration (minutes)", "duration_minutes", "number", 'min="1" max="600"')}
        ${field("Pass percentage", "pass_percent", "number", 'min="0" max="100" step="0.5"')}
        ${field("Marks per correct answer", "marks_correct", "number", 'min="0.25" step="0.25"')}
        ${field("Marks deducted per wrong answer", "marks_wrong", "number", 'min="0" step="0.25"')}
      </div>
      <div class="row">
        ${field("Attempts allowed per participant (0 = unlimited)", "max_attempts", "number", 'min="0"')}
        ${field("Auto-submit after leaving the window more than N times (0 = never, only record)", "max_tab_switches", "number", 'min="0"')}
      </div>
      <div class="row">
        ${field("Shuffle question order for each participant", "shuffle_questions", "checkbox")}
        ${field("Shuffle options A-D for each participant", "shuffle_options", "checkbox")}
        ${field("Open for participants now", "is_active", "checkbox")}
      </div>
    </div>
    <div class="card">
      <div class="toolbar">
        <h2 class="grow" style="margin:0">Questions (<span id="qCount">${ED.questions.length}</span>)</h2>
        <label class="btn secondary" style="margin:0">Import CSV<input type="file" id="csvIn" accept=".csv" hidden></label>
        <button class="btn secondary" id="addQ" ${locked ? "disabled" : ""}>+ Add question</button>
      </div>
      <p class="small muted">CSV columns: <span class="mono">question, option_a, option_b, option_c, option_d, answer (A-D), topic, explanation</span>,
        plus optional English columns <span class="mono">question_en, option_a_en … option_d_en, explanation_en</span>.
        <a href="/question_template.csv" download>Download template</a>. Save the CSV as UTF-8 so Marathi text stays readable.</p>
      <div id="qList"></div>
    </div>
    <div class="toolbar"><span class="grow"></span><button class="btn success" id="saveExam2">Save exam</button></div>`;
  renderQuestions();
  $("backBtn").onclick = () => show("exams");
  $("saveExam").onclick = $("saveExam2").onclick = saveExam;
  $("addQ").onclick = () => { collect(); ED.questions.push(blankQ()); renderQuestions(); $("qList").lastElementChild.scrollIntoView({ behavior: "smooth" }); };
  $("csvIn").onchange = importCsv;
}

function renderQuestions() {
  const locked = ED.attempt_count > 0;
  $("qCount").textContent = ED.questions.length;
  $("qList").innerHTML = ED.questions.map((q, i) => `
    <div class="qedit" data-q="${i}">
      <div class="qe-head"><b>Q${i + 1}</b>
        <input type="text" data-f="topic" value="${esc(q.topic)}" placeholder="Topic" style="max-width:260px">
        <button class="btn sm ghost" data-up="${i}" ${i === 0 || locked ? "disabled" : ""}>↑</button>
        <button class="btn sm ghost" data-down="${i}" ${i === ED.questions.length - 1 || locked ? "disabled" : ""}>↓</button>
        <button class="btn sm ghost" data-rm="${i}" style="color:var(--red)" ${locked ? "disabled" : ""}>Remove</button>
      </div>
      <div class="row">
        <div><label>Question (Marathi)</label><textarea data-f="text">${esc(q.text)}</textarea></div>
        <div><label>Question (English, optional)</label><textarea data-f="text_en">${esc(q.text_en)}</textarea></div>
      </div>
      <div class="small muted" style="margin-top:8px">Tick the correct answer:</div>
      ${[0, 1, 2, 3].map((j) => `<div class="opt-edit">
        <input type="radio" name="ans${i}" value="${j}" ${q.answer === j ? "checked" : ""} title="Correct answer">
        <input type="text" data-o="${j}" value="${esc(q.options[j] || "")}" placeholder="Option ${"ABCD"[j]} (Marathi)">
        <input type="text" data-oe="${j}" value="${esc((q.options_en || [])[j] || "")}" placeholder="Option ${"ABCD"[j]} (English)">
      </div>`).join("")}
      <details ${q.explanation || q.explanation_en ? "open" : ""}><summary>Explanation shown after the exam (optional)</summary>
        <div class="row"><div><textarea data-f="explanation" placeholder="Marathi">${esc(q.explanation)}</textarea></div>
        <div><textarea data-f="explanation_en" placeholder="English">${esc(q.explanation_en)}</textarea></div></div>
      </details>
    </div>`).join("");
  const move = (i, d) => { collect(); const qs_ = ED.questions; [qs_[i], qs_[i + d]] = [qs_[i + d], qs_[i]]; renderQuestions(); };
  document.querySelectorAll("[data-up]").forEach((b) => (b.onclick = () => move(+b.dataset.up, -1)));
  document.querySelectorAll("[data-down]").forEach((b) => (b.onclick = () => move(+b.dataset.down, 1)));
  document.querySelectorAll("[data-rm]").forEach((b) => (b.onclick = () => { collect(); ED.questions.splice(+b.dataset.rm, 1); renderQuestions(); }));
}

function collect() {
  document.querySelectorAll("[data-k]").forEach((el) => {
    const k = el.dataset.k;
    ED[k] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value;
  });
  ED.questions = [...document.querySelectorAll(".qedit")].map((box, i) => {
    const q = { options: [], options_en: [] };
    box.querySelectorAll("[data-f]").forEach((el) => (q[el.dataset.f] = el.value.trim()));
    box.querySelectorAll("[data-o]").forEach((el) => (q.options[+el.dataset.o] = el.value.trim()));
    box.querySelectorAll("[data-oe]").forEach((el) => (q.options_en[+el.dataset.oe] = el.value.trim()));
    if (!q.options_en.some(Boolean)) q.options_en = [];
    const r = box.querySelector(`input[name=ans${i}]:checked`);
    q.answer = r ? +r.value : 0;
    return q;
  });
}

async function importCsv(e) {
  const file = e.target.files[0];
  if (!file) return;
  const fd = new FormData(); fd.append("file", file);
  const qsIn = await run(() => api("/api/admin/parse-questions-csv", { method: "POST", form: fd }));
  e.target.value = "";
  collect();
  const onlyBlank = ED.questions.length === 1 && !ED.questions[0].text;
  let replace = onlyBlank || ED.attempt_count > 0;
  if (!replace && ED.questions.length) replace = await ask(`Imported ${qsIn.length} questions. Replace the ${ED.questions.length} existing question(s)? Choose Cancel to add them at the end instead.`, "Replace", false);
  ED.questions = replace ? qsIn : ED.questions.concat(qsIn);
  renderQuestions();
  toast(`${qsIn.length} questions imported. Review them, then click Save.`);
}

async function saveExam() {
  collect();
  const body = { ...ED };
  ["isNew", "attempt_count", "question_count", "live_count"].forEach((k) => delete body[k]);
  if (!body.id) delete body.id;
  const r = await run(() => api("/api/admin/exams", { method: "POST", body }), "Exam saved");
  if (r) editExam(r.id);
}

// ------------------------------------------------------------ results / live monitor
async function viewResults() {
  if (!EXAMS.length) EXAMS = await run(() => api("/api/admin/exams"));
  if (!selectedExam && EXAMS.length) {
    // Open on the exam that matters: active first, then the one with the most attempts.
    const best = [...EXAMS].sort((a, b) => (b.is_active - a.is_active) || ((b.attempt_count || 0) - (a.attempt_count || 0)))[0];
    selectedExam = best.id;
  }
  $("view").innerHTML = `
    <div class="toolbar">
      <select id="examPick" style="max-width:420px">${EXAMS.map((e) => `<option value="${esc(e.id)}" ${e.id === selectedExam ? "selected" : ""}>${esc(e.title)}</option>`).join("")}</select>
      <span class="grow small muted" id="refreshNote">Refreshes every 10 seconds</span>
      <button class="btn ghost" id="retryFailed">Retry failed emails</button>
      <button class="btn ghost" id="resendMarathi" title="Re-send certificates to students whose names are in Marathi">Re-send Marathi-name certificates</button>
      <button class="btn ghost" id="exportCsv">Results CSV</button>
      <a class="btn secondary" id="xlsxReport">Excel report</a>
      <a class="btn" id="pdfReport" target="_blank">Final report (PDF)</a>
    </div>
    <div id="report"><p class="muted">Loading…</p></div>`;
  if (!EXAMS.length) { $("report").innerHTML = `<p class="muted">Create an exam first.</p>`; return; }
  const setLinks = () => {
    $("xlsxReport").href = `/api/admin/exams/${encodeURIComponent(selectedExam)}/report.xlsx`;
    $("pdfReport").href = `/report.html?exam=${encodeURIComponent(selectedExam)}`;
  };
  setLinks();
  $("examPick").onchange = (e) => { selectedExam = e.target.value; setLinks(); loadReport(); };
  $("retryFailed").onclick = async () => {
    const r = await run(() => api(`/api/admin/exams/${selectedExam}/resend-failed`, { method: "POST" }));
    if (r) toast(r.queued ? `Re-sending ${r.queued} email(s)` : "No failed emails");
    setTimeout(loadReport, 2000);
  };
  $("resendMarathi").onclick = async () => {
    if (!(await ask("Re-send the result email and certificate to every student who typed their name in Marathi? Use this once, for certificates sent before Marathi names were supported.", "Re-send", false))) return;
    const r = await run(() => api(`/api/admin/exams/${selectedExam}/resend-marathi-names`, { method: "POST" }));
    const title = (EXAMS.find((e) => e.id === selectedExam) || {}).title || "this exam";
    if (r) toast(r.queued
      ? `Re-sending ${r.queued} email(s) for "${title}"`
      : `No submitted attempts with Marathi names in "${title}". Only students who have finished this exam can be re-sent a certificate.`
      + (r.in_progress ? ` ${r.in_progress} Marathi-name student(s) are still writing it.` : ""), false, r.queued ? 3200 : 9000);
    setTimeout(loadReport, 2000);
  };
  $("exportCsv").onclick = async () => {
    const res = await fetch(`/api/admin/exams/${selectedExam}/results.csv`, { credentials: "same-origin" });
    if (!res.ok) return toast("Export failed", true);
    downloadBlob(await res.blob(), `${selectedExam}-results.csv`);
  };
  await loadReport();
  refreshTimer = setInterval(() => { if (document.visibilityState === "visible" && !document.querySelector(".modal-back")) loadReport(); }, 10000);
}

async function loadReport() {
  let r;
  try { r = await api(`/api/admin/exams/${selectedExam}/report`); }
  catch (err) { if (err.status === 401) return showLogin(); return; }
  const s = r.summary;
  const kpi = (k, v) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`;
  const statusBadge = (a) => a.status === "submitted"
    ? `<span class="badge ${a.passed ? "green" : "red"}">${a.passed ? "Pass" : "Fail"}</span>`
    : a.status === "in_progress" ? `<span class="badge amber">Writing · ${fmtClock(a.remaining_seconds)} left</span>`
    : `<span class="badge gray">Time over</span>`;
  const mode = { manual: "Submitted", auto_timer: "Auto (timer)", auto_server: "Auto (server)", auto_violation: "Auto (left window)" };
  const emailBadge = (a) => !a.email_status ? "" : `<span class="badge ${{ sent: "green", saved_to_outbox: "blue", pending: "amber", failed: "red" }[a.email_status]}" title="${esc(a.email_error || "")}">${{ sent: "Sent", saved_to_outbox: "Outbox", pending: "Sending", failed: "Failed" }[a.email_status]}</span>`;
  let rank = 0;
  $("report").innerHTML = `
    <div class="kpis">${kpi("Attempts", s.registered_attempts)}${kpi("Writing now", s.in_progress)}${kpi("Submitted", s.submitted)}
      ${kpi("Average", s.average_percent + "%")}${kpi("Highest", s.highest_percent + "%")}${kpi("Pass rate", s.pass_rate + "%")}</div>
    <div class="table-wrap"><table class="data"><thead><tr>
      <th>#</th><th>Participant</th><th>Phone / qualification</th><th>Status</th><th>Score</th><th>Time</th><th>Left window</th><th>Mode</th><th>Email</th><th></th>
    </tr></thead><tbody>
    ${r.attempts.map((a) => `<tr>
      <td>${a.status === "submitted" ? ++rank : ""}</td>
      <td><b>${esc(a.name)}</b><div class="small muted">${esc(a.email)}</div></td>
      <td class="small">${esc(a.phone)}<div class="muted">${esc(a.qualification)}</div></td>
      <td>${statusBadge(a)}</td>
      <td>${a.percent != null ? `<b>${a.percent}%</b> <span class="small muted">${a.score}/${a.max_score}</span>` : ""}</td>
      <td>${secs(a.time_taken)}</td>
      <td>${a.tab_switches ? `<span class="badge ${a.tab_switches > 2 ? "red" : "amber"}">${a.tab_switches}</span>` : "0"}</td>
      <td class="small">${mode[a.submit_mode] || ""}</td>
      <td>${emailBadge(a)}</td>
      <td style="white-space:nowrap">
        ${a.status === "submitted" ? `<a class="btn sm secondary" href="/result.html?attempt=${a.id}" target="_blank">Result</a>
          ${a.certificate_id ? `<a class="btn sm secondary" href="/api/attempts/${a.id}/certificate" target="_blank">Certificate</a>` : ""}
          <button class="btn sm ghost" data-resend="${a.id}">Resend email</button>` :
          `<button class="btn sm ghost" data-force="${a.id}">Submit now</button>`}
        <button class="btn sm ghost" data-retake="${a.id}" data-name="${esc(a.name)}" style="color:var(--red)">Allow retake</button>
      </td></tr>`).join("") || `<tr><td colspan="10" class="muted">No attempts yet.</td></tr>`}
    </tbody></table></div>
    <h2 style="margin-top:26px">Question analysis</h2>
    <p class="small muted">Questions with a low correct rate may be too hard, or have a wrong answer key. Check them first.</p>
    <div class="table-wrap"><table class="data"><thead><tr><th>Q</th><th>Question</th><th>Topic</th><th>Correct</th><th>Skipped</th><th>Answers chosen A / B / C / D</th></tr></thead><tbody>
    ${r.questions.slice().sort((a, b) => a.correct_rate - b.correct_rate).map((q) => `<tr>
      <td>${q.position}</td><td style="max-width:420px">${esc(q.text)}</td><td class="small">${esc(q.topic)}</td>
      <td><span class="badge ${q.correct_rate >= 70 ? "green" : q.correct_rate >= 40 ? "amber" : "red"}">${q.correct_rate}%</span></td>
      <td>${q.skip_rate}%</td>
      <td class="mono">${q.option_counts.map((c, i) => (i === q.correct_index ? `<b style="color:var(--green)">${c}✓</b>` : c)).join(" / ")}</td>
    </tr>`).join("")}
    </tbody></table></div>`;
  document.querySelectorAll("[data-resend]").forEach((b) => (b.onclick = async () => {
    await run(() => api(`/api/admin/attempts/${b.dataset.resend}/resend`, { method: "POST" }), "Email queued");
    setTimeout(loadReport, 1500);
  }));
  document.querySelectorAll("[data-force]").forEach((b) => (b.onclick = async () => {
    if (!(await ask("Submit this attempt now with the answers saved so far?", "Submit now"))) return;
    await run(() => api(`/api/admin/attempts/${b.dataset.force}/force-submit`, { method: "POST" }), "Submitted");
    loadReport();
  }));
  document.querySelectorAll("[data-retake]").forEach((b) => (b.onclick = async () => {
    if (!(await ask(`Delete <b>${esc(b.dataset.name)}</b>'s attempt so they can take the exam again (for example after a power cut)? Their current answers and result will be lost.`, "Delete attempt"))) return;
    await run(() => api(`/api/admin/attempts/${b.dataset.retake}`, { method: "DELETE" }), "Attempt deleted");
    loadReport();
  }));
}

function downloadBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function csvCell(v) { v = String(v ?? ""); return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; }

// ------------------------------------------------------------ participants
let PEOPLE = [];
async function viewParticipants() {
  const cfg = await api("/api/config");
  $("view").innerHTML = `
    <div class="row" style="align-items:stretch">
      <form class="card" id="addOne" style="margin:0">
        <h3>Add one participant</h3>
        <div class="row"><div><label>Full name</label><input type="text" id="pName" required></div>
          <div><label>Email</label><input type="email" id="pEmail" required></div></div>
        <div class="row"><div><label>Phone</label><input type="tel" id="pPhone"></div>
          <div><label>Qualification</label><select id="pQual"><option value="">-</option>${cfg.qualifications.map((q) => `<option>${esc(q)}</option>`).join("")}</select></div></div>
        <label>Password (leave empty to generate)</label><input type="text" id="pPass">
        <label class="check"><input type="checkbox" id="pSend" checked> Email the login details to the participant</label>
        <button class="btn">Add participant</button>
      </form>
      <form class="card" id="bulk" style="margin:0">
        <h3>Upload a participant list (CSV)</h3>
        <p class="small muted">Columns: <span class="mono">name, email, phone, qualification, password</span>. Only name and email are required; empty passwords are generated.
          <a href="/participants_template.csv" download>Download template</a></p>
        <input type="file" id="bulkFile" accept=".csv" required>
        <label class="check"><input type="checkbox" id="bulkSend" checked> Email login details to everyone</label>
        <button class="btn">Upload list</button>
        <p class="small muted">Self-registration on the login page is currently <b>${cfg.allow_registration ? "ON" : "OFF"}</b> (ALLOW_SELF_REGISTRATION in .env).</p>
      </form>
    </div>
    <div id="credBox"></div>
    <div class="card">
      <div class="toolbar"><h3 class="grow" style="margin:0">Participants (<span id="pCount">0</span>)</h3>
        <input type="text" id="pSearch" placeholder="Search name, email or phone" style="max-width:300px">
        <button class="btn secondary" id="pExport">Export CSV</button></div>
      <div class="table-wrap"><table class="data"><thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Qualification</th><th>Exams taken</th><th>Status</th><th></th></tr></thead>
      <tbody id="pBody"></tbody></table></div>
    </div>`;
  $("addOne").onsubmit = async (e) => {
    e.preventDefault();
    const r = await run(() => api("/api/admin/participants", { method: "POST", body: {
      name: pName.value, email: pEmail.value, phone: pPhone.value, qualification: pQual.value,
      password: pPass.value || null, send_email: pSend.checked } }), "Participant added");
    if (r) { showCreds([r], [], pSend.checked); e.target.reset(); pSend.checked = true; loadPeople(); }
  };
  $("bulk").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(); fd.append("file", bulkFile.files[0]); fd.append("send_email", bulkSend.checked);
    const r = await run(() => api("/api/admin/participants/csv", { method: "POST", form: fd }));
    if (r) { showCreds(r.created, r.skipped, bulkSend.checked); e.target.reset(); bulkSend.checked = true; loadPeople(); }
  };
  $("pSearch").oninput = renderPeople;
  $("pExport").onclick = () => {
    const rows = [["name", "email", "phone", "qualification", "exams_taken", "active"], ...PEOPLE.map((p) => [p.name, p.email, p.phone, p.qualification, p.exams_taken, p.is_active])];
    downloadBlob(new Blob(["﻿" + rows.map((r) => r.map(csvCell).join(",")).join("\n")], { type: "text/csv" }), "participants.csv");
  };
  loadPeople();
}

function showCreds(created, skipped, emailed) {
  const rows = [["name", "email", "password"], ...created.map((c) => [c.name, c.email, c.password])];
  $("credBox").innerHTML = `<div class="card">
    <h3>${created.length} account(s) created${emailed ? " · login details are being emailed" : ""}</h3>
    <p class="small muted">Passwords are shown only now. Download them if you want to share them another way (for example WhatsApp).</p>
    <button class="btn secondary sm" id="dlCreds">Download logins (CSV)</button>
    ${skipped.length ? `<div class="error">Skipped ${skipped.length}: ${skipped.map((s) => `line ${s.line} ${esc(s.email)} (${esc(s.reason)})`).join("; ")}</div>` : ""}
    <div class="table-wrap" style="margin-top:12px;max-height:260px"><table class="data"><tbody>
    ${created.map((c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.email)}</td><td class="mono">${esc(c.password)}</td></tr>`).join("")}
    </tbody></table></div></div>`;
  $("dlCreds").onclick = () => downloadBlob(new Blob(["﻿" + rows.map((r) => r.map(csvCell).join(",")).join("\n")], { type: "text/csv" }), "participant-logins.csv");
}

async function loadPeople() { PEOPLE = await run(() => api("/api/admin/participants")); renderPeople(); }

function renderPeople() {
  const q = ($("pSearch").value || "").toLowerCase();
  const list = PEOPLE.filter((p) => !q || `${p.name} ${p.email} ${p.phone}`.toLowerCase().includes(q));
  $("pCount").textContent = PEOPLE.length;
  $("pBody").innerHTML = list.map((p) => `<tr>
    <td><b>${esc(p.name)}</b></td><td>${esc(p.email)}</td><td>${esc(p.phone)}</td><td>${esc(p.qualification)}</td><td>${p.exams_taken}</td>
    <td><span class="badge ${p.is_active ? "green" : "gray"}">${p.is_active ? "Active" : "Blocked"}</span></td>
    <td style="white-space:nowrap">
      <button class="btn sm ghost" data-reset="${p.id}">Reset password</button>
      <button class="btn sm ghost" data-block="${p.id}" data-active="${p.is_active}">${p.is_active ? "Block" : "Unblock"}</button>
      <button class="btn sm ghost" data-pdel="${p.id}" style="color:var(--red)">Delete</button>
    </td></tr>`).join("") || `<tr><td colspan="7" class="muted">No participants yet.</td></tr>`;
  document.querySelectorAll("[data-reset]").forEach((b) => (b.onclick = async () => {
    const send = await ask("Generate a new password for this participant and email it to them?", "Reset & email", false);
    if (!send) return;
    const r = await run(() => api(`/api/admin/participants/${b.dataset.reset}/reset-password`, { method: "POST", body: { send_email: true } }));
    if (r) modal(`<h2>New password</h2><p>${esc(r.email)}<br><b class="mono" style="font-size:20px">${esc(r.password)}</b></p><p class="small muted">It has also been emailed.</p><div class="actions"><button class="btn" data-ok>Done</button></div>`,
      { onMount: (m, close) => (m.querySelector("[data-ok]").onclick = close) });
  }));
  document.querySelectorAll("[data-block]").forEach((b) => (b.onclick = async () => {
    await run(() => api(`/api/admin/participants/${b.dataset.block}`, { method: "PATCH", body: { is_active: b.dataset.active !== "true" } }));
    loadPeople();
  }));
  document.querySelectorAll("[data-pdel]").forEach((b) => (b.onclick = async () => {
    if (!(await ask("Delete this participant and all their attempts and results?", "Delete"))) return;
    await run(() => api(`/api/admin/participants/${b.dataset.pdel}`, { method: "DELETE" }), "Deleted");
    loadPeople();
  }));
}

// ------------------------------------------------------------ settings
async function viewSettings() {
  const admins = await run(() => api("/api/admin/admins"));
  $("view").innerHTML = `
    <div class="row" style="align-items:stretch">
      <form class="card" id="pwForm" style="margin:0"><h3>Change my password</h3>
        <label>Current password</label><input type="password" id="curPw" required>
        <label>New password</label><input type="password" id="newPw" minlength="8" required>
        <button class="btn" style="margin-top:14px">Change password</button></form>
      <form class="card" id="adminForm" style="margin:0"><h3>Add another admin</h3>
        <div class="row"><div><label>Name</label><input type="text" id="adName" required></div>
          <div><label>Email</label><input type="email" id="adEmail" required></div></div>
        <label>Password (min 8 characters)</label><input type="text" id="adPw" minlength="8" required>
        <button class="btn" style="margin-top:14px">Add admin</button></form>
    </div>
    <div class="card"><h3>Admins</h3><table class="data"><tbody>
      ${admins.map((a) => `<tr><td>${esc(a.name)}</td><td>${esc(a.email)}</td><td class="small muted">since ${fmtDate(a.created_at)}</td></tr>`).join("")}
    </tbody></table></div>
    <div class="card"><h3>Server</h3><p>Database: <b>${ADMIN.database}</b>${ADMIN.database === "SQLite" ? " (data lives on this server's disk)" : " (data is stored safely outside the server)"}</p></div>
    <div class="card"><h3>Email</h3><p>${ADMIN.smtp_configured
      ? `<span class="badge green">Configured (${ADMIN.email_via})</span> Result emails and certificates are sent automatically.`
      : `<span class="badge amber">Not configured</span> Emails are saved to the server's outbox folder. Add SMTP settings to .env and restart to send real emails.`}</p></div>`;
  $("pwForm").onsubmit = async (e) => {
    e.preventDefault();
    await run(() => api("/api/admin/change-password", { method: "POST", body: { current_password: curPw.value, new_password: newPw.value } }), "Password changed");
    e.target.reset();
  };
  $("adminForm").onsubmit = async (e) => {
    e.preventDefault();
    await run(() => api("/api/admin/admins", { method: "POST", body: { name: adName.value, email: adEmail.value, password: adPw.value } }), "Admin added");
    viewSettings();
  };
}

init();
