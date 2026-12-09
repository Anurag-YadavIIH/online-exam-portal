"""Exam-level report for admins: JSON (for the live page and printable report) and an Excel workbook."""
import json
import time
from datetime import datetime
from io import BytesIO

from fastapi import HTTPException


def build_exam_report(conn, exam_id: str) -> dict:
    exam = conn.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not exam:
        raise HTTPException(404, "Exam not found")
    rows = conn.execute(
        """SELECT a.*, u.phone, u.qualification FROM attempts a LEFT JOIN users u ON u.id = a.user_id
           WHERE a.exam_id=? ORDER BY a.submitted_at IS NULL, a.score DESC, (a.submitted_at - a.started_at) ASC""",
        (exam_id,)).fetchall()
    qs = conn.execute("SELECT * FROM questions WHERE exam_id=? ORDER BY position", (exam_id,)).fetchall()
    now = time.time()
    submitted = [r for r in rows if r["submitted_at"] is not None]

    attempts, rank = [], 0
    for r in rows:
        done = r["submitted_at"] is not None
        rank += 1 if done else 0
        attempts.append({
            "id": r["id"], "rank": rank if done else None, "name": r["name"], "email": r["email"],
            "phone": r["phone"] or "", "qualification": r["qualification"] or "",
            "started_at": r["started_at"], "submitted_at": r["submitted_at"],
            "status": "submitted" if done else ("in_progress" if now <= r["deadline"] else "expired"),
            "remaining_seconds": max(0, r["deadline"] - now) if not done else 0,
            "submit_mode": r["submit_mode"], "score": r["score"], "max_score": r["max_score"], "percent": r["percent"],
            "passed": bool(r["passed"]) if r["passed"] is not None else None,
            "time_taken": round(r["submitted_at"] - r["started_at"]) if done else None,
            "tab_switches": r["tab_switches"], "certificate_id": r["certificate_id"],
            "email_status": r["email_status"], "email_error": r["email_error"],
            "answers": json.loads(r["answers"]),
        })

    # Question difficulty and topic averages
    questions, topics = [], {}
    n_sub = len(submitted)
    for q in qs:
        qid, chosen, answered = str(q["id"]), [0, 0, 0, 0], 0
        for r in submitted:
            a = json.loads(r["answers"]).get(qid)
            if a is not None:
                answered += 1
                chosen[a] += 1
        correct = chosen[q["correct_index"]]
        rate = round(correct / n_sub * 100, 1) if n_sub else 0
        questions.append({
            "id": qid, "position": q["position"], "text": q["text"], "text_en": q["text_en"], "topic": q["topic"],
            "options": json.loads(q["options"]), "correct_index": q["correct_index"], "option_counts": chosen,
            "correct_rate": rate, "skip_rate": round((n_sub - answered) / n_sub * 100, 1) if n_sub else 0,
        })
        t = topics.setdefault(q["topic"], {"topic": q["topic"], "questions": 0, "correct": 0})
        t["questions"] += 1
        t["correct"] += correct
    topic_list = [{"topic": t["topic"], "questions": t["questions"],
                   "average_percent": round(t["correct"] / (t["questions"] * n_sub) * 100, 1) if n_sub else 0}
                  for t in topics.values()]
    topic_list.sort(key=lambda t: t["average_percent"])

    pct = [r["percent"] for r in submitted]
    buckets = [0] * 10
    for p in pct:
        buckets[min(int(p // 10), 9)] += 1
    distribution = [{"range": f"{i * 10}-{i * 10 + 10 if i < 9 else 100}", "count": c} for i, c in enumerate(buckets)]

    by_qual = {}
    for a in attempts:
        if a["status"] != "submitted":
            continue
        g = by_qual.setdefault(a["qualification"] or "Not given", {"group": a["qualification"] or "Not given", "count": 0, "sum": 0, "passed": 0})
        g["count"] += 1
        g["sum"] += a["percent"]
        g["passed"] += 1 if a["passed"] else 0
    qual_list = [{"group": g["group"], "count": g["count"], "average_percent": round(g["sum"] / g["count"], 1),
                  "pass_rate": round(g["passed"] / g["count"] * 100, 1)} for g in by_qual.values()]
    qual_list.sort(key=lambda g: -g["count"])

    modes = {}
    for r in submitted:
        modes[r["submit_mode"]] = modes.get(r["submit_mode"], 0) + 1
    times = [a["time_taken"] for a in attempts if a["time_taken"] is not None]
    pct_sorted = sorted(pct)
    median = (pct_sorted[len(pct_sorted) // 2] if len(pct_sorted) % 2 else
              (pct_sorted[len(pct_sorted) // 2 - 1] + pct_sorted[len(pct_sorted) // 2]) / 2) if pct_sorted else 0

    summary = {
        "registered_attempts": len(rows), "submitted": n_sub,
        "in_progress": sum(a["status"] == "in_progress" for a in attempts),
        "passed": sum(1 for r in submitted if r["passed"]),
        "average_percent": round(sum(pct) / len(pct), 1) if pct else 0,
        "median_percent": round(median, 1),
        "highest_percent": max(pct) if pct else 0, "lowest_percent": min(pct) if pct else 0,
        "pass_rate": round(sum(1 for r in submitted if r["passed"]) / n_sub * 100, 1) if n_sub else 0,
        "average_time_seconds": round(sum(times) / len(times)) if times else 0,
        "flagged_tab_switches": sum(1 for r in submitted if r["tab_switches"]),
        "submit_modes": modes,
        "certificates_issued": sum(1 for r in submitted if r["certificate_id"]),
        "emails_sent": sum(1 for r in submitted if r["email_status"] in ("sent", "saved_to_outbox")),
        "emails_failed": sum(1 for r in submitted if r["email_status"] == "failed"),
        "first_start": min((r["started_at"] for r in rows), default=None),
        "last_submit": max((r["submitted_at"] for r in submitted), default=None),
    }
    exam_info = {k: exam[k] for k in ("id", "title", "title_en", "event_name", "duration_minutes", "pass_percent",
                                      "marks_correct", "marks_wrong")}
    exam_info["question_count"] = len(qs)
    return {"exam": exam_info, "summary": summary, "attempts": attempts, "questions": questions,
            "topics": topic_list, "distribution": distribution, "by_qualification": qual_list,
            "generated_at": now}


MODE_LABEL = {"manual": "Submitted by participant", "auto_timer": "Auto (timer ran out)",
              "auto_server": "Auto (time over, tab closed)", "auto_violation": "Auto (left window too often)"}


def build_report_xlsx(report: dict, org_name: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    navy, head_fill = "16205A", PatternFill("solid", fgColor="16205A")
    green, red = PatternFill("solid", fgColor="E3F5EA"), PatternFill("solid", fgColor="FDECEB")
    bold, white = Font(bold=True), Font(bold=True, color="FFFFFF")
    ex, s = report["exam"], report["summary"]

    def header(ws, cols, row=1):
        for i, c in enumerate(cols, start=1):
            cell = ws.cell(row=row, column=i, value=c)
            cell.font, cell.fill = white, head_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.freeze_panes = f"A{row + 1}"

    def widths(ws, w):
        for i, v in enumerate(w, start=1):
            ws.column_dimensions[get_column_letter(i)].width = v

    fmt_dt = lambda ts: datetime.fromtimestamp(ts).strftime("%d-%m-%Y %H:%M") if ts else ""
    wb = Workbook()

    # Summary
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = f"{org_name}: Exam report"
    ws["A1"].font = Font(bold=True, size=16, color=navy)
    ws["A2"] = ex["title"]
    ws["A2"].font = Font(bold=True, size=13)
    ws["A3"] = ex["title_en"] or ""
    ws["A4"] = f"Generated {fmt_dt(report['generated_at'])}"
    rows = [
        ("Questions", ex["question_count"]), ("Duration (minutes)", ex["duration_minutes"]),
        ("Pass mark (%)", ex["pass_percent"]), ("Marks per correct / deducted per wrong", f"{ex['marks_correct']:g} / {ex['marks_wrong']:g}"),
        ("", ""),
        ("Attempts started", s["registered_attempts"]), ("Submitted", s["submitted"]), ("Still writing", s["in_progress"]),
        ("Passed", s["passed"]), ("Pass rate (%)", s["pass_rate"]), ("Average (%)", s["average_percent"]),
        ("Median (%)", s["median_percent"]), ("Highest (%)", s["highest_percent"]), ("Lowest (%)", s["lowest_percent"]),
        ("Average time taken", f"{s['average_time_seconds'] // 60}m {s['average_time_seconds'] % 60}s"),
        ("Participants who left the exam window", s["flagged_tab_switches"]),
        ("Certificates issued", s["certificates_issued"]), ("Result emails sent", s["emails_sent"]),
        ("Result emails failed", s["emails_failed"]),
        ("First attempt started", fmt_dt(s["first_start"])), ("Last submission", fmt_dt(s["last_submit"])),
    ] + [(MODE_LABEL.get(k, k), v) for k, v in s["submit_modes"].items()]
    for i, (k, v) in enumerate(rows, start=6):
        ws.cell(row=i, column=1, value=k).font = bold
        ws.cell(row=i, column=2, value=v)
    widths(ws, [44, 26])

    # Score distribution with chart
    ws.cell(row=6, column=4, value="Score range (%)").font = bold
    ws.cell(row=6, column=5, value="Participants").font = bold
    for i, d in enumerate(report["distribution"], start=7):
        ws.cell(row=i, column=4, value=d["range"])
        ws.cell(row=i, column=5, value=d["count"])
    chart = BarChart()
    chart.title, chart.y_axis.title, chart.x_axis.title = "Score distribution", "Participants", "Score %"
    chart.add_data(Reference(ws, min_col=5, min_row=6, max_row=16), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=4, min_row=7, max_row=16))
    chart.legend, chart.height, chart.width = None, 7.5, 16
    ws.add_chart(chart, "G6")
    ws.column_dimensions["D"].width = 16
    ws.column_dimensions["E"].width = 14

    # Merit list
    ws = wb.create_sheet("Merit list")
    header(ws, ["Rank", "Name", "Email", "Phone", "Qualification", "Score", "Out of", "Percent", "Result",
                "Time taken (min)", "Submitted at", "How submitted", "Left window (times)", "Certificate ID", "Email"])
    r = 2
    for a in report["attempts"]:
        if a["status"] != "submitted":
            continue
        ws.append([a["rank"], a["name"], a["email"], a["phone"], a["qualification"], a["score"], a["max_score"],
                   a["percent"], "PASS" if a["passed"] else "FAIL", round(a["time_taken"] / 60, 1),
                   fmt_dt(a["submitted_at"]), MODE_LABEL.get(a["submit_mode"], a["submit_mode"]), a["tab_switches"],
                   a["certificate_id"] or "", a["email_status"] or ""])
        ws.cell(row=r, column=9).fill = green if a["passed"] else red
        r += 1
    widths(ws, [7, 28, 30, 15, 15, 8, 8, 9, 8, 10, 17, 26, 10, 22, 14])
    ws.auto_filter.ref = ws.dimensions

    # Not submitted
    pending = [a for a in report["attempts"] if a["status"] != "submitted"]
    if pending:
        ws = wb.create_sheet("Not submitted")
        header(ws, ["Name", "Email", "Phone", "Status", "Started at"])
        for a in pending:
            ws.append([a["name"], a["email"], a["phone"], a["status"], fmt_dt(a["started_at"])])
        widths(ws, [28, 30, 15, 14, 17])

    # Question analysis
    ws = wb.create_sheet("Question analysis")
    header(ws, ["Q", "Question", "Question (English)", "Topic", "Correct answer", "Correct %", "Skipped %",
                "Chose A", "Chose B", "Chose C", "Chose D"])
    for q in report["questions"]:
        ws.append([q["position"], q["text"], q["text_en"], q["topic"],
                   f"{'ABCD'[q['correct_index']]}. {q['options'][q['correct_index']]}", q["correct_rate"],
                   q["skip_rate"], *q["option_counts"]])
        row = ws.max_row
        ws.cell(row=row, column=6).fill = green if q["correct_rate"] >= 60 else red if q["correct_rate"] < 40 else PatternFill()
        ws.cell(row=row, column=8 + q["correct_index"]).font = Font(bold=True, color="17914F")
        for c in (2, 3, 5):
            ws.cell(row=row, column=c).alignment = Alignment(wrap_text=True, vertical="top")
    widths(ws, [5, 60, 50, 22, 32, 10, 10, 9, 9, 9, 9])

    # Topics and qualification groups
    ws = wb.create_sheet("Topics & groups")
    header(ws, ["Topic", "Questions", "Average correct %"])
    for t in report["topics"]:
        ws.append([t["topic"], t["questions"], t["average_percent"]])
    start = ws.max_row + 3
    for i, c in enumerate(["Qualification", "Participants", "Average %", "Pass rate %"], start=1):
        cell = ws.cell(row=start, column=i, value=c)
        cell.font, cell.fill = white, head_fill
    for g in report["by_qualification"]:
        start += 1
        for i, v in enumerate([g["group"], g["count"], g["average_percent"], g["pass_rate"]], start=1):
            ws.cell(row=start, column=i, value=v)
    widths(ws, [34, 14, 18, 14])

    # Full responses matrix
    ws = wb.create_sheet("Responses")
    qcols = [f"Q{q['position']}" for q in report["questions"]]
    header(ws, ["Rank", "Name", "Email", "Percent"] + qcols)
    ws.append(["", "Correct answer", "", ""] + ["ABCD"[q["correct_index"]] for q in report["questions"]])
    for c in range(1, 5 + len(qcols)):
        ws.cell(row=2, column=c).font = Font(bold=True, color="17914F")
    for a in report["attempts"]:
        if a["status"] != "submitted":
            continue
        picks = []
        for q in report["questions"]:
            v = a["answers"].get(q["id"])
            picks.append("ABCD"[v] if v is not None else "-")
        ws.append([a["rank"], a["name"], a["email"], a["percent"]] + picks)
        row = ws.max_row
        for j, q in enumerate(report["questions"]):
            v = a["answers"].get(q["id"])
            if v is not None:
                ws.cell(row=row, column=5 + j).fill = green if v == q["correct_index"] else red
            ws.cell(row=row, column=5 + j).alignment = Alignment(horizontal="center")
    widths(ws, [6, 26, 28, 9] + [5] * len(qcols))
    ws.freeze_panes = "E3"

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
