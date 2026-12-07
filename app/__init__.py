from dotenv import load_dotenv
from flask import Flask, render_template, request

from config import Config, INSTANCE, ROOT

from .cli import create_admin, init_db
from .cli_tramites import demo_data, reevaluate_open
from .extensions import csrf, db, login
from .main import bp
from .models import Role
from .routes import (admin, auth, documents, evaluation, notifications, oversight,
                     panel, profile, recruitment, reports, tramites)


def create_app(test_config=None):
    load_dotenv(ROOT / ".env")
    app = Flask(__name__, instance_path=str(INSTANCE))
    app.config.from_object(Config)
    app.config["MAX_CONTENT_LENGTH"] = 11 * 1024 * 1024
    app.config["SECRET_KEY"] = Config.secret_key()
    if test_config is not None:
        app.config.update(test_config)
    if not app.secret_key:
        raise RuntimeError("Configura SIGEM_SECRET_KEY en el archivo .env.")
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
    app.cli.add_command(demo_data)
    app.cli.add_command(reevaluate_open)
    app.jinja_env.globals["Role"] = Role

    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def page_error(error):
        title = {403: "Acceso restringido", 404: "Página no encontrada", 413: "Archivo demasiado grande"}[error.code]
        return render_template("error.html", title=title, code=error.code), error.code

    @app.after_request
    def prevent_private_caching(response):
        if request.endpoint not in {"static", "main.health"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
