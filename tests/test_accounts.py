import re
from zlib import crc32

import pytest
from sqlalchemy import URL, func, select, text
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.cli import catalog_areas
from app.extensions import db
from app.models import Area, Auditoria, Role, User


PASSWORD = "Prueba-local-2026"
NEW_PASSWORD = "Prueba-renovada-2026"
ROOT_EMAIL = "admin@example.test"


@pytest.fixture
def app(tmp_path, monkeypatch):
    application = create_app({
        "TESTING": True,
        "MAIL_MODE": "real",
        "SESSION_IDLE_SECONDS": 900, "SESSION_ABSOLUTE_SECONDS": 3600, "SESSION_WARNING_SECONDS": 60,
        "SECRET_KEY": "sigem-clave-ficticia-de-testing",
        "SQLALCHEMY_DATABASE_URI": URL.create("sqlite", database=str(tmp_path / "test.db")),
    })
    outbox = {}
    application.extensions["test_otp"] = outbox
    monkeypatch.setattr("app.services.mail.send_otp", lambda user, code: outbox.update({user.email: code}))
    return application


@pytest.fixture
def ready(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(args=["create-admin"],
                           input=f"adminlocal\nNombre\nPrueba\n{ROOT_EMAIL}\n{mock_dni('adminlocal')}\n{PASSWORD}\n{PASSWORD}\n")
    assert result.exit_code == 0, (result.output, result.exception)
    return app


def post(client, path, data, token_from=None):
    html = client.get(token_from or path).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*\bvalue="([^"]+)"', html)
    assert match, f"Falta el campo CSRF en {token_from or path}"
    return client.post(path, data={"csrf_token": match[1], **data})


def account(username="ciudadano", email="persona@example.test"):
    return {"nombres": "Nombre", "apellidos": "Prueba", "username": username,
            "email": email, "dni": mock_dni(username), "password": PASSWORD, "confirm": PASSWORD}


def mock_dni(username):
    return f"{crc32(username.encode()) % 10**8:08d}"


def sign_in(client, email=ROOT_EMAIL, password=PASSWORD, suffix=""):
    result = password_step(client, email, password, suffix)
    if result.location == "/verificar-acceso":
        return post(client, result.location, {"codigo": client.application.extensions["test_otp"][email]})
    return result


def password_step(client, email=ROOT_EMAIL, password=PASSWORD, suffix=""):
    return post(client, "/iniciar-sesion" + suffix, {"email": email, "password": password})


def create_worker(app, client):
    with app.app_context():
        area = db.session.scalar(select(Area).order_by(Area.id))
        area_id = area.id
    response = post(client, "/admin/usuarios/nuevo", {
        **account("operador", "operador@example.test"), "role": "trabajador", "area_id": area_id,
    })
    assert response.status_code == 302, response.get_data(as_text=True)
    with app.app_context():
        return db.session.scalar(select(User.id).where(User.username == "operador")), area_id


def test_init_db_idempotent_and_foreign_keys(ready):
    with ready.app_context():
        before = {area.nombre: area.id for area in db.session.scalars(select(Area))}
    assert set(before) == catalog_areas()
    runner = ready.test_cli_runner()
    result = runner.invoke(args=["init-db"])
    assert result.exit_code == 0, (result.output, result.exception)
    assert runner.invoke(args=["create-admin"]).exit_code == 1
    with ready.app_context():
        after = {area.nombre: area.id for area in db.session.scalars(select(Area))}
        assert after == before
        assert db.session.scalar(text("PRAGMA foreign_keys")) == 1
        user = User(username="invalido", email="invalid@example.test", nombres="N", apellidos="A", dni=mock_dni("invalido"),
                    role=Role.TRABAJADOR, area_id=999999)
        user.set_password(PASSWORD)
        db.session.add(user)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_init_db_preserves_incompatible_table(app):
    with app.app_context():
        with db.engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)"))
            connection.execute(text("INSERT INTO users VALUES (7, 'registro-previo')"))
    result = app.test_cli_runner().invoke(args=["init-db"])
    assert result.exit_code == 1
    assert "Esquema incompatible" in result.output
    with app.app_context():
        assert db.session.scalar(text("SELECT username FROM users WHERE id = 7")) == "registro-previo"


