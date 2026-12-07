from enum import Enum

from sqlalchemy import Enum as SqlEnum, String
from sqlalchemy.orm import Mapped, mapped_column

from .extensions import db


class Role(str, Enum):
    ADMINISTRADOR = "administrador"
    TRABAJADOR = "trabajador"
    CIUDADANO = "ciudadano"


class User(db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    role: Mapped[Role] = mapped_column(
        SqlEnum(Role, values_callable=lambda roles: [role.value for role in roles],
                validate_strings=True, create_constraint=True),
        default=Role.CIUDADANO,
    )
