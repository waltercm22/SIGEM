from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import version
from io import BytesIO
import json
from threading import Lock
from textwrap import wrap
import warnings

from pypdf import PdfReader

from config import ROOT
from .pdf_files import MAX_PDF, iter_pdf_text


MAX_PAGES = 20
MAX_TEXT = 24000
MAX_FRAGMENTS = 60
MAX_FRAGMENT = 800
_pipeline_lock = Lock()


class CurricularUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Classification:
    text: str
    category: str
    confidence: float
    probabilities: dict[str, float]
    low_confidence: bool
    non_curricular: bool


@dataclass(frozen=True)
class DocumentAnalysis:
    status: str
    messages: list[str]
    fragments: list[Classification]
    counts: dict[str, int]
    threshold: float | None = None


@lru_cache(maxsize=1)
def model_metadata():
    path = ROOT / "modelos" / "informacion_modelo_curricular.json"
    with path.open(encoding="utf-8") as source:
        return json.load(source)


@lru_cache(maxsize=1)
def _load_pipeline():
    import joblib
    from sklearn.exceptions import InconsistentVersionWarning
    from sklearn.naive_bayes import ComplementNB

    info = model_metadata()
    for package, expected in info["versiones"].items():
        if package != "python" and version(package) != expected:
            raise ValueError("Dependencias curriculares incompatibles")
    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        pipeline = joblib.load(ROOT / "modelos" / "modelo_curricular.joblib")
    if (list(pipeline.named_steps) != ["tfidf", "clasificador"]
            or not isinstance(pipeline.named_steps["clasificador"], ComplementNB)
            or set(pipeline.classes_) != set(info["categorias"])):
        raise ValueError("El Pipeline curricular no coincide con su ficha técnica")
    return pipeline


def load_pipeline():
    try:
        with _pipeline_lock:
            return _load_pipeline()
    except Exception:
        raise CurricularUnavailable("El modelo curricular no está disponible.") from None


def classify(texts):
    clean = [text.strip() for text in texts if text.strip()]
    if not clean:
        return []
    if len(clean) > MAX_FRAGMENTS or any(len(text) > MAX_FRAGMENT for text in clean):
        raise ValueError("Los fragmentos superan los límites de análisis.")
    pipeline = load_pipeline()
    info = model_metadata()
    try:
        classes = [str(category) for category in pipeline.classes_]
        predictions = pipeline.predict(clean)
        probabilities = pipeline.predict_proba(clean)
        results = []
        for text, prediction, values in zip(clean, predictions, probabilities, strict=True):
            scores = dict(zip(classes, map(float, values), strict=True))
            category = str(prediction)
            confidence = scores[category]
            results.append(Classification(text, category, confidence, scores,
                                          confidence < info["umbral_revision_manual"],
                                          category == info["categoria_no_curricular"]))
        return results
    except Exception:
        raise CurricularUnavailable("No se pudo clasificar el texto.") from None


def extract_fragments(payload):
    messages = []
    if len(payload) > MAX_PDF:
        return [], ["El PDF supera el límite permitido de 10 MB."]
    try:
        reader = PdfReader(BytesIO(payload), strict=True)
        if reader.is_encrypted:
            return [], ["El PDF está protegido. Revísalo manualmente."]
        pages = reader.pages
        pieces = []
        remaining = MAX_TEXT
        limited = len(pages) > MAX_PAGES
        for index, text in enumerate(iter_pdf_text(pages, MAX_PAGES)):
            if len(text) > remaining:
                limited = True
            pieces.append(text[:remaining])
            remaining -= min(len(text), remaining)
            if remaining == 0:
                limited |= index + 1 < len(pages)
                break
    except Exception:
        return [], ["El PDF está dañado o su texto no se pudo leer. Consulta el archivo original."]
    if not any(text.strip() for text in pieces):
        return [], ["El PDF no tiene texto extraíble. Puede ser un escaneo; revisa el original."]

    unique = {}
    for page in pieces:
        for line in page.splitlines():
            for fragment in wrap(" ".join(line.split()), width=MAX_FRAGMENT, break_on_hyphens=False):
                if sum(any(character.isalpha() for character in word) for word in fragment.split()) >= 3:
                    unique.setdefault(fragment.casefold(), fragment)
    if limited or len(unique) > MAX_FRAGMENTS:
        messages.append("El análisis es parcial porque se alcanzó un límite de páginas, texto o fragmentos.")
    return list(unique.values())[:MAX_FRAGMENTS], messages


def analyze_pdf(payload):
    fragments, messages = extract_fragments(payload)
    if not fragments:
        return DocumentAnalysis("Revisión documental necesaria",
                                messages or ["El documento contiene demasiado poco texto para el análisis."], [], {})
    try:
        results = classify(fragments)
    except CurricularUnavailable:
        messages.append("El modelo curricular no está disponible. Puedes continuar la revisión manual.")
        return DocumentAnalysis("Análisis no disponible", messages, [], {})

    counts = dict.fromkeys(results[0].probabilities, 0)
    counts.update(Counter(result.category for result in results))
    if len(results) < 3:
        messages.append("Se encontraron pocos fragmentos. La información puede ser insuficiente.")
    if any(result.non_curricular for result in results):
        messages.append("Algunos fragmentos parecen ajenos al contexto curricular. Revisa el documento completo.")
    if any(result.low_confidence for result in results):
        messages.append("Hay fragmentos por debajo del umbral orientativo de confianza.")
    return DocumentAnalysis("Revisión documental sugerida" if messages else "Análisis textual disponible",
                            messages, results, counts, model_metadata()["umbral_revision_manual"])

