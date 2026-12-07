from time import time

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login
from app.forms import LoginForm, RegisterForm
from app.models import LoginAttempt, User, utc_now
from app.services.accounts import add_errors, audit, identity_conflicts, lock_writes


bp = Blueprint("auth", __name__)
DUMMY_HASH = generate_password_hash("sigem-verificacion-sin-cuenta")


@login.user_loader
def load_user(token):
    return db.session.scalar(select(User).where(User.session_id == token, User.activo.is_(True)))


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
            token = user.session_id
            lock_writes()
            db.session.refresh(user)
            if user.activo and user.session_id == token:
                user.ultimo_acceso = utc_now()
                audit("iniciar_sesion", "autenticacion", "Inicio de sesión.", user)
                attempt = db.session.get(LoginAttempt, request.remote_addr or "local")
                if attempt:
                    db.session.delete(attempt)
                db.session.commit()
                session.clear()
                login_user(user)
                return redirect(url_for("panel.index"))
            db.session.rollback()
        flash("El correo o la contraseña no son válidos.", "danger")
    return render_template("auth.html", title="Iniciar sesión", form=form)


@bp.route("/registro", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("panel.index"))
    form = RegisterForm()
    if form.validate_on_submit():
        user = User(username=form.username.data, email=form.email.data,
                    nombres=form.nombres.data, apellidos=form.apellidos.data)
        user.set_password(form.password.data)
        lock_writes()
        conflicts = identity_conflicts(user.email, user.username)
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
    audit("cerrar_sesion", "autenticacion", "Cierre de sesión.", current_user)
    db.session.commit()
    logout_user()
    session.clear()
    return redirect(url_for("auth.sign_in"))

