// Exam screen: timer, navigation, autosave, auto-submit and anti-copy measures.
const attemptId = qs("attempt");
const S = {
  data: null, idx: 0, answers: {}, marked: new Set(), visited: new Set(), timeSpent: {},
  tabSwitches: 0, endAt: 0, dirty: false, saving: false, submitting: false, started: false,
  shownAt: 0, lastViolation: 0, warned5: false, warned1: false,
};

document.getElementById("langSlot").innerHTML = langToggleHTML();
wireLangToggle();

if (!attemptId) location.replace("/");

// ------------------------------------------------------------ load
async function load() {
  let d;
  try { d = await api(`/api/attempts/${attemptId}`); }
  catch (err) {
    if (err.status === 401) { alertAndGo(t("session_expired"), "/"); return; }
    document.body.innerHTML = `<div class="container"><div class="card">${esc(err.message)}</div></div>`;
    return;
  }
  if (d.status === "submitted") { location.replace(`/result.html?attempt=${attemptId}`); return; }
  S.data = d;
  S.answers = { ...d.answers };
  S.marked = new Set(d.marked);
  S.timeSpent = { ...d.time_spent };
  S.tabSwitches = d.tab_switches || 0;
  Object.keys(S.answers).forEach((q) => S.visited.add(q));
  Object.keys(S.timeSpent).forEach((q) => S.visited.add(q));
  S.endAt = Date.now() + d.remaining_seconds * 1000;
  document.getElementById("candName").textContent = d.candidate.name;
  document.getElementById("candEmail").textContent = d.candidate.email;
  buildWatermark(d.candidate.name, d.candidate.email);
  renderTitle();
  showGate(false);
  tick();
  setInterval(tick, 250);
}

function alertAndGo(msg, url) { toast(msg, true); setTimeout(() => location.replace(url), 1500); }

// ------------------------------------------------------------ fullscreen gate
const fsSupported = !!(document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen);
function isFullscreen() { return !!(document.fullscreenElement || document.webkitFullscreenElement); }

function showGate(resume) {
  document.getElementById("gateTitle").textContent = t(resume ? "gate_resume_title" : "gate_title");
  document.getElementById("gateBody").textContent = t(resume ? "gate_resume_body" : "gate_body");
  document.getElementById("gateBtn").textContent = t(resume ? "gate_btn_resume" : "gate_btn");
  document.getElementById("gate").classList.remove("hidden");
}
document.getElementById("gateBtn").addEventListener("click", async () => {
  if (fsSupported) {
    try {
      const el = document.documentElement;
      await (el.requestFullscreen ? el.requestFullscreen() : el.webkitRequestFullscreen());
    } catch { /* some browsers refuse; continue anyway */ }
  }
  document.getElementById("gate").classList.add("hidden");
  if (!S.started) {
    S.started = true;
    document.getElementById("layout").classList.remove("hidden");
    go(0);
  }
});

function onFullscreenChange() {
  if (!S.started || S.submitting || !fsSupported) return;
  if (!isFullscreen()) { recordViolation(); showGate(true); }
}
document.addEventListener("fullscreenchange", onFullscreenChange);
document.addEventListener("webkitfullscreenchange", onFullscreenChange);

// ------------------------------------------------------------ rendering
function renderTitle() {
  const e = S.data.exam;
  document.getElementById("examTitle").textContent = pick(e, "title");
  document.title = `${pick(e, "title")} · ${t("time_left")}`;
}

function currentQ() { return S.data.questions[S.idx]; }