def test_public_registration_normalizes_hides_password_and_prevents_privilege(ready):
    client = ready.test_client()
    data = {**account(email="Persona@Example.Test"), "role": "administrador", "area_id": "1", "activo": "0"}
    assert post(client, "/registro", data).status_code == 302
    duplicate = post(client, "/registro", account("distinto"))
    assert "El correo ya está registrado" in duplicate.get_data(as_text=True)
    with ready.app_context():
        user = db.session.scalar(select(User).where(User.email == "persona@example.test"))
        assert user.role == Role.CIUDADANO and user.activo and user.area_id is None
        assert user.password_hash != PASSWORD and user.check_password(PASSWORD)
        entry = db.session.scalar(select(Auditoria).where(Auditoria.usuario_id == user.id))
        assert entry.accion == "crear_usuario" and PASSWORD not in entry.detalle


def test_login_logout_next_access_and_audit(ready):
    client = ready.test_client()
    assert "/iniciar-sesion" in client.get("/admin/usuarios").location
    assert client.get("/inexistente").status_code == 404
    result = sign_in(client, suffix="?next=https://example.test")
    assert result.location == "/panel/"
    assert client.get(result.location).location == "/panel/administrador"
    assert client.get("/panel/administrador").status_code == 200
    assert client.get("/panel/ciudadano").status_code == 403
    assert client.get("/cerrar-sesion").status_code == 405
    assert client.post("/cerrar-sesion").status_code == 400
    assert post(client, "/cerrar-sesion", {}, "/panel/administrador").status_code == 302
    assert client.get("/perfil/").status_code == 302
    with ready.app_context():
        actions = db.session.scalars(select(Auditoria.accion)).all()
        assert {"iniciar_sesion", "cerrar_sesion"}.issubset(actions)
        assert db.session.scalar(select(User.ultimo_acceso).where(User.email == ROOT_EMAIL))


def test_invalid_credentials_and_rate_limit(ready):
    client = ready.test_client()
    for index in range(10):
        response = sign_in(client, ROOT_EMAIL if index % 2 else "otra@example.test", "incorrecta")
        assert "El correo o la contraseña no son válidos." in response.get_data(as_text=True)
    assert sign_in(client).status_code == 429


def test_admin_worker_edit_reset_and_disable_sessions(ready):
    admin, worker = ready.test_client(), ready.test_client()
    assert sign_in(admin).status_code == 302
    assert admin.get("/admin/areas").status_code == 200
    invalid = post(admin, "/admin/usuarios/nuevo", {**account(), "role": "trabajador", "area_id": 0})
    assert "Selecciona un área válida" in invalid.get_data(as_text=True)
    worker_id, area_id = create_worker(ready, admin)
    assert "operador@example.test" in admin.get("/admin/usuarios?q=Nombre+Prueba&role=trabajador&estado=activo").get_data(as_text=True)
    assert sign_in(worker, "operador@example.test").status_code == 302
    assert worker.get("/panel/").location == "/panel/trabajador"
    assert worker.get("/panel/trabajador").status_code == 200
    assert worker.get("/admin/usuarios").status_code == 403
    assert worker.get("/admin/areas").status_code == 403
    assert worker.get("/admin/usuarios/nuevo").status_code == 403
    path = f"/admin/usuarios/{worker_id}"
    assert post(admin, f"{path}/editar", {
        **account("operador", "operador@example.test"), "nombres": "Nombre actualizado",
        "role": "trabajador", "area_id": area_id,
    }).status_code == 302
    reset = post(admin, f"{path}/contrasena", {"password": NEW_PASSWORD, "confirm": NEW_PASSWORD})
    assert reset.status_code == 302
    assert worker.get("/perfil/").status_code == 302
    assert sign_in(worker, "operador@example.test", NEW_PASSWORD).status_code == 302
    assert post(admin, f"{path}/estado", {"activo": "0"}, "/admin/usuarios").status_code == 302
    assert worker.get("/perfil/").status_code == 302
    assert "no son válidos" in sign_in(worker, "operador@example.test", NEW_PASSWORD).get_data(as_text=True)
    assert post(admin, f"{path}/estado", {"activo": "1"}, "/admin/usuarios").status_code == 302
    assert sign_in(worker, "operador@example.test", NEW_PASSWORD).status_code == 302
    with ready.app_context():
        user = db.session.get(User, worker_id)
        assert user.nombres == "Nombre actualizado" and user.area_id == area_id and user.activo
        entries = db.session.scalars(select(Auditoria)).all()
        assert {"modificar_usuario", "cambiar_contrasena", "cambiar_estado_usuario"}.issubset(
            {entry.accion for entry in entries})
        assert all(PASSWORD not in entry.detalle and NEW_PASSWORD not in entry.detalle for entry in entries)


