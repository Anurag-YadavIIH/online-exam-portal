"""End-to-end API tests. Run with:  pytest -q"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.update({
    "DATA_DIR": TMP, "ADMIN_EMAIL": "admin@test.org", "ADMIN_PASSWORD": "AdminPass1",
    "SMTP_HOST": "", "SWEEP_INTERVAL_SECONDS": "3600", "GRACE_SECONDS": "5", "BASE_URL": "http://testserver",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import session  # noqa: E402
from app.main import app  # noqa: E402
from app.services import sweep_expired  # noqa: E402

EXAM = json.loads((Path(__file__).resolve().parent.parent / "questions" / "sample_exam.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        r = c.post("/api/admin/login", json={"email": "admin@test.org", "password": "AdminPass1"})
        assert r.status_code == 200, r.text
        yield c


def participant(email, name="Test User"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"name": name, "email": email, "phone": "9876543210",
                                           "qualification": "Graduate", "password": "secret123"})
    assert r.status_code == 200, r.text
    return c


def key_for(exam_id):
    with session() as conn:
        return {str(r["id"]): r["correct_index"] for r in
                conn.execute("SELECT id, correct_index FROM questions WHERE exam_id=?", (exam_id,))}


def test_admin_required(admin):
    assert TestClient(app).get("/api/admin/exams").status_code == 401
    assert TestClient(app).post("/api/admin/login", json={"email": "admin@test.org", "password": "x"}).status_code == 401
    exams = {e["id"]: e for e in admin.get("/api/admin/exams").json()}
    assert "sample-ambedkar-quiz" in exams
    assert exams["sample-ambedkar-quiz"]["question_count"] == 12


def test_full_flow_manual_submit(admin):
    exam = {**EXAM, "id": "flow", "shuffle_options": True, "max_attempts": 1}
    assert admin.post("/api/admin/exams", json=exam).status_code == 200
    c = participant("ram@test.org", "Ram Kumar")
    assert c.get("/api/exams").status_code == 200
    a = c.post("/api/exams/flow/start").json()
    data = c.get(f"/api/attempts/{a['attempt_id']}").json()
    assert data["status"] == "in_progress" and len(data["questions"]) == 12
    assert 890 < data["remaining_seconds"] <= 900
    leaked = {"answer", "correct_index", "explanation", "explanation_en", "topic"}
    assert all(not (leaked & set(q)) for q in data["questions"])

    # Answer first 10 correctly using the displayed order, leave 2 blank.
    key = key_for("flow")
    with session() as conn:
        perms = json.loads(conn.execute("SELECT option_orders FROM attempts WHERE id=?", (a["attempt_id"],)).fetchone()[0])
    answers = {q["id"]: perms[q["id"]].index(key[q["id"]]) for q in data["questions"][:10]}
    assert c.post(f"/api/attempts/{a['attempt_id']}/save", json={"answers": answers, "tab_switches": 1}).json()["status"] == "saved"
    r = c.post(f"/api/attempts/{a['attempt_id']}/submit", json={"answers": answers, "tab_switches": 1}).json()
    assert r["status"] == "submitted"

    res = c.get(f"/api/attempts/{a['attempt_id']}/result").json()
    s = res["summary"]
    assert (s["correct"], s["wrong"], s["skipped"]) == (10, 0, 2)
    assert s["percent"] == pytest.approx(83.33) and s["passed"] and s["submit_mode"] == "manual"
    assert res["insights"] and {"en", "mr"} <= set(res["insights"][0])
    pdf = c.get(f"/api/attempts/{a['attempt_id']}/certificate")
    assert pdf.content[:4] == b"%PDF"
    assert "Valid certificate" in TestClient(app).get(f"/verify/{res['certificate_id']}").text

    # email saved to outbox with certificate attached (sent by the background email worker)
    from app.delivery import wait_for_deliveries
    wait_for_deliveries()
    emails = list((Path(TMP) / "outbox").glob("*ram_test.org.eml"))
    assert emails and b"Certificate-" in emails[0].read_bytes()

    # one attempt only; other users can't see this attempt
    assert c.post("/api/exams/flow/start").status_code == 403
    other = participant("sita@test.org")
    assert other.get(f"/api/attempts/{a['attempt_id']}/result").status_code == 404
    # admin sees report + CSV
    rep = admin.get("/api/admin/exams/flow/report").json()
    assert rep["summary"]["submitted"] == 1 and rep["attempts"][0]["phone"] == "9876543210"
    assert "Ram Kumar" in admin.get("/api/admin/exams/flow/results.csv").text
    x = admin.get("/api/admin/exams/flow/report.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    import io, openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert {"Summary", "Merit list", "Question analysis", "Responses"} <= set(wb.sheetnames)
    assert wb["Merit list"]["B2"].value == "Ram Kumar"


def test_expired_attempt_auto_submitted_with_autosaved_answers(admin):
    c = participant("late@test.org")
    a = c.post("/api/exams/sample-ambedkar-quiz/start").json()["attempt_id"]
    data = c.get(f"/api/attempts/{a}").json()
    key = key_for("sample-ambedkar-quiz")
    first = data["questions"][0]["id"]
    c.post(f"/api/attempts/{a}/save", json={"answers": {first: key[first]}})
    with session() as conn:  # pretend the time ran out a minute ago and the tab was closed
        conn.execute("UPDATE attempts SET deadline=? WHERE id=?", (time.time() - 60, a))
    assert a in sweep_expired()
    res = c.get(f"/api/attempts/{a}/result").json()
    assert res["summary"]["correct"] == 1 and res["summary"]["submit_mode"] == "auto_server"


def test_late_submit_ignores_new_answers(admin):
    c = participant("cheat@test.org")
    a = c.post("/api/exams/sample-ambedkar-quiz/start").json()["attempt_id"]
    data = c.get(f"/api/attempts/{a}").json()
    key = key_for("sample-ambedkar-quiz")
    with session() as conn:
        conn.execute("UPDATE attempts SET deadline=? WHERE id=?", (time.time() - 60, a))
    all_right = {q["id"]: key[q["id"]] for q in data["questions"]}
    c.post(f"/api/attempts/{a}/submit", json={"answers": all_right})
    assert c.get(f"/api/attempts/{a}/result").json()["summary"]["correct"] == 0


def test_tab_switch_limit_auto_submits(admin):
    assert admin.post("/api/admin/exams", json={**EXAM, "id": "strict", "max_tab_switches": 2}).status_code == 200
    c = participant("tabs@test.org")
    a = c.post("/api/exams/strict/start").json()["attempt_id"]
    assert c.post(f"/api/attempts/{a}/save", json={"tab_switches": 2}).json()["status"] == "saved"
    assert c.post(f"/api/attempts/{a}/save", json={"tab_switches": 3}).json()["status"] == "submitted"
    assert c.get(f"/api/attempts/{a}/result").json()["summary"]["submit_mode"] == "auto_violation"


def test_resume_returns_same_attempt(admin):
    c = participant("resume@test.org")
    a1 = c.post("/api/exams/sample-ambedkar-quiz/start").json()
    a2 = c.post("/api/exams/sample-ambedkar-quiz/start").json()
    assert a1["attempt_id"] == a2["attempt_id"] and a2["resumed"]


def test_csv_upload_and_bulk_participants(admin):
    csv_text = (Path(__file__).resolve().parent.parent / "static" / "question_template.csv").read_bytes()
    r = admin.post("/api/admin/exams/csv", files={"file": ("q.csv", csv_text, "text/csv")},
                   data={"title": "CSV Exam", "duration_minutes": "5"})
    assert r.status_code == 200 and r.json()["question_count"] == 3, r.text
    bad = admin.post("/api/admin/exams/csv", files={"file": ("q.csv", b"question,option_a\nx,y\n", "text/csv")},
                     data={"title": "Bad", "duration_minutes": "5"})
    assert bad.status_code == 400

    people = b"name,email,phone,qualification\nAsha Pawar,asha@test.org,9000000001,12th\nDup,asha@test.org,,\n"
    r = admin.post("/api/admin/participants/csv", files={"file": ("p.csv", people, "text/csv")},
                   data={"send_email": "true"}).json()
    assert len(r["created"]) == 1 and len(r["skipped"]) == 1
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "asha@test.org", "password": r["created"][0]["password"]}).status_code == 200
    assert list((Path(TMP) / "outbox").glob("*asha_test.org.eml"))


def test_fix_answer_key_regrades(admin):
    c = participant("regrade@test.org")
    exam = {**EXAM, "id": "regrade", "shuffle_questions": False}
    admin.post("/api/admin/exams", json=exam)
    a = c.post("/api/exams/regrade/start").json()["attempt_id"]
    q1 = c.get(f"/api/attempts/{a}").json()["questions"][0]["id"]
    c.post(f"/api/attempts/{a}/submit", json={"answers": {q1: 1}})  # option B, wrong under the original key
    assert c.get(f"/api/attempts/{a}/result").json()["summary"]["correct"] == 0
    fixed = json.loads(json.dumps(exam))
    fixed["questions"][0]["answer"] = "B"
    assert admin.post("/api/admin/exams", json=fixed).status_code == 200
    assert c.get(f"/api/attempts/{a}/result").json()["summary"]["correct"] == 1
    fewer = {**fixed, "questions": fixed["questions"][:5]}
    assert admin.post("/api/admin/exams", json=fewer).status_code == 409


def test_brevo_email_payload(monkeypatch):
    """Emails go over HTTPS to Brevo when BREVO_API_KEY is set (for hosts that block SMTP)."""
    import base64
    from app import delivery
    from app.config import settings
    sent = {}

    class FakeResponse:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"{}"

    def fake_urlopen(req, timeout):
        sent["url"], sent["key"] = req.full_url, req.headers["Api-key"]
        sent["body"] = json.loads(req.data)
        return FakeResponse()

    monkeypatch.setattr(settings, "BREVO_API_KEY", "test-key")
    monkeypatch.setattr(delivery.urllib.request, "urlopen", fake_urlopen)
    status = delivery.send_email("a@b.org", "Hi", "<b>x</b>", "x", [("c.pdf", b"%PDF-1", "application/pdf")])
    assert status == "sent" and sent["url"].endswith("/v3/smtp/email") and sent["key"] == "test-key"
    assert base64.b64decode(sent["body"]["attachment"][0]["content"]) == b"%PDF-1"
    assert sent["body"]["to"] == [{"email": "a@b.org"}]
    assert sent["body"]["replyTo"]["email"] == settings.SMTP_FROM


def test_marathi_name_certificate_is_shaped(admin):
    """A name typed in Marathi is printed in the Marathi font (not empty boxes)."""
    import io, time as _t
    from pypdf import PdfReader
    from app.certificate import render_certificate
    pdf = render_certificate(name="ज्ञानेश्वर क्षीरसागर", exam_title="x", event_name="", percent=80, score=40,
                             max_score=50, passed=True, issued_at=_t.time(), certificate_id="EFH-TEST")
    fonts = set()
    for page in PdfReader(io.BytesIO(pdf)).pages:
        for f in (page["/Resources"].get("/Font") or {}).values():
            fonts.add(str(f.get_object().get("/BaseFont")))
    assert any("Tiro" in f for f in fonts), fonts

    c = participant("marathi@test.org", "प्रिया पाटील")
    a = c.post("/api/exams/sample-ambedkar-quiz/start").json()["attempt_id"]
    c.post(f"/api/attempts/{a}/submit", json={})
    from app.delivery import wait_for_deliveries
    wait_for_deliveries()
    r = admin.post("/api/admin/exams/sample-ambedkar-quiz/resend-marathi-names").json()
    assert r["queued"] == 1
    wait_for_deliveries()


def test_login_throttle_and_no_api_docs(admin):
    from app import auth
    auth._failures.clear()
    c = TestClient(app)
    for _ in range(auth.LOGIN_MAX_FAILURES):
        assert c.post("/api/admin/login", json={"email": "admin@test.org", "password": "wrong"}).status_code == 401
    r = c.post("/api/admin/login", json={"email": "admin@test.org", "password": "wrong"})
    assert r.status_code == 429
    # even the right password waits until the window passes
    assert c.post("/api/admin/login", json={"email": "admin@test.org", "password": "x"}).status_code == 429
    auth._failures.clear()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(path).status_code == 404