function render() {
  const q = currentQ(), total = S.data.questions.length;
  document.getElementById("qNum").textContent = t("question_of", { n: S.idx + 1, t: total });
  const wantsEn = getLang() === "en";
  const hasEn = !!(q.text_en && q.options_en && q.options_en.length);
  document.getElementById("qText").textContent = wantsEn && hasEn ? q.text_en : q.text;
  document.getElementById("qNote").classList.toggle("hidden", !(wantsEn && !hasEn));
  const opts = wantsEn && hasEn ? q.options_en : q.options;
  const sel = S.answers[q.id];
  document.getElementById("options").innerHTML = opts.map((o, i) =>
    `<button type="button" class="option${sel === i ? " selected" : ""}" data-i="${i}" aria-pressed="${sel === i}">
       <span class="letter">${"ABCD"[i]}</span><span>${esc(o)}</span></button>`).join("");
  document.querySelectorAll(".option").forEach((b) => b.addEventListener("click", () => choose(+b.dataset.i)));
  const isMarked = S.marked.has(q.id);
  document.querySelector("#markBtn .lbl").textContent = t(isMarked ? "unmark" : "mark");
  document.getElementById("markBtn").classList.toggle("on", isMarked);
  document.getElementById("markedBadge").classList.toggle("hidden", !isMarked);
  document.getElementById("prevBtn").disabled = S.idx === 0;
  const last = S.idx === total - 1, next = document.getElementById("nextBtn");
  // Next never submits: on the last question it is disabled, and Submit is a separate button in the card
  next.querySelector(".lbl").textContent = last ? t("last_q") : t("next");
  next.querySelector(".ico").textContent = last ? "" : "›";
  next.disabled = last;
  document.getElementById("lastBox").classList.toggle("hidden", !last);
  renderPalette();
}

function renderPalette() {
  const pal = document.getElementById("palette");
  pal.innerHTML = S.data.questions.map((q, i) => {
    const cls = ["pal"];
    if (S.answers[q.id] !== undefined) cls.push("answered");
    else if (S.visited.has(q.id)) cls.push("visited");
    if (S.marked.has(q.id)) cls.push("marked");
    if (i === S.idx) cls.push("current");
    return `<button type="button" class="${cls.join(" ")}" data-i="${i}">${i + 1}</button>`;
  }).join("");
  pal.querySelectorAll(".pal").forEach((b) => b.addEventListener("click", () => { go(+b.dataset.i); closeSheet(); }));
  const answered = Object.keys(S.answers).length, total = S.data.questions.length;
  document.getElementById("cAns").textContent = answered;
  document.getElementById("cNot").textContent = total - answered;
  document.getElementById("palCount").textContent = `${answered}/${total}`;
  document.getElementById("progressBar").style.width = `${(answered / total) * 100}%`;
}

// ------------------------------------------------------------ actions
function trackTime() {
  if (!S.started) return;
  const q = currentQ();
  if (q && S.shownAt) {
    S.timeSpent[q.id] = (S.timeSpent[q.id] || 0) + (Date.now() - S.shownAt) / 1000;
  }
  S.shownAt = Date.now();
}

