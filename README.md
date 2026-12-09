# EduFellow Hub Exam Portal

A web app that runs timed multiple-choice quizzes in Marathi and English. It grades each attempt, shows the participant an analysis of their result, and emails them the result together with a PDF certificate.

**At a glance**

- **What:** an online exam portal with participant and admin logins, a running timer, auto-submit, results analysis, certificates and email.
- **Why:** built for EduFellow Hub's quiz on Dr. Babasaheb Ambedkar (Mahaparinirvan Din, 6 December 2026), to replace a Google Form plus a separate timer tool.
- **Result:** one app covers registration, the timed exam, grading, certificates, email and an end-of-exam report. Phone-first design. 11 automated tests pass, and a load test with 250 simulated participants ran with 0 errors.
- **How:** the server owns the clock and keeps the answer key, so participants never receive correct answers before they submit. Answers autosave, and the server submits any attempt whose time has run out.
- **Built with:** Python, FastAPI, SQLite or PostgreSQL, vanilla HTML/CSS/JavaScript, ReportLab, pypdf, openpyxl. Runs free on Render, Neon and Brevo.

![Exam screen in Marathi with timer, question palette and watermark](docs/exam-screen.png)
*The exam screen in Marathi. The timer is top right. The palette shows answered (green), marked (purple) and visited but unanswered (red) questions.*

**About this copy.** This is the public version of the code. It ships with a 12-question sample quiz and a built-in certificate design. The real exam (its questions and answer key) and EduFellow Hub's own certificate design, which carries real signatures, stay private and are not in this repository or its history.

## In plain words

A participant logs in and opens the quiz. A countdown starts. They answer 4-option questions and can switch between Marathi and English at any time. When they click Submit, or when the timer reaches zero, the quiz is graded at once. They see their score, which topics they did well or badly on, and every question with the correct answer. Then an email arrives with the same result and their certificate attached. Organisers log in to a separate admin area to add questions, manage participants, watch the exam live and download a final report.

## What it does

**For participants (designed for phones first, works the same on laptops)**
- On phones: the timer and progress bar stay at the top, big answer buttons fill the screen, and a fixed bottom bar holds Previous, Clear, Mark and Next. The question grid opens as a slide-up panel. Laptops keep the side-by-side layout.
- Locking the phone, a call or switching apps does not lose answers: they are sent as the page goes to the background, the timer catches up on return, and a submission the server made meanwhile is detected.
- Register (name, email, phone, education qualification) or log in with details the organisers send.
- Marathi is the default language, with an English | मराठी switch on every page and inside the exam.
- Timer with warnings at 5 minutes and 1 minute. The exam submits automatically at zero.
- Question palette, mark for review, clear answer, and keyboard shortcuts (1 to 4, arrow keys).
- Answers save every few seconds. Closing the tab or losing internet does not lose answers. The server submits the last saved answers when the time runs out.
- Result page: score, pass or fail, accuracy, time taken, rank, topic-wise bars, written analysis in both languages, and a full answer review with explanations.
- Certificate download, and an email with the result and the certificate as a PDF.

**Anti-cheating measures on the exam screen**
- Copy, cut, paste, right-click, text selection and drag are blocked, as are Ctrl+C/A/P/S/U and F12.
- The exam runs in full screen. Leaving the window or full screen is counted, shown to the participant as a warning, and reported to the admin.
- Optional: auto-submit after a set number of window switches (set per exam).
- A faint watermark of the participant's email sits over the questions, so a leaked screenshot can be traced.
- Questions can be shuffled per participant, and so can options A to D.

A browser cannot stop a phone camera and cannot fully block screenshots. These measures make cheating harder and record it, but they cannot make it impossible.

**For admins** (`/admin.html`)
- Create and edit exams in the browser, in Marathi with optional English for every question. Import questions from CSV.
- Fix a wrong answer key even after people have taken the exam. Submitted results are re-graded automatically.
- Add participants one at a time or upload a CSV list. Passwords are generated and can be emailed. Reset passwords, block or delete accounts.
- Live monitor that refreshes every 10 seconds: who is writing now, time left, scores, window switches and email status. Resend an email, force-submit an attempt, or allow a retake after a power cut.
- Question analysis: correct rate, skip rate and how many people chose each option, so a wrong answer key stands out.
- **End-of-exam report:** a printable report (Save as PDF from the browser) with overview numbers, score distribution, pass rate, topic and qualification breakdowns, merit list, integrity flags and question analysis, plus an **Excel workbook** with Summary, Merit list, Question analysis, Topics, and a full Responses sheet.
- Add more admins and change passwords.

![Admin live results and question analysis](docs/admin-results.png)

**Certificates**

