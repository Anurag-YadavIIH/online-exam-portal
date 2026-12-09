"""Core exam logic: creating exams, starting attempts, saving answers, grading."""
import csv
import io
import json
import logging
import random
import secrets
import sqlite3
import time
import uuid
from datetime import datetime
from typing import Optional

from .config import settings
from .db import session
from .schemas import AnswerPayload, ExamIn, QuestionIn, slugify

log = logging.getLogger("exam")


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------- exams

def save_exam(conn: sqlite3.Connection, exam: ExamIn) -> str:
    exam_id = slugify(exam.id or exam.title)
    existing = conn.execute("SELECT id FROM exams WHERE id=?", (exam_id,)).fetchone()
    if existing:
        used = conn.execute("SELECT COUNT(*) FROM attempts WHERE exam_id=?", (exam_id,)).fetchone()[0]
        if used:
            _update_in_place(conn, exam_id, exam)
            return exam_id
        conn.execute("DELETE FROM exams WHERE id=?", (exam_id,))
    conn.execute(
        """INSERT INTO exams (id, title, title_en, description, description_en, event_name, duration_minutes, pass_percent,
               marks_correct, marks_wrong, shuffle_questions, shuffle_options, max_attempts, max_tab_switches,
               is_active, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (exam_id, exam.title.strip(), exam.title_en.strip(), exam.description.strip(), exam.description_en.strip(),
         exam.event_name.strip(), exam.duration_minutes,
         exam.pass_percent, exam.marks_correct, exam.marks_wrong, int(exam.shuffle_questions),
         int(exam.shuffle_options), exam.max_attempts, exam.max_tab_switches, int(exam.is_active), time.time()),
    )
    for pos, q in enumerate(exam.questions, start=1):
        conn.execute(
            """INSERT INTO questions (exam_id, position, text, options, correct_index, topic, explanation,
                   text_en, options_en, explanation_en)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (exam_id, pos, q.text.strip(), json.dumps(q.options, ensure_ascii=False), q.answer, q.topic,
             q.explanation.strip(), q.text_en.strip(), json.dumps(q.options_en, ensure_ascii=False) if q.options_en else "",
             q.explanation_en.strip()),
        )
    return exam_id


def _update_in_place(conn, exam_id: str, exam: ExamIn) -> None:
    """Exam already has attempts: allow fixing text, options, answers and settings, but not adding or
    removing questions (that would break attempts in progress). Submitted attempts are re-graded."""
    qrows = conn.execute("SELECT id FROM questions WHERE exam_id=? ORDER BY position", (exam_id,)).fetchall()
    if len(qrows) != len(exam.questions):
        raise ServiceError(409, f"This exam already has attempts, so the number of questions must stay {len(qrows)}. "
                                "You can still fix question text, options and answers. To change the number of "
                                "questions, create a new exam with a different id.")
    conn.execute(
        """UPDATE exams SET title=?, title_en=?, description=?, description_en=?, event_name=?, duration_minutes=?,
               pass_percent=?, marks_correct=?, marks_wrong=?, shuffle_questions=?, shuffle_options=?, max_attempts=?,
               max_tab_switches=?, is_active=? WHERE id=?""",
        (exam.title.strip(), exam.title_en.strip(), exam.description.strip(), exam.description_en.strip(),
         exam.event_name.strip(), exam.duration_minutes, exam.pass_percent, exam.marks_correct, exam.marks_wrong,
         int(exam.shuffle_questions), int(exam.shuffle_options), exam.max_attempts, exam.max_tab_switches,
         int(exam.is_active), exam_id),
    )
    for row, q in zip(qrows, exam.questions):
        conn.execute(
            """UPDATE questions SET text=?, options=?, correct_index=?, topic=?, explanation=?, text_en=?,
                   options_en=?, explanation_en=? WHERE id=?""",
            (q.text.strip(), json.dumps(q.options, ensure_ascii=False), q.answer, q.topic, q.explanation.strip(),
             q.text_en.strip(), json.dumps(q.options_en, ensure_ascii=False) if q.options_en else "",
             q.explanation_en.strip(), row["id"]),
        )
    for a in conn.execute("SELECT id FROM attempts WHERE exam_id=? AND submitted_at IS NOT NULL", (exam_id,)).fetchall():
        score, max_score, percent, passed = _grade(conn, get_attempt_row(conn, a["id"]))
        conn.execute("UPDATE attempts SET score=?, max_score=?, percent=?, passed=? WHERE id=?",
                     (score, max_score, percent, int(passed), a["id"]))


