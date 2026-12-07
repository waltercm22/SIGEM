from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.main import PENDING_MODULES, panel_redirect
from app.models import Role
from app.services.accounts import roles_required
from app.services.dashboard import dashboard


bp = Blueprint("panel", __name__, url_prefix="/panel")


@bp.get("/")
@login_required
def index():
    return panel_redirect()


@bp.get("/administrador")
@roles_required(Role.ADMINISTRADOR)
def administrator():
    return show_dashboard("Panel administrativo")


@bp.get("/trabajador")
@roles_required(Role.TRABAJADOR)
def worker():
    return show_dashboard("Panel de área")


@bp.get("/ciudadano")
@roles_required(Role.CIUDADANO)
def citizen():
    return show_dashboard("Panel personal")


def show_dashboard(title):
    summary, recent, charts = dashboard(current_user)
    return render_template("panel.html", title=title, modules=PENDING_MODULES,
                           summary=summary, recent=recent, charts=charts)

