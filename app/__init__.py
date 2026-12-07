from dotenv import load_dotenv
from flask import Flask

from config import Config, INSTANCE, ROOT

from . import models
from .extensions import csrf, db, login
from .main import bp


def create_app(test_config=None):
    load_dotenv(ROOT / ".env")
    app = Flask(__name__, instance_path=str(INSTANCE))
    app.config.from_object(Config)
    app.config["SECRET_KEY"] = Config.secret_key()
    if test_config is not None:
        app.config.update(test_config)
    if not app.secret_key:
        raise RuntimeError("Configura SIGEM_SECRET_KEY en el archivo .env.")
    if test_config is None:
        INSTANCE.mkdir(exist_ok=True)

    db.init_app(app)
    login.init_app(app)
    csrf.init_app(app)
    app.register_blueprint(bp)
    return app