Out of the box, the app draws its own A4 certificate (shown below) with the participant's name, the exam title, the score, the date and a QR code. You can use your organisation's own design instead: export it as a PDF (for example a Canva "PDF Print" export) and save it as `app/assets/certificate_template.pdf`, or point `CERT_TEMPLATE_PATH` at it. The app then prints the name, certificate ID, date and QR code on top of your design. The design's images are copied byte for byte with no recompression, and the template's bleed and crop marks are trimmed off so participants get a clean A4 page (set `CERT_KEEP_BLEED=true` to keep them for a print shop). The organisation template used for the real exam is private and not included here.

In both cases the name and QR code are vector graphics and every font is embedded, so the certificate prints sharp. Names typed in Devanagari are printed in the Tiro Devanagari Marathi font. The QR code and certificate ID link to a public page, `/verify/<id>`, that confirms the certificate is genuine. All-lowercase or all-capitals names are turned into Title Case, and long names shrink to fit.

![Built-in certificate design with a sample participant name](docs/certificate.png)

## Why you can trust it

- `tests/test_flow.py` runs 11 tests against the real app. They use SQLite by default; set `DATABASE_URL` to run them against PostgreSQL. They cover the full exam flow, no answer key sent to the browser, auto-submit of expired attempts using autosaved answers, answers sent after time is up being ignored, the window-switch limit, resuming an attempt, CSV uploads, the Excel report, re-grading after an answer-key fix, the Brevo email request, Marathi names on certificates, and the login limit.
- The server decides the deadline. The browser timer only displays it and resyncs with the server on every save. A submit that arrives more than `GRACE_SECONDS` (default 15) after the deadline is ignored, and the last autosave counts.
- Passwords are stored as PBKDF2-SHA256 hashes. Logins use HTTP-only cookies. After 5 wrong passwords for one account from one address, logins for that pair pause for 15 minutes. The automatic API explorer (`/docs`) is switched off. An online deployment will not create its first admin with the default password from the code; set `ADMIN_PASSWORD`.
- Load test (`scripts/loadtest.py`): 250 simulated phones registered, started the real 50-question exam, autosaved every 3 seconds for a minute (about six times the real pace), then all submitted at the same moment. Result: 0 errors out of about 6,000 requests, autosave p95 16 ms, submit p95 1.3 s, result page p95 0.9 s, all 250 result emails with certificates produced, peak memory 196 MB. This ran on a full CPU core against PostgreSQL. Render's free server has 0.1 CPU, so see the estimates under "Putting it online for free". The real exam is private, so the script now uses the sample quiz by default; set `LOADTEST_EXAM` to an exam id to test a different exam.

## Quick start (local)

Tested with Python 3.13 on Linux; the tests also pass on Python 3.12 on Windows. Python 3.10 or newer should work.

```bash
git clone https://github.com/Anurag-YadavIIH/online-exam-portal.git
cd online-exam-portal
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # then edit .env
uvicorn app.main:app --reload
```

Open http://localhost:8000 for participants and http://localhost:8000/admin.html for admins. Admins log in with `ADMIN_EMAIL` and `ADMIN_PASSWORD` from `.env`. A 12-question sample quiz is loaded on first start.

Run the tests with `pytest -q`.

If `SMTP_HOST` is empty, emails are saved as `.eml` files in `data/outbox/`. You can open them in any mail app to check them.

## Putting it online for free

This setup costs nothing and needs no credit card. It uses three free services:

| Service | Job | Free limit that matters |
|---|---|---|
| Render | runs the app | sleeps after 15 minutes with no visitors and takes about a minute to wake; may restart at any time; blocks SMTP email |
| Neon | stores the database (PostgreSQL) | 1 GB, far more than one exam needs |
| Brevo | sends result emails over HTTPS | 300 emails a day |

Because Render's free server can restart and lose its local files, the data lives in Neon. Because Render's free plan blocks SMTP, email goes through Brevo's web API instead.

**1. Database (Neon), about 3 minutes**
1. Sign up at neon.com and create a project. Pick the Singapore (Asia Pacific) region.
2. Copy the connection string. It starts with `postgresql://` and ends with `?sslmode=require`.

**2. Email (Brevo), about 10 minutes**
1. Sign up at brevo.com.
2. Add and verify a sender address (Senders, Domains and Dedicated IPs). This is the "from" address. If your organisation has its own domain, verifying the domain gives better delivery than a Gmail address.
3. Create an API key (SMTP and API, then API keys).
4. Turn off blocking of unknown IP addresses for API keys (Settings, Security, Authorized IPs). Render's free servers do not have a fixed IP address, so leaving it on can block the emails.

