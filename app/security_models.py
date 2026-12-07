from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from .extensions import db


class OtpChallenge(db.Model):
    __tablename__ = "otp_challenges"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    account_stamp: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str | None] = mapped_column(String(64))
    created: Mapped[int]
    expires: Mapped[int]
    sent: Mapped[int]
    attempts: Mapped[int] = mapped_column(default=0)
    resends: Mapped[int] = mapped_column(default=0)
    sending: Mapped[bool] = mapped_column(default=True)


class OtpLimit(db.Model):
    __tablename__ = "otp_limits"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    window: Mapped[int]
    count: Mapped[int] = mapped_column(default=0)
    blocked_until: Mapped[int] = mapped_column(default=0)


class AuthSession(db.Model):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    account_stamp: Mapped[str] = mapped_column(String(64))
    created: Mapped[int]
    last_activity: Mapped[int]
    expires: Mapped[int]
    revoked: Mapped[bool] = mapped_column(default=False)

