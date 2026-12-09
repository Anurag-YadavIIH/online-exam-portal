// Login / registration and the participant dashboard.
let CONFIG = null, ME = null, EXAMS = [];

document.getElementById("langSlot").innerHTML = langToggleHTML();
wireLangToggle();

async function init() {
  CONFIG = await api("/api/config");
  document.querySelectorAll(".org").forEach((el) => (el.textContent = CONFIG.org_name));
  const sel = document.getElementById("rQual");
  sel.innerHTML = `<option value="" data-i18n="choose"></option>` +
    CONFIG.qualifications.map((q) => `<option>${esc(q)}</option>`).join("");
  applyI18n();
  try {
    ME = await api("/api/auth/me");
    showDashboard();
  } catch {
    showAuth();
  }
}

function showAuth() {
  document.getElementById("authView").classList.remove("hidden");
  document.getElementById("dashView").classList.add("hidden");
  document.getElementById("logoutBtn").classList.add("hidden");
  document.getElementById("who").textContent = "";
  if (!CONFIG.allow_registration) document.getElementById("registerTab").classList.add("hidden");
}

function switchTab(name) {
  if (name === "register" && !CONFIG.allow_registration) {
    document.getElementById("regClosed").classList.remove("hidden");
    return;
  }
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  document.getElementById("loginForm").classList.toggle("hidden", name !== "login");
  document.getElementById("registerForm").classList.toggle("hidden", name !== "register");
}
document.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
document.querySelectorAll("[data-goto]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); switchTab(a.dataset.goto); }));

function showErr(id, msg) { const el = document.getElementById(id); el.textContent = msg; el.classList.remove("hidden"); }

document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  document.getElementById("loginErr").classList.add("hidden");
  const btn = e.target.querySelector("button");
  btn.disabled = true;
  try {
    ME = await api("/api/auth/login", { method: "POST", body: { email: lEmail.value, password: lPass.value } });
    showDashboard();
  } catch (err) { showErr("loginErr", err.message); }
  btn.disabled = false;
});

document.getElementById("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  document.getElementById("regErr").classList.add("hidden");
  const btn = e.target.querySelector("button");
  btn.disabled = true;
  try {
    ME = await api("/api/auth/register", { method: "POST", body: {
      name: rName.value, email: rEmail.value, phone: rPhone.value, qualification: rQual.value, password: rPass.value } });
    showDashboard();
  } catch (err) { showErr("regErr", err.message); }
  btn.disabled = false;
});

document.getElementById("logoutBtn").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" }).catch(() => {});
  ME = null;
  showAuth();
});

async function showDashboard() {
  document.getElementById("authView").classList.add("hidden");
  document.getElementById("dashView").classList.remove("hidden");
  document.getElementById("logoutBtn").classList.remove("hidden");
  document.getElementById("who").textContent = ME.email;
  try { EXAMS = await api("/api/exams"); } catch (err) { if (err.status === 401) return showAuth(); EXAMS = []; }
  renderDashboard();
}

function renderDashboard() {
  if (!ME) return;
  document.getElementById("welcome").textContent = t("welcome", { name: ME.name });
  const grid = document.getElementById("examGrid");
  document.getElementById("noExams").classList.toggle("hidden", EXAMS.length > 0);
  grid.innerHTML = EXAMS.map((e, i) => {
    const last = e.results[0];
    let actions = "";
    if (e.open_attempt) actions += `<a class="btn" href="/exam.html?attempt=${e.open_attempt}">${t("resume_exam")}</a>`;
    else if (e.attempts_left === null || e.attempts_left > 0) actions += `<button class="btn" data-start="${i}">${t("start_exam")}</button>`;
    else actions += `<span class="badge gray">${t("no_attempts_left")}</span>`;
    if (last) actions += `<a class="btn secondary" href="/result.html?attempt=${last.attempt_id}">${t("view_result")}</a>`;
    return `<div class="card exam-card">
      <h3>${esc(pick(e, "title"))}</h3>
      <div class="muted small">${esc(pick(e, "description"))}</div>
      <div class="chips">
        <span class="chip">${t("n_questions", { n: e.question_count })}</span>
        <span class="chip">${t("n_minutes", { n: e.duration_minutes })}</span>
        <span class="chip">${t("pass_mark", { n: e.pass_percent })}</span>
        <span class="chip">${e.marks_wrong ? t("negative", { n: e.marks_wrong }) : t("no_negative")}</span>
      </div>
      ${last ? `<div><span class="badge ${last.passed ? "green" : "red"}">${t("last_score", { p: last.percent })}</span></div>` : ""}
      ${e.attempts_left !== null && !e.open_attempt ? `<div class="small muted">${t("attempts_left", { n: e.attempts_left })}</div>` : ""}
      <div class="actions">${actions}</div>
    </div>`;
  }).join("");
  grid.querySelectorAll("[data-start]").forEach((b) => b.addEventListener("click", () => showInstructions(EXAMS[+b.dataset.start])));
}

function showInstructions(exam) {
  const items = ["ins_timer", "ins_options", "ins_autosave", "ins_auto", "ins_cheat", "ins_screenshot", "ins_lang", "ins_email"].map((k) => `<li>${t(k)}</li>`);
  if (exam.max_tab_switches) items.splice(5, 0, `<li><b>${t("ins_tabs_limit", { n: exam.max_tab_switches })}</b></li>`);
  modal(`
    <h2>${t("instructions")}</h2>
    <p><b>${esc(pick(exam, "title"))}</b><br>
      <span class="muted">${t("n_questions", { n: exam.question_count })} · ${t("n_minutes", { n: exam.duration_minutes })} ·
      ${t("marks_each", { n: exam.marks_correct })} · ${t("pass_mark", { n: exam.pass_percent })}</span></p>
    <ul>${items.join("")}</ul>
    <label class="check"><input type="checkbox" id="agree"> ${t("agree")}</label>
    <div class="error hidden" id="startErr"></div>
    <div class="actions">
      <button class="btn ghost" data-close>${t("cancel")}</button>
      <button class="btn" id="goStart" disabled>${t("start_exam")}</button>
    </div>`, {
    onMount(m, close) {
      m.querySelector("[data-close]").onclick = close;
      const go = m.querySelector("#goStart");
      m.querySelector("#agree").onchange = (e) => (go.disabled = !e.target.checked);
      go.onclick = async () => {
        go.disabled = true;
        try {
          const r = await api(`/api/exams/${encodeURIComponent(exam.id)}/start`, { method: "POST" });
          location.href = `/exam.html?attempt=${r.attempt_id}`;
        } catch (err) {
          const el = m.querySelector("#startErr"); el.textContent = err.message; el.classList.remove("hidden");
          go.disabled = false;
        }
      };
    },
  });
}

document.addEventListener("langchange", renderDashboard);
init();
