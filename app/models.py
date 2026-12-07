from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Enum as SqlEnum, ForeignKey, Index, LargeBinary, String
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship, validates
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def session_token():
    return uuid4().hex


class Role(str, Enum):
    ADMINISTRADOR = "administrador"
    TRABAJADOR = "trabajador"
    CIUDADANO = "ciudadano"


class Area(db.Model):
    __tablename__ = "areas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    descripcion: Mapped[str] = mapped_column(String(500), default="")
    activo: Mapped[bool] = mapped_column(default=True)
    fecha_creacion: Mapped[datetime] = mapped_column(default=utc_now)


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("(role = 'trabajador' AND area_id IS NOT NULL) OR "
                        "(role <> 'trabajador' AND area_id IS NULL)", name="area_segun_rol"),
        CheckConstraint("dni IS NULL OR (length(dni) = 8 AND dni NOT GLOB '*[^0-9]*')", name="dni_formato"),
        CheckConstraint("celular IS NULL OR (length(celular) = 9 AND substr(celular,1,1) = '9' "
                        "AND celular NOT GLOB '*[^0-9]*')", name="celular_formato"),
        Index("ix_users_dni_unique", "dni", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    nombres: Mapped[str] = mapped_column(String(80))
    apellidos: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    dni: Mapped[str | None] = mapped_column(String(8))
    celular: Mapped[str | None] = mapped_column(String(9))
    foto: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    tiene_foto: Mapped[bool] = column_property(foto.is_not(None))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(
        SqlEnum(Role, values_callable=lambda roles: [role.value for role in roles],
                validate_strings=True, create_constraint=True),
        default=Role.CIUDADANO,
    )
    area_id: Mapped[int | None] = mapped_column(ForeignKey("areas.id"), index=True)
    area: Mapped[Area | None] = relationship()
    activo: Mapped[bool] = mapped_column(default=True)
    fecha_creacion: Mapped[datetime] = mapped_column(default=utc_now)
    ultimo_acceso: Mapped[datetime | None]
    session_id: Mapped[str] = mapped_column(String(32), unique=True, default=session_token)

    @validates("email", "username")
    def normalize(self, _key, value):
        return value.strip().lower()

    @property
    def is_active(self):
        return self.activo

    def get_id(self):
        return self.session_id

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
        self.session_id = session_token()

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Auditoria(db.Model):
    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    accion: Mapped[str] = mapped_column(String(40))
    modulo: Mapped[str] = mapped_column(String(40))
    detalle: Mapped[str] = mapped_column(String(250))
    fecha: Mapped[datetime] = mapped_column(default=utc_now)


class LoginAttempt(db.Model):
    __tablename__ = "login_attempts"

    source: Mapped[str] = mapped_column(String(64), primary_key=True)
    started_at: Mapped[int]
    count: Mapped[int]
