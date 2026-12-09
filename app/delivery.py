"""Email delivery: results with certificate, and login details for participants."""
import base64
import html
import json
import logging
import queue
import re
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from .analysis import build_result
from .certificate import render_certificate
from .config import settings
from .db import session

log = logging.getLogger("exam")


def send_email(to: str, subject: str, html_body: str, text_body: str, attachments=()) -> str:
    """Send through Brevo's HTTPS API or SMTP, or save as .eml in the outbox when neither is configured.
    Returns 'sent' or 'saved_to_outbox'. Raises on failure."""
    if settings.BREVO_API_KEY:
        return _send_brevo(to, subject, html_body, text_body, attachments)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((settings.SMTP_FROM_NAME, settings.SMTP_FROM))
    msg["To"] = to
    msg["Message-ID"] = make_msgid()
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    for filename, data, mime in attachments:
        maintype, subtype = mime.split("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)

    if not settings.SMTP_HOST:
        settings.OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^a-zA-Z0-9._-]", "_", to)
        path = settings.OUTBOX_DIR / f"{int(time.time() * 1000)}_{safe}.eml"
        path.write_bytes(bytes(msg))
        log.info("SMTP not configured; saved email to %s", path)
        return "saved_to_outbox"

    ctx = ssl.create_default_context()
    if settings.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=ctx, timeout=30) as s:
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as s:
            if settings.SMTP_USE_TLS:
                s.starttls(context=ctx)
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    return "sent"


def _send_brevo(to, subject, html_body, text_body, attachments) -> str:
    payload = {
        "sender": {"name": settings.SMTP_FROM_NAME, "email": settings.SMTP_FROM},
        # Brevo may swap a Gmail sender for its own domain; replies still reach the NGO's inbox.
        "replyTo": {"name": settings.SMTP_FROM_NAME, "email": settings.SMTP_FROM},
        "to": [{"email": to}],
        "subject": subject,
        "htmlContent": html_body,
        "textContent": text_body,
    }
    if attachments:
        payload["attachment"] = [{"name": name, "content": base64.b64encode(data).decode()}
                                 for name, data, _ in attachments]
    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email", data=json.dumps(payload).encode(), method="POST",
        headers={"api-key": settings.BREVO_API_KEY, "content-type": "application/json", "accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            res.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"Brevo refused the email ({e.code}): {detail}") from None
    return "sent"


# One worker thread sends result emails one at a time. When hundreds of people submit together this keeps
# certificate building from competing with the result pages for the (small) server CPU; emails simply
# go out over the next few minutes instead.
_queue: "queue.Queue[str]" = queue.Queue()
_worker_lock = threading.Lock()
_worker = None


def _worker_loop():
    while True:
        attempt_id = _queue.get()
        try:
            deliver_results(attempt_id)
        except Exception:
            log.exception("Delivery of %s failed", attempt_id)
        finally:
            _queue.task_done()


def enqueue_delivery(attempt_id: str) -> None:
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_worker_loop, name="email-worker", daemon=True)
            _worker.start()
    _queue.put(attempt_id)


def wait_for_deliveries() -> None:
    """Block until every queued email has been handled (used by tests)."""
    _queue.join()


def retry_unsent_emails() -> int:
    """Re-send results whose email got stuck (for example the free server restarted mid-send)."""
    cutoff = time.time() - 180
    with session() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM attempts WHERE submitted_at IS NOT NULL AND email_status='pending' AND submitted_at < ?",
            (cutoff,))]
    for attempt_id in ids:
        enqueue_delivery(attempt_id)
    return len(ids)


def _wrap(inner: str) -> str:
    return f"""<!doctype html><html><body style="margin:0;background:#f3f4f8;font-family:Arial,Helvetica,sans-serif;color:#222">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f8;padding:24px 0"><tr><td align="center">
<table width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#fff;border-radius:10px;overflow:hidden">
<tr><td style="background:#1f2a5a;color:#fff;padding:20px 28px;font-size:18px;font-weight:bold">{html.escape(settings.ORG_NAME)}</td></tr>
<tr><td style="padding:28px">{inner}</td></tr>
<tr><td style="background:#fafafa;color:#888;font-size:12px;padding:14px 28px">This is an automated email from {html.escape(settings.ORG_NAME)}. Please do not reply.</td></tr>
</table></td></tr></table></body></html>"""


