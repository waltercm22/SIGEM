from io import BytesIO

from PIL import Image
from sqlalchemy import func, select, text
from sqlalchemy.schema import CreateTable

from app.extensions import db
from app.models import Area, User
from app.routes.evaluation import CASES
from app.services import access
from app.services.prediction import FEATURES, predict
from app.services.tramites import features_for
from app.tramite_models import HistorialTramite, Prediccion, TipoTramite, Tramite
from test_accounts import app, create_worker, post, ready, sign_in
from test_completion import pdf_text
from test_tramites import citizen, submit


def test_exhibition_clocks_keep_absolute_deadline(ready, monkeypatch):
    ready.config.update(SESSION_IDLE_SECONDS=60, SESSION_ABSOLUTE_SECONDS=180, SESSION_WARNING_SECONDS=15)
    clock = [1000]
    monkeypatch.setattr(access, "now", lambda: clock[0])
    browser = ready.test_client()
    assert sign_in(browser).status_code == 302
    assert "03:00" in browser.get("/panel/administrador").get_data(as_text=True)
    assert browser.get("/sesion/estado").json["inactividad"] == 60
    for elapsed in (45, 90, 135, 165):
        clock[0] = 1000 + elapsed
        assert browser.get("/admin/usuarios").status_code == 200
        state = browser.get("/sesion/estado").json
        assert state["absoluto"] == 180 - elapsed and state["inactividad"] == 60
    clock[0] = 1180
    assert browser.get("/sesion/estado").status_code == 401
    assert sign_in(browser).status_code == 302
    clock[0] += 55
    assert browser.get("/sesion/estado").json["inactividad"] == 5
    clock[0] += 5
    assert browser.get("/sesion/estado").status_code == 401


def test_rejection_permissions_history_and_terminal_scope(ready):
    admin = ready.test_client()
    sign_in(admin)
    _, area_id = create_worker(ready, admin)
    worker = ready.test_client()
    sign_in(worker, "operador@example.test")
    owner = citizen(ready, "rechazo", "rechazo@example.test")
    with ready.app_context():
        kind = db.session.scalar(select(TipoTramite.id).where(TipoTramite.area_id == area_id).limit(1))
    item_id = submit(owner, kind)
    other_id = submit(owner, kind)
    path = f"/tramites/{item_id}"
    rejection = path + "/rechazo"
    assert owner.get(rejection).status_code == 403
    assert admin.get(rejection).status_code == 409
    assert post(worker, rejection, {"motivo": "Prueba"}).status_code == 200
    args = {"motivo": "Requisito incumplido", "justificacion": "El documento obligatorio no acredita la condición.", "confirmar": "y"}
    assert post(worker, rejection, args).status_code == 302
    assert "Requisito incumplido" not in owner.get(path).get_data(as_text=True)
    assert post(admin, rejection, {**args, "confirmar": "false"}).status_code == 200
    assert post(admin, rejection, args).status_code == 302
    page = owner.get(path).get_data(as_text=True)
    assert "Rechazado" in page and args["justificacion"] in page and "Calificar atención" in page
    assert "Evaluación de prioridad" not in page and "Probabilidad estimada" not in page and "Prioridad recomendada" not in page
    assert "Prioridad operativa" not in owner.get("/tramites/").get_data(as_text=True)
    assert "Abiertos con prioridad alta" not in owner.get("/panel/ciudadano").get_data(as_text=True)
    assert owner.get("/tramites/?prioridad=Alta").status_code == 403
    assert "Prioridad" not in pdf_text(owner.get(f"/reportes/tramites/{item_id}.pdf"))
    assert "Prioridad" not in pdf_text(owner.get("/reportes/tramites.pdf"))
    assert "Decisión desfavorable" in owner.get("/notificaciones/").get_data(as_text=True)
    assert "Evaluación de prioridad" in worker.get(path).get_data(as_text=True)
    assert post(admin, path + "/reevaluar", {}, path).status_code == 409
    assert post(owner, path + "/satisfaccion", {"valoracion": 4}).status_code == 302
    with ready.app_context():
        item = db.session.get(Tramite, item_id)
        assert item.finalizado and item.fecha_resolucion and not item.vencido
        assert features_for(db.session.get(Tramite, other_id))["carga_area"] == 0


