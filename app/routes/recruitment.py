from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired
from sqlalchemy import select
from wtforms import DateField, SelectField, SelectMultipleField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import InputRequired

from app.completion_models import (
    APPLICATION_STATES, CALL_STATES, ApplicationEvent, ApplicationWorkflow, Convocatoria, Postulacion,
)
from app.tramite_models import Notificacion
from app.extensions import db
from app.forms import Length, required, trimmed
from app.models import Role, User
from app.routes.tramites import choices
from app.services.accounts import audit, lock_account, roles_required
from app.services.dates import lima_today
from app.services.pdf_files import download, matches, normalize, read_upload
from app.services.curricular import analyze_pdf


bp = Blueprint("recruitment", __name__, url_prefix="/convocatorias")
admin = roles_required(Role.ADMINISTRADOR)
staff_only = roles_required(Role.ADMINISTRADOR, Role.TRABAJADOR)
TRANSITIONS = {
    "Presentado": ("En revisión", "Observado", "Revisión finalizada"),
    "En revisión": ("Observado", "Revisión finalizada"),
    "Observado": (),
    "Subsanado": ("En revisión", "Observado", "Revisión finalizada"),
    "Revisión finalizada": (),
}


class CallForm(FlaskForm):
    titulo = StringField("Título", filters=[trimmed], validators=[required, Length(max=150)])
    descripcion = TextAreaField("Descripción", filters=[trimmed], validators=[required, Length(max=3000)])
    requisitos = TextAreaField("Requisitos profesionales objetivos, uno por línea",
                               validators=[required, Length(max=1500)])
    inicio = DateField("Fecha de inicio", validators=[InputRequired()])
    cierre = DateField("Fecha de cierre", validators=[InputRequired()])
    estado = SelectField("Estado", choices=choices(CALL_STATES))


class ApplyForm(FlaskForm):
    archivo = FileField("Currículo PDF", validators=[FileRequired("Selecciona un PDF.")],
                        render_kw={"accept": ".pdf,application/pdf"})


class ApplicationReviewForm(FlaskForm):
    estado = SelectField("Estado de revisión", choices=choices(APPLICATION_STATES))
    verificados = SelectMultipleField("Requisitos comprobados por el personal", coerce=int)
    observacion = TextAreaField("Observación para el postulante", filters=[trimmed], validators=[Length(max=1000)])


class AssignmentForm(FlaskForm):
    asignado_id = SelectField("Trabajador responsable", coerce=int)


def application_scope():
    if current_user.role == Role.ADMINISTRADOR:
        return select(Postulacion)
    if current_user.role == Role.TRABAJADOR:
        return select(Postulacion).where(Postulacion.workflow.has(asignado_id=current_user.id))
    return select(Postulacion).where(Postulacion.usuario_id == current_user.id)


def application_event(entry, action, notice=None, observation="", recipient=None):
    db.session.add(ApplicationEvent(postulacion_id=entry.id, usuario_id=current_user.id,
                                    accion=action, estado=entry.status, observacion=observation))
    event = audit(action, "convocatorias", f"Postulación #{entry.id}.", current_user)
    db.session.flush()
    if notice:
        notify_application(entry, recipient or entry.usuario_id, notice, event.id)
    return event.id


def notify_application(entry, recipient, notice, event_id):
    db.session.add(Notificacion(usuario_id=recipient, postulacion_id=entry.id, titulo=notice,
                                mensaje=f"{entry.code} · {entry.status}.", tipo="convocatoria",
                                clave=f"cv:{entry.id}:{event_id}:{recipient}"))


def find_call(call_id):
    if current_user.role == Role.TRABAJADOR:
        abort(403)
    call = db.get_or_404(Convocatoria, call_id)
    if current_user.role != Role.ADMINISTRADOR and call.estado == "Borrador":
        existing = db.session.scalar(application_scope().where(Postulacion.convocatoria_id == call.id).limit(1))
        if existing is None:
            abort(404)
    return call


@bp.get("/")
@login_required
def listing():
    if current_user.role == Role.TRABAJADOR:
        abort(403)
    query = select(Convocatoria)
    opened = request.args.get("estado") != "todas" and current_user.role == Role.CIUDADANO
    if current_user.role != Role.ADMINISTRADOR:
        own = application_scope().with_only_columns(Postulacion.convocatoria_id)
        query = query.where((Convocatoria.estado != "Borrador") | Convocatoria.id.in_(own))
    if opened:
        today = lima_today()
        query = query.where(Convocatoria.estado == "Publicada", Convocatoria.inicio <= today, Convocatoria.cierre >= today)
    page = db.paginate(query.order_by(Convocatoria.id.desc()), per_page=20)
    return render_template("calls.html", page=page, opened=opened)


