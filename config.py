import os
from pathlib import Path

from sqlalchemy import URL


ROOT = Path(__file__).resolve().parent
INSTANCE = ROOT / "instance"


class Config:
    SQLALCHEMY_DATABASE_URI = URL.create("sqlite", database=str(INSTANCE / "sigem.db"))
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    DEBUG = False

    @staticmethod
    def secret_key():
        return os.environ.get("SIGEM_SECRET_KEY")

    @staticmethod
    def access():
        defaults = {
            "MAIL_PROVIDER": "mailjet", "MAIL_MODE": "real", "MAILJET_API_KEY": "",
            "MAILJET_SECRET_KEY": "", "MAILJET_FROM_EMAIL": "", "MAILJET_FROM_NAME": "SIGEM",
            "MAILJET_API_URL": "https://api.mailjet.com/v3.1/send",
            "MAIL_TIMEOUT_SECONDS": 15, "OTP_LENGTH": 6, "OTP_EXPIRATION_SECONDS": 300,
            "OTP_RESEND_SECONDS": 30, "OTP_MAX_ATTEMPTS": 3, "OTP_MAX_RESENDS": 3,
            "OTP_LOCKOUT_SECONDS": 300, "OTP_FLOW_SECONDS": 900,
            "SESSION_IDLE_SECONDS": 60, "SESSION_ABSOLUTE_SECONDS": 180, "SESSION_WARNING_SECONDS": 15,
        }
        values = {key: type(value)(os.environ.get(key, value)) for key, value in defaults.items()}
        values["MAIL_DEMO_INBOX"] = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SIGEM" / "demo-mail"
        return values
