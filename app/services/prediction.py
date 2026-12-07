import json
import math
import warnings
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from importlib.metadata import version
from threading import Lock

from config import ROOT
from app.models import utc_now
from app.tramite_models import COMPLEXITIES, IMPACTS, PRIORITIES
from .catalog import training_catalog


FEATURES = (
    "tipo_tramite", "area_responsable", "dias_transcurridos", "plazo_maximo",
    "documentos_requeridos", "documentos_entregados", "carga_area",
    "nivel_complejidad", "impacto_servicio",
)
_load_lock = Lock()


@dataclass(frozen=True)
class Estimate:
    prioridad_recomendada: str
    probabilidad_estimada: float
    probabilidades: dict
    fecha_prediccion: datetime
    version_modelo: str
    caracteristicas: dict


@lru_cache(maxsize=1)
def model_info():
    with (ROOT / "modelos" / "informacion_modelo.json").open(encoding="utf-8") as source:
        return json.load(source)


@lru_cache(maxsize=1)
def _load_pipeline():
    info = model_info()
    for library, expected in info["dependencias"].items():
        if version(library) != expected:
            raise ValueError(f"Versión incompatible de {library}")
    import joblib
    from sklearn.exceptions import InconsistentVersionWarning

    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        pipeline = joblib.load(ROOT / "modelos" / "modelo_prioridad.joblib")
    if tuple(pipeline.feature_names_in_) != FEATURES or set(pipeline.classes_) != set(PRIORITIES):
        raise ValueError("El pipeline no coincide con el contrato de SIGEM")
    return pipeline


def load_pipeline():
    with _load_lock:
        return _load_pipeline()


def predict(features):
    from pandas import DataFrame

    entry = training_catalog().get(features["tipo_tramite"])
    if (not entry or entry["area"] != features["area_responsable"]
            or features["nivel_complejidad"] not in COMPLEXITIES
            or features["impacto_servicio"] not in IMPACTS):
        raise ValueError("Categoría fuera del catálogo de entrenamiento")
    pipeline = load_pipeline()
    frame = DataFrame([features], columns=FEATURES)
    priority = str(pipeline.predict(frame)[0])
    probabilities = {str(label): float(value) for label, value in
                     zip(pipeline.classes_, pipeline.predict_proba(frame)[0], strict=True)}
    if (priority not in probabilities or not all(0 <= p <= 1 for p in probabilities.values())
            or not math.isclose(sum(probabilities.values()), 1, abs_tol=1e-8)):
        raise ValueError("Probabilidades inválidas")
    return Estimate(priority, probabilities[priority], probabilities, utc_now(),
                    model_info()["version_modelo"], features)

