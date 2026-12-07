LABELS = {
    "Acceso a informacion publica": "Acceso a información pública",
    "Secretaria General": "Secretaría General",
    "Administracion": "Administración",
    "Licencia de construccion": "Licencia de construcción",
    "Desarrollo Economico": "Desarrollo Económico",
    "Atencion al Ciudadano": "Atención al Ciudadano",
    "Tramite tributario": "Trámite tributario",
    "Administracion Tributaria": "Administración Tributaria",
    "Constancia de posesion": "Constancia de posesión",
    "Solicitud de servicios publicos": "Solicitud de servicios públicos",
}


def label(value):
    return LABELS.get(value, value)


def masked(value):
    return "••••" + value[-4:] if value else "Pendiente"


def demo_feedback(item_id):
    options = (
        "Pude revisar el estado de mi solicitud sin tener que volver a la oficina.",
        "La observación fue clara, aunque me habría ayudado ver los requisitos desde el inicio.",
        "Recibí el aviso de resolución y encontré el expediente con facilidad.",
        "El seguimiento fue sencillo. Me gustaría recibir una explicación más detallada al cierre.",
    )
    return options[item_id % len(options)]

