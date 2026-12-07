from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf import FlaskForm
from sqlalchemy import func, or_, select
from wtforms import RadioField, TextAreaField
from wtforms.fields import SelectChoice

from app.completion_models import Satisfaccion
from app.extensions import db
from app.forms import Length, trimmed
from app.models import Auditoria, Role, User
from app.routes.tramites import find_item
from app.services.accounts import audit, lock_account, roles_required
from app.services.filters import date_conditions, parameter
from app.services.display import demo_feedback
from app.tramite_models import Tramite


bp = Blueprint("oversight", __name__)
admin = roles_required(Role.ADMINISTRADOR)


SCORES = ("Muy insatisfecho", "Insatisfecho", "Neutral", "Satisfecho", "Muy satisfecho")


class FeedbackForm(FlaskForm):
    valoracion = RadioField("Valoración de la atención",
                            choices=[SelectChoice(i, f"{'★' * i} · {label}") for i, label in enumerate(SCORES, 1)],
                            coerce=int)
    comentario = TextAreaField("Comentario opcional", filters=[trimmed], validators=[Length(max=500)])


@bp.route("/tramites/<int:item_id>/satisfaccion", methods=["GET", "POST"])
@roles_required(Role.CIUDADANO)
def feedback(item_id):
    if request.method == "POST":
        lock_account(current_user)
    item = find_item(item_id)
    if not item.finalizado:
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
    return render_template("form_page.html", title="Calificar atención", form=form, back=back)


@bp.get("/admin/satisfaccion")
@admin
def satisfaction():
    score = request.args.get("valoracion", "")
    source = request.args.get("origen", "")
    conditions = []
    if score:
        if score not in {"1", "2", "3", "4", "5"}:
            abort(400, "Selecciona una valoración entre 1 y 5.")
        conditions.append(Satisfaccion.valoracion == int(score))
    if source in {"prueba", "registro"}:
        conditions.append(Tramite.demo_key.is_not(None) if source == "prueba" else Tramite.demo_key.is_(None))
    elif source:
        abort(400, "Selecciona un origen válido.")
    query = select(Satisfaccion).join(Tramite).where(*conditions)
    count, average = db.session.execute(query.with_only_columns(
        func.count(Satisfaccion.id), func.avg(Satisfaccion.valoracion)
    )).one()
    distribution = dict(db.session.execute(query.with_only_columns(
        Satisfaccion.valoracion, func.count()
    ).group_by(Satisfaccion.valoracion)).all())
    page = db.paginate(query.order_by(Satisfaccion.id.desc()), per_page=20)
    items = {item.id: item for item in db.session.scalars(select(Tramite).where(
        Tramite.id.in_([row.tramite_id for row in page.items])
    ))}
    examples = {row.id: demo_feedback(row.tramite_id) for row in page.items
                if items[row.tramite_id].demo_key and row.comentario == "Valoración ficticia de demostración."
                and row.valoracion == 3 + row.tramite_id % 3}
    return render_template("satisfaction.html", count=count, average=average, distribution=distribution,
                           page=page, items=items, examples=examples, filters={"valoracion": score, "origen": source})


@bp.get("/admin/auditoria")
@admin
def audit_log():
    filters = {key: parameter(key, 100) for key in ("q", "accion", "usuario", "desde", "hasta")}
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
    statement = statement.where(*date_conditions(filters, Auditoria.fecha))
    page = db.paginate(statement.order_by(Auditoria.id.desc()), per_page=30)
    users = dict(db.session.execute(select(User.id, User.username).where(
        User.id.in_([row.usuario_id for row in page.items if row.usuario_id is not None])
    )).all())
    actions = db.session.scalars(select(Auditoria.accion).distinct().order_by(Auditoria.accion)).all()
    return render_template("audit.html", page=page, users=users, actions=actions, filters=filters)

