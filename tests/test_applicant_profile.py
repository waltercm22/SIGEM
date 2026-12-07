from io import BytesIO
import re

from PIL import Image
from sqlalchemy import select

from app.extensions import db
from app.tramite_models import TipoTramite
from test_accounts import account, app, create_worker, post, ready, sign_in
from test_tramites import citizen, submit


def upload_photo(client):
    data = BytesIO()
    Image.new("RGB", (300, 180), "navy").save(data, "PNG")
    data.seek(0)
    assert post(client, "/perfil/foto", {"imagen": (data, "perfil.png")}, "/perfil/").status_code == 302


def test_applicant_card_and_photo_follow_case_permissions(ready):
    admin = ready.test_client()
    sign_in(admin)
    _, area_id = create_worker(ready, admin)
    worker = ready.test_client()
    sign_in(worker, "operador@example.test")
    owner = ready.test_client()
    email = "solicitante@example.test"
    assert post(owner, "/registro", {
        **account("solicitante", email), "nombres": "María Elena", "apellidos": "Quispe Flores",
        "dni": "01234678", "celular": "912345678",
    }).status_code == 302
    sign_in(owner, email)
    other = citizen(ready, "externa", "externa@example.test")
    with ready.app_context():
        own_type = db.session.scalar(select(TipoTramite.id).where(TipoTramite.area_id == area_id).limit(1))
        other_type = db.session.scalar(select(TipoTramite.id).where(TipoTramite.area_id != area_id).limit(1))
    path = f"/tramites/{submit(owner, own_type)}"
    outside = f"/tramites/{submit(other, other_type)}"
    photo_url = path + "/solicitante/foto"
    for staff in (admin, worker):
        page = staff.get(path).get_data(as_text=True)
        for detail in ("Información del solicitante", "María Elena", "Quispe Flores", email, "01234678", "912345678", "Activa"):
            assert detail in page
        assert re.search(r'applicant-avatar"[^>]*>\s*MQ\s*</span>', page)
        assert staff.get(photo_url).status_code == 404
    assert "No registrado" in admin.get(outside).get_data(as_text=True)
    upload_photo(owner)
    for staff in (admin, worker):
        assert f'src="{photo_url}"' in staff.get(path).get_data(as_text=True)
        photo = staff.get(photo_url)
        assert photo.mimetype == "image/jpeg" and photo.headers["Cache-Control"] == "no-store"
        assert photo.data == owner.get("/perfil/foto").data
    assert worker.get(outside).status_code == 404
    assert worker.get(outside + "/solicitante/foto").status_code == 404
    assert other.get(path).status_code == 404
    assert other.get(photo_url).status_code == 403
    assert owner.get(photo_url).status_code == 403
    assert ready.test_client().get(photo_url).status_code == 302
    assert "Información del solicitante" not in owner.get(path).get_data(as_text=True)
    assert email not in admin.get("/tramites/").get_data(as_text=True)


def test_profile_avatar_states_in_all_roles(ready):
    admin = ready.test_client()
    sign_in(admin)
    create_worker(ready, admin)
    worker = ready.test_client()
    sign_in(worker, "operador@example.test")
    owner = citizen(ready, "imagen", "imagen@example.test")
    for client, role in ((admin, "Administrador"), (worker, "Trabajador"), (owner, "Ciudadano")):
        page = client.get("/perfil/").get_data(as_text=True)
        assert re.search(r'avatar-preview"[^>]*>\s*NP\s*</span>', page)
        assert f">{role}</span>" in page and "Cuenta activa" in page
        assert "Eliminar fotografía" not in page
        upload_photo(client)
        page = client.get("/perfil/").get_data(as_text=True)
        assert re.search(r'avatar-preview"[^>]*>\s*<img src="/perfil/foto"', page)
        assert "Cambiar fotografía" in page and "Eliminar fotografía" in page and 'id="photo-preview"' in page
        assert post(client, "/perfil/foto/eliminar", {}, "/perfil/").status_code == 302
        assert "Eliminar fotografía" not in client.get("/perfil/").get_data(as_text=True)
