"""FastAPI app: participant + admin APIs and static pages."""
import asyncio
import csv
import html
import io
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth
from .analysis import build_result
from .certificate import render_certificate
from .config import BASE_DIR, settings
from .db import init_db, is_postgres, session
from .delivery import enqueue_delivery, retry_unsent_emails, send_credentials
from .reports import build_exam_report, build_report_xlsx
from .schemas import (QUALIFICATIONS, AnswerPayload, ExamIn, ExamPatch, LoginRequest, PasswordChange,
                      RegisterRequest, ResetPassword, SubmitPayload, UserCreate)
from .services import (ServiceError, apply_payload, finalize_attempt, get_attempt_row, is_expired,
                       parse_questions_csv, save_exam, start_attempt, sweep_expired)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("exam")


def seed_exams() -> None:
    """Load every exam file in questions/ whose id is not in the database yet (first start)."""
    for path in sorted((BASE_DIR / "questions").glob("*.json")):
        try:
            exam = ExamIn(**json.loads(path.read_text(encoding="utf-8")))
            with session() as conn:
                if conn.execute("SELECT 1 FROM exams WHERE id=?", (exam.id,)).fetchone():
                    continue
                save_exam(conn, exam)
            log.info("Loaded exam %s from %s", exam.id, path.name)
        except Exception:
            log.exception("Could not load %s", path.name)


async def _sweeper():
    rounds = 0
    while True:
        try:
            await asyncio.to_thread(sweep_expired)
            if rounds % 6 == 0:
                await asyncio.to_thread(retry_unsent_emails)
        except Exception:
            log.exception("Sweeper failed")
        rounds += 1
        await asyncio.sleep(settings.SWEEP_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    auth.ensure_bootstrap_admin()
    if settings.SEED_SAMPLE_EXAM:
        seed_exams()
    if settings.ADMIN_PASSWORD == "ChangeMe@123":
        log.warning("ADMIN_PASSWORD is the default. Set it in .env before going live.")
    task = asyncio.create_task(_sweeper())
    yield
    task.cancel()


# No public API explorer (/docs, /redoc, /openapi.json): the site is for participants and admins only.
app = FastAPI(title=f"{settings.ORG_NAME} Exam Portal", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


def _exam_public(e) -> dict:
    return {"id": e["id"], "title": e["title"], "title_en": e["title_en"], "description": e["description"],
            "description_en": e["description_en"], "event_name": e["event_name"],
            "duration_minutes": e["duration_minutes"], "pass_percent": e["pass_percent"],
            "marks_correct": e["marks_correct"], "marks_wrong": e["marks_wrong"], "max_attempts": e["max_attempts"],
            "max_tab_switches": e["max_tab_switches"]}


# ================================================================ public / participant auth

@app.get("/api/health")
def health():
    """For uptime monitors: keeps a free server awake on exam day without touching the database."""
    return {"ok": True}


@app.get("/api/config")
def public_config():
    return {"org_name": settings.ORG_NAME, "allow_registration": settings.ALLOW_SELF_REGISTRATION,
            "qualifications": QUALIFICATIONS}


@app.post("/api/auth/register")
def register(req: RegisterRequest, response: Response):
    if not settings.ALLOW_SELF_REGISTRATION:
        raise HTTPException(403, "Registration is closed. Please contact the organisers for your login.")
    with session() as conn:
        uid = auth.create_user(conn, "participant", req.name, req.email, req.password, req.phone, req.qualification)
    return auth.start_session(response, "participant", {"id": uid, "name": req.name, "email": req.email})


@app.post("/api/auth/login")
def participant_login(req: LoginRequest, request: Request, response: Response):
    return auth.login(response, "participant", req.email, req.password, request.client.host if request.client else "-")


@app.post("/api/auth/logout")
def participant_logout(request: Request, response: Response):
    auth.logout(request, response, "participant")
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(auth.current_participant)):
    return {k: user[k] for k in ("id", "name", "email", "phone", "qualification")}


@app.post("/api/auth/change-password")
def change_password(req: PasswordChange, user=Depends(auth.current_participant)):
    return _change_password(user, req)


def _change_password(user: dict, req: PasswordChange):
    if not auth.verify_password(req.current_password, user["password_hash"]):
        raise HTTPException(400, "Current password is wrong")
    with session() as conn:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(req.new_password), user["id"]))
    return {"ok": True}


