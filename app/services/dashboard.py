from sqlalchemy import func, select

from app.extensions import db
from app.models import Area, Role, utc_now
from app.tramite_models import Tramite
from .tramites import priority_expression, scope


def dashboard(user):
    conditions = scope(user)
    total = func.count(Tramite.id)

    def count_where(expression):
        return func.count(Tramite.id).filter(expression)

    priority = priority_expression()
    summary = db.session.execute(select(
        total, count_where(Tramite.estado.in_(("Registrado", "En revisión", "Observado"))),
        count_where(Tramite.estado == "En proceso"), count_where(Tramite.estado == "Resuelto"),
        count_where((priority == "Alta") & (Tramite.estado != "Resuelto")),
        count_where((Tramite.estado != "Resuelto") &
                    (func.julianday(utc_now().date().isoformat()) -
                     func.julianday(func.date(Tramite.fecha_registro)) > Tramite.plazo_maximo)),
    ).where(*conditions)).one()
    recent = db.session.scalars(select(Tramite).where(*conditions)
                                .order_by(Tramite.fecha_registro.desc(), Tramite.id.desc()).limit(8)).all()
    charts = {}
    if user.role != Role.CIUDADANO:
        groups = (
            ("Trámites por área", Area.nombre, True),
            ("Distribución de estados", Tramite.estado, False),
            ("Distribución de prioridades", func.coalesce(priority, "Pendiente"), False),
            ("Solicitudes por mes", func.strftime("%Y-%m", Tramite.fecha_registro), False),
        )
        for title, dimension, join_area in groups:
            query = select(dimension, total).select_from(Tramite).where(*conditions)
            if join_area:
                query = query.join(Area, Tramite.area_id == Area.id)
            charts[title] = [list(row) for row in db.session.execute(
                query.group_by(dimension).order_by(dimension)
            )]
    return summary, recent, charts

