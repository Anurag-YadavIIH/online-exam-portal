// Shared helpers: API calls, English/Marathi switching, small UI utilities.

const I18N = {
  en: {
    lang_en: "English", lang_mr: "मराठी",
    tagline: "Online quiz portal",
    login: "Log in", register: "Register", logout: "Log out",
    login_title: "Participant login", register_title: "New registration",
    name: "Full name", email: "Email", password: "Password", phone: "Phone number",
    qualification: "Education qualification", choose: "Select…",
    password_hint: "At least 6 characters", no_account: "New here? Register", have_account: "Already registered? Log in",
    registration_closed: "Registration is closed. Please use the login details sent by the organisers.",
    welcome: "Welcome, {name}", your_exams: "Your exams", no_exams: "No exams are open right now. Please check back later.",
    n_questions: "{n} questions", n_minutes: "{n} minutes", pass_mark: "Pass: {n}%", marks_each: "{n} mark each",
    negative: "−{n} per wrong answer", no_negative: "No negative marking",
    start_exam: "Start exam", resume_exam: "Resume exam", view_result: "View result", attempts_left: "Attempts left: {n}",
    no_attempts_left: "No attempts left", last_score: "Your score: {p}%",
    instructions: "Instructions", agree: "I have read and understood the instructions", cancel: "Cancel",
    ins_timer: "The timer starts as soon as you click Start and cannot be paused.",
    ins_options: "Each question has 4 options. Choose one. You can change it any time before submitting.",
    ins_autosave: "Your answers are saved automatically.",
    ins_auto: "When time is up, the exam is submitted automatically.",
    ins_cheat: "Copying, right-click and leaving the exam window are not allowed. Every attempt is recorded.",
    ins_screenshot: "Screenshots and photos of the questions are not allowed. Your name and email are printed on every question, so a shared screenshot shows who took it and can lead to disqualification.",
    ins_tabs_limit: "If you leave the exam window more than {n} times, the exam will be submitted automatically.",
    ins_email: "Your result and certificate will be emailed to you.",
    ins_lang: "You can switch between Marathi and English at any time.",
    question_of: "Question {n} of {t}", time_left: "Time left",
    prev: "Previous", next: "Save & Next", clear: "Clear answer", mark: "Mark for review", unmark: "Remove mark",
    submit: "Submit exam", answered: "Answered", not_answered: "Not answered", not_visited: "Not visited", marked: "Marked",
    confirm_title: "Submit the exam?",
    confirm_body: "You have answered {a} of {t} questions. {u} are unanswered. You cannot change answers after submitting.",
    go_back: "Go back", yes_submit: "Yes, submit",
    last_q: "Last question", last_note: "This is the last question. Check your answers, then submit when you are ready.",
    shield_title: "Return to the exam", shield_body: "The questions are hidden while the exam window is not active.",
    warn_tab: "You left the exam window. This has been recorded ({n}).",
    warn_tab_limit: "Leave {n} more time(s) and the exam will be submitted automatically.",
    copy_blocked: "Copying is not allowed during the exam.",
    five_min: "Only 5 minutes left", one_min: "Only 1 minute left",
    times_up: "Time is up. Submitting your exam…", submitting: "Submitting…",
    saved: "Saved", saving: "Saving…", offline: "No internet. Answers will be saved when you reconnect.",
    gate_title: "Ready to begin?", gate_body: "The exam opens in full screen. Do not leave the exam window until you submit.",
    gate_resume_title: "Continue your exam", gate_resume_body: "You left full screen. This was recorded. Click below to continue.",
    gate_btn: "Start in full screen", gate_btn_resume: "Continue in full screen",
    no_english: "English version not available for this question.",
    auto_violation: "The exam was submitted automatically because you left the window too many times.",
    result_title: "Your result", passed: "PASSED", not_passed: "NOT PASSED", score: "Score", percentage: "Percentage",
    correct: "Correct", wrong: "Wrong", skipped: "Unanswered", accuracy: "Accuracy", time_taken: "Time taken", rank: "Rank",
    rank_of: "{r} of {n}", topic_perf: "Topic-wise performance", analysis: "Analysis", review: "Answer review",
    all: "All", your_answer: "Your answer", correct_answer: "Correct answer", explanation: "Explanation",
    download_cert: "Download certificate", back_dashboard: "Back to my exams",
    email_sent: "Your result and certificate have been emailed to {email}.",
    email_pending: "Sending your result to {email}…",
    email_failed: "We couldn't send the email. The organisers can resend it.",
    sub_auto: "Submitted automatically when time ran out", sub_violation: "Submitted automatically for leaving the window",
    sub_manual: "Submitted by you", time_spent: "Time spent: {t}", loading: "Loading…",
    err_generic: "Something went wrong. Please try again.", session_expired: "Please log in again.",
  },
  mr: {
    lang_en: "English", lang_mr: "मराठी",
    tagline: "ऑनलाइन प्रश्नमंजुषा",
    login: "लॉगिन", register: "नोंदणी करा", logout: "लॉगआउट",
    login_title: "सहभागी लॉगिन", register_title: "नवीन नोंदणी",
    name: "पूर्ण नाव", email: "ईमेल", password: "पासवर्ड", phone: "फोन नंबर",
    qualification: "शैक्षणिक पात्रता", choose: "निवडा…",
    password_hint: "किमान 6 अक्षरे", no_account: "नवीन आहात? नोंदणी करा", have_account: "आधीच नोंदणी केली आहे? लॉगिन करा",
    registration_closed: "नोंदणी बंद आहे. आयोजकांनी पाठवलेल्या लॉगिन तपशीलांचा वापर करा.",
    welcome: "स्वागत आहे, {name}", your_exams: "तुमच्या परीक्षा", no_exams: "सध्या कोणतीही परीक्षा उपलब्ध नाही. कृपया नंतर पुन्हा पहा.",
    n_questions: "{n} प्रश्न", n_minutes: "{n} मिनिटे", pass_mark: "उत्तीर्ण: {n}%", marks_each: "प्रत्येकी {n} गुण",
    negative: "चुकीच्या उत्तरास −{n} गुण", no_negative: "नकारात्मक गुण नाहीत",
    start_exam: "परीक्षा सुरू करा", resume_exam: "परीक्षा पुढे सुरू ठेवा", view_result: "निकाल पहा", attempts_left: "उरलेले प्रयत्न: {n}",
    no_attempts_left: "प्रयत्न संपले", last_score: "तुमचे गुण: {p}%",
    instructions: "सूचना", agree: "मी सूचना वाचल्या आहेत व समजल्या आहेत", cancel: "रद्द करा",
    ins_timer: "'परीक्षा सुरू करा' वर क्लिक करताच वेळ सुरू होईल; ती थांबवता येणार नाही.",
    ins_options: "प्रत्येक प्रश्नाला 4 पर्याय आहेत. एक पर्याय निवडा. सबमिट करण्यापूर्वी उत्तर कधीही बदलू शकता.",
    ins_autosave: "तुमची उत्तरे आपोआप जतन होतात.",
    ins_auto: "वेळ संपताच परीक्षा आपोआप सबमिट होईल.",
    ins_cheat: "कॉपी करणे, राईट-क्लिक करणे आणि परीक्षेची विंडो सोडणे यास परवानगी नाही. प्रत्येक प्रयत्नाची नोंद होते.",
    ins_screenshot: "प्रश्नांचे स्क्रीनशॉट किंवा फोटो घेण्यास परवानगी नाही. प्रत्येक प्रश्नावर तुमचे नाव व ईमेल छापलेले असते, त्यामुळे शेअर केलेला स्क्रीनशॉट कोणी घेतला ते समजते आणि त्यामुळे अपात्र ठरवले जाऊ शकते.",
    ins_tabs_limit: "परीक्षेची विंडो {n} पेक्षा जास्त वेळा सोडल्यास परीक्षा आपोआप सबमिट होईल.",
    ins_email: "तुमचा निकाल व प्रमाणपत्र ईमेलवर पाठवले जाईल.",
    ins_lang: "तुम्ही कधीही मराठी व इंग्रजी भाषेत बदल करू शकता.",
    question_of: "प्रश्न {n} / {t}", time_left: "उरलेला वेळ",
    prev: "मागील", next: "जतन करा व पुढे", clear: "उत्तर पुसा", mark: "पुनरावलोकनासाठी खूण", unmark: "खूण काढा",
    submit: "परीक्षा सबमिट करा", answered: "उत्तर दिले", not_answered: "उत्तर दिले नाही", not_visited: "न पाहिलेले", marked: "खूण केलेले",
    confirm_title: "परीक्षा सबमिट करायची?",
    confirm_body: "तुम्ही {t} पैकी {a} प्रश्नांची उत्तरे दिली आहेत. {u} प्रश्न बाकी आहेत. सबमिट केल्यानंतर उत्तरे बदलता येणार नाहीत.",
    go_back: "मागे जा", yes_submit: "होय, सबमिट करा",
    last_q: "शेवटचा प्रश्न", last_note: "हा शेवटचा प्रश्न आहे. उत्तरे तपासा आणि तयार झाल्यावर सबमिट करा.",
    shield_title: "परीक्षेकडे परत या", shield_body: "परीक्षेची विंडो सक्रिय नसताना प्रश्न लपवले जातात.",
    warn_tab: "तुम्ही परीक्षेची विंडो सोडली. याची नोंद झाली आहे ({n}).",
    warn_tab_limit: "आणखी {n} वेळा विंडो सोडल्यास परीक्षा आपोआप सबमिट होईल.",
    copy_blocked: "परीक्षेदरम्यान कॉपी करण्यास परवानगी नाही.",
    five_min: "फक्त 5 मिनिटे शिल्लक", one_min: "फक्त 1 मिनिट शिल्लक",
    times_up: "वेळ संपली. परीक्षा सबमिट होत आहे…", submitting: "सबमिट होत आहे…",
    saved: "जतन झाले", saving: "जतन होत आहे…", offline: "इंटरनेट नाही. कनेक्शन आल्यावर उत्तरे जतन होतील.",
    gate_title: "सुरू करायला तयार?", gate_body: "परीक्षा पूर्ण स्क्रीनमध्ये उघडेल. सबमिट करेपर्यंत परीक्षेची विंडो सोडू नका.",
    gate_resume_title: "परीक्षा पुढे सुरू ठेवा", gate_resume_body: "तुम्ही पूर्ण स्क्रीनमधून बाहेर पडलात. याची नोंद झाली आहे. पुढे सुरू ठेवण्यासाठी खाली क्लिक करा.",
    gate_btn: "पूर्ण स्क्रीनमध्ये सुरू करा", gate_btn_resume: "पूर्ण स्क्रीनमध्ये पुढे सुरू ठेवा",
    no_english: "या प्रश्नाची इंग्रजी आवृत्ती उपलब्ध नाही.",
    auto_violation: "तुम्ही विंडो अनेक वेळा सोडल्यामुळे परीक्षा आपोआप सबमिट झाली.",
    result_title: "तुमचा निकाल", passed: "उत्तीर्ण", not_passed: "अनुत्तीर्ण", score: "गुण", percentage: "टक्केवारी",
    correct: "बरोबर", wrong: "चूक", skipped: "न सोडवलेले", accuracy: "अचूकता", time_taken: "लागलेला वेळ", rank: "क्रमांक",
    rank_of: "{n} पैकी {r}", topic_perf: "विषयानुसार कामगिरी", analysis: "विश्लेषण", review: "उत्तरांचा आढावा",
    all: "सर्व", your_answer: "तुमचे उत्तर", correct_answer: "बरोबर उत्तर", explanation: "स्पष्टीकरण",
    download_cert: "प्रमाणपत्र डाउनलोड करा", back_dashboard: "माझ्या परीक्षांकडे परत",
    email_sent: "तुमचा निकाल व प्रमाणपत्र {email} वर पाठवले आहे.",
    email_pending: "{email} वर निकाल पाठवत आहोत…",
    email_failed: "ईमेल पाठवता आला नाही. आयोजक तो पुन्हा पाठवू शकतात.",
    sub_auto: "वेळ संपल्यामुळे आपोआप सबमिट झाले", sub_violation: "विंडो सोडल्यामुळे आपोआप सबमिट झाले",
    sub_manual: "तुम्ही सबमिट केले", time_spent: "लागलेला वेळ: {t}", loading: "लोड होत आहे…",
    err_generic: "काहीतरी चुकले. कृपया पुन्हा प्रयत्न करा.", session_expired: "कृपया पुन्हा लॉगिन करा.",
  },
};

