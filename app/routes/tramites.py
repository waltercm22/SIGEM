from datetime import date, datetime, time, timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import IntegerField, SelectField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import InputRequired, Length, NumberRange

from app.extensions import db
from app.completion_models import Documento
from app.forms import required, trimmed
from app.models import Area, Role
from app.services.accounts import lock_account, roles_required
from app.services.prediction import load_pipeline
from app.services.tramites import (
    alert_high, change_state, evaluate, priority_expression, record, register, scope,
)
from app.tramite_models import (
    COMPLEXITIES, IMPACTS, PRIORITIES, STATES, TRANSITIONS, HistorialTramite, Prediccion,
    TipoTramite, Tramite,
)


bp = Blueprint("tramites", __name__, url_prefix="/tramites")
staff = roles_required(Role.ADMINISTRADOR, Role.TRABAJADOR)


def choices(values):
    return [SelectChoice(value, value) for value in values]


class RequestForm(FlaskForm):
    tipo_tramite_id = SelectField("Tipo de trámite", coerce=int)
    asunto = StringField("Asunto", filters=[trimmed], validators=[required, Length(max=160)])
    descripcion = TextAreaField("Descripción", filters=[trimmed], validators=[required, Length(max=3000)])


class StatusForm(FlaskForm):
    estado = SelectField("Nuevo estado")
    observacion = TextAreaField("Observación visible para el ciudadano", filters=[trimmed],
                                validators=[Length(max=1000)])


class ReviewForm(FlaskForm):
    documentos_entregados = IntegerField("Documentos verificados", validators=[InputRequired(), NumberRange(min=0)])
    nivel_complejidad = SelectField("Complejidad", choices=choices(COMPLEXITIES))
    impacto_servicio = SelectField("Impacto", choices=choices(IMPACTS))
    observacion = TextAreaField("Nota interna", filters=[trimmed], validators=[Length(max=1000)])


class PriorityForm(FlaskForm):
    prioridad_validada = SelectField("Prioridad validada", choices=choices(PRIORITIES))
    observacion = TextAreaField("Motivo interno del cambio o validación", filters=[trimmed],
                                validators=[Length(max=1000)])


def find_item(item_id):
    item = db.session.scalar(select(Tramite).where(Tramite.id == item_id, *scope(current_user)))
    if item is None:
        abort(404)
    return item


def filtered_expedientes():
    query = select(Tramite).where(*scope(current_user))
    filters = {key: request.args.get(key, "").strip()[:80]
               for key in ("codigo", "tipo", "area", "estado", "prioridad", "desde", "hasta")}
    if filters["codigo"]:
        query = query.where(Tramite.codigo_expediente.icontains(filters["codigo"], autoescape=True))
    for key, column in (("tipo", Tramite.tipo_tramite_id), ("area", Tramite.area_id)):
        if filters[key].isascii() and filters[key].isdigit() and len(filters[key]) <= 18:
            query = query.where(column == int(filters[key]))
    if filters["estado"] in STATES:
        query = query.where(Tramite.estado == filters["estado"])
    if filters["prioridad"] in PRIORITIES:
        query = query.where(priority_expression() == filters["prioridad"])
    try:
        if filters["desde"]:
            query = query.where(Tramite.fecha_registro >= datetime.combine(date.fromisoformat(filters["desde"]), time.min))
        if filters["hasta"]:
            end = date.fromisoformat(filters["hasta"])
            if end < date.max:
                query = query.where(Tramite.fecha_registro < datetime.combine(end + timedelta(days=1), time.min))
    except ValueError:
        flash("Revisa el formato de las fechas del filtro.", "warning")
    return query.order_by(Tramite.fecha_registro.desc(), Tramite.id.desc()), filters


@bp.get("/")
@login_required
def listing():
    query, filters = filtered_expedientes()
    page = db.paginate(query, per_page=20)
    return render_template("tramites.html", page=page, filters=filters, states=STATES, priorities=PRIORITIES,
                           types=db.session.scalars(select(TipoTramite).order_by(TipoTramite.nombre)).all(),
                           areas=db.session.scalars(select(Area).order_by(Area.nombre)).all())


@bp.route("/nuevo", methods=["GET", "POST"])
@roles_required(Role.CIUDADANO)
def new():
    form = RequestForm()
    if request.method == "POST":
        # La carga en frío puede tardar varios segundos sin necesitar el bloqueo de SQLite.
        try:
            load_pipeline()
        except Exception:
            current_app.logger.warning("No se pudo precargar el modelo para el registro")
        lock_account(current_user)
    types = db.session.scalars(select(TipoTramite).join(TipoTramite.area).where(
        TipoTramite.activo.is_(True), Area.activo.is_(True)
    ).order_by(TipoTramite.nombre)).all()
    form.tipo_tramite_id.choices = [SelectChoice(kind.id, kind.nombre) for kind in types]
    if form.validate_on_submit():
        kind = next(kind for kind in types if kind.id == form.tipo_tramite_id.data)
        item = register(current_user, kind, form.asunto.data, form.descripcion.data)
        item_id = item.id
        db.session.commit()
        flash("Solicitud registrada.", "success")
        return redirect(url_for("tramites.detail", item_id=item_id))
    return render_template("tramite_new.html", form=form, types=types)