@bp.route("/nueva", methods=["GET", "POST"])
@bp.route("/<int:call_id>/editar", methods=["GET", "POST"])
@admin
def edit(call_id=None):
    if request.method == "POST":
        lock_account(current_user)
    call = db.get_or_404(Convocatoria, call_id) if call_id else None
    form = CallForm(obj=call)
    if request.method == "GET" and call:
        form.requisitos.data = "\n".join(call.requisitos)
    if form.validate_on_submit():
        requirements = list(dict.fromkeys(line.strip() for line in form.requisitos.data.splitlines() if line.strip()))
        applications = call and db.session.scalar(select(Postulacion.id).where(
            Postulacion.convocatoria_id == call.id
        ).limit(1))
        if not 1 <= len(requirements) <= 15 or any(not normalize(rule) or len(rule) > 120 for rule in requirements):
            form.requisitos.errors.append("Incluye de 1 a 15 requisitos de hasta 120 caracteres.")
        elif applications and call.requisitos != requirements:
            form.requisitos.errors.append("Los requisitos se conservan después de recibir postulaciones.")
        elif form.inicio.data > form.cierre.data:
            form.cierre.errors.append("El cierre debe ser igual o posterior al inicio.")
        else:
            if call is None:
                call = Convocatoria()
                db.session.add(call)
            for key in ("titulo", "descripcion", "inicio", "cierre", "estado"):
                setattr(call, key, getattr(form, key).data)
            call.requisitos = requirements
            db.session.flush()
            audit("guardar_convocatoria", "convocatorias", f"Convocatoria #{call.id}.", current_user)
            db.session.commit()
            return redirect(url_for("recruitment.detail", call_id=call.id))
    return render_template("form_page.html", form=form, title="Convocatoria laboral", back=url_for("recruitment.listing"))


@bp.route("/<int:call_id>", methods=["GET", "POST"])
@login_required
def detail(call_id):
    call = find_call(call_id)
    query = application_scope().where(Postulacion.convocatoria_id == call.id)
    staff = current_user.role != Role.CIUDADANO
    form = ApplyForm()
    if request.method == "POST":
        if current_user.role != Role.CIUDADANO:
            abort(403)
        if not call.abierta:
            abort(409)
        if form.validate_on_submit():
            try:
                name, payload, _, text = read_upload(form.archivo.data, extract=True)
            except ValueError as error:
                form.archivo.errors.append(str(error))
            else:
                lock_account(current_user)
                db.session.refresh(call)
                if not call.abierta or db.session.scalar(query.limit(1)):
                    abort(409)
                entry = Postulacion(convocatoria_id=call.id, usuario_id=current_user.id,
                                   nombre=name, contenido=payload, coincidencias=matches(text, call.requisitos),
                                   workflow=ApplicationWorkflow(estado="Presentado"))
                db.session.add(entry)
                db.session.flush()
                application_event(entry, "Presentación de postulación", "Postulación presentada")
                db.session.commit()
                return redirect(url_for("recruitment.detail", call_id=call_id))
    page = db.paginate(query.order_by(Postulacion.id.desc()), per_page=20)
    return render_template("call_detail.html", call=call, page=page, form=form, staff=staff)


def find_application(application_id):
    entry = db.session.scalar(application_scope().where(Postulacion.id == application_id))
    if entry is None:
        abort(404)
    return entry


@bp.get("/postulaciones")
@login_required
def applications():
    page = db.paginate(application_scope().order_by(Postulacion.id.desc()), per_page=20)
    calls = dict(db.session.execute(select(Convocatoria.id, Convocatoria.titulo).where(
        Convocatoria.id.in_([entry.convocatoria_id for entry in page.items])
    )).all())
    return render_template("applications.html", page=page, calls=calls)


