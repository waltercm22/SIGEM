from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired
from sqlalchemy import distinct, func, select
from wtforms import SelectField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import Length

from app.completion_models import DOC_STATES, Documento
from app.extensions import db
from app.forms import trimmed
from app.models import Role
from app.routes.tramites import choices, find_item, staff
from app.services.accounts import lock_account, roles_required
from app.services.pdf_files import download, read_upload
from app.services.tramites import evaluate, notify, record


bp = Blueprint("documents", __name__, url_prefix="/tramites")


class UploadForm(FlaskForm):
    requisito = SelectField("Requisito del expediente", coerce=int)
    archivo = FileField("Documento PDF", validators=[FileRequired("Selecciona un PDF.")],
                        render_kw={"accept": ".pdf,application/pdf"})


class ReviewForm(FlaskForm):
    estado = SelectField("Resultado de revisión", choices=choices(DOC_STATES))
    observacion = TextAreaField("Observación visible para el ciudadano", filters=[trimmed],
                                validators=[Length(max=1000)])


def list_url(item_id):
    return url_for("documents.listing", item_id=item_id)


def sync_requirements(item):
    count = db.session.scalar(select(func.count(distinct(Documento.requisito))).where(
        Documento.tramite_id == item.id, Documento.estado == "Validado"
    ))
    if count != item.documentos_entregados:
        item.documentos_entregados = count
        evaluate(item, "Revisión documental", current_user)


@bp.get("/<int:item_id>/documentos")
@login_required
def listing(item_id):
    item = find_item(item_id)
    rows = db.session.scalars(select(Documento).where(Documento.tramite_id == item.id)
                              .order_by(Documento.requisito, Documento.id.desc())).all()
    return render_template("documents.html", item=item, rows=rows)


@bp.route("/<int:item_id>/documentos/subir", methods=["GET", "POST"])
@roles_required(Role.CIUDADANO)
def upload(item_id):
    item = find_item(item_id)
    if item.estado == "Resuelto" or not item.documentos_requeridos:
        abort(409)
    form = UploadForm()
    form.requisito.choices = [SelectChoice(n, f"Requisito {n}") for n in range(1, item.documentos_requeridos + 1)]
    if form.validate_on_submit():
        try:
            name, payload, digest, _ = read_upload(form.archivo.data)
        except ValueError as error:
            form.archivo.errors.append(str(error))
        else:
            lock_account(current_user)
            db.session.refresh(item)
            if item.estado == "Resuelto":
                abort(409)
            duplicate = db.session.scalar(select(Documento.id).where(
                Documento.tramite_id == item.id, Documento.huella == digest
            ).limit(1))
            if duplicate is not None:
                form.archivo.errors.append("Ese PDF ya está asociado al expediente.")
            else:
                db.session.add(Documento(tramite_id=item.id, usuario_id=current_user.id,
                                         requisito=form.requisito.data, nombre=name, huella=digest,
                                         contenido=payload))
                record(item, current_user, "cargar_documento", public=True)
                sync_requirements(item)
                db.session.commit()
                flash("PDF registrado y pendiente de revisión.", "success")
                return redirect(list_url(item_id))
    return render_template("form_page.html", form=form, title="Cargar documento PDF",
                           back=list_url(item_id), multipart=True)


def document(item_id, doc_id):
    item = find_item(item_id)
    row = db.session.scalar(select(Documento).where(Documento.id == doc_id, Documento.tramite_id == item.id))
    if row is None:
        abort(404)
    return item, row


@bp.get("/<int:item_id>/documentos/<int:doc_id>/pdf")
@login_required
def file(item_id, doc_id):
    _, row = document(item_id, doc_id)
    return download(row.contenido, row.nombre)


@bp.route("/<int:item_id>/documentos/<int:doc_id>/revisar", methods=["GET", "POST"])
@staff
def review(item_id, doc_id):
    if request.method == "POST":
        lock_account(current_user)
    item, row = document(item_id, doc_id)
    if item.estado == "Resuelto":
        abort(409)
    form = ReviewForm(obj=row)
    if form.validate_on_submit():
        note = form.observacion.data or ""
        if form.estado.data == "Observado" and not note:
            form.observacion.errors.append("Explica qué debe subsanar el ciudadano.")
        elif (row.estado, row.observacion) != (form.estado.data, note):
            row.estado, row.observacion = form.estado.data, note
            sync_requirements(item)
            event = record(item, current_user, "revisar_documento",
                           f"Requisito {row.requisito} · {row.estado}. {note}", public=True)
            db.session.flush()
            if row.estado != "Pendiente":
                notify(item, item.ciudadano_id, "documento", f"Documento {row.estado.lower()}",
                       f"{item.codigo_expediente} · requisito {row.requisito}.", f"documento:{event.id}")
            db.session.commit()
            flash("Revisión registrada.", "success")
            return redirect(list_url(item_id))
        else:
            return redirect(list_url(item_id))
    return render_template("form_page.html", form=form, title="Revisar documento", back=list_url(item_id))

