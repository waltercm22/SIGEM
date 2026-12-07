from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.extensions import db
from app.models import User, utc_now
from app.services.dashboard import dashboard
from app.services.prediction import FEATURES, predict
from app.services.tramites import features_for
from app.tramite_models import HistorialTramite, Notificacion, Prediccion, TipoTramite, Tramite
from test_accounts import account, app, create_worker, post, ready, sign_in


def citizen(app, username, email):
    client = app.test_client()
    assert post(client, "/registro", account(username, email)).status_code == 302
    assert sign_in(client, email).status_code == 302
    return client


def submit(client, kind_id):
    response = post(client, "/tramites/nuevo", {
        "tipo_tramite_id": kind_id, "asunto": "Solicitud ficticia", "descripcion": "Descripción de prueba.",
        "ciudadano_id": 1, "area_id": 999, "plazo_maximo": 123, "documentos_entregados": 5,
        "prioridad_validada": "Alta",
    })
    assert response.status_code == 302, response.get_data(as_text=True)
    return int(response.location.rsplit("/", 1)[-1])


def test_catalog_root_and_evaluation_access(ready):
    admin = ready.test_client()
    sign_in(admin)
    assert admin.get("/").location == "/panel/administrador"
    result = admin.get("/", follow_redirects=True)
    assert result.request.path == "/panel/administrador"
    page = admin.get("/admin/evaluacion-modelo").get_data(as_text=True)
    assert "82,40 %" in page and "datos sintéticos" in page and "Importancia" in page
    assert admin.get("/admin/evaluacion-modelo/graficos/07_matriz_confusion.png").status_code == 200
    assert admin.get("/admin/evaluacion-modelo/graficos/metricas.json").status_code == 404
    assert admin.get("/admin/catalogo").status_code == 200
    visitor = citizen(ready, "ciudadano01", "c1@example.test")
    assert visitor.get("/", follow_redirects=True).request.path == "/panel/ciudadano"
    assert visitor.get("/admin/evaluacion-modelo").status_code == 403
    assert visitor.get("/admin/evaluacion-modelo/graficos/07_matriz_confusion.png").status_code == 403
    assert ready.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    with ready.app_context():
        assert db.session.scalar(select(func.count(TipoTramite.id))) == 8


def test_registration_real_prediction_and_concurrent_codes(ready):
    clients = [citizen(ready, f"ciudadano{i}", f"persona{i}@example.test") for i in range(2)]
    with ready.app_context():
        kind = db.session.scalar(select(TipoTramite).where(TipoTramite.nombre == "Licencia de funcionamiento"))
        kind_id, area_id = kind.id, kind.area_id
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda client: submit(client, kind_id), clients))
    assert len(set(ids)) == 2
    with ready.app_context():
        records = db.session.scalars(select(Tramite).order_by(Tramite.id)).all()
        assert len({item.codigo_expediente for item in records}) == 2
        for index, item in enumerate(records):
            assert item.estado == "Registrado" and item.area_id == area_id and item.ciudadano_id != 1
            assert (item.plazo_maximo, item.documentos_requeridos, item.documentos_entregados) == (15, 5, 0)
            assert item.prioridad_validada is None and not item.prediccion_pendiente
            estimate = db.session.scalar(select(Prediccion).where(Prediccion.tramite_id == item.id))
            assert set(estimate.caracteristicas) == set(FEATURES)
            assert estimate.caracteristicas["dias_transcurridos"] == 0
            assert estimate.caracteristicas["carga_area"] == index
            assert set(estimate.probabilidades) == {"Alta", "Baja", "Media"}
            assert sum(estimate.probabilidades.values()) == pytest.approx(1.0)
            assert estimate.probabilidad_estimada == estimate.probabilidades[estimate.prioridad_recomendada]
            assert predict(estimate.caracteristicas).prioridad_recomendada == estimate.prioridad_recomendada
        assert features_for(records[0])["carga_area"] == 1
    assert clients[0].get(f"/tramites/{ids[1]}").status_code == 404
    assert clients[0].get(f"/tramites/{ids[0]}").status_code == 200
    assert clients[0].get("/tramites/?estado=Registrado").status_code == 200


