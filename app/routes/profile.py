from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user, login_required, login_user

from app.extensions import db
from app.forms import ChangePasswordForm, ProfileForm
from app.services.accounts import add_errors, audit, identity_conflicts, lock_account


bp = Blueprint("profile", __name__, url_prefix="/perfil")


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        lock_account(current_user)
        conflicts = identity_conflicts(form.email.data, exclude_id=current_user.id)
        if not conflicts:
            for key in ("email", "nombres", "apellidos"):
                setattr(current_user, key, getattr(form, key).data)
            audit("modificar_usuario", "perfil", "Actualización de datos personales.", current_user)
            db.session.commit()
            flash("Perfil actualizado.", "success")
            return redirect(url_for("profile.index"))
        db.session.rollback()
        add_errors(form, conflicts)
    return render_template("profile.html", form=form)


@bp.route("/contrasena", methods=["GET", "POST"])
@login_required
def password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        lock_account(current_user)
        if current_user.check_password(form.current_password.data):
            current_user.set_password(form.password.data)
            audit("cambiar_contrasena", "perfil", "Cambio de contraseña propia.", current_user)
            db.session.commit()
            login_user(current_user)
            flash("Contraseña actualizada.", "success")
            return redirect(url_for("profile.index"))
        db.session.rollback()
        form.current_password.errors.append("La contraseña actual es incorrecta.")
    return render_template("form_page.html", title="Cambiar contraseña", form=form,
                           back=url_for("profile.index"))