const LANG_KEY = "efh_lang";
function getLang() {
  try { return localStorage.getItem(LANG_KEY) || "mr"; } catch { return "mr"; }
}
function setLang(lang) {
  try { localStorage.setItem(LANG_KEY, lang); } catch {}
  document.documentElement.lang = lang;
  applyI18n();
  document.dispatchEvent(new CustomEvent("langchange", { detail: lang }));
}
function t(key, vars = {}) {
  const s = (I18N[getLang()] && I18N[getLang()][key]) || I18N.en[key] || key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
}
function applyI18n(root = document) {
  root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  root.querySelectorAll("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
  document.querySelectorAll(".lang-toggle button").forEach((b) => b.classList.toggle("on", b.dataset.lang === getLang()));
}
function langToggleHTML() {
  return `<div class="lang-toggle" role="group" aria-label="Language">
    <button type="button" data-lang="mr">मराठी</button><button type="button" data-lang="en">English</button></div>`;
}
function wireLangToggle() {
  document.querySelectorAll(".lang-toggle button").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));
  applyI18n();
}

async function api(path, { method = "GET", body, form, keepalive } = {}) {
  const opts = { method, credentials: "same-origin", headers: {}, keepalive };
  if (form) opts.body = form;
  else if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const res = await fetch(path, opts);
  let data = null;
  const type = res.headers.get("content-type") || "";
  if (type.includes("application/json")) data = await res.json();
  else data = await res.text();
  if (!res.ok) {
    let msg = data && data.detail;
    if (Array.isArray(msg)) msg = msg.map((d) => (d.msg || "").replace(/^Value error, /, "")).join(". ");
    const err = new Error(msg || t("err_generic"));
    err.status = res.status;
    throw err;
  }
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function qs(name) { return new URLSearchParams(location.search).get(name); }
function fmtClock(sec) {
  sec = Math.max(0, Math.ceil(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}
function fmtDur(sec) {
  sec = Math.round(sec || 0);
  const m = Math.floor(sec / 60), s = sec % 60;
  if (getLang() === "mr") return m ? `${m} मि. ${s} से.` : `${s} से.`;
  return m ? `${m}m ${s}s` : `${s}s`;
}
// Bilingual field picker: Marathi is the main text, English is optional.
function pick(obj, field) {
  if (getLang() === "en" && obj[field + "_en"] && (!Array.isArray(obj[field + "_en"]) || obj[field + "_en"].length)) return obj[field + "_en"];
  return obj[field];
}

let toastTimer;
function toast(msg, warn = false, ms = 3200) {
  let el = document.getElementById("toast");
  if (!el) { el = document.createElement("div"); el.id = "toast"; document.body.appendChild(el); }
  el.className = "toast" + (warn ? " warn" : "");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

function modal(html, { onMount } = {}) {
  const back = document.createElement("div");
  back.className = "modal-back";
  back.innerHTML = `<div class="modal" role="dialog" aria-modal="true">${html}</div>`;
  document.body.appendChild(back);
  const close = () => back.remove();
  if (onMount) onMount(back.querySelector(".modal"), close);
  return close;
}

document.documentElement.lang = getLang();
