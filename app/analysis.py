"""Turns a submitted attempt into a result report with analysis."""
import json


def fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds or 0))
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def build_result(conn, row) -> dict:
    exam = conn.execute("SELECT * FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
    qrows = {str(r["id"]): r for r in conn.execute("SELECT * FROM questions WHERE exam_id=?", (row["exam_id"],))}
    order = [str(q) for q in json.loads(row["question_order"])]
    answers = json.loads(row["answers"])
    time_spent = json.loads(row["time_spent"])

    questions, topics = [], {}
    for n, qid in enumerate(order, start=1):
        q = qrows.get(qid)
        if q is None:
            continue
        sel = answers.get(qid)
        status = "skipped" if sel is None else ("correct" if sel == q["correct_index"] else "wrong")
        questions.append({
            "number": n,
            "id": qid,
            "text": q["text"],
            "options": json.loads(q["options"]),
            "correct_index": q["correct_index"],
            "selected_index": sel,
            "status": status,
            "topic": q["topic"],
            "explanation": q["explanation"],
            "text_en": q["text_en"],
            "options_en": json.loads(q["options_en"]) if q["options_en"] else [],
            "explanation_en": q["explanation_en"],
            "time_spent": time_spent.get(qid, 0),
        })
        t = topics.setdefault(q["topic"], {"topic": q["topic"], "total": 0, "correct": 0, "wrong": 0, "skipped": 0})
        t["total"] += 1
        t[status] += 1

    topic_list = []
    for t in topics.values():
        t["percent"] = round(t["correct"] / t["total"] * 100, 1) if t["total"] else 0
        topic_list.append(t)
    topic_list.sort(key=lambda t: (t["percent"], t["topic"]))

    total = len(questions)
    correct = sum(q["status"] == "correct" for q in questions)
    wrong = sum(q["status"] == "wrong" for q in questions)
    skipped = total - correct - wrong
    attempted = correct + wrong
    duration = exam["duration_minutes"] * 60
    time_taken = min(max((row["submitted_at"] or row["deadline"]) - row["started_at"], 0), duration)

    # Rank among everyone who has submitted this exam so far (higher score, then faster, ranks higher)
    others = conn.execute(
        "SELECT id, score, submitted_at - started_at AS t FROM attempts WHERE exam_id=? AND submitted_at IS NOT NULL",
        (row["exam_id"],),
    ).fetchall()
    my_score = row["score"] or 0
    rank = 1 + sum(1 for o in others if o["id"] != row["id"] and
                   ((o["score"] or 0) > my_score or ((o["score"] or 0) == my_score and (o["t"] or 0) < time_taken)))
    lower = sum(1 for o in others if o["id"] != row["id"] and (o["score"] or 0) < my_score)
    participants = len(others)
    better_than = round(lower / (participants - 1) * 100, 1) if participants > 1 else None

    summary = {
        "total_questions": total,
        "attempted": attempted,
        "correct": correct,
        "wrong": wrong,
        "skipped": skipped,
        "score": row["score"],
        "max_score": row["max_score"],
        "percent": row["percent"],
        "accuracy": round(correct / attempted * 100, 1) if attempted else 0,
        "passed": bool(row["passed"]),
        "pass_percent": exam["pass_percent"],
        "marks_correct": exam["marks_correct"],
        "marks_wrong": exam["marks_wrong"],
        "time_taken_seconds": round(time_taken),
        "time_taken": fmt_duration(time_taken),
        "duration_seconds": duration,
        "avg_seconds_per_question": round(time_taken / total, 1) if total else 0,
        "submit_mode": row["submit_mode"],
        "tab_switches": row["tab_switches"],
        "rank": rank,
        "participants": participants,
        "better_than_percent": better_than,
    }

    return {
        "attempt_id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "exam": {"id": exam["id"], "title": exam["title"], "title_en": exam["title_en"],
                 "event_name": exam["event_name"]},
        "started_at": row["started_at"],
        "submitted_at": row["submitted_at"],
        "certificate_id": row["certificate_id"],
        "email_status": row["email_status"],
        "summary": summary,
        "topics": topic_list,
        "insights": _insights(summary, topic_list, questions),
        "questions": questions,
    }


def _mr_duration(seconds: float) -> str:
    seconds = int(round(seconds or 0))
    m, sec = divmod(seconds, 60)
    return f"{m} मि. {sec} से." if m else f"{sec} से."


