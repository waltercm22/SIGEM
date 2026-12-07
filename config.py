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
