import json

from config import ROOT


def load_metrics():
    with (ROOT / "resultados" / "metricas.json").open(encoding="utf-8") as source:
        return json.load(source)
