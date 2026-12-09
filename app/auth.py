"""Password hashing, login sessions and FastAPI dependencies for admins and participants."""
import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, Response

from .config import settings
from .db import session

ADMIN_COOKIE = "efh_admin"
USER_COOKIE = "efh_user"
# 100k PBKDF2 rounds: still strong, and light enough that ~200 people logging in together
# don't queue up on a small free server. Existing hashes keep their own round count.
_ITERATIONS = settings.PASSWORD_ITERATIONS


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITERATIONS).hex()
    return f"pbkdf2_sha256${_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, digest = stored.split("$")
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        return hmac.compare_digest(check, digest)
    except Exception:
        return False


def generate_password() -> str:
    # Easy to type from an email: no look-alike characters.
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(10))


def create_user(conn, role: str, name: str, email: str, password: str, phone: str = "", qualification: str = "") -> int:
    if conn.execute("SELECT 1 FROM users WHERE role=? AND email=?", (role, email)).fetchone():
        raise HTTPException(409, f"An account with {email} already exists")
    cur = conn.execute(
        """INSERT INTO users (role, name, email, phone, qualification, password_hash, created_at)
           VALUES (?,?,?,?,?,?,?) RETURNING id""",
        (role, name, email, phone, qualification, hash_password(password), time.time()),
    )
    return cur.fetchone()[0]


DEFAULT_ADMIN_PASSWORD = "ChangeMe@123"
log = logging.getLogger("efh.auth")


def ensure_bootstrap_admin() -> None:
    with session() as conn:
        if not conn.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            if settings.DATABASE_URL and settings.ADMIN_PASSWORD == DEFAULT_ADMIN_PASSWORD:
                # Online (PostgreSQL) deployments must set their own ADMIN_PASSWORD: the default is public.
                log.error("Not creating the first admin: set ADMIN_PASSWORD to your own strong password.")
                return
            create_user(conn, "admin", settings.ADMIN_NAME, settings.ADMIN_EMAIL, settings.ADMIN_PASSWORD)


# Failed-login throttle: after LOGIN_MAX_FAILURES wrong passwords for one email from one address within
# LOGIN_WINDOW_SECONDS, that pair is blocked until the window passes. A separate per-address cap stops
# one machine guessing across many emails. In memory, so it resets on restart (fine for one server).
LOGIN_MAX_FAILURES = 5
LOGIN_MAX_FAILURES_PER_IP = 100  # generous: many phones on one mobile network can share an address
LOGIN_WINDOW_SECONDS = 15 * 60
_failures: dict = defaultdict(deque)
_failures_lock = threading.Lock()


def _recent(key, now):
    q = _failures[key]
    while q and q[0] < now - LOGIN_WINDOW_SECONDS:
        q.popleft()
    return q


def _check_throttle(role: str, email: str, ip: str) -> None:
    now = time.time()
    with _failures_lock:
        if len(_recent((role, email, ip), now)) >= LOGIN_MAX_FAILURES or \
           len(_recent(("ip", ip), now)) >= LOGIN_MAX_FAILURES_PER_IP:
            raise HTTPException(429, "Too many wrong attempts. Please wait 15 minutes and try again.")


def _record_failure(role: str, email: str, ip: str) -> None:
    now = time.time()
    with _failures_lock:
        _recent((role, email, ip), now).append(now)
        _recent(("ip", ip), now).append(now)


def _clear_failures(role: str, email: str, ip: str) -> None:
    with _failures_lock:
        _failures.pop((role, email, ip), None)


def login(response: Response, role: str, email: str, password: str, ip: str = "-") -> dict:
    _check_throttle(role, email, ip)
    with session() as conn:
        user = conn.execute("SELECT * FROM users WHERE role=? AND email=?", (role, email)).fetchone()
        if not user or not user["is_active"] or not verify_password(password, user["password_hash"]):
            _record_failure(role, email, ip)
            raise HTTPException(401, "Wrong email or password")
    _clear_failures(role, email, ip)
    return start_session(response, role, user)


def start_session(response: Response, role: str, user) -> dict:
    with session() as conn:
        token = secrets.token_urlsafe(32)
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
        conn.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?,?,?)",
                     (token, user["id"], time.time() + settings.SESSION_HOURS * 3600))
    response.set_cookie(
        ADMIN_COOKIE if role == "admin" else USER_COOKIE, token,
        max_age=settings.SESSION_HOURS * 3600, httponly=True, samesite="lax", secure=settings.COOKIE_SECURE,
    )
    return {"id": user["id"], "name": user["name"], "email": user["email"], "role": role}


def logout(request: Request, response: Response, role: str) -> None:
    cookie = ADMIN_COOKIE if role == "admin" else USER_COOKIE
    token = request.cookies.get(cookie)
    if token:
        with session() as conn:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
    response.delete_cookie(cookie)


def _user_from_cookie(request: Request, cookie: str, role: str):
    token = request.cookies.get(cookie)
    if not token:
        return None
    with session() as conn:
        user = conn.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token=? AND s.expires_at > ? AND u.role=? AND u.is_active=1""",
            (token, time.time(), role),
        ).fetchone()
    return dict(user) if user else None


def current_admin(request: Request) -> dict:
    user = _user_from_cookie(request, ADMIN_COOKIE, "admin")
    if not user:
        raise HTTPException(401, "Admin login required")
    return user


def current_participant(request: Request) -> dict:
    user = _user_from_cookie(request, USER_COOKIE, "participant")
    if not user:
        raise HTTPException(401, "Please log in")
    return user


def optional_admin(request: Request):
    return _user_from_cookie(request, ADMIN_COOKIE, "admin")


def optional_participant(request: Request):
    return _user_from_cookie(request, USER_COOKIE, "participant")
