from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .extensions import db
from .models import Area, User, utc_now


TERMINAL = ("Resuelto", "Rechazado")
STATES = ("Registrado", "En revisión", "Observado", "En proceso", *TERMINAL)
TRANSITIONS = {
    "Registrado": ("En revisión",),
    "En revisión": ("Observado", "En proceso"),
    "Observado": ("En revisión",),
    "En proceso": ("Observado", "Resuelto"),
    "Resuelto": (),
    "Rechazado": (),
}
PRIORITIES = ("Alta", "Baja", "Media")
COMPLEXITIES = ("Baja", "Media", "Alta")
IMPACTS = ("Bajo", "Medio", "Alto")


class TipoTramite(db.Model):
    __tablename__ = "tipos_tramite"
    __table_args__ = (CheckConstraint("plazo_maximo > 0 AND documentos_requeridos >= 0"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160), unique=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id"))
    area: Mapped[Area] = relationship()
    descripcion: Mapped[str] = mapped_column(String(500), default="")
    plazo_maximo: Mapped[int]
    documentos_requeridos: Mapped[int]
    nivel_complejidad: Mapped[str] = mapped_column(String(10), default="Media")
    impacto_servicio: Mapped[str] = mapped_column(String(10), default="Medio")
    activo: Mapped[bool] = mapped_column(default=True)
    fecha_creacion: Mapped[datetime] = mapped_column(default=utc_now)


class Tramite(db.Model):
    __tablename__ = "tramites"
    __table_args__ = (
        CheckConstraint("estado IN ('Registrado','En revisión','Observado','En proceso','Resuelto','Rechazado')"),
        CheckConstraint("(estado IN ('Resuelto','Rechazado')) = (fecha_resolucion IS NOT NULL)"),
        CheckConstraint("plazo_maximo > 0 AND documentos_entregados BETWEEN 0 AND documentos_requeridos"),
        CheckConstraint("nivel_complejidad IN ('Baja','Media','Alta') AND impacto_servicio IN ('Bajo','Medio','Alto')"),
        CheckConstraint("prioridad_recomendada IN ('Baja','Media','Alta')"),
        CheckConstraint("prioridad_validada IN ('Baja','Media','Alta')"),
        CheckConstraint("probabilidad_estimada BETWEEN 0 AND 1"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo_expediente: Mapped[str] = mapped_column(String(32), unique=True)
    ciudadano_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    ciudadano: Mapped[User] = relationship(foreign_keys=[ciudadano_id])
    trabajador_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    trabajador: Mapped[User | None] = relationship(foreign_keys=[trabajador_id])
    tipo_tramite_id: Mapped[int] = mapped_column(ForeignKey("tipos_tramite.id"), index=True)
    tipo: Mapped[TipoTramite] = relationship()
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id"), index=True)
    area: Mapped[Area] = relationship()
    asunto: Mapped[str] = mapped_column(String(160))
    descripcion: Mapped[str] = mapped_column(String(3000))
    estado: Mapped[str] = mapped_column(String(20), default="Registrado")
    fecha_registro: Mapped[datetime] = mapped_column(default=utc_now, index=True)
    fecha_actualizacion: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
    fecha_resolucion: Mapped[datetime | None]
    plazo_maximo: Mapped[int]
    documentos_requeridos: Mapped[int]
    documentos_entregados: Mapped[int] = mapped_column(default=0)
    nivel_complejidad: Mapped[str] = mapped_column(String(10))
    impacto_servicio: Mapped[str] = mapped_column(String(10))
    prioridad_recomendada: Mapped[str | None] = mapped_column(String(10))
    prioridad_validada: Mapped[str | None] = mapped_column(String(10))
    probabilidad_estimada: Mapped[float | None]
    fecha_ultima_prediccion: Mapped[datetime | None]
    version_modelo: Mapped[str | None] = mapped_column(String(30))
    prediccion_pendiente: Mapped[bool] = mapped_column(default=True)
    demo_key: Mapped[str | None] = mapped_column(String(32), unique=True)

    @property
    def asunto_publico(self):
        prefix = "Demostración ficticia "
        return f"Solicitud de muestra {self.asunto[len(prefix):]}" if self.demo_key and self.asunto.startswith(prefix) else self.asunto

    @property
    def prioridad_operativa(self):
        return self.prioridad_validada or (None if self.prediccion_pendiente else self.prioridad_recomendada)

    @property
    def finalizado(self):
        return self.estado in TERMINAL

    @property
    def vencido(self):
        return not self.finalizado and (utc_now().date() - self.fecha_registro.date()).days > self.plazo_maximo


class Prediccion(db.Model):
    __tablename__ = "predicciones"
    __table_args__ = (CheckConstraint("probabilidad_estimada BETWEEN 0 AND 1"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tramite_id: Mapped[int] = mapped_column(ForeignKey("tramites.id"), index=True)
    prioridad_recomendada: Mapped[str] = mapped_column(String(10))
    probabilidad_estimada: Mapped[float]
    probabilidades: Mapped[dict] = mapped_column(JSON)
    caracteristicas: Mapped[dict] = mapped_column(JSON)
    version_modelo: Mapped[str] = mapped_column(String(30))
    fecha_prediccion: Mapped[datetime]
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    motivo: Mapped[str] = mapped_column(String(80))


class HistorialTramite(db.Model):
    __tablename__ = "historial_tramites"
    id: Mapped[int] = mapped_column(primary_key=True)
    tramite_id: Mapped[int] = mapped_column(ForeignKey("tramites.id"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    estado_anterior: Mapped[str | None] = mapped_column(String(20))
    estado_nuevo: Mapped[str] = mapped_column(String(20))
    accion: Mapped[str] = mapped_column(String(80))
    observacion: Mapped[str] = mapped_column(String(1000), default="")
    visible_ciudadano: Mapped[bool] = mapped_column(default=False)
    fecha: Mapped[datetime] = mapped_column(default=utc_now)


class Notificacion(db.Model):
    __tablename__ = "notificaciones"
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    tramite_id: Mapped[int | None] = mapped_column(ForeignKey("tramites.id"))
    postulacion_id: Mapped[int | None] = mapped_column(ForeignKey("postulaciones.id"), index=True)
    titulo: Mapped[str] = mapped_column(String(120))
    mensaje: Mapped[str] = mapped_column(String(300))
    tipo: Mapped[str] = mapped_column(String(20))
    leida: Mapped[bool] = mapped_column(default=False)
    fecha_creacion: Mapped[datetime] = mapped_column(default=utc_now)
    clave: Mapped[str] = mapped_column(String(100), unique=True)

