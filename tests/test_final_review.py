from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from app.extensions import db
from app.models import Area, User, utc_now
from app.services.deadlines import notify_deadlines
from app.tramite_models import Notificacion, TipoTramite, Tramite
from test_access import begin, enter
from test_accounts import PASSWORD, ROOT_EMAIL, account, app, post, ready, sign_in
from test_tramites import citizen, submit


def test_private_urls_require_completed_otp(ready):
    client = ready.test_client()
    paths = (
        "/panel/administrador", "/perfil/", "/tramites/nuevo", "/tramites/1/documentos/1/pdf",
        "/reportes/tramites/1.pdf", "/convocatorias/postulaciones/1/pdf", "/convocatorias/postulaciones/1/revisar",
        "/notificaciones/contador", "/admin/usuarios", "/admin/auditoria", "/admin/satisfaccion", "/reportes/modelo.pdf",
    )
    for path in paths:
        assert client.get(path).location.startswith("/iniciar-sesion")
    code = begin(client)
    for path in paths:
        assert client.get(path).location.startswith("/iniciar-sesion")
    assert enter(client, code).location == "/panel/"
    assert client.get("/admin/satisfaccion").status_code == 200


@pytest.mark.parametrize(("field", "value"), [
    ("dni", "1234567"), ("dni", "１２３４５６７８"), ("celular", "812345678"),
    ("celular", "90000000.1"), ("nombres", "Ana3"), ("apellidos", "M@rcado"),
    ("nombres", "A" * 61), ("apellidos", "B" * 81), ("username", "abc"),
    ("apellidos", "Quispe1"), ("dni", "0123456A"), ("celular", "91234567A"),
    ("celular", "91234567"), ("email", "persona.example.test"), ("email", "persona@example"),
    ("email", "persona@@example.test"), ("email", " persona@example.test"),
    ("email", "persona@example..test"), ("username", "ciudad ano"), ("username", " ciudadano"),
    ("confirm", "Otra-clave-de-prueba-12"),
])
def test_rejects_invalid_identity_fields(ready, field, value):
    data = {**account(), field: value}
    response = post(ready.test_client(), "/registro", data)
    assert response.status_code == 200
    assert 'aria-invalid="true"' in response.get_data(as_text=True)
    with ready.app_context():
        assert db.session.scalar(select(User).where(User.email == data["email"])) is None


def test_identity_privacy_duplicate_and_area_rules(ready):
    client = ready.test_client()
    data = {**account(), "dni": "01230009", "celular": "900000009",
            "nombres": "María José", "apellidos": "D’Ávila-Güemez"}
    assert post(client, "/registro", data).status_code == 302
    duplicate = {**account("duplicado", "duplicado@example.test"), "dni": data["dni"]}
    assert "No se puede registrar ese DNI" in post(client, "/registro", duplicate).get_data(as_text=True)
    sign_in(client, data["email"])
    response = post(client, "/perfil/", {**data, "dni": "00112299", "celular": ""})
    assert response.status_code in {302, 400}
    with ready.app_context():
        user = db.session.scalar(select(User).where(User.email == data["email"]))
        assert user.dni == "01230009"
        if response.status_code == 302:
            assert user.celular is None
    admin = ready.test_client()
    sign_in(admin, ROOT_EMAIL)
    html = admin.get("/admin/usuarios").get_data(as_text=True)
    assert "••••0009" in html and "01230009" not in html
    with ready.app_context():
        area = db.session.scalar(select(Area.id).limit(1))
    assert "Solo los trabajadores" in post(admin, "/admin/usuarios/nuevo", {
        **account("sinarea", "sinarea@example.test"), "role": "administrador", "area_id": area,
    }).get_data(as_text=True)
    assert post(admin, "/admin/usuarios/nuevo", {
        **account("sinarea", "sinarea@example.test"), "role": "ciudadano",
    }).status_code == 302


