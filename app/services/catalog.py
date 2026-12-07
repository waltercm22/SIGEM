import json
from functools import lru_cache

from config import ROOT


@lru_cache(maxsize=1)
def training_catalog():
    with (ROOT / "data" / "catalogo_tramites.json").open(encoding="utf-8") as source:
        return json.load(source)

