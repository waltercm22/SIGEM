from time import time

import re

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login
from app.forms import LoginForm, RegisterForm
from app.models import LoginAttempt, User
from app.services.accounts import add_errors, audit, identity_conflicts, lock_writes
from app.services import access


bp = Blueprint("auth", __name__)
DUMMY_HASH = generate_password_hash("sigem-verificacion-sin-cuenta")


@login.user_loader
def load_user(token):
    return access.load_authenticated(token)


def allow_login_attempt():
    source = request.remote_addr or "local"
    now = int(time())
    lock_writes()
    entry = db.session.get(LoginAttempt, source)
    if entry is None:
        db.session.add(LoginAttempt(source=source, started_at=now, count=1))
    elif now - entry.started_at >= 300:
        entry.started_at, entry.count = now, 1
    elif entry.count >= 10:
        db.session.rollback()
        return False
    else:
        entry.count += 1
    db.session.commit()
    return True


@bp.route("/iniciar-sesion", methods=["GET", "POST"])
def sign_in():
    if current_user.is_authenticated:
        return redirect(url_for("panel.index"))
    form = LoginForm()
    if form.validate_on_submit():
        if not allow_login_attempt():
            flash("Demasiados intentos. Vuelve a intentarlo en unos minutos.", "warning")
            return render_template("auth.html", title="Iniciar sesión", form=form), 429

        user = db.session.scalar(select(User).where(User.email == form.email.data))
        valid = check_password_hash(user.password_hash if user else DUMMY_HASH, form.password.data)
        if valid and user and user.activo:
            challenge, error = access.issue(user)
            if challenge:
                session.clear()
                session["otp"] = challenge
                return redirect(url_for("auth.otp"))
            flash(error, "warning")
            return render_template("auth.html", title="Iniciar sesión", form=form)
        flash("El correo o la contraseña no son válidos.", "danger")
    return render_template("auth.html", title="Iniciar sesión", form=form)


@bp.route("/verificar-acceso", methods=["GET", "POST"])
def otp():
    challenge = access.get_challenge()
    moment = access.now()
    if not challenge or access.absolute_end(challenge) <= moment:
        session.pop("otp", None)
        return redirect(url_for("auth.sign_in"))
    if request.method == "POST":
        code = request.form.get("codigo", "")[:32]
        if not code:
            code = "".join(request.form.get(f"d{i}", "")[:2] for i in range(6))
        if not re.fullmatch(r"[0-9]{6}", code):
            flash("Introduce los seis dígitos del código.", "warning")
        else:
            verdict = access.verify(code)
            if verdict == "ok":
                return redirect(url_for("panel.index"))
            if verdict in {"restart", "blocked"}:
                session.pop("otp", None)
                flash("Inicia sesión de nuevo." if verdict == "restart"
                      else "Acceso bloqueado temporalmente por intentos incorrectos.", "warning")
                return redirect(url_for("auth.sign_in"))
            flash("El código ha caducado. Solicita un nuevo envío." if verdict == "expired"
                  else "El código no es correcto.", "warning")
    cfg = current_app.config
    return render_template("otp.html", expires=max(0, challenge.expires - moment),
                           wait=max(0, challenge.sent + cfg["OTP_RESEND_SECONDS"] - moment),
                           attempts=cfg["OTP_MAX_ATTEMPTS"] - challenge.attempts,
                           can_resend=challenge.resends < cfg["OTP_MAX_RESENDS"] and not challenge.sending)


@bp.post("/verificar-acceso/reenviar")
def resend():
    challenge = access.get_challenge()
    if not challenge:
        return redirect(url_for("auth.sign_in"))
    identifier, error = access.resend(challenge)
    flash("Enviamos un nuevo código." if identifier else error,
          "success" if identifier else "warning")
    return redirect(url_for("auth.otp"))


@bp.post("/verificar-acceso/cancelar")
def cancel():
    lock_writes()
    challenge = access.get_challenge()
    if challenge:
        db.session.delete(challenge)
    db.session.commit()
    session.pop("otp", None)
    return redirect(url_for("auth.sign_in"))


@bp.get("/sesion/estado")
def session_status():
    if not current_user.is_authenticated:
        return {"restante": 0}, 401
    from .notifications import unread_count

    absolute, idle = access.time_limits(g.auth_session, access.now())
    return {"restante": min(absolute, idle), "absoluto": absolute, "inactividad": idle,
            "pendientes": unread_count()}


@bp.route("/registro", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("panel.index"))
    form = RegisterForm()
    if form.validate_on_submit():
        user = User(username=form.username.data, email=form.email.data,
                    nombres=form.nombres.data, apellidos=form.apellidos.data, dni=form.dni.data,
                    celular=form.celular.data or None)
        user.set_password(form.password.data)
        lock_writes()
        conflicts = identity_conflicts(user.email, user.username, dni=user.dni)
        if not conflicts:
            db.session.add(user)
            db.session.flush()
            audit("crear_usuario", "usuarios", "Registro público de ciudadano.", user)
            db.session.commit()
            flash("Cuenta de ciudadano creada. Ya puedes iniciar sesión.", "success")
            return redirect(url_for("auth.sign_in"))
        db.session.rollback()
        add_errors(form, conflicts)
    return render_template("auth.html", title="Registro de ciudadanos", form=form, register=True)


@bp.post("/cerrar-sesion")
@login_required
def sign_out():
    access.revoke(current_user.id)
    audit("cerrar_sesion", "autenticacion", "Cierre de sesión.", current_user)
    db.session.commit()
    logout_user()
    session.clear()
    return redirect(url_for("auth.sign_in"))

