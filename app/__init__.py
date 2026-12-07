from dotenv import load_dotenv
from pathlib import Path

from flask import Flask, g, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from sqlalchemy import URL, select

from config import Config, INSTANCE, ROOT

from .cli import change_demo_email, create_admin, init_db
from .cli_tramites import demo_data, reevaluate_open
from .extensions import csrf, db, login
from .main import bp
from .models import Role
from .completion_models import ApplicationWorkflow
from .services import access
from .services.dates import lima
from .services.display import label, masked
from .routes import (admin, auth, documents, evaluation, notifications, oversight,
                     panel, profile, recruitment, reports, tramites)


def create_app(test_config=None):
    load_dotenv(ROOT / ".env")
    app = Flask(__name__, instance_path=str(INSTANCE))
    app.config.from_object(Config)
    app.config.update(Config.access())
    if app.config["MAIL_MODE"] == "demo":
        app.config["SQLALCHEMY_DATABASE_URI"] = URL.create("sqlite", database=str(INSTANCE / "sigem-demo.db"))
    app.config["MAX_CONTENT_LENGTH"] = 11 * 1024 * 1024
    app.config["SECRET_KEY"] = Config.secret_key()
    if test_config is not None:
        app.config.update(test_config)
    if not app.secret_key:
        raise RuntimeError("Configura SIGEM_SECRET_KEY en el archivo .env.")
    numeric = [value for key, value in app.config.items()
               if key.startswith(("OTP_", "SESSION_")) and type(value) is int]
    if app.config["MAIL_MODE"] not in {"real", "demo"} or app.config["OTP_LENGTH"] != 6 or min(numeric) <= 0:
        raise RuntimeError("Revisa MAIL_MODE y los límites de acceso de .env. OTP_LENGTH debe ser 6.")
    if test_config is None:
        INSTANCE.mkdir(exist_ok=True)

    db.init_app(app)
    login.init_app(app)
    login.login_view = "auth.sign_in"
    login.login_message = "Inicia sesión para continuar."
    login.login_message_category = "warning"
    csrf.init_app(app)
    for blueprint in (bp, auth.bp, panel.bp, admin.bp, profile.bp, tramites.bp,
                      notifications.bp, evaluation.bp, documents.bp, recruitment.bp,
                      reports.bp, oversight.bp):
        app.register_blueprint(blueprint)
    app.cli.add_command(init_db)
    app.cli.add_command(create_admin)
    app.cli.add_command(change_demo_email)
    app.cli.add_command(demo_data)
    app.cli.add_command(reevaluate_open)
    app.jinja_env.globals["Role"] = Role
    app.jinja_env.filters["lima"] = lima
    app.jinja_env.filters["duracion"] = access.duration
    app.jinja_env.filters["etiqueta"] = label
    app.jinja_env.filters["privado"] = masked

    def asset_stamp(filename):
        try:
            return str((Path(app.static_folder) / filename).stat().st_mtime_ns)
        except OSError:
            return None

    def asset(filename):
        return url_for("static", filename=filename, v=asset_stamp(filename))

    app.jinja_env.globals["asset"] = asset

    @app.context_processor
    def access_display():
        assignments = current_user.is_authenticated and current_user.role == Role.TRABAJADOR and db.session.scalar(
            select(ApplicationWorkflow.postulacion_id).where(ApplicationWorkflow.asignado_id == current_user.id).limit(1)
        ) is not None
        row = getattr(g, "auth_session", None)
        absolute, idle = access.time_limits(row, access.now()) if row else (0, 0)
        return {"session_absolute": absolute, "session_idle": idle, "has_assignments": assignments}

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    @app.errorhandler(413)
    def page_error(error):
        title = {400: "Solicitud inválida", 403: "Acceso restringido", 404: "Página no encontrada",
                 409: "Acción no disponible", 413: "Archivo demasiado grande"}[error.code]
        message = ("El formulario caducó. Recarga la página e inténtalo de nuevo." if isinstance(error, CSRFError)
                   else error.description if error.code == 400 and error.description != type(error).description else None)
        return render_template("error.html", title=title, code=error.code, message=message), error.code

    @app.after_request
    def prevent_private_caching(response):
        if request.endpoint == "static" and response.status_code in {200, 304}:
            version = request.args.get("v")
            if version and version == asset_stamp(request.view_args["filename"]):
                response.headers["Cache-Control"] = "public, max-age=86400"
        elif request.endpoint not in {"static", "main.health"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