function go(i) {
  if (i < 0 || i >= S.data.questions.length) return;
  trackTime();
  S.idx = i;
  S.visited.add(currentQ().id);
  S.shownAt = Date.now();
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function choose(i) {
  S.answers[currentQ().id] = i;
  markDirty();
  render();
}

document.getElementById("prevBtn").onclick = () => go(S.idx - 1);
document.getElementById("nextBtn").onclick = () => {
  if (S.idx >= S.data.questions.length - 1) return;
  save();
  go(S.idx + 1);
};
document.getElementById("submitInline").onclick = confirmSubmit;
document.getElementById("clearBtn").onclick = () => { delete S.answers[currentQ().id]; markDirty(); render(); };
document.getElementById("markBtn").onclick = () => {
  const id = currentQ().id;
  S.marked.has(id) ? S.marked.delete(id) : S.marked.add(id);
  markDirty();
  render();
};
document.getElementById("submitBtn").onclick = () => { closeSheet(); confirmSubmit(); };

// Question palette is a bottom sheet on phones
function openSheet() {
  document.getElementById("side").classList.add("open");
  document.getElementById("sheetBack").classList.remove("hidden");
}
function closeSheet() {
  document.getElementById("side").classList.remove("open");
  document.getElementById("sheetBack").classList.add("hidden");
}
document.getElementById("palBtn").onclick = openSheet;
document.getElementById("closeSheet").onclick = closeSheet;
document.getElementById("sheetBack").onclick = closeSheet;

// ------------------------------------------------------------ saving
function payload() {
  trackTime();
  const answers = {};
  S.data.questions.forEach((q) => { answers[q.id] = S.answers[q.id] ?? null; });
  return { answers, time_spent: S.timeSpent, marked: [...S.marked], tab_switches: S.tabSwitches };
}

let saveTimer;
function markDirty() {
  S.dirty = true;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(save, 1500);
}

function setSaveState(key) { document.getElementById("saveState").textContent = key ? t(key) : ""; }

async function save() {
  if (S.saving || S.submitting || !S.data) return;
  S.saving = true;
  const wasDirty = S.dirty;
  S.dirty = false;
  if (wasDirty) setSaveState("saving");
  try {
    const r = await api(`/api/attempts/${attemptId}/save`, { method: "POST", body: payload() });
    if (r.status === "submitted") { S.submitting = true; goToResult(); return; }
    const serverEnd = Date.now() + r.remaining_seconds * 1000;
    if (Math.abs(serverEnd - S.endAt) > 2000) S.endAt = serverEnd;  // resync clock drift
    setSaveState("saved");
  } catch (err) {
    S.dirty = true;
    if (err.status === 401) { alertAndGo(t("session_expired"), "/"); return; }
    setSaveState("offline");
    toast(t("offline"), true);
  } finally {
    S.saving = false;
  }
}
setInterval(() => { if (S.dirty) save(); }, 10000);
setInterval(() => { if (S.started && !S.submitting) save(); }, 60000);  // heartbeat + time sync

// ------------------------------------------------------------ timer & submit
function tick() {
  if (!S.data) return;
  const left = (S.endAt - Date.now()) / 1000;
  document.getElementById("clock").textContent = fmtClock(left);
  const timer = document.getElementById("timer");
  timer.classList.toggle("warn", left <= 300 && left > 60);
  timer.classList.toggle("danger", left <= 60);
  if (left <= 300 && !S.warned5 && left > 60) { S.warned5 = true; toast(t("five_min"), true); }
  if (left <= 60 && !S.warned1) { S.warned1 = true; toast(t("one_min"), true); }
  if (left <= 0 && !S.submitting) submit(true);
}

function confirmSubmit() {
  const total = S.data.questions.length, a = Object.keys(S.answers).length;
  modal(`<h2>${t("confirm_title")}</h2><p>${t("confirm_body", { a, t: total, u: total - a })}</p>
    <div class="actions"><button class="btn ghost" data-close>${t("go_back")}</button>
    <button class="btn danger" id="yesSubmit">${t("yes_submit")}</button></div>`, {
    onMount(m, close) {
      m.querySelector("[data-close]").onclick = close;
      m.querySelector("#yesSubmit").onclick = () => { close(); submit(false); };
    },
  });
}

async function submit(auto) {
  if (S.submitting) return;
  S.submitting = true;
  clearTimeout(saveTimer);
  shield(false);
  toast(auto ? t("times_up") : t("submitting"), auto, 10000);
  document.querySelectorAll("button").forEach((b) => (b.disabled = true));
  const body = { ...payload(), auto };
  for (let i = 0; i < 20; i++) {
    try {
      await api(`/api/attempts/${attemptId}/submit`, { method: "POST", body });
      return goToResult();
    } catch (err) {
      if (err.status === 401) return alertAndGo(t("session_expired"), "/");
      setSaveState("offline");
      await new Promise((r) => setTimeout(r, 3000));  // keep retrying; the server also auto-submits saved answers
    }
  }
  goToResult();
}

function goToResult() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  location.replace(`/result.html?attempt=${attemptId}`);
}