@bp.route("/postulaciones/<int:application_id>", methods=["GET", "POST"])
@login_required
def application(application_id):
    entry = find_application(application_id)
    call = db.get_or_404(Convocatoria, entry.convocatoria_id)
    form = ApplyForm()
    can_update = current_user.role == Role.CIUDADANO and entry.status == "Observado"
    if request.method == "POST":
        if not can_update:
            abort(403)
        if form.validate_on_submit():
            try:
                name, payload, _, text = read_upload(form.archivo.data, extract=True)
            except ValueError as error:
                form.archivo.errors.append(str(error))
            else:
                lock_account(current_user)
                db.session.expire_all()
                entry = find_application(application_id)
                if entry.status != "Observado":
                    abort(409)
                entry.nombre, entry.contenido = name, payload
                entry.coincidencias, entry.verificados = matches(text, call.requisitos), []
                entry.workflow.estado = "Subsanado"
                event_id = application_event(entry, "Actualización de currículo", "Currículo actualizado")
                if entry.workflow.asignado_id:
                    notify_application(entry, entry.workflow.asignado_id, "Currículo actualizado para revisión", event_id)
                db.session.commit()
                return redirect(url_for("recruitment.application", application_id=entry.id))
    events = db.session.scalars(select(ApplicationEvent).where(ApplicationEvent.postulacion_id == entry.id)
                                .order_by(ApplicationEvent.id.desc())).all()
    return render_template("application.html", entry=entry, call=call, events=events, form=form, can_update=can_update)


@bp.route("/postulaciones/<int:application_id>/asignar", methods=["GET", "POST"])
@admin
def assign(application_id):
    if request.method == "POST":
        lock_account(current_user)
    entry = find_application(application_id)
    form = AssignmentForm(asignado_id=(entry.workflow.asignado_id or 0) if entry.workflow else 0)
    workers = db.session.scalars(select(User).where(User.activo.is_(True), User.role == Role.TRABAJADOR)
                                 .order_by(User.username)).all()
    form.asignado_id.choices = [SelectChoice(0, "Sin asignar")] + [
        SelectChoice(worker.id, f"{worker.nombres} {worker.apellidos} · {worker.username}") for worker in workers
    ]
    back = url_for("recruitment.application", application_id=entry.id)
    if form.validate_on_submit():
        if entry.workflow is None:
            entry.workflow = ApplicationWorkflow(estado=entry.status)
        worker_id = form.asignado_id.data or None
        if entry.workflow.asignado_id != worker_id:
            entry.workflow.asignado_id = worker_id
            application_event(entry, "Asignación de revisión", "Revisión de postulación asignada" if worker_id else None,
                              recipient=worker_id)
        db.session.commit()
        return redirect(back)
    return render_template("form_page.html", form=form, title="Asignar revisión", back=back)


@bp.get("/postulaciones/<int:application_id>/pdf")
@bp.get("/postulaciones/<int:application_id>/ver-pdf", defaults={"inline": True})
@login_required
def file(application_id, inline=False):
    entry = find_application(application_id)
    return download(entry.contenido, entry.nombre, inline=inline)


@bp.route("/postulaciones/<int:application_id>/revisar", methods=["GET", "POST"])
@staff_only
def review(application_id):
    analyze = request.method == "POST" and request.form.get("accion") == "analizar_curriculo"
    if request.method == "POST" and not analyze:
        lock_account(current_user)
    entry = find_application(application_id)
    call = db.get_or_404(Convocatoria, entry.convocatoria_id)
    analysis = None
    if analyze:
        payload = entry.contenido
        analysis = analyze_pdf(payload)
        db.session.expire_all()
        entry = find_application(application_id)
        if entry.contenido != payload:
            abort(409)
    form = ApplicationReviewForm(formdata=None, obj=entry) if analyze else ApplicationReviewForm(obj=entry)
    allowed = (entry.status, *TRANSITIONS[entry.status])
    form.estado.choices = choices(allowed)
    if request.method == "GET" or analyze:
        form.estado.data = entry.status
    form.verificados.choices = [SelectChoice(i, requirement) for i, requirement in enumerate(call.requisitos)]
    if not analyze and form.validate_on_submit():
        note = form.observacion.data or ""
        if form.estado.data == "Observado" and not note:
            form.observacion.errors.append("Indica qué debe revisar el postulante.")
        elif (entry.status, entry.verificados, entry.observacion) != (form.estado.data, form.verificados.data, note):
            if entry.workflow is None:
                entry.workflow = ApplicationWorkflow(estado=entry.status)
            entry.workflow.estado, entry.verificados, entry.observacion = form.estado.data, form.verificados.data, note
            application_event(entry, "Revisión de postulación", "Postulación actualizada", note)
            db.session.commit()
            return redirect(url_for("recruitment.application", application_id=entry.id))
        else:
            return redirect(url_for("recruitment.application", application_id=entry.id))
    return render_template("application_review.html", form=form, entry=entry, call=call, analysis=analysis)

