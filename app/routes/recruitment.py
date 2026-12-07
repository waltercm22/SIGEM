from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired
from sqlalchemy import select
from wtforms import DateField, SelectField, SelectMultipleField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import InputRequired, Length

from app.completion_models import APPLICATION_STATES, CALL_STATES, Convocatoria, Postulacion
from app.tramite_models import Notificacion
from app.extensions import db
from app.forms import required, trimmed
from app.models import Role
from app.routes.tramites import choices
from app.services.accounts import audit, lock_account, roles_required
from app.services.pdf_files import download, matches, normalize, read_upload


bp = Blueprint("recruitment", __name__, url_prefix="/convocatorias")
admin = roles_required(Role.ADMINISTRADOR)


class CallForm(FlaskForm):
    titulo = StringField("Título", filters=[trimmed], validators=[required, Length(max=160)])
    descripcion = TextAreaField("Descripción", filters=[trimmed], validators=[required, Length(max=3000)])
    requisitos = TextAreaField("Requisitos profesionales objetivos, uno por línea",
                               validators=[required, Length(max=1500)])
    inicio = DateField("Fecha de inicio (UTC)", validators=[InputRequired()])
    cierre = DateField("Fecha de cierre (UTC)", validators=[InputRequired()])
    estado = SelectField("Estado", choices=choices(CALL_STATES))


class ApplyForm(FlaskForm):
    archivo = FileField("Currículo PDF", validators=[FileRequired("Selecciona un PDF.")],
                        render_kw={"accept": ".pdf,application/pdf"})


class ApplicationReviewForm(FlaskForm):
    estado = SelectField("Estado de revisión", choices=choices(APPLICATION_STATES))
    verificados = SelectMultipleField("Requisitos comprobados por el personal", coerce=int)
    observacion = TextAreaField("Observación para el postulante", filters=[trimmed], validators=[Length(max=1000)])


def find_call(call_id):
    call = db.get_or_404(Convocatoria, call_id)
    if current_user.role != Role.ADMINISTRADOR and call.estado == "Borrador":
        existing = db.session.scalar(select(Postulacion.id).where(
            Postulacion.convocatoria_id == call.id, Postulacion.usuario_id == current_user.id
        ))
        if existing is None:
            abort(404)
    return call


@bp.get("/")
@login_required
def listing():
    query = select(Convocatoria)
    if current_user.role != Role.ADMINISTRADOR:
        own = select(Postulacion.convocatoria_id).where(Postulacion.usuario_id == current_user.id)
        query = query.where((Convocatoria.estado != "Borrador") | Convocatoria.id.in_(own))
    page = db.paginate(query.order_by(Convocatoria.id.desc()), per_page=20)
    return render_template("calls.html", page=page)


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
    query = select(Postulacion).where(Postulacion.convocatoria_id == call.id)
    staff = current_user.role == Role.ADMINISTRADOR
    if not staff:
        query = query.where(Postulacion.usuario_id == current_user.id)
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
                                   nombre=name, contenido=payload, coincidencias=matches(text, call.requisitos))
                db.session.add(entry)
                db.session.flush()
                db.session.add(Notificacion(usuario_id=current_user.id, titulo="Postulación recibida",
                                            mensaje=f"Consulta la convocatoria #{call.id}.", tipo="convocatoria",
                                            clave=f"cv:{entry.id}:recibida"))
                audit("registrar_postulacion", "convocatorias", f"Postulación #{entry.id}.", current_user)
                db.session.commit()
                return redirect(url_for("recruitment.detail", call_id=call_id))
    page = db.paginate(query.order_by(Postulacion.id.desc()), per_page=20)
    return render_template("call_detail.html", call=call, page=page, form=form, staff=staff)


def find_application(application_id):
    entry = db.get_or_404(Postulacion, application_id)
    if current_user.role != Role.ADMINISTRADOR and entry.usuario_id != current_user.id:
        abort(404)
    return entry


@bp.get("/postulaciones/<int:application_id>/pdf")
@login_required
def file(application_id):
    entry = find_application(application_id)
    return download(entry.contenido, entry.nombre)


@bp.route("/postulaciones/<int:application_id>/revisar", methods=["GET", "POST"])
@admin
def review(application_id):
    if request.method == "POST":
        lock_account(current_user)
    entry = find_application(application_id)
    call = db.get_or_404(Convocatoria, entry.convocatoria_id)
    form = ApplicationReviewForm(obj=entry)
    form.verificados.choices = [SelectChoice(i, requirement) for i, requirement in enumerate(call.requisitos)]
    if form.validate_on_submit():
        note = form.observacion.data or ""
        if form.estado.data == "Observada" and not note:
            form.observacion.errors.append("Indica qué debe revisar el postulante.")
        elif (entry.estado, entry.verificados, entry.observacion) != (form.estado.data, form.verificados.data, note):
            entry.estado, entry.verificados, entry.observacion = form.estado.data, form.verificados.data, note
            event = audit("revisar_postulacion", "convocatorias", f"Postulación #{entry.id}.", current_user)
            db.session.flush()
            db.session.add(Notificacion(usuario_id=entry.usuario_id, titulo="Postulación actualizada",
                                        mensaje=f"Convocatoria #{call.id} · {entry.estado}.", tipo="convocatoria",
                                        clave=f"cv:{entry.id}:{event.id}"))
            db.session.commit()
            return redirect(url_for("recruitment.detail", call_id=call.id))
        else:
            return redirect(url_for("recruitment.detail", call_id=call.id))
    return render_template("application_review.html", form=form, entry=entry, call=call)

