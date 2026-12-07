from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import BooleanField, IntegerField, SelectField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import InputRequired, NumberRange

from app.extensions import db
from app.completion_models import Documento, Satisfaccion
from app.forms import Length, required, trimmed
from app.models import Area, Role
from app.services.accounts import audit, lock_account, roles_required
from app.services.prediction import load_pipeline
from app.services.filters import date_conditions, parameter
from app.services.display import label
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
    asunto = StringField("Asunto", filters=[trimmed], validators=[required, Length(max=150)])
    descripcion = TextAreaField("Descripción", filters=[trimmed], validators=[required, Length(max=2000)])


class StatusForm(FlaskForm):
    estado = SelectField("Nuevo estado")
    observacion = TextAreaField("Observación visible para el ciudadano", filters=[trimmed],
                                validators=[Length(max=1000)])


class CountField(IntegerField):
    def process_formdata(self, values):
        if values and not (values[0].isascii() and values[0].isdigit() and len(values[0]) <= 4):
            self.data = None
            raise ValueError("Ingresa un número entero no negativo de hasta cuatro dígitos.")
        super().process_formdata(values)


class ReviewForm(FlaskForm):
    documentos_entregados = CountField("Documentos verificados", validators=[
        InputRequired("Ingresa la cantidad de documentos."),
        NumberRange(min=0, max=9999, message="Ingresa un número entero entre 0 y 9999."),
    ], render_kw={"inputmode": "numeric", "step": 1})
    nivel_complejidad = SelectField("Complejidad", choices=choices(COMPLEXITIES))
    impacto_servicio = SelectField("Impacto", choices=choices(IMPACTS))
    observacion = TextAreaField("Nota interna", filters=[trimmed], validators=[Length(max=1000)])


class PriorityForm(FlaskForm):
    prioridad_validada = SelectField("Prioridad validada", choices=choices(PRIORITIES))
    observacion = TextAreaField("Motivo interno del cambio o validación", filters=[trimmed],
                                validators=[Length(max=500)])


class RejectionForm(FlaskForm):
    motivo = StringField("Motivo de la decisión", filters=[trimmed], validators=[required, Length(max=150)])
    justificacion = TextAreaField("Justificación administrativa", filters=[trimmed],
                                  validators=[required, Length(max=800)])
    confirmar = BooleanField("Confirmo esta operación", validators=[required])


def find_item(item_id):
    item = db.session.scalar(select(Tramite).where(Tramite.id == item_id, *scope(current_user)))
    if item is None:
        abort(404)
    return item


def filtered_expedientes():
    query = select(Tramite).where(*scope(current_user))
    citizen = current_user.role == Role.CIUDADANO
    filters = {key: parameter(key, 80)
               for key in ("codigo", "tipo", "area", "estado", "prioridad", "desde", "hasta")}
    if citizen:
        if filters["prioridad"]:
            abort(403)
        del filters["prioridad"]
    if filters["codigo"]:
        query = query.where(Tramite.codigo_expediente.icontains(filters["codigo"], autoescape=True))
    for key, column in (("tipo", Tramite.tipo_tramite_id), ("area", Tramite.area_id)):
        value = filters[key]
        if value:
            if not (value.isascii() and value.isdigit() and len(value) <= 18 and int(value) > 0):
                abort(400, "Selecciona un área o tipo de trámite válido.")
            query = query.where(column == int(value))
    if filters["estado"] in STATES:
        query = query.where(Tramite.estado == filters["estado"])
    if filters.get("prioridad") in PRIORITIES:
        query = query.where(priority_expression() == filters["prioridad"])
    if (filters["estado"] and filters["estado"] not in STATES) or (
            filters.get("prioridad") and filters["prioridad"] not in PRIORITIES):
        abort(400, "Selecciona un estado y una prioridad válidos.")
    query = query.where(*date_conditions(filters, Tramite.fecha_registro))
    return query.order_by(Tramite.fecha_registro.desc(), Tramite.id.desc()), filters


@bp.get("/")
@login_required
def listing():
    query, filters = filtered_expedientes()
    page = db.paginate(query, per_page=20)
    ratings = {}
    if current_user.role == Role.CIUDADANO:
        ratings = dict(db.session.execute(select(Satisfaccion.tramite_id, Satisfaccion.valoracion).where(
            Satisfaccion.ciudadano_id == current_user.id, Satisfaccion.tramite_id.in_([item.id for item in page.items])
        )).all())
    return render_template("tramites.html", page=page, filters=filters, states=STATES, priorities=PRIORITIES,
                           ratings=ratings,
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
    form.tipo_tramite_id.choices = [SelectChoice(kind.id, label(kind.nombre)) for kind in types]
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
    predictions = [] if citizen else db.session.scalars(select(Prediccion).where(
        Prediccion.tramite_id == item.id
    ).order_by(Prediccion.id.desc())).all()
    rating = db.session.scalar(select(Satisfaccion).where(
        Satisfaccion.tramite_id == item.id, Satisfaccion.ciudadano_id == current_user.id
    )) if citizen else None
    return render_template("tramite_detail.html", item=item, history=history, predictions=predictions,
                           applicant=item.ciudadano if current_user.role in (Role.ADMINISTRADOR, Role.TRABAJADOR) else None,
                           has_proposal=any(event.accion == "proponer_rechazo" for event in history),
                           rating=rating,
                           can_review=not citizen and not item.finalizado)


@bp.get("/<int:item_id>/solicitante/foto")
@staff
def applicant_photo(item_id):
    applicant = find_item(item_id).ciudadano
    if not applicant.tiene_foto:
        abort(404)
    return Response(applicant.foto, mimetype="image/jpeg", headers={"X-Content-Type-Options": "nosniff"})


@bp.route("/<int:item_id>/rechazo", methods=["GET", "POST"])
@staff
def rejection(item_id):
    if request.method == "POST":
        lock_account(current_user)
    item = find_item(item_id)
    if item.finalizado:
        abort(409)
    proposal = db.session.scalar(select(HistorialTramite).where(
        HistorialTramite.tramite_id == item.id, HistorialTramite.accion == "proponer_rechazo"
    ).order_by(HistorialTramite.id.desc()).limit(1))
    administrator = current_user.role == Role.ADMINISTRADOR
    if administrator and proposal is None:
        abort(409)
    form = RejectionForm()
    if form.validate_on_submit():
        reason = f"Motivo: {form.motivo.data}\nJustificación: {form.justificacion.data}"
        if administrator:
            change_state(item, "Rechazado", reason, current_user)
            audit("confirmar_rechazo", "tramites", f"Expediente #{item.id}; propuesta #{proposal.id}.", current_user)
            flash("Rechazo confirmado y notificado.", "success")
        else:
            record(item, current_user, "proponer_rechazo", reason)
            flash("Propuesta registrada para revisión de la administración.", "success")
        db.session.commit()
        return redirect(url_for("tramites.detail", item_id=item.id))
    return render_template("rejection.html", form=form, item=item, proposal=proposal, administrator=administrator)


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
    if item.finalizado:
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
    if item.finalizado:
        abort(409)
    form = PriorityForm()
    if request.method == "GET":
        form.prioridad_validada.data = item.prioridad_operativa
    if form.validate_on_submit():
        selected = form.prioridad_validada.data
        if (item.prediccion_pendiente or selected != item.prioridad_recomendada) and not form.observacion.data:
            form.observacion.errors.append("Indica el motivo de la prioridad operativa.")
        else:
            previous = item.prioridad_validada or "Pendiente de validación"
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
    if item.finalizado:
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

