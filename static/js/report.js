// Printable end-of-exam report for admins (browser "Save as PDF" keeps Marathi text perfect).
const examId = qs("exam");
const dt = (ts) => (ts ? new Date(ts * 1000).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "-");
const mins = (s) => (s == null ? "" : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`);
const MODES = { manual: "Submitted by participant", auto_timer: "Auto: timer ran out", auto_server: "Auto: time over (tab closed)", auto_violation: "Auto: left window too often" };

document.getElementById("xlsxBtn").href = `/api/admin/exams/${encodeURIComponent(examId)}/report.xlsx`;

function barChart(data) {
  const W = 420, H = 190, pad = 28, max = Math.max(1, ...data.map((d) => d.count));
  const bw = (W - pad * 2) / data.length;
  const bars = data.map((d, i) => {
    const h = (d.count / max) * (H - 50), x = pad + i * bw + 4, y = H - 26 - h;
    const col = i >= 8 ? "#17914f" : i >= 5 ? "#1e4fd8" : "#c93b31";
    return `<rect x="${x}" y="${y}" width="${bw - 8}" height="${h}" rx="3" fill="${col}"/>
      <text x="${x + (bw - 8) / 2}" y="${y - 4}" font-size="11" text-anchor="middle" fill="#1d2233">${d.count || ""}</text>
      <text x="${x + (bw - 8) / 2}" y="${H - 10}" font-size="9" text-anchor="middle" fill="#667089">${d.range}</text>`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="100%"><line x1="${pad}" y1="${H - 26}" x2="${W - pad}" y2="${H - 26}" stroke="#e3e7f0"/>${bars}
    <text x="${W / 2}" y="12" font-size="12" font-weight="600" text-anchor="middle" fill="#16205a">Score distribution (% range → participants)</text></svg>`;
}

function donut(passed, total) {
  const r = 60, c = 2 * Math.PI * r, frac = total ? passed / total : 0;
  return `<svg viewBox="0 0 180 180" width="170">
    <circle cx="90" cy="90" r="${r}" fill="none" stroke="#fdeceb" stroke-width="22"/>
    <circle cx="90" cy="90" r="${r}" fill="none" stroke="#17914f" stroke-width="22" stroke-dasharray="${c * frac} ${c}" transform="rotate(-90 90 90)"/>
    <text x="90" y="88" text-anchor="middle" font-size="26" font-weight="800" fill="#16205a">${total ? Math.round(frac * 100) : 0}%</text>
    <text x="90" y="108" text-anchor="middle" font-size="12" fill="#667089">passed (${passed}/${total})</text></svg>`;
}

