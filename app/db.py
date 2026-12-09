"""Storage. SQLite by default (local use); PostgreSQL when DATABASE_URL is set (free cloud hosting with Neon).

The rest of the app writes SQLite-style SQL with ? placeholders; for PostgreSQL this module converts it."""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS exams (
    id                TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    title_en          TEXT NOT NULL DEFAULT '',
    description       TEXT NOT NULL DEFAULT '',
    description_en    TEXT NOT NULL DEFAULT '',
    event_name        TEXT NOT NULL DEFAULT '',
    duration_minutes  INTEGER NOT NULL,
    pass_percent      REAL NOT NULL DEFAULT 40,
    marks_correct     REAL NOT NULL DEFAULT 1,
    marks_wrong       REAL NOT NULL DEFAULT 0,
    shuffle_questions INTEGER NOT NULL DEFAULT 1,
    shuffle_options   INTEGER NOT NULL DEFAULT 0,
    max_attempts      INTEGER NOT NULL DEFAULT 1,
    max_tab_switches  INTEGER NOT NULL DEFAULT 0,
    is_active         INTEGER NOT NULL DEFAULT 1,
    created_at        REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id        TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL,
    text           TEXT NOT NULL,
    options        TEXT NOT NULL,
    correct_index  INTEGER NOT NULL,
    topic          TEXT NOT NULL DEFAULT 'General',
    explanation    TEXT NOT NULL DEFAULT '',
    text_en        TEXT NOT NULL DEFAULT '',
    options_en     TEXT NOT NULL DEFAULT '',
    explanation_en TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_questions_exam ON questions(exam_id, position);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'participant')),
    name          TEXT NOT NULL,
    email         TEXT NOT NULL,
    phone         TEXT NOT NULL DEFAULT '',
    qualification TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    REAL NOT NULL,
    UNIQUE (role, email)
);

CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    id             TEXT PRIMARY KEY,
    exam_id        TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    email          TEXT NOT NULL,
    started_at     REAL NOT NULL,
    deadline       REAL NOT NULL,
    submitted_at   REAL,
    submit_mode    TEXT,
    question_order TEXT NOT NULL,
    option_orders  TEXT NOT NULL,
    answers        TEXT NOT NULL DEFAULT '{}',
    marked         TEXT NOT NULL DEFAULT '[]',
    time_spent     TEXT NOT NULL DEFAULT '{}',
    tab_switches   INTEGER NOT NULL DEFAULT 0,
    score          REAL,
    max_score      REAL,
    percent        REAL,
    passed         INTEGER,
    certificate_id TEXT UNIQUE,
    email_status   TEXT,
    email_error    TEXT,
    emailed_at     REAL
);
CREATE INDEX IF NOT EXISTS idx_attempts_exam_user ON attempts(exam_id, user_id);
CREATE INDEX IF NOT EXISTS idx_attempts_open ON attempts(submitted_at, deadline);
"""
# Column notes: options/options_en are JSON lists; question_order is the shuffled list of question ids;
# option_orders maps question id -> original option indexes in display order; answers maps question id ->
# original option index; submit_mode is manual | auto_timer | auto_server | auto_violation;
# email_status is pending | sent | saved_to_outbox | failed. An attempt id is a random UUID.


def is_postgres() -> bool:
    return settings.DATABASE_URL.startswith(("postgres://", "postgresql://"))


# ---------------------------------------------------------------- PostgreSQL

class _Row(dict):
    """Row usable both as row["column"] and row[0], like sqlite3.Row."""
    __slots__ = ("_values",)

    def __init__(self, names, values):
        super().__init__(zip(names, values))
        self._values = values

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _row_factory(cursor):
    names = [c.name for c in cursor.description] if cursor.description else []
    return lambda values: _Row(names, values)


class _PgConn:
    """Gives a psycopg connection the small part of the sqlite3 API the app uses."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql: str, params=()):
        cur = self._conn.cursor(row_factory=_row_factory)
        cur.execute(sql.replace("%", "%%").replace("?", "%s") if params else sql, params or None)
        return cur

    def executescript(self, script: str):
        script = (script.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
                        .replace(" REAL", " DOUBLE PRECISION"))
        for stmt in (s.strip() for s in script.split(";")):
            if stmt:
                self._conn.execute(stmt)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()


_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    global _pool
    with _pool_lock:
        if _pool is None:
            from psycopg_pool import ConnectionPool
            _pool = ConnectionPool(
                settings.DATABASE_URL, min_size=1, max_size=settings.DB_POOL_SIZE, open=True,
                # prepare_threshold=None keeps it working behind Neon's pooled (PgBouncer) endpoint
                kwargs={"prepare_threshold": None, "connect_timeout": 15},
                check=ConnectionPool.check_connection,  # Neon idles connections; replace dead ones
                max_idle=240,
            )
        return _pool


# ---------------------------------------------------------------- shared API

def connect() -> sqlite3.Connection:
    Path(settings.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def session():
    if is_postgres():
        with _get_pool().connection() as raw:  # commits on success, rolls back on error
            yield _PgConn(raw)
        return
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with session() as conn:
        conn.executescript(SCHEMA)
