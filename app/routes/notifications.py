from flask import Blueprint, abort, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_, select, update

from app.extensions import db
from app.completion_models import Postulacion
from app.models import Role
from app.services.accounts import lock_account
from app.tramite_models import Notificacion, Tramite


bp = Blueprint("notifications", __name__, url_prefix="/notificaciones")


def owned():
    conditions = [Notificacion.usuario_id == current_user.id]
    if current_user.role == Role.CIUDADANO:
        conditions.append(Notificacion.tipo != "prioridad")
    if current_user.role != Role.ADMINISTRADOR:
        if current_user.role == Role.TRABAJADOR:
            expediente = Tramite.area_id == current_user.area_id
            postulacion = Postulacion.workflow.has(asignado_id=current_user.id)
        else:
            expediente = Tramite.ciudadano_id == current_user.id
            postulacion = Postulacion.usuario_id == current_user.id
        conditions.extend((
            or_(Notificacion.tramite_id.is_(None), Notificacion.tramite_id.in_(select(Tramite.id).where(expediente))),
            or_(Notificacion.postulacion_id.is_(None), Notificacion.postulacion_id.in_(select(Postulacion.id).where(postulacion))),
        ))
    return conditions


@bp.get("/")
@login_required
def inbox():
    page = db.paginate(select(Notificacion).where(*owned())
                       .order_by(Notificacion.id.desc()), per_page=20)
    return render_template("notifications.html", page=page)


@bp.get("/contador")
@login_required
def count():
    return {"pendientes": unread_count()}


def unread_count():
    return db.session.scalar(select(func.count(Notificacion.id)).where(
        *owned(), Notificacion.leida.is_(False)
    ))


@bp.post("/<int:item_id>/leer")
@login_required
def read(item_id):
    lock_account(current_user)
    item = db.session.scalar(select(Notificacion).where(*owned(), Notificacion.id == item_id))
    if item is None:
        abort(404)
    item.leida = True
    db.session.commit()
    return redirect(url_for("notifications.inbox"))


@bp.post("/leer-todas")
@login_required
def read_all():
    lock_account(current_user)
    db.session.execute(update(Notificacion).where(*owned(), Notificacion.leida.is_(False)).values(leida=True))
    db.session.commit()
    return redirect(url_for("notifications.inbox"))

