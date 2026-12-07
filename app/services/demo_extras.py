from datetime import timedelta
from hashlib import sha256
from io import BytesIO

from reportlab.pdfgen import canvas
from sqlalchemy import select

from app.completion_models import ApplicationEvent, ApplicationWorkflow, Convocatoria, Documento, Postulacion, Satisfaccion
from app.extensions import db
from app.models import utc_now
from app.tramite_models import Notificacion, Tramite
from .pdf_files import matches
from .display import demo_feedback
from .tramites import notify, record


def demo_pdf(message):
    stream = BytesIO()
    document = canvas.Canvas(stream)
    document.drawString(55, 770, "SIGEM - Ejemplo ficticio de demostracion")
    document.drawString(55, 740, message)
    document.save()
    return stream.getvalue()


def supplement_demo():
    items = db.session.scalars(select(Tramite).where(Tramite.demo_key.startswith("sigem-demo-"))
                               .order_by(Tramite.id)).all()
    added = 0
    for item in [entry for entry in items if not entry.finalizado and entry.documentos_requeridos][:4]:
        name = "sigem-demo-requisito.pdf"
        if db.session.scalar(select(Documento.id).where(Documento.tramite_id == item.id, Documento.nombre == name)):
            continue
        # Los expedientes ya gestionados no se alteran al ampliar la demostración.
        if db.session.scalar(select(Documento.id).where(Documento.tramite_id == item.id).limit(1)):
            continue
        for requirement in range(1, max(1, item.documentos_entregados) + 1):
            content = demo_pdf(f"Requisito {requirement} del expediente {item.codigo_expediente}")
            db.session.add(Documento(
                tramite_id=item.id, usuario_id=item.ciudadano_id, requisito=requirement,
                nombre=name if requirement == 1 else f"sigem-demo-requisito-{requirement}.pdf",
                contenido=content, huella=sha256(content).hexdigest(),
                estado="Validado" if item.documentos_entregados else "Pendiente",
            ))
        record(item, item.ciudadano, "documento_demo", "Documentos ficticios de demostración.", public=True)
        notify(item, item.ciudadano_id, "documento", "Documentos ficticios disponibles",
               f"Consulta los archivos de {item.codigo_expediente}.", "demo_pdf")
        added += 1
    for item in [entry for entry in items if entry.estado == "Resuelto"][:4]:
        if not db.session.scalar(select(Satisfaccion.id).where(Satisfaccion.tramite_id == item.id)):
            db.session.add(Satisfaccion(tramite_id=item.id, ciudadano_id=item.ciudadano_id,
                                        valoracion=3 + item.id % 3, comentario=demo_feedback(item.id)))
            added += 1
    if items and not db.session.scalar(select(Convocatoria.id).where(Convocatoria.demo_key == "sigem-demo-convocatoria")):
        today = utc_now().date()
        rules = ["Gestión documental", "Hojas de cálculo"]
        call = Convocatoria(titulo="Convocatoria ficticia · Asistencia administrativa",
                            descripcion="Ejemplo académico para revisar currículos de demostración.",
                            inicio=today - timedelta(days=1), cierre=today + timedelta(days=30),
                            estado="Publicada", requisitos=rules, demo_key="sigem-demo-convocatoria")
        db.session.add(call)
        db.session.flush()
        citizen_ids = list(dict.fromkeys(item.ciudadano_id for item in items))
        for citizen_id in citizen_ids[:2]:
            text = "Experiencia ficticia en gestión documental"
            entry = Postulacion(convocatoria_id=call.id, usuario_id=citizen_id, nombre="curriculo-ficticio.pdf",
                                contenido=demo_pdf(text), coincidencias=matches(text, rules),
                                verificados=[0], estado="En revisión", workflow=ApplicationWorkflow(estado="En revisión"))
            db.session.add(entry)
            db.session.flush()
            db.session.add(ApplicationEvent(postulacion_id=entry.id, usuario_id=citizen_id,
                                            accion="Presentación de postulación", estado="Presentado"))
            db.session.add(Notificacion(usuario_id=citizen_id, postulacion_id=entry.id, titulo="Postulación en revisión",
                                        mensaje="Consulta la convocatoria de demostración.", tipo="convocatoria",
                                        clave=f"cv:{entry.id}:demo"))
        added += 1
    return added

