from flask import Blueprint, abort, flash, redirect, render_template, session, url_for, Response
from flask_login import current_user, login_required, logout_user
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired

from app.extensions import db
from app.forms import ChangePasswordForm, ProfileForm
from app.services.accounts import add_errors, audit, identity_conflicts, lock_account
from app.services.access import revoke
from app.services.photos import profile_photo


bp = Blueprint("profile", __name__, url_prefix="/perfil")


class PhotoForm(FlaskForm):
    imagen = FileField("Fotografía", validators=[FileRequired("Selecciona una imagen.")],
                       render_kw={"accept": "image/jpeg,image/png,image/webp"})


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        lock_account(current_user)
        conflicts = identity_conflicts(form.email.data, exclude_id=current_user.id)
        if not conflicts:
            changed_email = current_user.email != form.email.data
            if changed_email:
                revoke(current_user.id, all_sessions=True)
            for key in ("email", "nombres", "apellidos"):
                setattr(current_user, key, getattr(form, key).data)
            current_user.celular = form.celular.data or None
            audit("modificar_usuario", "perfil", "Actualización de datos personales.", current_user)
            db.session.commit()
            flash("Perfil actualizado.", "success")
            if changed_email:
                logout_user()
                return redirect(url_for("auth.sign_in"))
            return redirect(url_for("profile.index"))
        db.session.rollback()
        add_errors(form, conflicts)
    return render_template("profile.html", form=form, photo_form=PhotoForm())


@bp.get("/foto")
@login_required
def photo():
    if not current_user.tiene_foto:
        abort(404)
    return Response(current_user.foto, mimetype="image/jpeg", headers={"X-Content-Type-Options": "nosniff"})


@bp.post("/foto")
@login_required
def upload_photo():
    form = PhotoForm()
    if form.validate_on_submit():
        try:
            result = profile_photo(form.imagen.data)
        except ValueError as error:
            form.imagen.errors.append(str(error))
        else:
            lock_account(current_user)
            current_user.foto = result
            audit("actualizar_foto", "perfil", "Fotografía de perfil actualizada.", current_user)
            db.session.commit()
            return redirect(url_for("profile.index"))
    return render_template("profile.html", form=ProfileForm(obj=current_user), photo_form=form), 400


@bp.post("/foto/eliminar")
@login_required
def remove_photo():
    lock_account(current_user)
    if current_user.tiene_foto:
        current_user.foto = None
        audit("eliminar_foto", "perfil", "Fotografía de perfil eliminada.", current_user)
        db.session.commit()
    return redirect(url_for("profile.index"))


@bp.route("/contrasena", methods=["GET", "POST"])
@login_required
def password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        lock_account(current_user)
        if current_user.check_password(form.current_password.data):
            current_user.set_password(form.password.data)
            revoke(current_user.id, all_sessions=True)
            audit("cambiar_contrasena", "perfil", "Cambio de contraseña propia.", current_user)
            db.session.commit()
            logout_user()
            session.clear()
            flash("Contraseña actualizada.", "success")
            return redirect(url_for("auth.sign_in"))
        db.session.rollback()
        form.current_password.errors.append("La contraseña actual es incorrecta.")
    return render_template("form_page.html", title="Cambiar contraseña", form=form,
                           back=url_for("profile.index"))

