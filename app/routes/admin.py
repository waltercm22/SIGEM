from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, or_, select
from wtforms.fields import SelectChoice

from app.extensions import db
from app.forms import AdminAccountForm, AdminCreateForm, AreaCreateForm, AreaEditForm, DniForm, PasswordForm
from app.models import Area, Role, User, session_token
from app.services.accounts import active_admin_count, add_errors, audit, identity_conflicts, lock_account, roles_required
from app.services.access import revoke
from app.services.filters import parameter
from app.services.display import label


bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_only = roles_required(Role.ADMINISTRADOR)


def get_user(user_id):
    return db.get_or_404(User, user_id)


@bp.get("/usuarios")
@admin_only
def users():
    query = select(User)
    q = parameter("q", 254)
    role = request.args.get("role", "")
    status = request.args.get("estado", "")
    if q:
        query = query.where(or_(*(column.icontains(q, autoescape=True) for column in (
            User.username, User.email, User.nombres + " " + User.apellidos,
        ))))
    if role in {value.value for value in Role}:
        query = query.where(User.role == Role(role))
    if status in {"activo", "inactivo"}:
        query = query.where(User.activo.is_(status == "activo"))
    users_page = db.paginate(query.order_by(User.username), per_page=25)
    return render_template("users.html", page=users_page, q=q, role=role, status=status)


def render_admin_form(form, title, endpoint):
    return render_template("form_page.html", form=form, title=title, back=url_for(endpoint))


@bp.route("/usuarios/nuevo", methods=["GET", "POST"])
@bp.route("/usuarios/<int:user_id>/editar", methods=["GET", "POST"])
@admin_only
def edit_user(user_id=None):
    if request.method == "POST":
        lock_account(current_user)
    user = get_user(user_id) if user_id is not None else None
    form = AdminAccountForm(obj=user) if user is not None else AdminCreateForm()
    if user:
        form.original_username = user.username
        form.username.render_kw = {}
        if user.dni:
            if request.method == "POST" and "dni" in request.form and request.form["dni"] != user.dni:
                abort(400)
            del form.dni
    areas = db.session.scalars(select(Area).order_by(Area.nombre)).all()
    form.area_id.choices = [SelectChoice(0, "Sin área")] + [
        SelectChoice(area.id, label(area.nombre) if area.activo else f"{label(area.nombre)} (inactiva)",
                     render_kw={"disabled": True} if not area.activo else {}) for area in areas
    ]
    if request.method == "GET" and user:
        form.role.data = user.role.value
        form.area_id.data = user.area_id or 0
    if form.validate_on_submit():
        role = Role(form.role.data)
        area_id = form.area_id.data or None
        area = next((item for item in areas if item.id == area_id), None)
        dni = user.dni if user and user.dni else form.dni.data
        errors = identity_conflicts(form.email.data, form.username.data, user_id, dni=dni)
        if role == Role.TRABAJADOR:
            if area is None or not area.activo:
                errors["area_id"] = "Selecciona un área válida para el trabajador."
        elif area_id is not None:
            errors["area_id"] = "Solo los trabajadores pueden tener un área asignada."
        if user and user.activo and user.role == Role.ADMINISTRADOR and role != user.role:
            if active_admin_count() <= 1:
                errors["role"] = "Debe quedar al menos un administrador activo."
            elif user.id == current_user.id:
                errors["role"] = "Pide a otro administrador que cambie tu rol."
        if not errors:
            creating = user is None
            if creating:
                user = User()
                user.set_password(form.password.data)
                db.session.add(user)
            elif role != user.role or area_id != user.area_id or form.email.data != user.email:
                user.session_id = session_token()
                revoke(user.id, all_sessions=True)
            for key in ("email", "username", "nombres", "apellidos"):
                setattr(user, key, getattr(form, key).data)
            user.dni, user.celular = dni, form.celular.data or None
            user.role, user.area_id = role, area_id
            db.session.flush()
            audit("crear_usuario" if creating else "modificar_usuario", "usuarios",
                  f"Cuenta #{user.id}.", current_user)
            db.session.commit()
            flash("Usuario guardado.", "success")
            return redirect(url_for("admin.users"))
        add_errors(form, errors)
    if request.method == "POST":
        db.session.rollback()
    return render_admin_form(form, "Editar usuario" if user else "Nuevo usuario", "admin.users")


