from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect


db = SQLAlchemy()
login = LoginManager()
csrf = CSRFProtect()


@login.user_loader
def load_user(_user_id):
    # Las sesiones permanecerán anónimas hasta implementar la autenticación.
    return None
