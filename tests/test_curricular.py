from io import BytesIO

import pytest
from pypdf import PdfWriter
from reportlab.pdfgen import canvas
from sqlalchemy import func, select

from config import ROOT
from app.extensions import db
from app.services import curricular
from app.services.curricular_metrics import read_rows
from app.tramite_models import Prediccion
from test_accounts import app, post, ready, sign_in
from test_tramites import citizen


def pdf(*lines):
    target = BytesIO()
    doc = canvas.Canvas(target)
    text = doc.beginText(30, 790)
    for line in lines:
        text.textLine(line)
    doc.drawText(text)
    doc.showPage()
    doc.save()
    return target.getvalue()


def test_curricular_pipeline_reproduces_export():
    rows = read_rows(ROOT / "resultados" / "predicciones_curricular.csv")
    pipeline = curricular.load_pipeline()
    assert curricular.load_pipeline() is pipeline
    assert list(pipeline.named_steps) == ["tfidf", "clasificador"]
    assert len(pipeline.classes_) == 6
    classified = []
    for start in range(0, len(rows), curricular.MAX_FRAGMENTS):
        classified.extend(curricular.classify([row["fragmento"] for row in rows[start:start + curricular.MAX_FRAGMENTS]]))
    assert {item.category for item in classified} == set(pipeline.classes_)
    for row, result in zip(rows, classified, strict=True):
        assert result.category == row["prediccion"]
        assert result.confidence == pytest.approx(float(row["confianza_estimada"]))
        assert sum(result.probabilities.values()) == pytest.approx(1)


def test_pdf_analysis_and_document_checks():
    rows = read_rows(ROOT / "resultados" / "predicciones_curricular.csv")
    unrelated = next(row["fragmento"] for row in rows if row["prediccion"] == "Contenido no curricular")
    degree = next(row["fragmento"] for row in rows if row["prediccion"] == "Formación académica")
    result = curricular.analyze_pdf(pdf(degree, unrelated, degree, " "))
    assert len(result.fragments) == 2 and result.counts["Contenido no curricular"] == 1
    assert any("insuficiente" in note for note in result.messages)
    assert curricular.classify(["", "  "]) == []
    assert any("escaneo" in note for note in curricular.analyze_pdf(pdf()).messages)
    assert any("dañado" in note for note in curricular.analyze_pdf(b"%PDF-invalid").messages)
    target = BytesIO()
    encrypted = PdfWriter()
    encrypted.add_blank_page(200, 200)
    encrypted.encrypt("prueba")
    encrypted.write(target)
    assert any("protegido" in note for note in curricular.analyze_pdf(target.getvalue()).messages)
    writer = PdfWriter()
    for _ in range(curricular.MAX_PAGES + 1):
        writer.add_blank_page(200, 200)
    long_doc = BytesIO()
    writer.write(long_doc)
    assert curricular.analyze_pdf(long_doc.getvalue()).fragments == []
    lines = [f"Experiencia en gestión documental del expediente {i}" for i in range(curricular.MAX_FRAGMENTS + 3)]
    bounded, notes = curricular.extract_fragments(pdf(*lines))
    assert len(bounded) == curricular.MAX_FRAGMENTS and "parcial" in notes[0]


def test_model_unavailable_does_not_abort_document_review(monkeypatch):
    def missing():
        raise FileNotFoundError("ruta privada de prueba")
    monkeypatch.setattr(curricular, "_load_pipeline", missing)
    result = curricular.analyze_pdf(pdf("Experiencia profesional gestionando solicitudes municipales"))
    assert result.status == "Análisis no disponible"
    assert "ruta privada" not in " ".join(result.messages)
    assert not result.fragments


def test_curricular_simulator_admin_only(ready):
    admin = ready.test_client()
    sign_in(admin)
    path = "/admin/evaluacion-modelo/curricular"
    page = admin.get(path).get_data(as_text=True)
    assert "96,67 %" in page and "10 aciertos de 12" in page
    assert admin.get("/admin/evaluacion-modelo/graficos/09_distribucion_curricular.png").status_code == 200
    text = read_rows(ROOT / "resultados" / "predicciones_curricular.csv")[0]["fragmento"]
    expected = curricular.classify([text])[0]
    result = post(admin, path, {"texto": text}).get_data(as_text=True)
    assert expected.category in result and "confianza estimada" in result
    assert admin.post(path, data={"texto": text}).status_code == 400
    visitor = citizen(ready, "curriculo", "curricular@example.test")
    assert visitor.get(path).status_code == 403
    assert admin.get("/admin/evaluacion-modelo").status_code == 200
    with ready.app_context():
        assert db.session.scalar(select(func.count(Prediccion.id))) == 0

