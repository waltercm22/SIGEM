import csv

from flask import Blueprint, abort, render_template, send_from_directory
from sqlalchemy import select

from config import ROOT
from app.extensions import db
from app.models import Role
from app.services.accounts import roles_required
from app.services.metrics import load_metrics
from app.services.prediction import model_info
from app.tramite_models import TipoTramite


bp = Blueprint("evaluation", __name__, url_prefix="/admin")
admin_only = roles_required(Role.ADMINISTRADOR)
CHARTS = {
    "06_comparacion_modelos.png": "Comparación de modelos",
    "07_matriz_confusion.png": "Matriz de confusión",
    "08_importancia_caracteristicas.png": "Importancia de características",
}


@bp.get("/evaluacion-modelo")
@admin_only
def model():
    path = ROOT / "resultados" / "importancia_caracteristicas.csv"
    importance = []
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as source:
            importance = list(csv.DictReader(source))
    return render_template("index.html", metrics=load_metrics(), info=model_info(),
                           importance=importance, charts=CHARTS)


@bp.get("/evaluacion-modelo/graficos/<filename>")
@admin_only
def chart(filename):
    if filename not in CHARTS:
        abort(404)
    return send_from_directory(ROOT / "resultados", filename)


@bp.get("/catalogo")
@admin_only
def catalog():
    types = db.session.scalars(select(TipoTramite).order_by(TipoTramite.nombre)).all()
    return render_template("catalog.html", types=types)