def parse_questions_csv(raw: bytes) -> list[QuestionIn]:
    """CSV columns: question, option_a, option_b, option_c, option_d, answer, topic, explanation.
    Optional English columns: question_en, option_a_en, option_b_en, option_c_en, option_d_en, explanation_en."""
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ServiceError(400, "The CSV file is empty")
    norm = {f: f.strip().lower().replace(" ", "_") for f in reader.fieldnames}
    needed = {"question", "option_a", "option_b", "option_c", "option_d", "answer"}
    missing = needed - set(norm.values())
    if missing:
        raise ServiceError(400, f"CSV is missing column(s): {', '.join(sorted(missing))}")
    questions, errors = [], []
    for line_no, row in enumerate(reader, start=2):
        r = {norm[k]: (v or "").strip() for k, v in row.items() if k in norm}
        if not any(r.values()):
            continue
        try:
            questions.append(QuestionIn(
                text=r["question"],
                options=[r["option_a"], r["option_b"], r["option_c"], r["option_d"]],
                answer=r["answer"],
                topic=r.get("topic", "") or "General",
                explanation=r.get("explanation", ""),
                text_en=r.get("question_en", ""),
                options_en=[r.get(f"option_{x}_en", "") for x in "abcd"],
                explanation_en=r.get("explanation_en", ""),
            ))
        except Exception as e:  # pydantic ValidationError
            msg = str(e).splitlines()[-1] if str(e) else "invalid row"
            errors.append(f"row {line_no}: {msg}")
    if errors:
        raise ServiceError(400, "CSV problems: " + "; ".join(errors[:10]))
    if not questions:
        raise ServiceError(400, "The CSV has no questions")
    return questions


# ---------------------------------------------------------------- attempts

def get_attempt_row(conn, attempt_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not row:
        raise ServiceError(404, "Attempt not found")
    return row


def is_expired(row, now: Optional[float] = None) -> bool:
    now = now or time.time()
    return row["submitted_at"] is None and now > row["deadline"] + settings.GRACE_SECONDS


def start_attempt(conn, exam_id: str, user: dict) -> tuple[str, bool, list[str]]:
    """Returns (attempt_id, resumed, ids_of_attempts_auto_finalized_here)."""
    exam = conn.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not exam or not exam["is_active"]:
        raise ServiceError(404, "This exam is not open right now")

    now = time.time()
    finalized = []
    open_row = conn.execute(
        "SELECT * FROM attempts WHERE exam_id=? AND user_id=? AND submitted_at IS NULL ORDER BY started_at DESC LIMIT 1",
        (exam_id, user["id"]),
    ).fetchone()
    if open_row:
        if now < open_row["deadline"]:
            return open_row["id"], True, finalized
        if finalize_attempt(conn, open_row["id"], "auto_server"):
            finalized.append(open_row["id"])

    if exam["max_attempts"] > 0:
        used = conn.execute("SELECT COUNT(*) FROM attempts WHERE exam_id=? AND user_id=?",
                            (exam_id, user["id"])).fetchone()[0]
        if used >= exam["max_attempts"]:
            raise ServiceError(403, f"You have already used your {exam['max_attempts']} attempt(s) for this exam.")

    qids = [r["id"] for r in conn.execute("SELECT id FROM questions WHERE exam_id=? ORDER BY position", (exam_id,))]
    if exam["shuffle_questions"]:
        random.shuffle(qids)
    option_orders = {}
    for qid in qids:
        perm = [0, 1, 2, 3]
        if exam["shuffle_options"]:
            random.shuffle(perm)
        option_orders[str(qid)] = perm

    attempt_id = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO attempts (id, exam_id, user_id, name, email, started_at, deadline, question_order, option_orders)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (attempt_id, exam_id, user["id"], user["name"], user["email"], now, now + exam["duration_minutes"] * 60,
         json.dumps(qids), json.dumps(option_orders)),
    )
    return attempt_id, False, finalized


