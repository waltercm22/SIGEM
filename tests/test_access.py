import json
from types import SimpleNamespace

import pytest

from app.services import access, mail
from test_accounts import ROOT_EMAIL, app, password_step, post, ready, sign_in


ORIGINAL_MAIL = mail.send_otp


def begin(client):
    result = password_step(client)
    assert result.location == "/verificar-acceso"
    return client.application.extensions["test_otp"][ROOT_EMAIL]


def enter(client, code):
    return post(client, "/verificar-acceso", {"codigo": code})


def incorrect(code):
    return "000000" if code != "000000" else "999999"


def test_otp_gate_correct_and_cannot_replay(ready):
    client = ready.test_client()
    code = begin(client)
    assert client.get("/admin/usuarios").status_code == 302
    pending = client.get_cookie("session").value
    assert enter(client, code).location == "/panel/"
    assert client.get("/admin/usuarios").status_code == 200
    replay = ready.test_client()
    replay.set_cookie("session", pending)
    assert replay.get("/verificar-acceso").location == "/iniciar-sesion"
    assert replay.get("/admin/usuarios").status_code == 302


def test_resend_keeps_attempts_and_blocks_for_300_seconds(ready, monkeypatch):
    clock = [10000]
    monkeypatch.setattr(access, "now", lambda: clock[0])
    client = ready.test_client()
    old = begin(client)
    assert "no es correcto" in enter(client, incorrect(old)).get_data(as_text=True)
    post(client, "/verificar-acceso/reenviar", {}, "/verificar-acceso")
    assert ready.extensions["test_otp"][ROOT_EMAIL] == old
    clock[0] += 30
    post(client, "/verificar-acceso/reenviar", {}, "/verificar-acceso")
    new = ready.extensions["test_otp"][ROOT_EMAIL]
    assert new != old
    assert "1 intentos disponibles" in enter(client, old).get_data(as_text=True)
    assert enter(client, incorrect(new)).location == "/iniciar-sesion"
    assert "bloqueado" in password_step(client).get_data(as_text=True)
    clock[0] += 300
    assert enter(client, begin(client)).location == "/panel/"


def test_otp_expiry_and_absolute_flow(ready, monkeypatch):
    clock = [20000]
    monkeypatch.setattr(access, "now", lambda: clock[0])
    client = ready.test_client()
    code = begin(client)
    clock[0] += 300
    assert "ha caducado" in enter(client, code).get_data(as_text=True)
    post(client, "/verificar-acceso/reenviar", {}, "/verificar-acceso")
    clock[0] += 600
    assert client.get("/verificar-acceso").location == "/iniciar-sesion"


def test_three_resends_are_the_limit(ready, monkeypatch):
    clock = [25000]
    monkeypatch.setattr(access, "now", lambda: clock[0])
    client = ready.test_client()
    code = begin(client)
    for _ in range(3):
        clock[0] += 30
        post(client, "/verificar-acceso/reenviar", {}, "/verificar-acceso")
        previous = code
        code = ready.extensions["test_otp"][ROOT_EMAIL]
        assert code != previous
    clock[0] += 30
    post(client, "/verificar-acceso/reenviar", {}, "/verificar-acceso")
    assert ready.extensions["test_otp"][ROOT_EMAIL] == code
    assert enter(client, code).location == "/panel/"


def test_session_idle_absolute_logout_and_revoked_cookie(ready, monkeypatch):
    clock = [30000]
    monkeypatch.setattr(access, "now", lambda: clock[0])
    client = ready.test_client()
    assert sign_in(client).location == "/panel/"
    clock[0] += 899
    assert client.get("/sesion/estado").json["restante"] == 1
    assert client.get("/notificaciones/contador").status_code == 200
    assert client.get("/panel/administrador", headers={"Sec-Purpose": "prefetch"}).status_code == 200
    clock[0] += 1
    assert client.get("/sesion/estado").status_code == 401
    assert client.get("/panel/").status_code == 302
    assert sign_in(client).location == "/panel/"
    for _ in range(4):
        clock[0] += 800
        assert client.get("/panel/administrador").status_code == 200
    clock[0] += 400
    assert client.get("/panel/administrador").status_code == 302
    assert sign_in(client).location == "/panel/"
    old = client.get_cookie("session").value
    assert post(client, "/cerrar-sesion", {}, "/panel/administrador").status_code == 302
    client.set_cookie("session", old)
    assert client.get("/sesion/estado").status_code == 401


def test_failed_mail_never_grants_access(ready, monkeypatch):
    def fail(_user, _code):
        raise mail.MailError("falla de prueba")
    monkeypatch.setattr(mail, "send_otp", fail)
    client = ready.test_client()
    page = password_step(client)
    assert "No se pudo entregar" in page.get_data(as_text=True)
    assert client.get("/verificar-acceso").location == "/iniciar-sesion"
    assert client.get("/panel/").status_code == 302


def test_mailjet_payload_response_and_demo_protection(app, tmp_path, monkeypatch):
    calls = []

    class Response:
        status = 200
        reply = {"Messages": [{"Status": "success"}]}
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def read(self, _):
            return json.dumps(self.reply).encode()

    def send(req, timeout):
        calls.append((req, timeout))
        return Response()

    monkeypatch.setattr(mail, "build_opener", lambda *_: SimpleNamespace(open=send))
    app.config.update(MAIL_MODE="real", MAILJET_API_KEY="dummy-public", MAILJET_SECRET_KEY="dummy-private",
                      MAILJET_FROM_EMAIL="remitente@example.com", MAIL_DEMO_INBOX=tmp_path / "mail")
    user = SimpleNamespace(id=2, email="destino@example.com", nombres="Prueba")
    with app.test_request_context():
        ORIGINAL_MAIL(user, "123456")
        req, timeout = calls[0]
        assert req.full_url == mail.API_URL and req.method == "POST" and timeout == 15
        assert req.get_header("Authorization").startswith("Basic ")
        message = json.loads(req.data)["Messages"][0]
        assert message["To"] == [{"Email": user.email}] and "123456" in message["HTMLPart"]
        Response.reply = {"Messages": [{"Status": "error"}]}
        with pytest.raises(mail.MailError):
            ORIGINAL_MAIL(user, "123456")
        user.email = "prueba@example.test"
        with pytest.raises(mail.MailError):
            ORIGINAL_MAIL(user, "123456")
        assert len(calls) == 2
        app.config["MAIL_MODE"] = "demo"
        ORIGINAL_MAIL(user, "123456")
        assert "123456" in (tmp_path / "mail" / "cuenta-2.txt").read_text(encoding="utf-8")
        user.email = "destino@example.com"
        with pytest.raises(mail.MailError):
            ORIGINAL_MAIL(user, "123456")
        assert len(calls) == 2