def _insights(s: dict, topics: list, questions: list) -> list[dict]:
    """Each insight in English ("en") and Marathi ("mr")."""
    tips = []

    def add(en, mr):
        tips.append({"en": en, "mr": mr})

    if s["passed"]:
        add(f"You passed with {s['percent']:g}% (pass mark {s['pass_percent']:g}%).",
            f"तुम्ही {s['percent']:g}% गुणांसह उत्तीर्ण झालात (उत्तीर्णतेसाठी {s['pass_percent']:g}%).")
    else:
        gap = s["pass_percent"] - s["percent"]
        add(f"You scored {s['percent']:g}%, which is {gap:.1f} points short of the {s['pass_percent']:g}% pass mark.",
            f"तुम्हाला {s['percent']:g}% गुण मिळाले. उत्तीर्ण होण्यासाठी ({s['pass_percent']:g}%) आणखी {gap:.1f}% गुण हवे होते.")

    if s["skipped"]:
        en = f"You left {s['skipped']} question(s) unanswered."
        mr = f"तुम्ही {s['skipped']} प्रश्न सोडवले नाहीत."
        if not s["marks_wrong"]:
            en += " There is no negative marking, so it is always worth attempting every question."
            mr += " नकारात्मक गुणपद्धती नसल्यामुळे प्रत्येक प्रश्न सोडवणे फायद्याचे असते."
        add(en, mr)

    if s["attempted"] and s["accuracy"] >= 80 and s["skipped"] >= 3:
        add(f"Your accuracy on attempted questions was high ({s['accuracy']:g}%). Attempting more questions would lift your score.",
            f"सोडवलेल्या प्रश्नांमध्ये तुमची अचूकता चांगली होती ({s['accuracy']:g}%). अधिक प्रश्न सोडवले असते तर गुण वाढले असते.")

    if len(topics) > 1:
        weak, strong = topics[0], topics[-1]
        if weak["percent"] < strong["percent"]:
            add(f"Strongest area: {strong['topic']} ({strong['percent']:g}%). Area to revise: {weak['topic']} ({weak['percent']:g}%).",
                f"सर्वात चांगला विषय: {strong['topic']} ({strong['percent']:g}%). उजळणी करावी असा विषय: {weak['topic']} ({weak['percent']:g}%).")

    per_q = s["duration_seconds"] / max(s["total_questions"], 1)
    if s["submit_mode"] in ("auto_timer", "auto_server"):
        add("Time ran out before you submitted, so the exam was submitted automatically. "
            f"Aim for about {per_q:.0f} seconds per question next time.",
            f"वेळ संपल्यामुळे परीक्षा आपोआप सबमिट झाली. पुढच्या वेळी प्रत्येक प्रश्नासाठी सुमारे {per_q:.0f} सेकंद ठेवा.")
    elif s["submit_mode"] == "auto_violation":
        add("The exam was submitted automatically because you left the exam window too many times.",
            "तुम्ही परीक्षेची विंडो अनेक वेळा सोडल्यामुळे परीक्षा आपोआप सबमिट झाली.")
    elif s["time_taken_seconds"] < 0.4 * s["duration_seconds"] and not s["passed"]:
        add(f"You finished in {s['time_taken']} with plenty of time left. Slowing down to re-read the questions may help.",
            f"तुम्ही {_mr_duration(s['time_taken_seconds'])} मध्ये परीक्षा संपवली आणि बराच वेळ शिल्लक होता. प्रश्न शांतपणे पुन्हा वाचल्यास फायदा होईल.")

    slow_wrong = sorted((q for q in questions if q["status"] == "wrong" and q["time_spent"]),
                        key=lambda q: q["time_spent"], reverse=True)[:2]
    if slow_wrong:
        en_parts = ", ".join(f"Q{q['number']} ({fmt_duration(q['time_spent'])})" for q in slow_wrong)
        mr_parts = ", ".join(f"प्रश्न {q['number']} ({_mr_duration(q['time_spent'])})" for q in slow_wrong)
        add(f"You spent the longest on {en_parts} and still got them wrong. Worth reviewing those explanations.",
            f"{mr_parts} यावर सर्वाधिक वेळ गेला, तरी उत्तर चुकले. त्यांचे स्पष्टीकरण नक्की वाचा.")

    if s["tab_switches"]:
        add(f"You switched away from the exam window {s['tab_switches']} time(s). This is recorded.",
            f"तुम्ही परीक्षेची विंडो {s['tab_switches']} वेळा सोडली. याची नोंद ठेवली आहे.")

    if s["better_than_percent"] is not None:
        add(f"You ranked {s['rank']} of {s['participants']} participants so far, ahead of {s['better_than_percent']:g}% of them.",
            f"आतापर्यंतच्या {s['participants']} सहभागींमध्ये तुमचा क्रमांक {s['rank']} आहे; तुम्ही {s['better_than_percent']:g}% सहभागींपेक्षा पुढे आहात.")
    return tips
