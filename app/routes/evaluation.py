import csv

from flask import Blueprint, abort, current_app, render_template, send_from_directory
from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import SelectField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import InputRequired, NumberRange

from config import ROOT
from app.extensions import db
from app.models import Role
from app.forms import Length, required, trimmed
from app.services.accounts import roles_required
from app.services.metrics import load_metrics
from app.services.curricular import MAX_FRAGMENT, CurricularUnavailable, classify, model_metadata
from app.services.curricular_metrics import evaluation_data
from app.services.prediction import FEATURES, model_info, predict
from app.services.catalog import training_catalog
from app.services.display import label
from app.routes.tramites import CountField, choices
from app.tramite_models import COMPLEXITIES, IMPACTS, TipoTramite


bp = Blueprint("evaluation", __name__, url_prefix="/admin")
admin_only = roles_required(Role.ADMINISTRADOR)
CHARTS = {
    "06_comparacion_modelos.png": "Comparación de modelos",
    "07_matriz_confusion.png": "Matriz de confusión",
    "08_importancia_caracteristicas.png": "Importancia de características",
}
CURRICULAR_CHARTS = {
    "09_distribucion_curricular.png": "Distribución de fragmentos",
    "10_comparacion_curricular.png": "Comparación de clasificadores",
    "11_matriz_confusion_curricular.png": "Matriz de confusión",
    "12_comparacion_referencia_curricular.png": "Comparación con el modelo de referencia",
}


class CurricularForm(FlaskForm):
    texto = TextAreaField("Fragmento de texto", filters=[trimmed],
                          validators=[required, Length(max=MAX_FRAGMENT)])
CASES = [
    ("Certificado municipal", "Administracion", 1, 7, 2, 2, 15, "Baja", "Bajo"),
    ("Licencia de funcionamiento", "Desarrollo Economico", 9, 15, 5, 4, 65, "Media", "Medio"),
    ("Solicitud de servicios publicos", "Servicios Municipales", 19, 10, 3, 3, 130, "Alta", "Alto"),
]


def count_field(label_text, minimum=0):
    return CountField(label_text, validators=[InputRequired("Ingresa un valor."),
                      NumberRange(min=minimum, max=9999, message=f"Usa un entero entre {minimum} y 9999.")],
                      render_kw={"inputmode": "numeric", "step": 1})


class SimulationForm(FlaskForm):
    tipo_tramite = SelectField("Tipo de trámite")
    area_responsable = SelectField("Área responsable")
    dias_transcurridos = count_field("Días transcurridos")
    plazo_maximo = count_field("Plazo de referencia", 1)
    documentos_requeridos = count_field("Documentos requeridos")
    documentos_entregados = count_field("Documentos entregados")
    carga_area = count_field("Carga del área")
    nivel_complejidad = SelectField("Complejidad", choices=choices(COMPLEXITIES))
    impacto_servicio = SelectField("Impacto", choices=choices(IMPACTS))


@bp.route("/evaluacion-modelo", methods=["GET", "POST"])
@admin_only
def model():
    form = SimulationForm()
    entries = training_catalog()
    form.tipo_tramite.choices = [SelectChoice(name, label(name)) for name in sorted(entries)]
    form.area_responsable.choices = [SelectChoice(name, label(name))
                                    for name in sorted({entry["area"] for entry in entries.values()})]
    estimate = None
    error = None
    if form.validate_on_submit():
        if entries[form.tipo_tramite.data]["area"] != form.area_responsable.data:
            form.area_responsable.errors.append("Selecciona el área que corresponde al tipo de trámite.")
        elif form.documentos_entregados.data > form.documentos_requeridos.data:
            form.documentos_entregados.errors.append("La cantidad entregada supera la requerida.")
        else:
            try:
                estimate = predict({name: getattr(form, name).data for name in FEATURES})
            except Exception:
                current_app.logger.exception("El simulador no pudo ejecutar el modelo.")
                error = "No se pudo calcular el escenario. Comprueba el modelo y sus dependencias."
    path = ROOT / "resultados" / "importancia_caracteristicas.csv"
    importance = []
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as source:
            importance = list(csv.DictReader(source))
    return render_template("index.html", metrics=load_metrics(), info=model_info(),
                           importance=importance, charts=CHARTS, form=form, estimate=estimate, error=error,
                           cases=[dict(zip(FEATURES, values, strict=True)) for values in CASES])


@bp.get("/evaluacion-modelo/graficos/<filename>")
@admin_only
def chart(filename):
    if filename not in CHARTS and filename not in CURRICULAR_CHARTS:
        abort(404)
    return send_from_directory(ROOT / "resultados", filename)


@bp.route("/evaluacion-modelo/curricular", methods=["GET", "POST"])
@admin_only
def curricular():
    form = CurricularForm()
    result = error = data = info = None
    try:
        data = evaluation_data()
        info = model_metadata()
    except (OSError, ValueError, KeyError):
        error = "No se pudo consultar toda la evaluación curricular exportada."
    if form.validate_on_submit():
        try:
            result = classify([form.texto.data])[0]
        except CurricularUnavailable as exc:
            error = str(exc)
    return render_template("curricular_evaluation.html", form=form, data=data, info=info,
                           charts=CURRICULAR_CHARTS, result=result, error=error)


@bp.get("/catalogo")
@admin_only
def catalog():
    types = db.session.scalars(select(TipoTramite).order_by(TipoTramite.nombre)).all()
    return render_template("catalog.html", types=types)

