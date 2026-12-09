"""Password hashing, login sessions and FastAPI dependencies for admins and participants."""
import hashlib
import hmac
import secrets
import time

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


def ensure_bootstrap_admin() -> None:
    with session() as conn:
        if not conn.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            create_user(conn, "admin", settings.ADMIN_NAME, settings.ADMIN_EMAIL, settings.ADMIN_PASSWORD)


def login(response: Response, role: str, email: str, password: str) -> dict:
    with session() as conn:
        user = conn.execute("SELECT * FROM users WHERE role=? AND email=?", (role, email)).fetchone()
        if not user or not user["is_active"] or not verify_password(password, user["password_hash"]):
            raise HTTPException(401, "Wrong email or password")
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
