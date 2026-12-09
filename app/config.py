"""App settings, read from environment variables (or a .env file in the project root)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    def __init__(self) -> None:
        data_dir = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
        self.DATA_DIR = data_dir
        self.DB_PATH = os.getenv("DB_PATH", str(data_dir / "exam.db"))
        self.OUTBOX_DIR = Path(os.getenv("OUTBOX_DIR", str(data_dir / "outbox")))
        # Set to a PostgreSQL URL (for example from Neon) to store data outside the server.
        self.DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
        self.DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))

        self.ORG_NAME = os.getenv("ORG_NAME", "EduFellow Hub")
        self.BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
        # First admin account, created on startup if no admin exists yet.
        self.ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@edufellowhub.org").strip().lower()
        self.ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeMe@123")
        self.ADMIN_NAME = os.getenv("ADMIN_NAME", "EduFellow Admin")
        self.ALLOW_SELF_REGISTRATION = _bool("ALLOW_SELF_REGISTRATION", True)
        self.SESSION_HOURS = int(os.getenv("SESSION_HOURS", "12"))
        self.PASSWORD_ITERATIONS = int(os.getenv("PASSWORD_ITERATIONS", "100000"))
        self.COOKIE_SECURE = self.BASE_URL.startswith("https://")

        # Seconds of network slack accepted after the timer hits zero.
        self.GRACE_SECONDS = int(os.getenv("GRACE_SECONDS", "15"))
        # How often the server auto-submits attempts whose time ran out (tab closed, etc).
        self.SWEEP_INTERVAL_SECONDS = int(os.getenv("SWEEP_INTERVAL_SECONDS", "20"))
        self.SEED_SAMPLE_EXAM = _bool("SEED_SAMPLE_EXAM", True)

        # Certificates
        self.CERT_ONLY_IF_PASSED = _bool("CERT_ONLY_IF_PASSED", False)
        self.CERT_SIGNATORY = os.getenv("CERT_SIGNATORY", "Programme Coordinator")
        self.CERT_FONT_PATH = os.getenv("CERT_FONT_PATH", "")  # optional TTF for names
        # PDF to print names on. Defaults to app/assets/certificate_template.pdf when present.
        self.CERT_TEMPLATE_PATH = os.getenv("CERT_TEMPLATE_PATH", "")
        self.CERT_NAME_Y = float(os.getenv("CERT_NAME_Y", "0.495"))  # name baseline, fraction of page height
        self.CERT_SHOW_SCORE = _bool("CERT_SHOW_SCORE", False)
        # Keep the print bleed and crop marks of a "PDF Print" template (for a print shop). Default: trim to A4.
        self.CERT_KEEP_BLEED = _bool("CERT_KEEP_BLEED", False)

        # Email over HTTPS with Brevo (works on hosts that block SMTP, such as Render's free plan).
        # When BREVO_API_KEY is set it is used instead of SMTP.
        self.BREVO_API_KEY = os.getenv("BREVO_API_KEY", "").strip()
        # Email over SMTP (leave SMTP_HOST empty to save emails as .eml files in OUTBOX_DIR instead)
        self.SMTP_HOST = os.getenv("SMTP_HOST", "")
        self.SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
        self.SMTP_USER = os.getenv("SMTP_USER", "")
        self.SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
        self.SMTP_FROM = os.getenv("SMTP_FROM", self.SMTP_USER or "no-reply@example.org")
        self.SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", self.ORG_NAME)
        self.SMTP_USE_TLS = _bool("SMTP_USE_TLS", True)


settings = Settings()
