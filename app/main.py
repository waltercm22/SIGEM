from flask import Blueprint, current_app, redirect, url_for
from flask_login import current_user
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .extensions import db
from .models import Role


bp = Blueprint("main", __name__)

PENDING_MODULES = (
    "Gestión documental",
    "Reportes",
    "Convocatorias y currículos",
    "Comentarios",
)


@bp.get("/")
def home():
    return panel_redirect() if current_user.is_authenticated else redirect(url_for("auth.sign_in"))


def panel_redirect():
    return redirect(url_for({
        Role.ADMINISTRADOR: "panel.administrator",
        Role.TRABAJADOR: "panel.worker",
        Role.CIUDADANO: "panel.citizen",
    }[current_user.role]))


@bp.get("/health")
def health():
    try:
        with db.engine.connect() as connection:
            connection.execute(text("PRAGMA user_version")).scalar_one()
    except SQLAlchemyError:
        current_app.logger.exception("Error al comprobar la base de datos")
        return {"status": "unavailable"}, 503
    return {"status": "ok"}
