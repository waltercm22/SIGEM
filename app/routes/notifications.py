from flask import Blueprint, abort, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app.extensions import db
from app.services.accounts import lock_account
from app.tramite_models import Notificacion


bp = Blueprint("notifications", __name__, url_prefix="/notificaciones")


def owned():
    return Notificacion.usuario_id == current_user.id


@bp.get("/")
@login_required
def inbox():
    page = db.paginate(select(Notificacion).where(owned())
                       .order_by(Notificacion.id.desc()), per_page=20)
    return render_template("notifications.html", page=page)


@bp.get("/contador")
@login_required
def count():
    unread = db.session.scalar(select(func.count(Notificacion.id)).where(
        owned(), Notificacion.leida.is_(False)
    ))
    return {"pendientes": unread}


@bp.post("/<int:item_id>/leer")
@login_required
def read(item_id):
    lock_account(current_user)
    item = db.session.scalar(select(Notificacion).where(owned(), Notificacion.id == item_id))
    if item is None:
        abort(404)
    item.leida = True
    db.session.commit()
    return redirect(url_for("notifications.inbox"))