def test_failure_preserves_registration_and_allows_retry(ready, monkeypatch):
    visitor = citizen(ready, "ciudadano01", "c1@example.test")
    with ready.app_context():
        kind_id = db.session.scalar(select(TipoTramite.id).limit(1))

    def fail(_features):
        raise RuntimeError("falla ficticia")

    with monkeypatch.context() as temporary:
        temporary.setattr("app.services.prediction.predict", fail)
        item_id = submit(visitor, kind_id)
    with ready.app_context():
        item = db.session.get(Tramite, item_id)
        assert item.prediccion_pendiente and item.prioridad_recomendada is None
        assert db.session.scalar(select(func.count(Prediccion.id))) == 0
    runner = ready.test_cli_runner()
    assert "nuevas: 1" in runner.invoke(args=["reevaluar-tramites"]).output
    assert "nuevas: 0" in runner.invoke(args=["reevaluar-tramites"]).output


def test_staff_transitions_validation_audits_internal_notes_and_notifications(ready):
    admin = ready.test_client()
    sign_in(admin)
    worker_id, area_id = create_worker(ready, admin)
    worker = ready.test_client()
    sign_in(worker, "operador@example.test")
    assert worker.get("/", follow_redirects=True).request.path == "/panel/trabajador"
    visitor = citizen(ready, "ciudadano01", "c1@example.test")
    with ready.app_context():
        own_type = db.session.scalar(select(TipoTramite.id).where(TipoTramite.area_id == area_id))
        other_type = db.session.scalar(select(TipoTramite.id).where(TipoTramite.area_id != area_id))
    item_id, foreign_id = submit(visitor, own_type), submit(visitor, other_type)
    path = f"/tramites/{item_id}"
    assert worker.get(f"/tramites/{foreign_id}").status_code == 404
    assert visitor.get(f"{path}/estado").status_code == 403
    assert worker.post(f"{path}/estado", data={"estado": "En revisión"}).status_code == 400
    assert post(worker, f"{path}/estado", {"estado": "Resuelto"}).status_code == 200
    assert post(worker, f"{path}/estado", {"estado": "En revisión"}).status_code == 302
    assert post(worker, f"{path}/estado", {"estado": "Observado"}).status_code == 200
    assert post(worker, f"{path}/estado", {"estado": "Observado", "observacion": "Adjunta el requisito simulado."}).status_code == 302
    assert post(worker, f"{path}/prioridad", {"prioridad_validada": "Alta", "observacion": "Motivo interno ficticio."}).status_code == 302
    assert post(worker, f"{path}/evaluacion", {
        "documentos_entregados": 1, "nivel_complejidad": "Alta", "impacto_servicio": "Alto",
        "observacion": "Nota privada ficticia.",
    }).status_code == 302
    assert post(worker, f"{path}/reevaluar", {}, path).status_code == 302
    assert "Distribución de estados" in admin.get("/panel/administrador").get_data(as_text=True)
    visible = visitor.get(path).get_data(as_text=True)
    assert "Adjunta el requisito" in visible and "Nota privada ficticia" not in visible
    assert "Nota privada ficticia" in worker.get(path).get_data(as_text=True)
    with ready.app_context():
        item = db.session.get(Tramite, item_id)
        assert item.trabajador_id == worker_id and item.prioridad_validada == "Alta"
        predictions = db.session.scalars(select(Prediccion).where(Prediccion.tramite_id == item_id)).all()
        assert len(predictions) == 2 and predictions[-1].caracteristicas["documentos_entregados"] == 1
        notices = db.session.scalars(select(Notificacion).where(Notificacion.tramite_id == item_id)).all()
        assert sum(n.tipo == "prioridad" and n.usuario_id == worker_id for n in notices) == 1
        assert db.session.scalar(select(func.count(HistorialTramite.id)).where(HistorialTramite.tramite_id == item_id)) == 5
        notice = next(n for n in notices if n.usuario_id == item.ciudadano_id)
        notification_id = notice.id
        user = db.session.get(User, worker_id)
        item.fecha_registro = utc_now() - timedelta(days=item.plazo_maximo + 2)
        db.session.commit()
        summary, recent, charts = dashboard(user)
        assert tuple(summary) == (1, 1, 0, 0, 1, 1, 0)
        assert len(recent) == 1 and len(charts) == 4
    assert visitor.get("/notificaciones/contador").json["pendientes"] == 4
    assert post(worker, f"/notificaciones/{notification_id}/leer", {}, "/perfil/").status_code == 404
    assert post(visitor, f"/notificaciones/{notification_id}/leer", {}, "/notificaciones/").status_code == 302
    assert visitor.get("/notificaciones/contador").json["pendientes"] == 3
    for state in ("En revisión", "En proceso", "Resuelto"):
        assert post(admin, f"{path}/estado", {"estado": state, "observacion": "Actualización ficticia."}).status_code == 302
    assert post(admin, f"{path}/reevaluar", {}, "/perfil/").status_code == 409
    with ready.app_context():
        assert db.session.get(Tramite, item_id).fecha_resolucion is not None

