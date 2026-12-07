from functools import wraps

from flask import abort, g
from flask_login import current_user, login_required
from sqlalchemy import func, select, text

from app.extensions import db
from app.models import Auditoria, Role, User


def roles_required(*roles):
    def decorate(view):
        @wraps(view)
        @login_required
        def protected(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return protected
    return decorate


def lock_writes():
    # SQLite serializa las decisiones que dependen de otras filas.
    db.session.execute(text("BEGIN IMMEDIATE"))


def lock_account(user):
    lock_writes()
    token = user.session_id
    db.session.refresh(user)
    active_session = getattr(g, "auth_session", None)
    if active_session is not None:
        from .access import now, remaining
        db.session.refresh(active_session)
        if active_session.revoked or not remaining(active_session, now()):
            abort(403)
    if not user.activo or user.session_id != token:
        abort(403)


def active_admin_count():
    return db.session.scalar(select(func.count()).select_from(User).where(
        User.role == Role.ADMINISTRADOR, User.activo.is_(True)
    ))


def audit(action, module, detail, actor=None):
    event = Auditoria(
        usuario_id=actor.id if actor is not None else None,
        accion=action, modulo=module, detalle=detail,
    )
    db.session.add(event)
    return event


def identity_conflicts(email, username=None, exclude_id=None, *, dni=None):
    def exists(column, value):
        query = select(User.id).where(column == value)
        if exclude_id is not None:
            query = query.where(User.id != exclude_id)
        return db.session.scalar(query.limit(1)) is not None

    return {
        field: message for field, message, column, value in (
            ("email", "El correo ya está registrado.", User.email, email),
            ("username", "El nombre de usuario ya está registrado.", User.username, username),
            ("dni", "No se puede registrar ese DNI. Comunícate con la administración si ya tienes cuenta.", User.dni, dni),
        ) if value is not None and exists(column, value)
    }


def add_errors(form, errors):
    for name, message in errors.items():
        getattr(form, name).errors.append(message)