@bp.route("/usuarios/<int:user_id>/dni", methods=["GET", "POST"])
@admin_only
def register_dni(user_id):
    if request.method == "POST":
        lock_account(current_user)
    user = get_user(user_id)
    if user.dni:
        abort(409)
    form = DniForm()
    if form.validate_on_submit():
        errors = identity_conflicts(user.email, exclude_id=user.id, dni=form.dni.data)
        if not errors:
            user.dni = form.dni.data
            audit("registrar_dni", "usuarios", f"Cuenta #{user.id}.", current_user)
            db.session.commit()
            flash("DNI registrado.", "success")
            return redirect(url_for("admin.users"))
        add_errors(form, errors)
    return render_admin_form(form, f"Registrar DNI · {user.username}", "admin.users")


@bp.post("/usuarios/<int:user_id>/estado")
@admin_only
def user_status(user_id):
    desired = request.form.get("activo")
    if desired not in {"0", "1"}:
        abort(400)
    lock_account(current_user)
    user = get_user(user_id)
    active = desired == "1"
    error = None
    if not active and user.id == current_user.id:
        error = "Tu cuenta debe permanecer activa."
    elif not active and user.activo and user.role == Role.ADMINISTRADOR and active_admin_count() <= 1:
        error = "Debe quedar al menos un administrador activo."
    elif active and user.role == Role.TRABAJADOR and not user.area.activo:
        error = "Activa el área o cambia la asignación antes de activar al trabajador."
    if error:
        db.session.rollback()
        flash(error, "warning")
    elif active != user.activo:
        user.activo = active
        user.session_id = session_token()
        revoke(user.id, all_sessions=True)
        audit("cambiar_estado_usuario", "usuarios",
              f"Cuenta #{user.id}. Estado: {'activo' if active else 'inactivo'}.", current_user)
        db.session.commit()
        flash("Estado actualizado.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/usuarios/<int:user_id>/contrasena", methods=["GET", "POST"])
@admin_only
def reset_password(user_id):
    if user_id == current_user.id:
        return redirect(url_for("profile.password"), code=303)
    user = get_user(user_id)
    form = PasswordForm()
    if form.validate_on_submit():
        lock_account(current_user)
        db.session.refresh(user)
        user.set_password(form.password.data)
        revoke(user.id, all_sessions=True)
        audit("cambiar_contrasena", "usuarios", f"Restablecimiento de cuenta #{user.id}.", current_user)
        db.session.commit()
        flash("Contraseña restablecida.", "success")
        return redirect(url_for("admin.users"))
    return render_admin_form(form, "Restablecer contraseña", "admin.users")


@bp.get("/areas")
@admin_only
def areas():
    q = parameter("q", 120)
    workers = select(func.count(User.id)).where(User.area_id == Area.id).correlate(Area).scalar_subquery()
    query = select(Area, workers).order_by(Area.nombre)
    if q:
        query = query.where(or_(Area.nombre.icontains(q, autoescape=True),
                                Area.descripcion.icontains(q, autoescape=True)))
    return render_template("areas.html", rows=db.session.execute(query).all(), q=q)


@bp.route("/areas/nueva", methods=["GET", "POST"])
@bp.route("/areas/<int:area_id>/editar", methods=["GET", "POST"])
@admin_only
def edit_area(area_id=None):
    if request.method == "POST":
        lock_account(current_user)
    area = db.get_or_404(Area, area_id) if area_id is not None else None
    form = AreaEditForm(obj=area) if area else AreaCreateForm()
    if form.validate_on_submit():
        if area is None and db.session.scalar(select(Area.id).where(
            func.lower(Area.nombre) == form.nombre.data.lower()
        )) is not None:
            form.nombre.errors.append("Ya existe un área con este nombre.")
        elif area and not form.activo.data and db.session.scalar(select(User.id).where(
            User.area_id == area.id, User.activo.is_(True)
        ).limit(1)) is not None:
            form.activo.errors.append("Reasigna o desactiva primero a los trabajadores activos del área.")
        else:
            creating = area is None
            if creating:
                area = Area(nombre=form.nombre.data)
                db.session.add(area)
            area.descripcion = form.descripcion.data or ""
            area.activo = form.activo.data
            db.session.flush()
            audit("crear_area" if creating else "modificar_area", "areas", f"Área #{area.id}.", current_user)
            db.session.commit()
            flash("Área guardada.", "success")
            return redirect(url_for("admin.areas"))
    if request.method == "POST":
        db.session.rollback()
    return render_admin_form(form, f"Editar área · {area.nombre}" if area else "Nueva área", "admin.areas")