async function load() {
  let r;
  try { r = await api(`/api/admin/exams/${encodeURIComponent(examId)}/report`); }
  catch (err) {
    document.getElementById("sheet").innerHTML = err.status === 401
      ? `<p>Please <a href="/admin.html">log in as admin</a> first.</p>` : `<p>${esc(err.message)}</p>`;
    return;
  }
  const s = r.summary, e = r.exam;
  const kpi = (k, v) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`;
  const done = r.attempts.filter((a) => a.status === "submitted");
  const pending = r.attempts.filter((a) => a.status !== "submitted");
  const hardest = r.questions.slice().sort((a, b) => a.correct_rate - b.correct_rate);
  const flagged = done.filter((a) => a.tab_switches > 0).sort((a, b) => b.tab_switches - a.tab_switches);

  document.title = `Report · ${e.title_en || e.title}`;
  document.getElementById("sheet").innerHTML = `
    <div class="rep-head">
      <div><div class="rep-org">EDUFELLOW HUB · EXAM REPORT</div>
        <h1>${esc(e.title)}</h1><div class="muted">${esc(e.title_en || "")}${e.event_name ? " · " + esc(e.event_name) : ""}</div></div>
      <div class="small muted" style="text-align:right">Generated<br><b>${dt(r.generated_at)}</b></div>
    </div>
    <div class="small muted">${e.question_count} questions · ${e.duration_minutes} minutes · ${e.marks_correct} mark each${e.marks_wrong ? ` · −${e.marks_wrong} per wrong` : ", no negative marking"} · pass mark ${e.pass_percent}%
      · first start ${dt(s.first_start)} · last submission ${dt(s.last_submit)}</div>

    <h2>Overview</h2>
    <div class="kpis">
      ${kpi("Attempts started", s.registered_attempts)}${kpi("Submitted", s.submitted)}${kpi("Passed", s.passed)}${kpi("Pass rate", s.pass_rate + "%")}
      ${kpi("Average score", s.average_percent + "%")}${kpi("Median score", s.median_percent + "%")}${kpi("Highest / lowest", `${s.highest_percent}% / ${s.lowest_percent}%`)}${kpi("Average time", mins(s.average_time_seconds))}
      ${kpi("Certificates issued", s.certificates_issued)}${kpi("Emails sent", s.emails_sent)}${kpi("Emails failed", s.emails_failed)}${kpi("Left exam window", s.flagged_tab_switches)}
    </div>
    <div class="charts">${barChart(r.distribution)}<div style="text-align:center">${donut(s.passed, s.submitted)}</div></div>
    ${pending.length ? `<p class="notice small">${pending.length} attempt(s) not submitted yet. They are submitted automatically when their time runs out. Re-open this report after that for final numbers.</p>` : ""}

    <h2>How exams were submitted</h2>
    <table class="data"><tbody>${Object.entries(s.submit_modes).map(([k, v]) => `<tr><td>${MODES[k] || k}</td><td style="text-align:right"><b>${v}</b></td></tr>`).join("") || `<tr><td class="muted">No submissions yet</td></tr>`}</tbody></table>

    <h2>Topic-wise performance (average correct)</h2>
    ${r.topics.map((t) => {
      const lvl = t.average_percent >= 75 ? "high" : t.average_percent >= 50 ? "mid" : "low";
      return `<div class="bar-row"><span>${esc(t.topic)} <span class="muted small">(${t.questions} Q)</span></span><div class="bar ${lvl}"><i style="width:${t.average_percent}%"></i></div><span style="text-align:right"><b>${t.average_percent}%</b></span></div>`;
    }).join("")}

    <h2>By education qualification</h2>
    <table class="data"><thead><tr><th>Qualification</th><th>Participants</th><th>Average</th><th>Pass rate</th></tr></thead><tbody>
      ${r.by_qualification.map((g) => `<tr><td>${esc(g.group)}</td><td>${g.count}</td><td>${g.average_percent}%</td><td>${g.pass_rate}%</td></tr>`).join("")}
    </tbody></table>

    <h2>Merit list</h2>
    <table class="data"><thead><tr><th>#</th><th>Name</th><th>Email / phone</th><th>Qualification</th><th>Score</th><th>%</th><th>Result</th><th>Time</th><th>Left window</th></tr></thead><tbody>
      ${done.map((a) => `<tr><td>${a.rank}</td><td><b>${esc(a.name)}</b></td><td class="small">${esc(a.email)}<br>${esc(a.phone)}</td><td class="small">${esc(a.qualification)}</td>
        <td>${a.score}/${a.max_score}</td><td><b>${a.percent}</b></td><td><span class="badge ${a.passed ? "green" : "red"}">${a.passed ? "PASS" : "FAIL"}</span></td>
        <td class="small">${mins(a.time_taken)}</td><td>${a.tab_switches || ""}</td></tr>`).join("") || `<tr><td colspan="9" class="muted">No submissions yet</td></tr>`}
    </tbody></table>

    ${flagged.length ? `<h2>Integrity flags (left the exam window)</h2>
    <table class="data"><thead><tr><th>Name</th><th>Email</th><th>Times</th><th>Score</th><th>How submitted</th></tr></thead><tbody>
      ${flagged.map((a) => `<tr><td>${esc(a.name)}</td><td>${esc(a.email)}</td><td><b>${a.tab_switches}</b></td><td>${a.percent}%</td><td class="small">${MODES[a.submit_mode] || ""}</td></tr>`).join("")}
    </tbody></table>` : ""}

    <h2>Question analysis (hardest first)</h2>
    <p class="small muted">A very low correct rate can mean a hard question or a wrong answer key. Worth checking those first.</p>
    <table class="data"><thead><tr><th>Q</th><th>Question</th><th>Correct answer</th><th>Correct</th><th>Skipped</th><th>A / B / C / D</th></tr></thead><tbody>
      ${hardest.map((q) => `<tr><td>${q.position}</td><td>${esc(q.text)}<div class="small muted">${esc(q.topic)}</div></td>
        <td class="small">${"ABCD"[q.correct_index]}. ${esc(q.options[q.correct_index])}</td>
        <td><span class="badge ${q.correct_rate >= 70 ? "green" : q.correct_rate >= 40 ? "amber" : "red"}">${q.correct_rate}%</span></td>
        <td>${q.skip_rate}%</td>
        <td class="mono small" style="white-space:nowrap">${q.option_counts.map((c, i) => (i === q.correct_index ? `<b style="color:var(--green)">${c}</b>` : c)).join(" / ")}</td></tr>`).join("")}
    </tbody></table>
    <div class="foot">EduFellow Hub · ${esc(e.title_en || e.title)} · Report generated ${dt(r.generated_at)}</div>`;
}
load();