def test_last_admin_and_self_deactivation_are_blocked(ready):
    client = ready.test_client()
    sign_in(client)
    with ready.app_context():
        admin_id = db.session.scalar(select(User.id).where(User.role == Role.ADMINISTRADOR))
    path = f"/admin/usuarios/{admin_id}"
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/panel/administrador").get_data(as_text=True))[1]
    assert client.post(f"{path}/estado", data={"activo": "0", "csrf_token": csrf}).status_code == 302
    response = post(client, f"{path}/editar", {**account("adminlocal", ROOT_EMAIL),
                                                "role": "ciudadano", "area_id": 0})
    assert "al menos un administrador activo" in response.get_data(as_text=True)
    with ready.app_context():
        assert db.session.scalar(select(func.count()).select_from(User).where(
            User.role == Role.ADMINISTRADOR, User.activo.is_(True))) == 1


def test_profile_data_and_password_have_separate_controls(ready):
    client = ready.test_client()
    post(client, "/registro", account())
    sign_in(client, "persona@example.test")
    assert client.get("/panel/").location == "/panel/ciudadano"
    assert client.get("/admin/usuarios").status_code == 403
    assert client.get("/panel/trabajador").status_code == 403
    data = {"nombres": "Nombre nuevo", "apellidos": "Prueba", "email": ROOT_EMAIL}
    assert "correo ya está registrado" in post(client, "/perfil/", data).get_data(as_text=True)
    data.update(email=" Nueva@Example.Test ", role="administrador", area_id="1", activo="0")
    assert post(client, "/perfil/", data).status_code == 302
    assert sign_in(client, "nueva@example.test").status_code == 302
    credentials = {"password": NEW_PASSWORD, "confirm": NEW_PASSWORD, "current_password": "incorrecta"}
    assert "contraseña actual es incorrecta" in post(client, "/perfil/contrasena", credentials).get_data(as_text=True)
    credentials["current_password"] = PASSWORD
    assert post(client, "/perfil/contrasena", credentials).status_code == 302
    assert client.get("/perfil/").status_code == 302
    assert sign_in(ready.test_client(), "nueva@example.test", NEW_PASSWORD).status_code == 302
    with ready.app_context():
        user = db.session.scalar(select(User).where(User.email == "nueva@example.test"))
        assert user.nombres == "Nombre nuevo" and user.role == Role.CIUDADANO and user.activo and user.area_id is None


def test_area_administration_preserves_catalog_names_and_active_assignments(ready):
    client = ready.test_client()
    sign_in(client)
    _, area_id = create_worker(ready, client)
    occupied = post(client, f"/admin/areas/{area_id}/editar", {"descripcion": "Prueba"})
    assert "trabajadores activos" in occupied.get_data(as_text=True)
    assert post(client, "/admin/areas/nueva", {
        "nombre": "Área ficticia", "descripcion": "Descripción inicial", "activo": "y",
    }).status_code == 302
    with ready.app_context():
        new_area = db.session.scalar(select(Area).where(Area.nombre == "Área ficticia"))
        new_id = new_area.id
    assert post(client, f"/admin/areas/{new_id}/editar", {
        "nombre": "Cambiar nombre", "descripcion": "Descripción final",
    }).status_code == 302
    assert "Descripción final" in client.get("/admin/areas?q=final").get_data(as_text=True)
    with ready.app_context():
        new_area = db.session.get(Area, new_id)
        assert new_area.nombre == "Área ficticia" and not new_area.activo
        assert {"crear_area", "modificar_area"}.issubset(db.session.scalars(select(Auditoria.accion)).all())


def test_csrf_required_for_public_and_admin_mutations(ready):
    client = ready.test_client()
    assert client.post("/registro", data=account()).status_code == 400
    assert sign_in(client).status_code == 302
    assert client.post("/admin/areas/nueva", data={"nombre": "Sin CSRF"}).status_code == 400

