// Result page: score, analysis, topic breakdown, answer review, certificate.
const attemptId = qs("attempt");
let R = null, filter = "all", polls = 0;

document.getElementById("langSlot").innerHTML = langToggleHTML();
wireLangToggle();

async function load() {
  try { R = await api(`/api/attempts/${attemptId}/result`); }
  catch (err) {
    if (err.status === 401) { location.replace("/"); return; }
    document.getElementById("main").innerHTML = `<div class="card">${esc(err.message)}</div>`;
    return;
  }
  render();
  pollEmail();
}

// While the result email is queued, check its status cheaply every 10 seconds (for up to 5 minutes).
function pollEmail() {
  if (!R || R.email_status !== "pending" || polls++ >= 30) return;
  setTimeout(async () => {
    try {
      const s = await api(`/api/attempts/${attemptId}/email-status`);
      if (s.email_status !== R.email_status) { R.email_status = s.email_status; render(); }
    } catch {}
    pollEmail();
  }, 10000);
}

function ring(pct, passed) {
  const r = 82, c = 2 * Math.PI * r, off = c * (1 - Math.min(pct, 100) / 100);
  const col = passed ? "var(--green)" : "var(--red)";
  return `<svg class="ring" viewBox="0 0 200 200" role="img" aria-label="${pct}%">
    <circle cx="100" cy="100" r="${r}" fill="none" stroke="#eef0f6" stroke-width="16"/>
    <circle cx="100" cy="100" r="${r}" fill="none" stroke="${col}" stroke-width="16" stroke-linecap="round"
      stroke-dasharray="${c}" stroke-dashoffset="${off}" transform="rotate(-90 100 100)"/>
    <text x="100" y="98" text-anchor="middle" font-size="40" font-weight="800" fill="var(--navy)">${pct}%</text>
    <text x="100" y="126" text-anchor="middle" font-size="15" fill="var(--muted)">${R.summary.score} / ${R.summary.max_score}</text>
  </svg>`;
}

function render() {
  const s = R.summary;
  const mode = { manual: "sub_manual", auto_timer: "sub_auto", auto_server: "sub_auto", auto_violation: "sub_violation" }[s.submit_mode];
  const emailMsg = {
    sent: ["green", t("email_sent", { email: R.email })],
    saved_to_outbox: ["green", t("email_sent", { email: R.email })],
    pending: ["blue", t("email_pending", { email: R.email })],
    failed: ["red", t("email_failed")],
  }[R.email_status] || null;
  const stats = [
    ["correct", s.correct, "good"], ["wrong", s.wrong, "bad"], ["skipped", s.skipped, ""],
    ["accuracy", s.accuracy + "%", ""], ["time_taken", fmtDur(s.time_taken_seconds), ""],
    ["rank", t("rank_of", { r: s.rank, n: s.participants }), ""],
  ];
  const title = getLang() === "en" && R.exam.title_en ? R.exam.title_en : R.exam.title;

  const topics = R.topics.slice().sort((a, b) => b.percent - a.percent).map((tp) => {
    const lvl = tp.percent >= 75 ? "high" : tp.percent >= 50 ? "mid" : "low";
    return `<div class="bar-row"><span>${esc(tp.topic)}</span>
      <div class="bar ${lvl}"><i style="width:${tp.percent}%"></i></div>
      <span style="text-align:right"><b>${tp.correct}/${tp.total}</b></span></div>`;
  }).join("");

  const counts = { all: R.questions.length, correct: s.correct, wrong: s.wrong, skipped: s.skipped };
  const review = R.questions.filter((q) => filter === "all" || q.status === filter).map((q) => {
    const opts = pick(q, "options");
    const optHtml = opts.map((o, i) => {
      let cls = "opt";
      if (i === q.correct_index) cls += " right";
      else if (i === q.selected_index) cls += " picked-wrong";
      return `<div class="${cls}">${"ABCD"[i]}. ${esc(o)}</div>`;
    }).join("");
    const expl = pick(q, "explanation");
    const badge = { correct: "green", wrong: "red", skipped: "gray" }[q.status];
    return `<div class="review-q ${q.status}">
      <div class="qhead"><span>${t("question_of", { n: q.number, t: R.questions.length })} · <span class="small">${esc(q.topic)}</span></span>
        <span class="badge ${badge}">${t(q.status)}</span></div>
      <div style="font-weight:600;margin:6px 0 10px">${esc(pick(q, "text"))}</div>
      ${optHtml}
      <div class="small muted" style="margin-top:6px">${q.selected_index == null ? t("not_answered") : ""}
        ${q.time_spent ? " · " + t("time_spent", { t: fmtDur(q.time_spent) }) : ""}</div>
      ${expl ? `<div class="expl"><b>${t("explanation")}:</b> ${esc(expl)}</div>` : ""}
    </div>`;
  }).join("");

  document.getElementById("main").innerHTML = `
    <div class="card">
      <div class="result-hero">
        ${ring(s.percent, s.passed)}
        <div>
          <div class="muted">${t("result_title")}</div>
          <h1 style="margin:2px 0 6px">${esc(R.name)}</h1>
          <div style="font-weight:600;color:var(--blue)">${esc(title)}</div>
          <div style="margin:10px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <span class="badge ${s.passed ? "green" : "red"}" style="font-size:15px;padding:4px 14px">${t(s.passed ? "passed" : "not_passed")}</span>
            <span class="small muted">${t(mode)}</span>
          </div>
          <div class="stats">${stats.map(([k, v, c]) => `<div class="stat ${c}"><div class="k">${t(k)}</div><div class="v">${v}</div></div>`).join("")}</div>
          <div style="margin-top:16px;display:flex;gap:10px;flex-wrap:wrap;align-items:center">
            ${R.certificate_id ? `<a class="btn gold" href="/api/attempts/${attemptId}/certificate" target="_blank" rel="noopener">${t("download_cert")}</a>` : ""}
            ${emailMsg ? `<span class="badge ${emailMsg[0]}" style="white-space:normal">${esc(emailMsg[1])}</span>` : ""}
          </div>
        </div>
      </div>
    </div>
    <div class="card">
      <h2>${t("analysis")}</h2>
      <ul class="insights">${R.insights.map((i) => `<li>${esc(i[getLang()] || i.en)}</li>`).join("")}</ul>
    </div>
    <div class="card"><h2>${t("topic_perf")}</h2>${topics}</div>
    <div class="card">
      <div class="toolbar"><h2 style="margin:0" class="grow">${t("review")}</h2>
        <div class="filters">${["all", "correct", "wrong", "skipped"].map((f) =>
          `<button class="btn sm secondary ${filter === f ? "on" : ""}" data-f="${f}">${t(f)} (${counts[f]})</button>`).join("")}</div>
      </div>
      ${review}
    </div>`;
  document.querySelectorAll("[data-f]").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.f; render(); }));
}

document.addEventListener("langchange", () => R && render());
load();