def apply_payload(conn, row, payload: AnswerPayload) -> None:
    """Store answers sent by the browser. Displayed option indexes are mapped back to originals."""
    perms = json.loads(row["option_orders"])
    answers = json.loads(row["answers"])
    for qid, shown in payload.answers.items():
        if qid not in perms:
            continue
        if shown is None:
            answers.pop(qid, None)
        elif 0 <= shown <= 3:
            answers[qid] = perms[qid][shown]

    duration = row["deadline"] - row["started_at"]
    time_spent = json.loads(row["time_spent"])
    for qid, secs in payload.time_spent.items():
        if qid in perms:
            time_spent[qid] = round(min(max(float(secs), 0.0), duration), 1)

    marked = [m for m in payload.marked if m in perms]
    conn.execute(
        "UPDATE attempts SET answers=?, time_spent=?, marked=?, tab_switches=? WHERE id=? AND submitted_at IS NULL",
        (json.dumps(answers), json.dumps(time_spent), json.dumps(marked),
         max(row["tab_switches"], int(payload.tab_switches)), row["id"]),
    )


def _new_certificate_id(conn) -> str:
    while True:
        cid = f"EFH-{datetime.now():%Y%m%d}-{secrets.token_hex(3).upper()}"
        if not conn.execute("SELECT 1 FROM attempts WHERE certificate_id=?", (cid,)).fetchone():
            return cid


def _grade(conn, row) -> tuple[float, float, float, bool]:
    exam = conn.execute("SELECT * FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
    key = {str(r["id"]): r["correct_index"] for r in
           conn.execute("SELECT id, correct_index FROM questions WHERE exam_id=?", (row["exam_id"],))}
    answers = json.loads(row["answers"])
    correct = sum(1 for qid, a in answers.items() if key.get(qid) == a)
    wrong = sum(1 for qid, a in answers.items() if qid in key and key[qid] != a)
    total = len(json.loads(row["question_order"]))
    score = correct * exam["marks_correct"] - wrong * exam["marks_wrong"]
    max_score = total * exam["marks_correct"]
    percent = round(max(score, 0) / max_score * 100, 2) if max_score else 0.0
    passed = percent >= exam["pass_percent"]
    return round(score, 2), max_score, percent, passed


def finalize_attempt(conn, attempt_id: str, mode: str) -> bool:
    """Grade and lock an attempt. Returns True only for the call that actually finalized it."""
    row = get_attempt_row(conn, attempt_id)
    if row["submitted_at"] is not None:
        return False
    score, max_score, percent, passed = _grade(conn, row)
    now = time.time()
    submitted_at = row["deadline"] if mode == "auto_server" else min(now, row["deadline"] + settings.GRACE_SECONDS)
    cert_id = None if (settings.CERT_ONLY_IF_PASSED and not passed) else _new_certificate_id(conn)

    cur = conn.execute(
        """UPDATE attempts SET submitted_at=?, submit_mode=?, score=?, max_score=?, percent=?, passed=?,
               certificate_id=?, email_status='pending' WHERE id=? AND submitted_at IS NULL""",
        (submitted_at, mode, score, max_score, percent, int(passed), cert_id, attempt_id),
    )
    return cur.rowcount == 1


def sweep_expired() -> list[str]:
    """Auto-submit attempts whose time is over but were never submitted (tab closed, lost internet...)."""
    from .delivery import enqueue_delivery  # local import avoids a cycle

    cutoff = time.time() - settings.GRACE_SECONDS
    with session() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM attempts WHERE submitted_at IS NULL AND deadline < ?", (cutoff,))]
        done = [i for i in ids if finalize_attempt(conn, i, "auto_server")]
    for attempt_id in done:
        log.info("Auto-submitted expired attempt %s", attempt_id)
        enqueue_delivery(attempt_id)
    return done