def deliver_results(attempt_id: str) -> str:
    """Build result + certificate and email the participant. Records the outcome on the attempt."""
    with session() as conn:
        row = conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
        if not row or row["submitted_at"] is None:
            return "skipped"
        r = build_result(conn, row)

    s = r["summary"]
    e = html.escape
    result_url = f"{settings.BASE_URL}/result.html?attempt={attempt_id}"
    status_word = "PASSED" if s["passed"] else "NOT PASSED"
    status_color = "#1b8a4b" if s["passed"] else "#c0392b"

    topic_rows = "".join(
        f"<tr><td style='padding:6px 8px;border-bottom:1px solid #eee'>{e(t['topic'])}</td>"
        f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:center'>{t['correct']}/{t['total']}</td>"
        f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right'>{t['percent']:g}%</td></tr>"
        for t in sorted(r["topics"], key=lambda t: -t["percent"])
    )
    stats = [("Score", f"{s['score']:g} / {s['max_score']:g}"), ("Percentage", f"{s['percent']:g}%"),
             ("Correct", s["correct"]), ("Wrong", s["wrong"]), ("Unanswered", s["skipped"]),
             ("Accuracy", f"{s['accuracy']:g}%"), ("Time taken", s["time_taken"]),
             ("Rank (at submission)", f"{s['rank']} of {s['participants']}")]
    stat_rows = "".join(
        f"<tr><td style='padding:6px 0;color:#666'>{k}</td><td style='padding:6px 0;text-align:right;font-weight:bold'>{v}</td></tr>"
        for k, v in stats)
    insights = "".join(f"<li style='margin-bottom:8px'>{e(t['mr'])}<br><span style='color:#777'>{e(t['en'])}</span></li>"
                       for t in r["insights"])
    cert_line = ("<p>Your certificate is attached to this email as a PDF.</p>" if r["certificate_id"] else "")

    inner = f"""
<p style="font-size:16px">Dear {e(r['name'])},</p>
<p>Thank you for taking <b>{e(r['exam']['title'])}</b>. Here is your result.</p>
<div style="text-align:center;margin:22px 0">
  <div style="font-size:44px;font-weight:bold;color:#1f2a5a">{s['percent']:g}%</div>
  <div style="display:inline-block;margin-top:6px;padding:4px 14px;border-radius:20px;background:{status_color};color:#fff;font-weight:bold;font-size:13px">{status_word}</div>
</div>
<table width="100%" cellpadding="0" cellspacing="0" style="font-size:14px">{stat_rows}</table>
<h3 style="color:#1f2a5a;margin:24px 0 8px">Topic-wise performance</h3>
<table width="100%" cellpadding="0" cellspacing="0" style="font-size:14px">{topic_rows}</table>
<h3 style="color:#1f2a5a;margin:24px 0 8px">Analysis</h3>
<ul style="padding-left:18px;font-size:14px;line-height:1.5">{insights}</ul>
{cert_line}
<p style="text-align:center;margin:26px 0 8px"><a href="{result_url}" style="background:#2c4fa3;color:#fff;text-decoration:none;padding:12px 22px;border-radius:6px;font-weight:bold">View full result and answers</a></p>
"""
    text = (f"Dear {r['name']},\n\nResult for {r['exam']['title']}: {s['percent']:g}% ({status_word})\n"
            f"Score {s['score']:g}/{s['max_score']:g}, correct {s['correct']}, wrong {s['wrong']}, "
            f"unanswered {s['skipped']}, time {s['time_taken']}.\n\n" + "\n".join(f"- {t['en']}" for t in r["insights"]) +
            f"\n\nFull result: {result_url}\n")

    attachments = []
    if r["certificate_id"]:
        pdf = render_certificate(
            name=r["name"], exam_title=r["exam"]["title_en"] or r["exam"]["title"], event_name=r["exam"]["event_name"],
            percent=s["percent"], score=s["score"], max_score=s["max_score"], passed=s["passed"],
            issued_at=r["submitted_at"], certificate_id=r["certificate_id"])
        attachments.append((f"Certificate-{r['certificate_id']}.pdf", pdf, "application/pdf"))

    try:
        status, error = send_email(r["email"], f"Your result: {r['exam']['title']} ({s['percent']:g}%)",
                                   _wrap(inner), text, attachments), None
    except Exception as exc:  # keep the result even if email fails; admin can resend
        log.exception("Email to %s failed", r["email"])
        status, error = "failed", str(exc)[:500]

    with session() as conn:
        conn.execute("UPDATE attempts SET email_status=?, email_error=?, emailed_at=? WHERE id=?",
                     (status, error, time.time(), attempt_id))
    return status


def send_credentials(name: str, email: str, password: str) -> str:
    e = html.escape
    login_url = f"{settings.BASE_URL}/"
    inner = f"""
<p style="font-size:16px">Dear {e(name)},</p>
<p>An account has been created for you on the {e(settings.ORG_NAME)} exam portal.</p>
<table cellpadding="0" cellspacing="0" style="font-size:15px;margin:16px 0;background:#f5f7fc;border-radius:8px;padding:14px 18px">
<tr><td style="padding:4px 16px 4px 0;color:#666">Login page</td><td><a href="{login_url}">{e(login_url)}</a></td></tr>
<tr><td style="padding:4px 16px 4px 0;color:#666">Email</td><td><b>{e(email)}</b></td></tr>
<tr><td style="padding:4px 16px 4px 0;color:#666">Password</td><td><b style="font-family:monospace;font-size:16px">{e(password)}</b></td></tr>
</table>
<p>Please log in a few minutes before the exam starts and keep these details private.</p>"""
    text = f"Dear {name},\n\nLogin: {login_url}\nEmail: {email}\nPassword: {password}\n"
    return send_email(email, f"Your login for the {settings.ORG_NAME} exam portal", _wrap(inner), text)
