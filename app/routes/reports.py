from flask import Blueprint
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Role
from app.routes.tramites import filtered_expedientes, find_item, visible_history
from app.services.accounts import roles_required
from app.services.metrics import load_metrics
from app.services.dates import lima
from app.services.display import label
from app.services.prediction import model_info
from app.services.reports import report


bp = Blueprint("reports", __name__, url_prefix="/reportes")


@bp.get("/tramites.pdf")
@login_required
def expedientes():
    query, filters = filtered_expedientes()
    items = db.session.scalars(query).all()
    active = ", ".join(f"{key}: {value}" for key, value in filters.items() if value)
    staff = current_user.role != Role.CIUDADANO
    return report("Reporte de expedientes", ["Código", "Asunto", "Área", "Estado",
                  *(["Prioridad"] if staff else []), "Registro"],
                  [(item.codigo_expediente, item.asunto_publico, label(item.area.nombre), item.estado,
                    *([item.prioridad_operativa] if staff else []), lima(item.fecha_registro)) for item in items],
                  "sigem-tramites.pdf", notes=(f"Filtros: {active or 'todos los permitidos'}", f"Total: {len(items)}"))


@bp.get("/tramites/<int:item_id>.pdf")
@login_required
def expediente(item_id):
    item = find_item(item_id)
    notes = [item.asunto_publico, item.descripcion, f"Área: {label(item.area.nombre)} · Estado: {item.estado}",
             f"Plazo de referencia: {item.plazo_maximo} días"]
    if current_user.role != Role.CIUDADANO:
        notes.append(f"Prioridad operativa: {item.prioridad_operativa or 'Pendiente'}")
    return report(f"Ficha {item.codigo_expediente}", ["Fecha", "Acción", "Estado", "Observación"],
                  [(lima(event.fecha), event.accion.replace("_", " "),
                    event.estado_nuevo, event.observacion) for event in visible_history(item)],
                  f"{item.codigo_expediente}.pdf",
                  notes=notes)


@bp.get("/modelo.pdf")
@roles_required(Role.ADMINISTRADOR)
def model():
    metrics = load_metrics()
    info = model_info()
    scores = {"Exactitud": "accuracy", "Precisión macro": "precision_macro", "Sensibilidad macro": "recall_macro",
              "F1 macro": "f1_macro", "Sensibilidad de prioridad alta": "recall_prioridad_alta",
              "Exactitud de referencia": "accuracy_modelo_base", "F1 de referencia": "f1_modelo_base"}
    rows = [(label, f"{metrics[key]:.2%}") for label, key in scores.items()]
    labels = metrics["orden_clases_matriz"]
    rows.extend((f"Matriz · real {label}", " / ".join(f"{target}: {value}" for target, value in zip(labels, values)))
                for label, values in zip(labels, metrics["matriz_confusion"]))
    return report("Evaluación del modelo Random Forest", ["Indicador", "Resultado"], rows,
                  "sigem-evaluacion-modelo.pdf",
                  notes=("Entrenamiento y evaluación con datos sintéticos.",
                         f"{info['registros_prueba']} registros de prueba."))

