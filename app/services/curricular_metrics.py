from collections import Counter
import csv
from functools import lru_cache
import json

from config import ROOT


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


@lru_cache(maxsize=1)
def evaluation_data():
    directory = ROOT / "resultados"
    with (directory / "metricas_curricular.json").open(encoding="utf-8") as source:
        metrics = json.load(source)
    counts = Counter(row["categoria"] for row in read_rows(ROOT / "data" / "fragmentos_curriculares.csv"))
    comparison = read_rows(directory / "comparacion_modelos_curriculares.csv")
    matrix = read_rows(directory / "matriz_confusion_curricular.csv")
    independent = read_rows(directory / "pruebas_independientes_curricular.csv")
    return metrics, counts, comparison, matrix, independent

