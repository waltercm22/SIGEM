from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.main import PENDING_MODULES
from app.models import Role
from app.services.accounts import roles_required


bp = Blueprint("panel", __name__, url_prefix="/panel")


@bp.get("/")
@login_required
def index():
    return redirect(url_for({
        Role.ADMINISTRADOR: "panel.administrator",
        Role.TRABAJADOR: "panel.worker",
        Role.CIUDADANO: "panel.citizen",
    }[current_user.role]))


@bp.get("/administrador")
@roles_required(Role.ADMINISTRADOR)
def administrator():
    return render_template("panel.html", title="Panel administrativo", modules=PENDING_MODULES)


@bp.get("/trabajador")
@roles_required(Role.TRABAJADOR)
def worker():
    return render_template("panel.html", title="Panel de área", modules=PENDING_MODULES)


@bp.get("/ciudadano")
@roles_required(Role.CIUDADANO)
def citizen():
    return render_template("panel.html", title="Panel personal", modules=PENDING_MODULES)

