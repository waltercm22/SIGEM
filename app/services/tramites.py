from dataclasses import asdict

from flask import current_app
from sqlalchemy import case, func, select
from sqlalchemy.dialects.sqlite import insert

from app.extensions import db
from app.models import Role, User, utc_now
from app.tramite_models import TERMINAL, HistorialTramite, Notificacion, Prediccion, Tramite
from .accounts import audit
from .display import label
from . import prediction


def scope(user):
    if user.role == Role.CIUDADANO:
        return (Tramite.ciudadano_id == user.id,)
    if user.role == Role.TRABAJADOR:
        return (Tramite.area_id == user.area_id,)
    return ()


def priority_expression():
    return func.coalesce(Tramite.prioridad_validada, case(
        (Tramite.prediccion_pendiente.is_(False), Tramite.prioridad_recomendada)
    ))


def latest_prediction(item):
    return db.session.scalar(select(Prediccion).where(Prediccion.tramite_id == item.id)
                             .order_by(Prediccion.id.desc()).limit(1))


def features_for(item):
    count = db.session.scalar(select(func.count(Tramite.id)).where(
        Tramite.area_id == item.area_id, Tramite.estado.not_in(TERMINAL), Tramite.id != item.id
    ))
    return {
        "tipo_tramite": item.tipo.nombre,
        "area_responsable": item.area.nombre,
        "dias_transcurridos": max(0, (utc_now().date() - item.fecha_registro.date()).days),
        "plazo_maximo": item.plazo_maximo,
        "documentos_requeridos": item.documentos_requeridos,
        "documentos_entregados": item.documentos_entregados,
        "carga_area": count,
        "nivel_complejidad": item.nivel_complejidad,
        "impacto_servicio": item.impacto_servicio,
    }


def notify(item, user_id, kind, title, message, event_key, when=None):
    db.session.execute(insert(Notificacion).values(
        tramite_id=item.id, usuario_id=user_id, titulo=title, mensaje=message,
        tipo=kind, clave=f"{item.id}:{user_id}:{event_key}", fecha_creacion=when or utc_now(),
    ).on_conflict_do_nothing(index_elements=[Notificacion.clave]))


def area_recipients(item, *, fallback=True):
    workers = select(User.id).where(
        User.role == Role.TRABAJADOR, User.activo.is_(True), User.area_id == item.area_id
    )
    if item.demo_key:
        workers = workers.where(User.email.startswith("sigem.demo.t"), User.email.endswith("@example.test"))
    recipients = db.session.scalars(workers).all()
    if not recipients and not item.demo_key and fallback:
        recipients = db.session.scalars(select(User.id).where(
            User.role == Role.ADMINISTRADOR, User.activo.is_(True)
        )).all()
    return recipients


def alert_high(item):
    if item.finalizado or item.prioridad_operativa != "Alta":
        return
    for recipient in area_recipients(item):
        notify(item, recipient, "prioridad", "Revisar expediente de prioridad alta",
               f"Revisa la prioridad de {item.codigo_expediente}.", "alta")


def evaluate(item, reason, actor=None):
    if item.finalizado:
        return False
    features = features_for(item)
    previous = latest_prediction(item)
    try:
        model_version = prediction.model_info()["version_modelo"]
        if previous and previous.version_modelo == model_version and previous.caracteristicas == features:
            item.prediccion_pendiente = False
            alert_high(item)
            return False
        estimate = prediction.predict(features)
    except Exception:
        current_app.logger.exception("Predicción no disponible para expediente %s", item.id)
        item.prediccion_pendiente = True
        return False
    item.prioridad_recomendada = estimate.prioridad_recomendada
    item.probabilidad_estimada = estimate.probabilidad_estimada
    item.fecha_ultima_prediccion = estimate.fecha_prediccion
    item.version_modelo = estimate.version_modelo
    item.prediccion_pendiente = False
    db.session.add(Prediccion(tramite_id=item.id, usuario_id=actor.id if actor is not None else None,
                              motivo=reason, **asdict(estimate)))
    audit("predecir_prioridad", "tramites", f"Expediente #{item.id}.", actor)
    alert_high(item)
    return True


def record(item, actor, action, observation="", previous=None, public=False, when=None):
    event = HistorialTramite(tramite_id=item.id, usuario_id=actor.id if actor is not None else None,
                           accion=action, observacion=observation, estado_anterior=previous,
                           estado_nuevo=item.estado, visible_ciudadano=public, fecha=when or utc_now())
    db.session.add(event)
    audit(action, "tramites", f"Expediente #{item.id}.", actor)
    return event


def register(citizen, kind, subject, description, *, registered=None, demo_key=None):
    # Todos los escritores reservan el identificador dentro de BEGIN IMMEDIATE.
    now = registered or utc_now()
    next_id = db.session.scalar(select(func.coalesce(func.max(Tramite.id), 0) + 1))
    item = Tramite(
        id=next_id, codigo_expediente=f"EXP-{now.year}-{next_id:06d}", ciudadano_id=citizen.id,
        tipo=kind, area=kind.area, asunto=subject, descripcion=description,
        fecha_registro=now, fecha_actualizacion=now, plazo_maximo=kind.plazo_maximo,
        documentos_requeridos=kind.documentos_requeridos, nivel_complejidad=kind.nivel_complejidad,
        impacto_servicio=kind.impacto_servicio, demo_key=demo_key,
    )
    db.session.add(item)
    db.session.flush()
    record(item, citizen, "registrar_tramite", public=True, when=now)
    notify(item, citizen.id, "registro", "Solicitud registrada",
           f"Se registró {item.codigo_expediente}. Área responsable: {label(item.area.nombre)}.", "registro", when=now)
    for recipient in area_recipients(item, fallback=False):
        notify(item, recipient, "asignacion", "Solicitud asignada a tu área",
               f"Consulta el expediente {item.codigo_expediente}.", "area")
    evaluate(item, "Registro inicial", citizen)
    return item


def change_state(item, state, observation, actor):
    old = item.estado
    item.estado = state
    if actor.role == Role.TRABAJADOR:
        item.trabajador_id = actor.id
    if state in TERMINAL:
        item.fecha_resolucion = utc_now()
    event = record(item, actor, "cambiar_estado", observation, previous=old, public=True)
    db.session.flush()
    title = {"Observado": "Documentación por subsanar", "Resuelto": "Expediente resuelto",
             "Rechazado": "Decisión desfavorable registrada"}.get(
        state, "Estado actualizado"
    )
    notify(item, item.ciudadano_id, "estado", title,
           f"{item.codigo_expediente} pasó a {state}.", f"estado:{event.id}")
    if state in TERMINAL:
        notify(item, item.ciudadano_id, "valoracion", "Ya puedes calificar la atención",
               f"Comparte tu valoración de {item.codigo_expediente}.", "valorar")