def test_public_registration_accepts_empty_phone_and_rejects_duplicate_username(ready):
    client = ready.test_client()
    data = {**account("registro", "registro@example.test"), "celular": "",
            "nombres": "María-José", "apellidos": "D’Ávila Güemez"}
    assert post(client, "/registro", data).status_code == 302
    duplicate = {**account("otra-cuenta", "otra@example.test"), "username": "REGISTRO"}
    result = post(client, "/registro", duplicate)
    assert "El nombre de usuario ya está registrado" in result.get_data(as_text=True)
    with ready.app_context():
        user = db.session.scalar(select(User).where(User.email == data["email"]))
        assert user.celular is None
        assert (user.nombres, user.apellidos) == (data["nombres"], data["apellidos"])


def test_deadline_notice_is_owned_deduplicated_and_can_mark_all(ready):
    owner = citizen(ready, "avisos", "avisos@example.test")
    other = citizen(ready, "externo", "externo@example.test")
    with ready.app_context():
        kind = db.session.scalar(select(TipoTramite.id).limit(1))
    item_id = submit(owner, kind)
    with ready.app_context():
        item = db.session.get(Tramite, item_id)
        item.fecha_registro = utc_now() - timedelta(days=item.plazo_maximo + 5)
        db.session.commit()
        notify_deadlines()
        notify_deadlines()
        notices = db.session.scalars(select(Notificacion).where(Notificacion.tipo == "vencimiento")).all()
        assert len(notices) == 1 and notices[0].usuario_id == item.ciudadano_id
        notice_id = notices[0].id
    assert "Plazo de atención superado" in owner.get("/notificaciones/").get_data(as_text=True)
    assert "Plazo de atención superado" not in other.get("/notificaciones/").get_data(as_text=True)
    assert other.post("/notificaciones/leer-todas").status_code == 400
    assert post(other, f"/notificaciones/{notice_id}/leer", {}, "/notificaciones/").status_code == 404
    assert post(owner, "/notificaciones/leer-todas", {}, "/notificaciones/").status_code == 302
    assert owner.get("/notificaciones/contador").json == {"pendientes": 0}


def test_legacy_user_migration_keeps_identity_and_dni_can_be_set_once(app):
    with app.app_context():
        with db.engine.begin() as connection:
            Area.__table__.create(connection)
            ddl = str(CreateTable(User.__table__).compile(connection))
            legacy_ddl = "\n".join(line for line in ddl.splitlines() if "dni" not in line and "celular" not in line)
            connection.exec_driver_sql(legacy_ddl)
            connection.execute(text("""
                INSERT INTO users (id, username, nombres, apellidos, email, password_hash, role, activo, fecha_creacion, session_id)
                VALUES (7, 'abc', 'Nombre anterior', 'Prueba', 'anterior@example.test', 'ficticia',
                        'ciudadano', 1, CURRENT_TIMESTAMP, 'marca-anterior')
            """))
    runner = app.test_cli_runner()
    for _ in range(2):
        result = runner.invoke(args=["init-db"])
        assert result.exit_code == 0, (result.output, result.exception)
    with app.app_context():
        user = db.session.get(User, 7)
        assert (user.username, user.dni, user.celular) == ("abc", None, None)
    admin = runner.invoke(args=["create-admin"], input=(
        f"adminlocal\nNombre\nPrueba\n{ROOT_EMAIL}\n12344567\n{PASSWORD}\n{PASSWORD}\n"
    ))
    assert admin.exit_code == 0, (admin.output, admin.exception)
    client = app.test_client()
    sign_in(client)
    assert post(client, "/admin/usuarios/7/dni", {"dni": "00123456"}).status_code == 302
    assert client.get("/admin/usuarios/7/dni").status_code == 409
    with app.app_context():
        user = db.session.get(User, 7)
        user.dni = "00123457"
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        assert db.session.get(User, 7).dni == "00123456"


def test_tramite_limits_and_date_ranges(ready):
    owner = citizen(ready, "limites", "limites@example.test")
    with ready.app_context():
        kind = db.session.scalar(select(TipoTramite.id).limit(1))
    response = post(owner, "/tramites/nuevo", {
        "tipo_tramite_id": kind, "asunto": "X" * 151, "descripcion": "X" * 2001,
    })
    assert "150 caracteres" in response.get_data(as_text=True)
    assert "2000 caracteres" in response.get_data(as_text=True)
    assert owner.get("/tramites/?desde=2026-12-07&hasta=2026-12-06").status_code == 400
    assert owner.get("/tramites/?tipo=1.2").status_code == 400

