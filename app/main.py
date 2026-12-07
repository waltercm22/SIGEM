from flask import Blueprint, current_app, render_template
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .extensions import db
from .services.metrics import load_metrics


bp = Blueprint("main", __name__)

PENDING_MODULES = (
    "Usuarios y acceso",
    "Trámites y seguimiento",
    "Gestión documental",
    "Recomendaciones de prioridad",
    "Notificaciones",
    "Panel administrativo y reportes",
    "Convocatorias y currículos",
    "Comentarios y auditoría",
)


@bp.get("/")
def home():
    return render_template("index.html", modules=PENDING_MODULES, metrics=load_metrics())


@bp.get("/health")
def health():
    try:
        with db.engine.connect() as connection:
            connection.execute(text("PRAGMA user_version")).scalar_one()
    except SQLAlchemyError:
        current_app.logger.exception("Error al comprobar la base de datos")
        return {"status": "unavailable"}, 503
    return {"status": "ok"}
