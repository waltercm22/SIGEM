import re

import pytest
from sqlalchemy import URL

from app import create_app
from app.extensions import db
from app.models import Role, User


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "sigem-clave-ficticia-de-pruebas",
        "SQLALCHEMY_DATABASE_URI": URL.create(
            "sqlite", database=str(tmp_path / "sigem.db")
        ),
    })


def test_home(app):
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 302
    assert response.location == "/iniciar-sesion"
    login = client.get(response.location)
    assert login.headers["Cache-Control"] == "no-store"
    html = login.get_data(as_text=True)
    assert "Sistema Inteligente de Gestión Municipal" in html
    versioned = re.search(r'href="(/static/vendor/bootstrap\.min\.css\?v=\d+)"', html)[1]
    assert client.get(versioned).headers["Cache-Control"] == "public, max-age=86400"
    assert client.get("/static/vendor/bootstrap.min.css").status_code == 200
    assert client.get("/static/vendor/chart.umd.js").status_code == 200


def test_health(app):
    response = app.test_client().get("/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_health_with_unavailable_database(tmp_path):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "sigem-clave-ficticia-de-pruebas",
        "SQLALCHEMY_DATABASE_URI": URL.create(
            "sqlite", database=str(tmp_path / "ausente" / "sigem.db")
        ),
    })
    response = app.test_client().get("/health")
    assert response.status_code == 503
    assert response.json == {"status": "unavailable"}


def test_csrf_rejects_post_without_token(app):
    @app.post("/prueba-csrf")
    def example():
        return "", 204

    assert app.test_client().post("/prueba-csrf").status_code == 400


def test_private_paths_are_not_served(app):
    client = app.test_client()
    for path in ("/.env", "/instance/sigem.db", "/uploads/ficticio.pdf",
                 "/modelos/modelo_prioridad.joblib", "/data/tramites_municipales.csv"):
        assert client.get(path).status_code == 404


def test_new_user_defaults_to_citizen(app):
    with app.app_context():
        db.create_all()
        user = User(username="usuario_ficticio", nombres="Usuario", apellidos="Ficticio", dni="09990000",
                    email="ficticio@example.test")
        user.set_password("prueba-ficticia-123")
        db.session.add(user)
        db.session.commit()
        assert user.role is Role.CIUDADANO
