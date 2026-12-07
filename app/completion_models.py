from datetime import date, datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .extensions import db
from .models import User, utc_now
from .services.dates import lima_today


DOC_STATES = ("Pendiente", "Validado", "Observado")
CALL_STATES = ("Borrador", "Publicada", "Cerrada")
APPLICATION_STATES = ("Presentado", "En revisión", "Observado", "Subsanado", "Revisión finalizada")
LEGACY_STATES = {"Recibida": "Presentado", "Observada": "Observado", "Revisión concluida": "Revisión finalizada"}


class Documento(db.Model):
    __tablename__ = "documentos"
    __table_args__ = (
        UniqueConstraint("tramite_id", "huella"),
        CheckConstraint("requisito > 0 AND estado IN ('Pendiente','Validado','Observado')"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    tramite_id: Mapped[int] = mapped_column(ForeignKey("tramites.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    usuario: Mapped[User] = relationship()
    requisito: Mapped[int]
    nombre: Mapped[str] = mapped_column(String(130))
    huella: Mapped[str] = mapped_column(String(64))
    contenido: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    estado: Mapped[str] = mapped_column(String(20), default="Pendiente")
    observacion: Mapped[str] = mapped_column(String(1000), default="")
    fecha: Mapped[datetime] = mapped_column(default=utc_now)


class Convocatoria(db.Model):
    __tablename__ = "convocatorias"
    __table_args__ = (CheckConstraint("inicio <= cierre AND estado IN ('Borrador','Publicada','Cerrada')"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(160))
    descripcion: Mapped[str] = mapped_column(String(3000))
    requisitos: Mapped[list] = mapped_column(JSON)
    inicio: Mapped[date]
    cierre: Mapped[date]
    estado: Mapped[str] = mapped_column(String(20), default="Borrador")
    demo_key: Mapped[str | None] = mapped_column(String(32), unique=True)

    @property
    def abierta(self):
        return self.estado == "Publicada" and self.inicio <= lima_today() <= self.cierre


class Postulacion(db.Model):
    __tablename__ = "postulaciones"
    __table_args__ = (
        UniqueConstraint("convocatoria_id", "usuario_id"),
        CheckConstraint("estado IN ('Recibida','En revisión','Observada','Revisión concluida')"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    convocatoria_id: Mapped[int] = mapped_column(ForeignKey("convocatorias.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    usuario: Mapped[User] = relationship()
    nombre: Mapped[str] = mapped_column(String(130))
    contenido: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    coincidencias: Mapped[list] = mapped_column(JSON)
    verificados: Mapped[list] = mapped_column(JSON, default=list)
    estado: Mapped[str] = mapped_column(String(25), default="Recibida")
    observacion: Mapped[str] = mapped_column(String(1000), default="")
    fecha: Mapped[datetime] = mapped_column(default=utc_now)
    workflow: Mapped["ApplicationWorkflow | None"] = relationship()

    @property
    def status(self):
        return self.workflow.estado if self.workflow else LEGACY_STATES.get(self.estado, self.estado)

    @property
    def code(self):
        return f"POS-{self.id:06d}"


class ApplicationWorkflow(db.Model):
    __tablename__ = "postulacion_flujo"
    __table_args__ = (CheckConstraint("estado IN ('Presentado','En revisión','Observado','Subsanado','Revisión finalizada')"),)
    postulacion_id: Mapped[int] = mapped_column(ForeignKey("postulaciones.id"), primary_key=True)
    estado: Mapped[str] = mapped_column(String(25), default="Presentado")
    asignado_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)


class ApplicationEvent(db.Model):
    __tablename__ = "postulacion_historial"
    id: Mapped[int] = mapped_column(primary_key=True)
    postulacion_id: Mapped[int] = mapped_column(ForeignKey("postulaciones.id"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    usuario: Mapped[User | None] = relationship()
    accion: Mapped[str] = mapped_column(String(80))
    estado: Mapped[str] = mapped_column(String(25))
    observacion: Mapped[str] = mapped_column(String(1000), default="")
    fecha: Mapped[datetime] = mapped_column(default=utc_now)


class Satisfaccion(db.Model):
    __tablename__ = "satisfaccion"
    __table_args__ = (CheckConstraint("valoracion BETWEEN 1 AND 5"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tramite_id: Mapped[int] = mapped_column(ForeignKey("tramites.id"), unique=True)
    ciudadano_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    valoracion: Mapped[int]
    comentario: Mapped[str] = mapped_column(String(1000), default="")
    fecha: Mapped[datetime] = mapped_column(default=utc_now)

