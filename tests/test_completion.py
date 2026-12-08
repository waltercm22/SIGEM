from datetime import timedelta
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

import pytest
from pypdf import PdfReader
from sqlalchemy import func, select, text

from app.completion_models import Convocatoria, Documento, Postulacion, Satisfaccion
from app.extensions import db
from app.models import utc_now
from app.services.demo_extras import demo_pdf
from app.tramite_models import Prediccion, TipoTramite, Tramite
from test_accounts import app, create_worker, post, ready, sign_in
from test_tramites import citizen, submit


def attachment(content, name="prueba.pdf"):
    return BytesIO(content), name


def test_documents_download_review_unique_requirements_and_foreign_access(ready):
    admin = ready.test_client()
    sign_in(admin)
    visitor = citizen(ready, "pruebadoc", "doc@example.test")
    other = citizen(ready, "pruebaotro", "otro@example.test")
    with ready.app_context():
        kind_id = db.session.scalar(select(TipoTramite.id).limit(1))
    item_id = submit(visitor, kind_id)
    base = f"/tramites/{item_id}/documentos"
    assert other.get(base).status_code == 404
    rejected = post(visitor, f"{base}/subir", {"requisito": 1, "archivo": attachment(b"texto")})
    assert "no corresponde" in rejected.get_data(as_text=True)
    large = post(visitor, f"{base}/subir", {
        "requisito": 1, "archivo": attachment(b"%PDF-" + b" " * (10 * 1024 * 1024)),
    })
    assert "límite de 10 MB" in large.get_data(as_text=True)
    first = demo_pdf("documento uno")
    assert post(visitor, f"{base}/subir", {"requisito": 1, "archivo": attachment(first)}).status_code == 302
    duplicate = post(visitor, f"{base}/subir", {"requisito": 2, "archivo": attachment(first)})
    assert "ya está asociado" in duplicate.get_data(as_text=True)
    assert post(visitor, f"{base}/subir", {"requisito": 1, "archivo": attachment(demo_pdf("otra versión"))}).status_code == 302
    with ready.app_context():
        ids = db.session.scalars(select(Documento.id).order_by(Documento.id)).all()
    assert visitor.get(base).status_code == 200
    assert visitor.get(f"{base}/{ids[0]}/pdf").data == first
    assert other.get(f"{base}/{ids[0]}/pdf").status_code == 404
    assert visitor.get(f"{base}/{ids[0]}/revisar").status_code == 403
    for doc_id in ids:
        assert post(admin, f"{base}/{doc_id}/revisar", {"estado": "Validado"}).status_code == 302
    assert post(admin, f"/tramites/{item_id}/evaluacion", {
        "documentos_entregados": 4, "nivel_complejidad": "Media", "impacto_servicio": "Medio",
    }).status_code == 302
    with ready.app_context():
        assert db.session.get(Tramite, item_id).documentos_entregados == 1
        last = db.session.scalar(select(Prediccion).order_by(Prediccion.id.desc()).limit(1))
        assert last.caracteristicas["documentos_entregados"] == 1
    assert post(admin, f"{base}/{ids[0]}/revisar", {
        "estado": "Observado", "observacion": "Revisa este requisito ficticio.",
    }).status_code == 302
    assert "Documento observado" in visitor.get("/notificaciones/").get_data(as_text=True)