def test_simulator_uses_pipeline_without_writing_predictions(ready):
    admin = ready.test_client()
    sign_in(admin)
    citizen_client = citizen(ready, "simular", "simular@example.test")
    path = "/admin/evaluacion-modelo"
    assert citizen_client.get(path).status_code == 403
    for values in CASES:
        features = dict(zip(FEATURES, values, strict=True))
        expected = predict(features)
        body = post(admin, path, features).get_data(as_text=True)
        assert f"Prioridad recomendada: {expected.prioridad_recomendada}" in body
        assert all(f"{value * 100:.1f} %" in body for value in expected.probabilidades.values())
    invalid = dict(zip(FEATURES, CASES[0], strict=True), plazo_maximo=0)
    assert "Usa un entero entre" in post(admin, path, invalid).get_data(as_text=True)
    with ready.app_context():
        assert db.session.scalar(select(func.count(Prediccion.id))) == 0


def test_private_photo_validates_normalizes_and_removes(ready):
    owner = citizen(ready, "avatar", "avatar@example.test")
    other = citizen(ready, "otrofoto", "otrofoto@example.test")
    profile = "/perfil/"
    assert ready.test_client().get("/perfil/foto").status_code == 302
    assert post(owner, "/perfil/foto", {"imagen": (BytesIO(b"<svg/>"), "foto.svg")}, profile).status_code == 400
    assert post(owner, "/perfil/foto", {"imagen": (BytesIO(b"x" * (2 * 1024 * 1024 + 1)), "foto.jpg")}, profile).status_code == 400
    data = BytesIO()
    Image.new("RGB", (300, 160), "red").save(data, "PNG")
    data.seek(0)
    assert post(owner, "/perfil/foto", {"imagen": (data, "foto.png")}, profile).status_code == 302
    photo = owner.get("/perfil/foto")
    assert photo.mimetype == "image/jpeg" and photo.headers["Cache-Control"] == "no-store"
    image = Image.open(BytesIO(photo.data))
    assert image.size == (256, 256) and not image.getexif()
    assert other.get("/perfil/foto").status_code == 404
    assert post(owner, "/perfil/foto/eliminar", {}, profile).status_code == 302
    assert owner.get("/perfil/foto").status_code == 404


def test_migration_rebuilds_legacy_state_check_preserving_history(app):
    with app.app_context():
        with db.engine.begin() as connection:
            old_ddl = str(CreateTable(Tramite.__table__).compile(connection))
            old_ddl = old_ddl.replace("estado IN ('Resuelto','Rechazado')", "estado = 'Resuelto'")
            old_ddl = old_ddl.replace(",'Rechazado'", "")
            connection.exec_driver_sql(old_ddl)
            db.metadata.create_all(connection)
        area = Area(nombre="Área de prueba")
        kind = TipoTramite(nombre="Trámite de prueba", area=area, plazo_maximo=7, documentos_requeridos=1)
        user = User(username="prueba", nombres="Usuario", apellidos="Prueba", email="prueba@example.test",
                    dni="01234567", password_hash="sin-acceso")
        item = Tramite(codigo_expediente="EXP-PRUEBA", tipo=kind, area=area, ciudadano=user, asunto="Solicitud",
                       descripcion="Prueba", plazo_maximo=7, documentos_requeridos=1, nivel_complejidad="Baja",
                       impacto_servicio="Bajo")
        db.session.add(item)
        db.session.flush()
        db.session.add(HistorialTramite(tramite_id=item.id, accion="registro", estado_nuevo=item.estado))
        db.session.commit()
        item_id = item.id
    for _ in range(2):
        result = app.test_cli_runner().invoke(args=["init-db"])
        assert result.exit_code == 0, (result.output, result.exception)
    with app.app_context():
        assert db.session.get(Tramite, item_id).codigo_expediente == "EXP-PRUEBA"
        assert db.session.scalar(select(HistorialTramite.tramite_id)) == item_id
        assert db.session.scalar(select(User.dni)) == "01234567"
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()

