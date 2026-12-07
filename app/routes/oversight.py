from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf import FlaskForm
from sqlalchemy import func, or_, select
from wtforms import SelectField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import Length

from app.completion_models import Satisfaccion
from app.extensions import db
from app.forms import trimmed
from app.models import Auditoria, Role, User
from app.routes.tramites import find_item
from app.services.accounts import audit, lock_account, roles_required
from app.tramite_models import Tramite


bp = Blueprint("oversight", __name__)
admin = roles_required(Role.ADMINISTRADOR)


class FeedbackForm(FlaskForm):
    valoracion = SelectField("Valoración (1 a 5)", choices=[SelectChoice(i, str(i)) for i in range(1, 6)], coerce=int)
    comentario = TextAreaField("Comentario opcional", filters=[trimmed], validators=[Length(max=1000)])


@bp.route("/tramites/<int:item_id>/satisfaccion", methods=["GET", "POST"])
@roles_required(Role.CIUDADANO)
def feedback(item_id):
    if request.method == "POST":
        lock_account(current_user)
    item = find_item(item_id)
    if item.estado != "Resuelto":
        abort(409)
    back = url_for("tramites.detail", item_id=item_id)
    if db.session.scalar(select(Satisfaccion.id).where(Satisfaccion.tramite_id == item.id)):
        flash("Ya registraste una valoración para este expediente.", "warning")
        return redirect(back)
    form = FeedbackForm()
    if form.validate_on_submit():
        db.session.add(Satisfaccion(tramite_id=item.id, ciudadano_id=current_user.id,
                                    valoracion=form.valoracion.data, comentario=form.comentario.data or ""))
        audit("registrar_satisfaccion", "satisfaccion", f"Expediente #{item.id}.", current_user)
        db.session.commit()
        flash("Gracias por compartir tu valoración.", "success")
        return redirect(back)
    return render_template("form_page.html", title="Valorar atención", form=form, back=back)


@bp.get("/admin/satisfaccion")
@admin
def satisfaction():
    count, average = db.session.execute(select(func.count(Satisfaccion.id), func.avg(Satisfaccion.valoracion))).one()
    distribution = dict(db.session.execute(select(Satisfaccion.valoracion, func.count())
                                           .group_by(Satisfaccion.valoracion)).all())
    page = db.paginate(select(Satisfaccion).order_by(Satisfaccion.id.desc()), per_page=20)
    codes = dict(db.session.execute(select(Tramite.id, Tramite.codigo_expediente).where(
        Tramite.id.in_([row.tramite_id for row in page.items])
    )).all())
    return render_template("satisfaction.html", count=count, average=average, distribution=distribution,
                           page=page, codes=codes)


@bp.get("/admin/auditoria")
@admin
def audit_log():
    filters = {key: request.args.get(key, "").strip()[:100] for key in ("q", "accion", "usuario", "desde", "hasta")}
    statement = select(Auditoria).outerjoin(User, User.id == Auditoria.usuario_id)
    q = filters["q"]
    if q:
        statement = statement.where(or_(Auditoria.modulo.icontains(q, autoescape=True),
                                        Auditoria.detalle.icontains(q, autoescape=True),
                                        Auditoria.accion.icontains(q, autoescape=True)))
    if filters["accion"]:
        statement = statement.where(Auditoria.accion == filters["accion"])
    if filters["usuario"]:
        statement = statement.where(User.username.icontains(filters["usuario"], autoescape=True))
    try:
        if filters["desde"]:
            statement = statement.where(func.date(Auditoria.fecha) >= date.fromisoformat(filters["desde"]).isoformat())
        if filters["hasta"]:
            statement = statement.where(func.date(Auditoria.fecha) <= date.fromisoformat(filters["hasta"]).isoformat())
    except ValueError:
        flash("Verifica las fechas de búsqueda.", "warning")
    page = db.paginate(statement.order_by(Auditoria.id.desc()), per_page=30)
    users = dict(db.session.execute(select(User.id, User.username).where(
        User.id.in_([row.usuario_id for row in page.items if row.usuario_id is not None])
    )).all())
    actions = db.session.scalars(select(Auditoria.accion).distinct().order_by(Auditoria.accion)).all()
    return render_template("audit.html", page=page, users=users, actions=actions, filters=filters)