# ================================================================ participant exams

@app.get("/api/exams")
def list_exams(user=Depends(auth.current_participant)):
    out = []
    with session() as conn:
        for e in conn.execute("SELECT * FROM exams WHERE is_active=1 ORDER BY created_at DESC"):
            qcount = conn.execute("SELECT COUNT(*) FROM questions WHERE exam_id=?", (e["id"],)).fetchone()[0]
            attempts = conn.execute(
                "SELECT id, submitted_at, deadline, percent, passed FROM attempts WHERE exam_id=? AND user_id=? "
                "ORDER BY started_at DESC", (e["id"], user["id"])).fetchall()
            now = time.time()
            open_attempt = next((a["id"] for a in attempts if a["submitted_at"] is None and a["deadline"] > now), None)
            done = [{"attempt_id": a["id"], "percent": a["percent"], "passed": bool(a["passed"]),
                     "submitted_at": a["submitted_at"]} for a in attempts if a["submitted_at"] is not None]
            remaining = None if e["max_attempts"] == 0 else max(e["max_attempts"] - len(attempts), 0)
            out.append({**_exam_public(e), "question_count": qcount, "open_attempt": open_attempt,
                        "results": done, "attempts_left": remaining})
    return out


@app.post("/api/exams/{exam_id}/start")
def start(exam_id: str, background: BackgroundTasks, user=Depends(auth.current_participant)):
    with session() as conn:
        attempt_id, resumed, finalized = start_attempt(conn, exam_id, user)
    for a in finalized:
        background.add_task(enqueue_delivery, a)
    return {"attempt_id": attempt_id, "resumed": resumed}


def _owned_attempt(conn, attempt_id: str, user: Optional[dict], admin: Optional[dict] = None):
    row = get_attempt_row(conn, attempt_id)
    if admin or (user and row["user_id"] == user["id"]):
        return row
    raise HTTPException(404, "Attempt not found")


def _auto_finalize_if_expired(conn, row, background: BackgroundTasks):
    if is_expired(row):
        if finalize_attempt(conn, row["id"], "auto_server"):
            background.add_task(enqueue_delivery, row["id"])
        return get_attempt_row(conn, row["id"])
    return row