def test_recruitment_human_checklist_and_curriculum_permissions(ready):
    admin = ready.test_client()
    sign_in(admin)
    visitor = citizen(ready, "pruebacv", "cv@example.test")
    other = citizen(ready, "otra", "otra@example.test")
    today = utc_now().date()
    payload = {"titulo": "Convocatoria de prueba", "descripcion": "Ejemplo ficticio",
               "requisitos": "Gestión documental\nHojas de cálculo", "inicio": today.isoformat(),
               "cierre": (today + timedelta(days=2)).isoformat(), "estado": "Publicada"}
    result = post(admin, "/convocatorias/nueva", payload)
    assert result.status_code == 302, result.get_data(as_text=True)
    cv = demo_pdf("Experiencia en gestion documental")
    assert post(visitor, result.location, {"archivo": attachment(cv)}).status_code == 302
    assert "Presentado" in visitor.get(result.location).get_data(as_text=True)
    assert "Presentado" not in other.get(result.location).get_data(as_text=True)
    with ready.app_context():
        entry = db.session.scalar(select(Postulacion))
        app_id = entry.id
        assert entry.coincidencias == [True, False] and entry.verificados == []
    path = f"/convocatorias/postulaciones/{app_id}"
    assert other.get(f"{path}/pdf").status_code == 404
    assert visitor.get(f"{path}/pdf").data == cv
    assert visitor.get(f"{path}/ver-pdf").headers["Content-Disposition"].startswith("inline;")
    assert visitor.get(f"{path}/revisar").status_code == 403
    assert "Coincidencia textual" in admin.get(f"{path}/revisar").get_data(as_text=True)
    worker_id, _ = create_worker(ready, admin)
    worker = ready.test_client()
    sign_in(worker, "operador@example.test")
    assert 'href="/convocatorias/postulaciones"' not in worker.get("/panel/trabajador").get_data(as_text=True)
    assert worker.get(f"{path}/pdf").status_code == 404
    analysis_action = {"accion": "analizar_curriculo"}
    assert post(worker, f"{path}/revisar", analysis_action, "/perfil/").status_code == 404
    assert post(visitor, f"{path}/revisar", analysis_action, "/perfil/").status_code == 403
    assert post(admin, f"{path}/asignar", {"asignado_id": worker_id}).status_code == 302
    assert "Revisión de postulación asignada" in worker.get("/notificaciones/").get_data(as_text=True)
    assert worker.get(f"{path}/pdf").status_code == 200
    analyzed = post(worker, f"{path}/revisar", {**analysis_action, "estado": "Revisión finalizada"})
    assert "Experiencia en gestion documental" in analyzed.get_data(as_text=True)
    assert admin.post(f"{path}/revisar", data=analysis_action).status_code == 400
    with ready.app_context():
        entry = db.session.get(Postulacion, app_id)
        assert entry.status == "Presentado" and not entry.verificados
    assert post(worker, f"{path}/revisar", {
        "estado": "Observado", "observacion": "Adjunta el documento de hojas de cálculo.",
    }).status_code == 302
    assert "Adjunta el documento" in visitor.get(path).get_data(as_text=True)
    assert post(visitor, path, {"archivo": attachment(demo_pdf("Gestion documental y hojas de calculo"))}).status_code == 302
    assert "Subsanado" in visitor.get("/convocatorias/postulaciones").get_data(as_text=True)
    updated = post(admin, f"{path}/revisar", analysis_action).get_data(as_text=True)
    assert "Gestion documental y hojas de calculo" in updated
    assert "Experiencia en gestion documental" not in updated
    assert post(worker, f"{path}/revisar", {
        "estado": "Revisión finalizada", "verificados": ["0"], "observacion": "Revisado por el personal.",
    }).status_code == 302
    history = visitor.get(path).get_data(as_text=True)
    assert "Revisión finalizada" in history and "Actualización de currículo" in history
    assert "Postulación actualizada" in visitor.get("/notificaciones/").get_data(as_text=True)
    assert post(visitor, result.location, {"archivo": attachment(cv)}, "/perfil/").status_code == 409


def pdf_text(response):
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    return " ".join(page.extract_text() for page in PdfReader(BytesIO(response.data)).pages)