// ------------------------------------------------------------ anti-cheating
function recordViolation() {
  if (!S.started || S.submitting) return;
  const now = Date.now();
  if (now - S.lastViolation < 1500) return;  // tab switch + fullscreen exit together count once
  S.lastViolation = now;
  S.tabSwitches += 1;
  const max = S.data.exam.max_tab_switches;
  let msg = t("warn_tab", { n: S.tabSwitches });
  if (max) msg += " " + t("warn_tab_limit", { n: Math.max(max - S.tabSwitches, 0) });
  toast(msg, true, 6000);
  S.dirty = true;
  save();
}

function beaconSave() {  // make sure the latest answers reach the server even if the phone kills the tab
  if (!S.started || S.submitting || !navigator.sendBeacon) return;
  navigator.sendBeacon(`/api/attempts/${attemptId}/save`, new Blob([JSON.stringify(payload())], { type: "application/json" }));
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") {
    recordViolation();  // switching apps, pulling down notifications to open an app, or locking the phone
    beaconSave();
  } else if (S.data) {
    tick();  // timers pause while the phone is locked; catch up at once
    if (S.started && !S.submitting) save();  // also learns if the server already auto-submitted
  }
});
window.addEventListener("pagehide", beaconSave);

// Hide the questions whenever the exam window is not active. Screenshot tools on laptops
// (for example Win+Shift+S) take focus from the page first, so they capture a blank screen.
function shield(on) {
  if (!S.started || S.submitting) on = false;
  document.getElementById("shield").classList.toggle("hidden", !on);
}
window.addEventListener("blur", () => shield(true));
window.addEventListener("focus", () => shield(false));
document.addEventListener("visibilitychange", () => shield(document.visibilityState === "hidden"));

["copy", "cut", "paste", "contextmenu", "selectstart", "dragstart", "drop"].forEach((ev) =>
  document.addEventListener(ev, (e) => {
    e.preventDefault();
    if (ev === "copy" || ev === "cut" || ev === "contextmenu") toast(t("copy_blocked"), true);
  }));

document.addEventListener("keydown", (e) => {
  const k = e.key.toLowerCase();
  const mod = e.ctrlKey || e.metaKey;
  const blocked = (mod && ["c", "x", "v", "a", "p", "s", "u", "f"].includes(k)) || k === "f12" ||
    (mod && e.shiftKey && ["i", "j", "c", "k"].includes(k)) || k === "printscreen";
  if (blocked) {
    e.preventDefault();
    e.stopPropagation();
    toast(t("copy_blocked"), true);
    return;
  }
  if (!S.started || S.submitting || mod || e.altKey || document.querySelector(".modal-back")) return;
  const map = { "1": 0, "2": 1, "3": 2, "4": 3, a: 0, b: 1, c: 2, d: 3 };
  if (k in map) { choose(map[k]); e.preventDefault(); }
  else if (k === "arrowright") go(S.idx + 1);
  else if (k === "arrowleft") go(S.idx - 1);
}, true);

document.addEventListener("keyup", (e) => {
  if (e.key === "PrintScreen" && navigator.clipboard) navigator.clipboard.writeText("").catch(() => {});
});

window.addEventListener("beforeunload", (e) => {
  if (S.started && !S.submitting) { e.preventDefault(); e.returnValue = ""; }
});

function buildWatermark(name, email) {
  // Name + email tiled over the whole question card, answers included, so any screenshot or photo
  // of the exam shows who took it. Phones cannot block screenshots from a web page; this makes them traceable.
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="300" height="150">
    <g transform="rotate(-22 150 75)" font-family="sans-serif" font-weight="700" fill="#16205a">
    <text x="150" y="70" text-anchor="middle" font-size="18">${esc(name)}</text>
    <text x="150" y="94" text-anchor="middle" font-size="14">${esc(email)}</text></g></svg>`;
  document.getElementById("watermark").style.background = `url("data:image/svg+xml;utf8,${encodeURIComponent(svg)}") repeat`;
}

document.addEventListener("langchange", () => { if (S.data) { renderTitle(); if (S.started) render(); } });
load();