**3. App (Render), about 10 minutes**
1. Push this folder to a GitHub repository (it can be private).
2. In Render: New, then Blueprint, and pick the repository. `render.yaml` sets everything up.
3. Fill in the secrets it asks for: `DATABASE_URL` (from Neon), `BREVO_API_KEY`, `SMTP_FROM` (the verified Brevo sender), `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `BASE_URL` (your `https://<name>.onrender.com` address; you can set it after the first deploy and redeploy).
4. Open `https://<name>.onrender.com/admin.html`. The Settings tab should say Database: PostgreSQL and Email: Configured (Brevo).

**4. Keep it awake on exam day (optional, free)**
Create a free monitor at uptimerobot.com that opens `https://<name>.onrender.com/api/health` every 5 minutes, starting an hour before the exam. Then nobody waits a minute for the server to wake. Pause it after the exam.

**What 250 participants means on the free server.** From the load test's CPU use, scaled to Render's 0.1 CPU (rough estimates, not measured on Render itself):
- While people write the exam, the server needs well under its limit.
- If all 250 press Submit in the same second, the last person waits roughly a minute for their result. In practice people start at slightly different times, so submissions spread out.
- If all 250 register in the same minute, the last one waits roughly a minute. Ask participants to register and log in 15 to 30 minutes early (a login lasts 12 hours).
- Result emails with certificates go out one at a time, all 250 within about 5 to 10 minutes.
- Do a trial with 5 to 10 volunteers on the live site before the real exam.

**If more than 300 people take the exam:** Brevo sends 300 a day on the free plan. Emails after that are marked failed. Everyone still sees their result and can download the certificate on the result page straight away. The next day, click **Retry failed emails** in Live and results.

The app also runs on any host with Docker (see `Dockerfile`). With a persistent disk you can skip Neon and keep SQLite.

### Exam-day checklist
1. Set a strong `ADMIN_PASSWORD` and the correct `BASE_URL`, and check that the Settings tab shows PostgreSQL and Brevo.
2. Add your exam. Create it in the Exams tab, import questions from CSV (`static/question_template.csv` shows the columns), or add a JSON file to `questions/` in the same format as `questions/sample_exam.json`. Every JSON file there loads automatically on first start; set `"is_active": false` so it loads **closed**. Review it in Exams, then Edit.
3. Take the exam yourself once with a test participant. Check the result page, the email and the certificate.
4. Close the sample quiz (Exams tab, Close) and **Open** yours.
5. During the exam, keep the Live & results tab open.
6. Afterwards, download the Excel report and the PDF report.

## Repository map

| Path | What it holds |
|---|---|
| `app/main.py` | All web routes: participant, admin, certificate, verify |
| `app/services.py` | Creating exams, starting attempts, saving answers, grading, auto-submit |
| `app/analysis.py` | Result analysis for one participant (English and Marathi) |
| `app/reports.py` | End-of-exam report and the Excel workbook |
| `app/certificate.py` | Certificate PDF (built-in design, or your own PDF template), with QR code |
| `app/delivery.py` | Result and login emails (Brevo API, SMTP, or outbox files) |
| `app/db.py` | Database layer: SQLite locally, PostgreSQL when `DATABASE_URL` is set |
| `render.yaml` | One-click free setup on Render |
| `app/auth.py` | Password hashing, sessions, admin and participant logins |
| `app/assets/` | Bundled fonts; put an optional `certificate_template.pdf` here |
| `static/` | Pages: login and dashboard, exam, result, admin, report, plus CSV templates |
| `questions/sample_exam.json` | Bilingual 12-question sample quiz for testing |
| `scripts/loadtest.py` | Load test that simulates many participants |
| `tests/` | End-to-end tests |

## Status and limitations

- Works: everything listed above, tested locally with automated tests and in Chrome.
- The admin area is in English only. Participant pages are in Marathi and English.
- The certificate uses the English exam title (`title_en`) when there is one. Names typed in Devanagari are supported.
- There is no "forgot password" self-service yet. Admins reset passwords from the Participants tab.
- The load test ran locally, not on Render. The free-server numbers above are estimates.
- Leaving the exam window is only recorded by default (`max_tab_switches` 0). On phones, an incoming call or a notification tap also counts, so if you turn on auto-submit, allow at least 3.
- This public copy contains only the 12 sample questions, for testing. The real exam and its answer key, and the organisation's certificate template, stay private.

## How this was built

I specified the requirements for EduFellow Hub (bilingual exam, logins, anti-cheating, certificate design, reports) and reviewed and tested the result. The code was written with the help of Claude, an AI assistant.

## Credits and copyright

- Fonts in `app/assets/fonts/`: Crimson Text, Poppins and Tiro Devanagari Marathi, all under the SIL Open Font License. The web pages load Mukta from Google Fonts.
- Code: Copyright (c) 2026 Anurag Yadav. All rights reserved. You may view this code; please contact me before reusing it.

## Contact

Anurag Yadav · [github.com/Anurag-YadavIIH](https://github.com/Anurag-YadavIIH)
