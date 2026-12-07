from threading import Thread

from sqlalchemy import func, select

from app.extensions import db
from app.models import utc_now
from app.tramite_models import TERMINAL, Notificacion, Tramite
from .accounts import lock_writes
from .tramites import area_recipients, notify


CHECK_SECONDS = 60


def notify_deadlines():
    exists = select(Notificacion.id).where(
        Notificacion.clave == Tramite.id.cast(db.String) + ":" + Tramite.ciudadano_id.cast(db.String) + ":vencimiento"
    ).correlate(Tramite).exists()
    candidates = db.session.scalars(select(Tramite.id).where(
        Tramite.estado.not_in(TERMINAL), ~exists,
        func.julianday(utc_now().date().isoformat()) - func.julianday(func.date(Tramite.fecha_registro)) > Tramite.plazo_maximo,
    ).order_by(Tramite.id).limit(100)).all()
    db.session.rollback()
    if not candidates:
        return
    lock_writes()
    for item in db.session.scalars(select(Tramite).where(Tramite.id.in_(candidates))):
        if item.vencido:
            notify(item, item.ciudadano_id, "vencimiento", "Plazo de atención superado",
                   f"Consulta el estado de {item.codigo_expediente}.", "vencimiento")
            for recipient in area_recipients(item, fallback=False):
                notify(item, recipient, "vencimiento", "Plazo de atención superado",
                       f"Revisa el expediente {item.codigo_expediente}.", "vencimiento")
    db.session.commit()


def start_deadline_monitor(app):
    from time import sleep

    def monitor():
        while True:
            try:
                with app.app_context():
                    notify_deadlines()
            except Exception:
                app.logger.exception("No se pudo comprobar el plazo de los expedientes.")
            sleep(CHECK_SECONDS)

    Thread(target=monitor, name="sigem-vencimientos", daemon=True).start()