def test_reports_satisfaction_and_audit_scope(ready):
    admin = ready.test_client()
    sign_in(admin)
    owner = citizen(ready, "valoracion", "valoracion@example.test")
    other = citizen(ready, "sinpermiso", "sinpermiso@example.test")
    with ready.app_context():
        kind_id = db.session.scalar(select(TipoTramite.id).limit(1))
    item_id = submit(owner, kind_id)
    assert other.get(f"/reportes/tramites/{item_id}.pdf").status_code == 404
    assert owner.get("/reportes/modelo.pdf").status_code == 403
    assert "82.40%" in pdf_text(admin.get("/reportes/modelo.pdf"))
    assert "Página 1" in pdf_text(owner.get(f"/reportes/tramites/{item_id}.pdf"))
    assert "Solicitud ficticia" not in pdf_text(admin.get("/reportes/tramites.pdf?estado=Resuelto"))
    assert "Solicitud ficticia" in pdf_text(admin.get("/reportes/tramites.pdf?estado=Registrado"))
    assert "Solicitud ficticia" not in pdf_text(other.get("/reportes/tramites.pdf"))
    feedback = f"/tramites/{item_id}/satisfaccion"
    assert owner.get(feedback).status_code == 409
    for state in ("En revisión", "En proceso", "Resuelto"):
        assert post(admin, f"/tramites/{item_id}/estado", {
            "estado": state, "observacion": "Observación ficticia.",
        }).status_code == 302
    assert "Calificar atención" in owner.get("/tramites/").get_data(as_text=True)
    assert "Muy satisfecho" in owner.get(feedback).get_data(as_text=True)
    assert post(owner, feedback, {"valoracion": 5, "comentario": "Atención ficticia."}).status_code == 302
    assert "5 de 5 estrellas" in owner.get("/tramites/").get_data(as_text=True)
    assert post(owner, feedback, {"valoracion": 1}, "/perfil/").status_code == 302
    assert "Atención ficticia." in admin.get("/admin/satisfaccion").get_data(as_text=True)
    assert owner.get("/admin/satisfaccion").status_code == 403
    assert owner.get("/admin/auditoria").status_code == 403
    log = admin.get("/admin/auditoria?accion=registrar_satisfaccion&usuario=valoracion").get_data(as_text=True)
    assert "registrar satisfaccion" in log and "Atención ficticia." not in log and "Prueba-local" not in log
    with ready.app_context():
        assert db.session.scalars(select(Satisfaccion.valoracion)).all() == [5]


def test_additive_upgrade_preserves_previous_tables(app):
    legacy = ("areas", "login_attempts", "users", "auditoria", "tipos_tramite",
              "tramites", "predicciones", "historial_tramites", "notificaciones")
    with app.app_context():
        db.metadata.create_all(db.engine, tables=[db.metadata.tables[name] for name in legacy])
    runner = app.test_cli_runner()
    for _ in range(2):
        result = runner.invoke(args=["init-db"])
        assert result.exit_code == 0, (result.output, result.exception)
    with app.app_context():
        assert db.session.scalar(text("SELECT count(*) FROM tipos_tramite")) == 8
        assert db.session.scalar(select(Convocatoria.id)) is None
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()


def test_portable_archive_excludes_local_data(tmp_path):
    executable = shutil.which("powershell")
    if executable is None:
        pytest.skip("La exportación se verifica con PowerShell en Windows")
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / "SIGEM portable.zip"
    result = subprocess.run([executable, "-NoProfile", "-File", str(root / "EXPORTAR_PROYECTO.ps1"),
                             "-Destino", str(output)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    with ZipFile(output) as archive:
        names = set(archive.namelist())
    assert {".env.example", "INSTALAR.bat", "INICIAR.bat", "PREPARAR_OFFLINE.bat",
            "modelos/modelo_prioridad.joblib", "app/templates/documents.html",
            "app/static/img/escudo-yau.svg", "app/static/img/escudo-yau.png",
            "modelos/modelo_curricular.joblib", "data/fragmentos_curriculares.csv",
            "resultados/metricas_curricular.json", "resultados/11_matriz_confusion_curricular.png"} <= names
    assert not any(name == ".env" or name.startswith((".venv/", ".git/", "instance/")) for name in names)


def test_demo_adds_related_examples_and_runs_idempotently(ready):
    runner = ready.test_cli_runner()
    first = runner.invoke(args=["generar-demo"], input="Ficticia-de-prueba-123\nFicticia-de-prueba-123\n")
    assert first.exit_code == 0, (first.output, first.exception)
    with ready.app_context():
        tables = (Tramite, Documento, Convocatoria, Postulacion, Satisfaccion)
        before = [db.session.scalar(select(func.count()).select_from(table)) for table in tables]
    assert before[0] == 40 and before[1] >= 4 and before[2:] == [1, 2, 4]
    result = runner.invoke(args=["generar-demo"])
    assert result.exit_code == 0, (result.output, result.exception)
    with ready.app_context():
        after = [db.session.scalar(select(func.count()).select_from(table)) for table in tables]
    assert after == before

