import hashlib
import hmac
import secrets
from time import time

from flask import current_app, g, request, session
from flask_login import login_user
from sqlalchemy import delete, select, update

from app.extensions import db
from app.models import LoginAttempt, User, utc_now
from app.security_models import AuthSession, OtpChallenge, OtpLimit
from .accounts import audit, lock_writes
from . import mail


PASSIVE = {"notifications.count", "auth.session_status", "profile.photo", "tramites.applicant_photo",
           "static", "main.health"}


def now():
    return int(time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def stamp(user):
    return digest(f"{user.session_id}:{user.email}")


def otp_digest(challenge, code):
    return hmac.new(current_app.secret_key.encode(), f"sigem-otp:{challenge}:{code}".encode(),
                    hashlib.sha256).hexdigest()


def _limits(user_id, moment):
    origin = digest(request.remote_addr or "local")
    rows = []
    for key, max_count in ((f"user:{user_id}", 8), (f"origin:{origin}", 40)):
        row = db.session.get(OtpLimit, key)
        if row is None:
            row = OtpLimit(key=key, window=moment, count=0, blocked_until=0)
            db.session.add(row)
        if row.blocked_until > moment:
            return None
        if moment - row.window >= 900:
            row.window, row.count = moment, 0
        if row.count >= max_count:
            return None
        rows.append(row)
    return rows


def _reserve_send(user_id, expected_stamp, previous=None):
    config = current_app.config
    moment = now()
    lock_writes()
    user = db.session.get(User, user_id, populate_existing=True)
    if not user or not user.activo or stamp(user) != expected_stamp:
        db.session.rollback()
        return None, "Vuelve a iniciar sesión."
    limits = _limits(user_id, moment)
    if limits is None:
        db.session.rollback()
        return None, "Demasiadas solicitudes o acceso bloqueado temporalmente. Intenta más tarde."
    if previous is None:
        db.session.execute(delete(OtpChallenge).where(
            (OtpChallenge.user_id == user_id) | (OtpChallenge.created < moment - 86400)
        ))
        identifier = secrets.token_urlsafe(32)
        challenge = OtpChallenge(id=identifier, user_id=user_id, account_stamp=expected_stamp,
                                 created=moment, sent=0, expires=0, sending=True)
        db.session.add(challenge)
    else:
        challenge = db.session.get(OtpChallenge, previous, populate_existing=True)
        if (not challenge or challenge.sending or absolute_end(challenge) <= moment
                or challenge.resends >= config["OTP_MAX_RESENDS"]
                or moment < challenge.sent + config["OTP_RESEND_SECONDS"]):
            db.session.rollback()
            return None, "Aún no puedes reenviar el código o alcanzaste el límite."
        identifier = challenge.id
        challenge.sending = True
        challenge.resends += 1
    for row in limits:
        row.count += 1
    previous_digest = challenge.digest
    db.session.commit()
    code = f"{secrets.randbelow(10 ** config['OTP_LENGTH']):0{config['OTP_LENGTH']}d}"
    while previous_digest and hmac.compare_digest(previous_digest, otp_digest(identifier, code)):
        code = f"{secrets.randbelow(10 ** config['OTP_LENGTH']):0{config['OTP_LENGTH']}d}"
    try:
        mail.send_otp(user, code)
        sent = True
    except mail.MailError:
        current_app.logger.warning("El envío del código de acceso no se completó.")
        sent = False

    moment = now()
    lock_writes()
    challenge = db.session.get(OtpChallenge, identifier, populate_existing=True)
    if not challenge or absolute_end(challenge) <= moment:
        db.session.rollback()
        return None, "El tiempo de verificación terminó. Vuelve a iniciar sesión."
    if sent:
        challenge.digest = otp_digest(identifier, code)
        challenge.sent = moment
        challenge.expires = min(moment + config["OTP_EXPIRATION_SECONDS"], absolute_end(challenge))
        challenge.sending = False
    elif previous is None:
        db.session.delete(challenge)
    else:
        challenge.sending = False
        challenge.sent = moment
    db.session.commit()
    return (identifier, None) if sent else (None, "No se pudo entregar el código. Intenta más tarde.")


def absolute_end(challenge):
    return challenge.created + current_app.config["OTP_FLOW_SECONDS"]


def get_challenge():
    identifier = session.get("otp")
    return db.session.get(OtpChallenge, identifier, populate_existing=True) if identifier else None


def issue(user):
    return _reserve_send(user.id, stamp(user))


def resend(challenge):
    return _reserve_send(challenge.user_id, challenge.account_stamp, challenge.id)


def verify(code):
    lock_writes()
    challenge = get_challenge()
    moment = now()
    if not challenge or not challenge.digest or absolute_end(challenge) <= moment:
        db.session.rollback()
        return "restart"
    user = db.session.get(User, challenge.user_id)
    if not user or not user.activo or stamp(user) != challenge.account_stamp:
        db.session.delete(challenge)
        db.session.commit()
        return "restart"
    if challenge.expires <= moment:
        db.session.rollback()
        return "expired"
    if not hmac.compare_digest(challenge.digest, otp_digest(challenge.id, code)):
        challenge.attempts += 1
        if challenge.attempts >= current_app.config["OTP_MAX_ATTEMPTS"]:
            limit = db.session.get(OtpLimit, f"user:{user.id}")
            limit.blocked_until = moment + current_app.config["OTP_LOCKOUT_SECONDS"]
            db.session.delete(challenge)
            db.session.commit()
            return "blocked"
        db.session.commit()
        return "invalid"

    token = secrets.token_urlsafe(32)
    db.session.add(AuthSession(id=digest(token), user_id=user.id, account_stamp=stamp(user),
                              created=moment, last_activity=moment,
                              expires=moment + current_app.config["SESSION_ABSOLUTE_SECONDS"]))
    db.session.delete(challenge)
    user.ultimo_acceso = utc_now()
    audit("iniciar_sesion", "autenticacion", "Acceso verificado por correo.", user)
    attempt = db.session.get(LoginAttempt, request.remote_addr or "local")
    if attempt:
        db.session.delete(attempt)
    db.session.commit()
    session.clear()
    login_user(user)
    session["sid"] = token
    return "ok"


def remaining(row, moment):
    return min(time_limits(row, moment))


def time_limits(row, moment):
    return (max(0, min(row.expires, row.created + current_app.config["SESSION_ABSOLUTE_SECONDS"]) - moment),
            max(0, row.last_activity + current_app.config["SESSION_IDLE_SECONDS"] - moment))


def duration(seconds):
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def load_authenticated(version):
    token = session.get("sid")
    if not token:
        session.clear()
        return None
    row = db.session.get(AuthSession, digest(token))
    moment = now()
    if row and not row.revoked and not remaining(row, moment):
        db.session.execute(update(AuthSession).where(
            AuthSession.id == row.id, AuthSession.revoked.is_(False),
            (AuthSession.expires <= moment) |
            (AuthSession.created <= moment - current_app.config["SESSION_ABSOLUTE_SECONDS"]) |
            (AuthSession.last_activity <= moment - current_app.config["SESSION_IDLE_SECONDS"]),
        ).values(revoked=True))
        db.session.commit()
        session.clear()
        return None
    user = db.session.get(User, row.user_id) if row else None
    if (not row or row.revoked or not remaining(row, moment) or not user or not user.activo
            or user.session_id != version or stamp(user) != row.account_stamp):
        session.clear()
        return None
    prefetch = "prefetch" in (request.headers.get("Sec-Purpose", "") + request.headers.get("Purpose", "")).lower()
    if request.endpoint not in PASSIVE and not prefetch and moment > row.last_activity:
        result = db.session.execute(update(AuthSession).where(
            AuthSession.id == row.id, AuthSession.revoked.is_(False), AuthSession.expires > moment,
            AuthSession.created > moment - current_app.config["SESSION_ABSOLUTE_SECONDS"],
            AuthSession.last_activity > moment - current_app.config["SESSION_IDLE_SECONDS"],
            AuthSession.last_activity < moment,
        ).values(last_activity=moment))
        updated = result.rowcount
        db.session.commit()
        db.session.refresh(row)
        if not updated and (row.revoked or not remaining(row, moment)):
            session.clear()
            return None
    g.auth_session = row
    return user


def revoke(user_id, *, all_sessions=False):
    statement = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked.is_(False))
    if not all_sessions:
        token = session.get("sid")
        if not token:
            return
        statement = statement.where(AuthSession.id == digest(token))
    else:
        db.session.execute(delete(OtpChallenge).where(OtpChallenge.user_id == user_id))
    db.session.execute(statement.values(revoked=True))