@app.get("/api/attempts/{attempt_id}")
def get_attempt(attempt_id: str, background: BackgroundTasks, user=Depends(auth.current_participant)):
    with session() as conn:
        row = _auto_finalize_if_expired(conn, _owned_attempt(conn, attempt_id, user), background)
        if row["submitted_at"] is not None:
            return {"status": "submitted", "attempt_id": attempt_id}
        exam = conn.execute("SELECT * FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
        qrows = {str(q["id"]): q for q in conn.execute("SELECT * FROM questions WHERE exam_id=?", (row["exam_id"],))}
        perms = json.loads(row["option_orders"])
        questions = []
        for qid in (str(q) for q in json.loads(row["question_order"])):
            q = qrows[qid]
            opts = json.loads(q["options"])
            opts_en = json.loads(q["options_en"]) if q["options_en"] else []
            questions.append({
                "id": qid, "text": q["text"], "text_en": q["text_en"],
                "options": [opts[i] for i in perms[qid]],
                "options_en": [opts_en[i] for i in perms[qid]] if opts_en else [],
            })
        answers = {qid: perms[qid].index(orig) for qid, orig in json.loads(row["answers"]).items()}
        now = time.time()
        return {
            "status": "in_progress",
            "attempt_id": attempt_id,
            "exam": _exam_public(exam),
            "candidate": {"name": row["name"], "email": row["email"]},
            "questions": questions,
            "answers": answers,
            "marked": json.loads(row["marked"]),
            "time_spent": json.loads(row["time_spent"]),
            "tab_switches": row["tab_switches"],
            "remaining_seconds": max(0.0, row["deadline"] - now),
            "duration_seconds": exam["duration_minutes"] * 60,
        }


def _violation(conn, row) -> bool:
    exam = conn.execute("SELECT max_tab_switches FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
    return bool(exam["max_tab_switches"]) and row["tab_switches"] > exam["max_tab_switches"]


@app.post("/api/attempts/{attempt_id}/save")
def save_answers(attempt_id: str, payload: AnswerPayload, background: BackgroundTasks,
                 user=Depends(auth.current_participant)):
    with session() as conn:
        row = _auto_finalize_if_expired(conn, _owned_attempt(conn, attempt_id, user), background)
        if row["submitted_at"] is not None:
            return {"status": "submitted"}
        apply_payload(conn, row, payload)
        row = get_attempt_row(conn, attempt_id)
        if _violation(conn, row):
            if finalize_attempt(conn, attempt_id, "auto_violation"):
                background.add_task(enqueue_delivery, attempt_id)
            return {"status": "submitted", "reason": "tab_switches"}
        return {"status": "saved", "remaining_seconds": max(0.0, row["deadline"] - time.time())}


@app.post("/api/attempts/{attempt_id}/submit")
def submit(attempt_id: str, payload: SubmitPayload, background: BackgroundTasks,
           user=Depends(auth.current_participant)):
    with session() as conn:
        row = _owned_attempt(conn, attempt_id, user)
        if row["submitted_at"] is not None:
            return {"status": "submitted", "attempt_id": attempt_id}
        late = is_expired(row)
        if not late:  # answers sent after the grace period are ignored; last autosave counts
            apply_payload(conn, row, payload)
            row = get_attempt_row(conn, attempt_id)
        if late:
            mode = "auto_server"
        elif _violation(conn, row):
            mode = "auto_violation"
        else:
            mode = "auto_timer" if payload.auto else "manual"
        if finalize_attempt(conn, attempt_id, mode):
            background.add_task(enqueue_delivery, attempt_id)
    return {"status": "submitted", "attempt_id": attempt_id, "late": late}


@app.get("/api/attempts/{attempt_id}/result")
def result(attempt_id: str, background: BackgroundTasks, request: Request):
    user, admin = auth.optional_participant(request), auth.optional_admin(request)
    if not user and not admin:
        raise HTTPException(401, "Please log in")
    with session() as conn:
        row = _auto_finalize_if_expired(conn, _owned_attempt(conn, attempt_id, user, admin), background)
        if row["submitted_at"] is None:
            raise HTTPException(409, "This exam has not been submitted yet")
        return build_result(conn, row)


@app.get("/api/attempts/{attempt_id}/email-status")
def email_status(attempt_id: str, user=Depends(auth.current_participant)):
    """Cheap check the result page polls while the result email is queued."""
    with session() as conn:
        row = _owned_attempt(conn, attempt_id, user)
    return {"email_status": row["email_status"]}


@app.get("/api/attempts/{attempt_id}/certificate")
def certificate(attempt_id: str, request: Request):
    user, admin = auth.optional_participant(request), auth.optional_admin(request)
    if not user and not admin:
        raise HTTPException(401, "Please log in")
    with session() as conn:
        row = _owned_attempt(conn, attempt_id, user, admin)
        if not row["certificate_id"]:
            raise HTTPException(404, "No certificate for this attempt")
        exam = conn.execute("SELECT * FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
    pdf = render_certificate(
        name=row["name"], exam_title=exam["title_en"] or exam["title"], event_name=exam["event_name"],
        percent=row["percent"], score=row["score"], max_score=row["max_score"], passed=bool(row["passed"]),
        issued_at=row["submitted_at"], certificate_id=row["certificate_id"])
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="Certificate-{row["certificate_id"]}.pdf"'})


@app.get("/verify/{certificate_id}", response_class=HTMLResponse)
def verify(certificate_id: str):
    with session() as conn:
        row = conn.execute(
            """SELECT a.name, a.percent, a.passed, a.submitted_at, e.title, e.title_en FROM attempts a
               JOIN exams e ON e.id = a.exam_id WHERE a.certificate_id=?""", (certificate_id,)).fetchone()
    e = html.escape
    if row:
        body = (f"<div class='ok'>&#10003; Valid certificate</div><h2>{e(row['name'])}</h2>"
                f"<p>{e(row['title_en'] or row['title'])}</p><p>Score: <b>{row['percent']:g}%</b> "
                f"({'Achievement' if row['passed'] else 'Participation'})</p>"
                f"<p>Issued: {datetime.fromtimestamp(row['submitted_at']):%d %B %Y}</p>"
                f"<p class='id'>Certificate ID: {e(certificate_id)}</p>")
    else:
        body = f"<div class='bad'>&#10007; No certificate found</div><p class='id'>{e(certificate_id)}</p>"
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Certificate verification</title><style>body{{font-family:system-ui,sans-serif;background:#f3f4f8;margin:0;
display:grid;place-items:center;min-height:100vh}}.card{{background:#fff;padding:32px 40px;border-radius:14px;
box-shadow:0 6px 30px #0001;text-align:center;max-width:460px}}.ok{{color:#1b8a4b;font-weight:700;font-size:20px}}
.bad{{color:#c0392b;font-weight:700;font-size:20px}}.id{{color:#888;font-size:13px}}h2{{margin:.4em 0;color:#1f2a5a}}
</style></head><body><div class="card"><div style="color:#888;font-size:13px;letter-spacing:.1em">{e(settings.ORG_NAME.upper())}</div>{body}</div></body></html>"""


# ================================================================ admin

@app.post("/api/admin/login")
def admin_login(req: LoginRequest, request: Request, response: Response):
    return auth.login(response, "admin", req.email, req.password, request.client.host if request.client else "-")


@app.post("/api/admin/logout")
def admin_logout(request: Request, response: Response):
    auth.logout(request, response, "admin")
    return {"ok": True}


@app.get("/api/admin/me")
def admin_me(admin=Depends(auth.current_admin)):
    return {"id": admin["id"], "name": admin["name"], "email": admin["email"],
            "smtp_configured": bool(settings.SMTP_HOST or settings.BREVO_API_KEY),
            "email_via": "Brevo" if settings.BREVO_API_KEY else ("SMTP" if settings.SMTP_HOST else "outbox"),
            "database": "PostgreSQL" if is_postgres() else "SQLite"}


@app.post("/api/admin/change-password")
def admin_change_password(req: PasswordChange, admin=Depends(auth.current_admin)):
    return _change_password(admin, req)


@app.get("/api/admin/exams")
def admin_list_exams(admin=Depends(auth.current_admin)):
    with session() as conn:
        rows = conn.execute(
            """SELECT e.*, (SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) AS question_count,
                      (SELECT COUNT(*) FROM attempts a WHERE a.exam_id=e.id) AS attempt_count,
                      (SELECT COUNT(*) FROM attempts a WHERE a.exam_id=e.id AND a.submitted_at IS NULL) AS live_count
               FROM exams e ORDER BY e.created_at DESC""").fetchall()
    return [{**_exam_public(r), "is_active": bool(r["is_active"]), "shuffle_questions": bool(r["shuffle_questions"]),
             "shuffle_options": bool(r["shuffle_options"]), "question_count": r["question_count"],
             "attempt_count": r["attempt_count"], "live_count": r["live_count"]} for r in rows]


@app.get("/api/admin/exams/{exam_id}")
def admin_get_exam(exam_id: str, admin=Depends(auth.current_admin)):
    with session() as conn:
        e = conn.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not e:
            raise HTTPException(404, "Exam not found")
        qs = conn.execute("SELECT * FROM questions WHERE exam_id=? ORDER BY position", (exam_id,)).fetchall()
        used = conn.execute("SELECT COUNT(*) FROM attempts WHERE exam_id=?", (exam_id,)).fetchone()[0]
    return {**_exam_public(e), "is_active": bool(e["is_active"]), "shuffle_questions": bool(e["shuffle_questions"]),
            "shuffle_options": bool(e["shuffle_options"]), "attempt_count": used,
            "questions": [{"text": q["text"], "options": json.loads(q["options"]), "answer": q["correct_index"],
                           "topic": q["topic"], "explanation": q["explanation"], "text_en": q["text_en"],
                           "options_en": json.loads(q["options_en"]) if q["options_en"] else [],
                           "explanation_en": q["explanation_en"]} for q in qs]}


@app.post("/api/admin/exams")
def admin_save_exam(exam: ExamIn, admin=Depends(auth.current_admin)):
    with session() as conn:
        exam_id = save_exam(conn, exam)
    return {"id": exam_id}


@app.post("/api/admin/exams/csv")
async def admin_upload_csv(
    file: UploadFile = File(...), title: str = Form(...), exam_id: str = Form(""), title_en: str = Form(""),
    description: str = Form(""), description_en: str = Form(""), event_name: str = Form(""),
    duration_minutes: int = Form(...), pass_percent: float = Form(40), marks_correct: float = Form(1),
    marks_wrong: float = Form(0), shuffle_questions: bool = Form(True), shuffle_options: bool = Form(False),
    max_attempts: int = Form(1), max_tab_switches: int = Form(0), admin=Depends(auth.current_admin),
):
    questions = parse_questions_csv(await file.read())
    exam = ExamIn(id=exam_id or None, title=title, title_en=title_en, description=description,
                  description_en=description_en, event_name=event_name, duration_minutes=duration_minutes,
                  pass_percent=pass_percent, marks_correct=marks_correct, marks_wrong=marks_wrong,
                  shuffle_questions=shuffle_questions, shuffle_options=shuffle_options, max_attempts=max_attempts,
                  max_tab_switches=max_tab_switches, questions=questions)
    with session() as conn:
        new_id = save_exam(conn, exam)
    return {"id": new_id, "question_count": len(questions)}


@app.post("/api/admin/parse-questions-csv")
async def admin_parse_csv(file: UploadFile = File(...), admin=Depends(auth.current_admin)):
    """Used by the exam editor to import questions from a CSV into the form before saving."""
    return [q.model_dump() for q in parse_questions_csv(await file.read())]


@app.patch("/api/admin/exams/{exam_id}")
def admin_patch_exam(exam_id: str, patch: ExamPatch, admin=Depends(auth.current_admin)):
    with session() as conn:
        if patch.is_active is not None:
            conn.execute("UPDATE exams SET is_active=? WHERE id=?", (int(patch.is_active), exam_id))
    return {"ok": True}


@app.delete("/api/admin/exams/{exam_id}")
def admin_delete_exam(exam_id: str, admin=Depends(auth.current_admin)):
    with session() as conn:
        conn.execute("DELETE FROM exams WHERE id=?", (exam_id,))
    return {"ok": True}


def _attempt_rows(conn, exam_id: str):
    return conn.execute(
        """SELECT a.*, u.phone, u.qualification FROM attempts a LEFT JOIN users u ON u.id = a.user_id
           WHERE a.exam_id=? ORDER BY a.percent IS NULL, a.score DESC, (a.submitted_at - a.started_at) ASC""",
        (exam_id,)).fetchall()


@app.get("/api/admin/exams/{exam_id}/report")
def admin_report(exam_id: str, admin=Depends(auth.current_admin)):
    with session() as conn:
        report = build_exam_report(conn, exam_id)
    for a in report["attempts"]:
        a.pop("answers", None)
    return report


@app.get("/api/admin/exams/{exam_id}/report.xlsx")
def admin_report_xlsx(exam_id: str, admin=Depends(auth.current_admin)):
    with session() as conn:
        report = build_exam_report(conn, exam_id)
    data = build_report_xlsx(report, settings.ORG_NAME)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{exam_id}-report.xlsx"'})


@app.get("/api/admin/exams/{exam_id}/results.csv")
def admin_results_csv(exam_id: str, admin=Depends(auth.current_admin)):
    with session() as conn:
        rows = _attempt_rows(conn, exam_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Rank", "Name", "Email", "Phone", "Qualification", "Score", "Max", "Percent", "Result",
                "Time taken (s)", "Submitted", "Submit mode", "Tab switches", "Certificate ID", "Email status"])
    rank = 0
    for r in rows:
        done = r["submitted_at"] is not None
        rank += 1 if done else 0
        w.writerow([rank if done else "", r["name"], r["email"], r["phone"] or "", r["qualification"] or "",
                    r["score"] if done else "", r["max_score"] if done else "", r["percent"] if done else "",
                    ("PASS" if r["passed"] else "FAIL") if done else "IN PROGRESS",
                    round(r["submitted_at"] - r["started_at"]) if done else "",
                    datetime.fromtimestamp(r["submitted_at"]).strftime("%Y-%m-%d %H:%M:%S") if done else "",
                    r["submit_mode"] or "", r["tab_switches"], r["certificate_id"] or "", r["email_status"] or ""])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{exam_id}-results.csv"'})


@app.post("/api/admin/attempts/{attempt_id}/resend")
def admin_resend(attempt_id: str, background: BackgroundTasks, admin=Depends(auth.current_admin)):
    with session() as conn:
        row = get_attempt_row(conn, attempt_id)
        if row["submitted_at"] is None:
            raise HTTPException(409, "Attempt not submitted yet")
        conn.execute("UPDATE attempts SET email_status='pending' WHERE id=?", (attempt_id,))
    background.add_task(enqueue_delivery, attempt_id)
    return {"ok": True}


@app.post("/api/admin/exams/{exam_id}/resend-failed")
def admin_resend_failed(exam_id: str, background: BackgroundTasks, admin=Depends(auth.current_admin)):
    """Retry every result email that failed (for example after the daily email limit reset)."""
    with session() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM attempts WHERE exam_id=? AND submitted_at IS NOT NULL AND email_status='failed'", (exam_id,))]
        for i in ids:
            conn.execute("UPDATE attempts SET email_status='pending' WHERE id=?", (i,))
    for i in ids:
        enqueue_delivery(i)
    return {"queued": len(ids)}


@app.post("/api/admin/exams/{exam_id}/resend-marathi-names")
def admin_resend_marathi(exam_id: str, admin=Depends(auth.current_admin)):
    """Re-send result emails to students whose names are in Marathi. Certificates sent before Marathi
    support showed their names as empty boxes; the certificate is rebuilt with the name shaped correctly."""
    from .certificate import has_devanagari
    with session() as conn:
        rows = conn.execute("SELECT id, name, submitted_at FROM attempts WHERE exam_id=?", (exam_id,)).fetchall()
        ids = [r["id"] for r in rows if r["submitted_at"] is not None and has_devanagari(r["name"])]
        in_progress = sum(1 for r in rows if r["submitted_at"] is None and has_devanagari(r["name"]))
        for i in ids:
            conn.execute("UPDATE attempts SET email_status='pending' WHERE id=?", (i,))
    for i in ids:
        enqueue_delivery(i)
    return {"queued": len(ids), "in_progress": in_progress}


@app.post("/api/admin/attempts/{attempt_id}/force-submit")
def admin_force_submit(attempt_id: str, background: BackgroundTasks, admin=Depends(auth.current_admin)):
    with session() as conn:
        if finalize_attempt(conn, attempt_id, "auto_server"):
            background.add_task(enqueue_delivery, attempt_id)
    return {"ok": True}


@app.delete("/api/admin/attempts/{attempt_id}")
def admin_delete_attempt(attempt_id: str, admin=Depends(auth.current_admin)):
    """Lets a participant retake (e.g. after a power cut)."""
    with session() as conn:
        conn.execute("DELETE FROM attempts WHERE id=?", (attempt_id,))
    return {"ok": True}


# ---------------------------------------------------------------- admin: participants & admins

def _user_out(u) -> dict:
    return {"id": u["id"], "name": u["name"], "email": u["email"], "phone": u["phone"],
            "qualification": u["qualification"], "is_active": bool(u["is_active"]), "created_at": u["created_at"]}


@app.get("/api/admin/participants")
def admin_participants(admin=Depends(auth.current_admin)):
    with session() as conn:
        rows = conn.execute(
            """SELECT u.*, (SELECT COUNT(*) FROM attempts a WHERE a.user_id=u.id AND a.submitted_at IS NOT NULL) AS done
               FROM users u WHERE role='participant' ORDER BY u.created_at DESC""").fetchall()
    return [{**_user_out(r), "exams_taken": r["done"]} for r in rows]


def _create_participant(conn, u: UserCreate, background: BackgroundTasks) -> dict:
    password = u.password or auth.generate_password()
    uid = auth.create_user(conn, "participant", " ".join(u.name.split()), u.email, password, u.phone, u.qualification)
    if u.send_email:
        background.add_task(send_credentials, u.name, u.email, password)
    return {"id": uid, "name": u.name, "email": u.email, "password": password}


@app.post("/api/admin/participants")
def admin_add_participant(u: UserCreate, background: BackgroundTasks, admin=Depends(auth.current_admin)):
    with session() as conn:
        return _create_participant(conn, u, background)


@app.post("/api/admin/participants/csv")
async def admin_bulk_participants(background: BackgroundTasks, file: UploadFile = File(...),
                                  send_email: bool = Form(False), admin=Depends(auth.current_admin)):
    """CSV columns: name, email, and optionally phone, qualification, password."""
    reader = csv.DictReader(io.StringIO((await file.read()).decode("utf-8-sig")))
    created, skipped = [], []
    with session() as conn:
        for line, raw in enumerate(reader, start=2):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
            if not any(r.values()):
                continue
            try:
                u = UserCreate(name=r.get("name", ""), email=r.get("email", ""), phone=r.get("phone", ""),
                               qualification=r.get("qualification", ""), password=r.get("password") or None,
                               send_email=send_email)
                created.append(_create_participant(conn, u, background))
            except HTTPException as e:
                skipped.append({"line": line, "email": r.get("email", ""), "reason": e.detail})
            except Exception as e:
                skipped.append({"line": line, "email": r.get("email", ""), "reason": str(e).splitlines()[-1]})
    return {"created": created, "skipped": skipped}


@app.post("/api/admin/participants/{user_id}/reset-password")
def admin_reset_password(user_id: int, req: ResetPassword, background: BackgroundTasks,
                         admin=Depends(auth.current_admin)):
    password = auth.generate_password()
    with session() as conn:
        u = conn.execute("SELECT * FROM users WHERE id=? AND role='participant'", (user_id,)).fetchone()
        if not u:
            raise HTTPException(404, "Participant not found")
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(password), user_id))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    if req.send_email:
        background.add_task(send_credentials, u["name"], u["email"], password)
    return {"email": u["email"], "password": password}


@app.patch("/api/admin/participants/{user_id}")
def admin_toggle_participant(user_id: int, patch: ExamPatch, admin=Depends(auth.current_admin)):
    with session() as conn:
        if patch.is_active is not None:
            conn.execute("UPDATE users SET is_active=? WHERE id=? AND role='participant'", (int(patch.is_active), user_id))
            if not patch.is_active:
                conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    return {"ok": True}


@app.delete("/api/admin/participants/{user_id}")
def admin_delete_participant(user_id: int, admin=Depends(auth.current_admin)):
    with session() as conn:
        conn.execute("DELETE FROM users WHERE id=? AND role='participant'", (user_id,))
    return {"ok": True}


@app.get("/api/admin/admins")
def admin_list_admins(admin=Depends(auth.current_admin)):
    with session() as conn:
        return [_user_out(r) for r in conn.execute("SELECT * FROM users WHERE role='admin' ORDER BY created_at")]


@app.post("/api/admin/admins")
def admin_add_admin(u: UserCreate, admin=Depends(auth.current_admin)):
    if not u.password or len(u.password) < 8:
        raise HTTPException(400, "Admin passwords need at least 8 characters")
    with session() as conn:
        uid = auth.create_user(conn, "admin", u.name, u.email, u.password)
    return {"id": uid}


# ================================================================ static pages (keep last)

app.mount("/", StaticFiles(directory=BASE_DIR / "static", html=True), name="static")