def visible_history(item):
    citizen = current_user.role == Role.CIUDADANO
    timeline = select(HistorialTramite).where(HistorialTramite.tramite_id == item.id)
    if citizen:
        timeline = timeline.where(HistorialTramite.visible_ciudadano.is_(True))
    return db.session.scalars(timeline.order_by(HistorialTramite.id.desc())).all()


@bp.get("/<int:item_id>")
@login_required
def detail(item_id):
    item = find_item(item_id)
    citizen = current_user.role == Role.CIUDADANO
    history = visible_history(item)
    query = select(Prediccion).where(Prediccion.tramite_id == item.id).order_by(Prediccion.id.desc())
    predictions = db.session.scalars(query.limit(1) if citizen else query).all()
    return render_template("tramite_detail.html", item=item, history=history, predictions=predictions,
                           can_review=not citizen and item.estado != "Resuelto")


@bp.route("/<int:item_id>/estado", methods=["GET", "POST"])
@staff
def status(item_id):
    if request.method == "POST":
        lock_account(current_user)
    item = find_item(item_id)
    if not TRANSITIONS[item.estado]:
        abort(409)
    form = StatusForm()
    form.estado.choices = choices(TRANSITIONS[item.estado])
    if form.validate_on_submit():
        if form.estado.data in {"Observado", "Resuelto"} and not form.observacion.data:
            form.observacion.errors.append("Explica al ciudadano la observación o la resolución.")
        else:
            change_state(item, form.estado.data, form.observacion.data or "", current_user)
            db.session.commit()
            return redirect(url_for("tramites.detail", item_id=item_id))
    return form_page(item_id, form, "Actualizar estado")


@bp.route("/<int:item_id>/evaluacion", methods=["GET", "POST"])
@staff
def review(item_id):
    if request.method == "POST":
        lock_account(current_user)
    item = find_item(item_id)
    if item.estado == "Resuelto":
        abort(409)
    form = ReviewForm(obj=item)
    has_documents = db.session.scalar(select(Documento.id).where(Documento.tramite_id == item.id).limit(1)) is not None
    if has_documents:
        del form.documentos_entregados
    if form.validate_on_submit():
        if not has_documents and form.documentos_entregados.data > item.documentos_requeridos:
            form.documentos_entregados.errors.append(f"El máximo es {item.documentos_requeridos}.")
        else:
            if not has_documents:
                item.documentos_entregados = form.documentos_entregados.data
            item.nivel_complejidad = form.nivel_complejidad.data
            item.impacto_servicio = form.impacto_servicio.data
            if current_user.role == Role.TRABAJADOR:
                item.trabajador_id = current_user.id
            record(item, current_user, "evaluar_tramite", form.observacion.data or "")
            evaluate(item, "Revisión administrativa", current_user)
            db.session.commit()
            return redirect(url_for("tramites.detail", item_id=item_id))
    return form_page(item_id, form, "Evaluación administrativa")


@bp.route("/<int:item_id>/prioridad", methods=["GET", "POST"])
@staff
def priority(item_id):
    if request.method == "POST":
        lock_account(current_user)
    item = find_item(item_id)
    if item.estado == "Resuelto":
        abort(409)
    form = PriorityForm()
    if request.method == "GET":
        form.prioridad_validada.data = item.prioridad_operativa
    if form.validate_on_submit():
        selected = form.prioridad_validada.data
        if (item.prediccion_pendiente or selected != item.prioridad_recomendada) and not form.observacion.data:
            form.observacion.errors.append("Indica el motivo de la prioridad operativa.")
        else:
            previous = item.prioridad_validada or "Sin validar"
            item.prioridad_validada = selected
            record(item, current_user, "validar_prioridad",
                   f"{previous} → {selected}. {form.observacion.data or ''}")
            alert_high(item)
            db.session.commit()
            return redirect(url_for("tramites.detail", item_id=item_id))
    return form_page(item_id, form, "Validar prioridad operativa")


@bp.post("/<int:item_id>/reevaluar")
@staff
def refresh(item_id):
    lock_account(current_user)
    item = find_item(item_id)
    if item.estado == "Resuelto":
        abort(409)
    refreshed = evaluate(item, "Reevaluación solicitada", current_user)
    pending = item.prediccion_pendiente
    db.session.commit()
    flash("Predicción pendiente o no disponible." if pending else
          "Predicción registrada." if refreshed else "Las variables de la última predicción siguen vigentes.",
          "warning" if pending else "success")
    return redirect(url_for("tramites.detail", item_id=item_id))


def form_page(item_id, form, title):
    return render_template("form_page.html", form=form, title=title,
                           back=url_for("tramites.detail", item_id=item_id))

