from datetime import date, timedelta

from flask import abort, request

from .dates import utc_boundary


def parameter(name, maximum):
    value = request.args.get(name, "").strip()
    if len(value) > maximum:
        abort(400, f"El filtro {name} admite hasta {maximum} caracteres.")
    return value


def date_conditions(filters, column):
    try:
        start = date.fromisoformat(filters["desde"]) if filters["desde"] else None
        end = date.fromisoformat(filters["hasta"]) if filters["hasta"] else None
        if start and end and start > end:
            abort(400, "La fecha inicial debe ser anterior o igual a la final.")
        conditions = []
        if start:
            conditions.append(column >= utc_boundary(start))
        if end and end < date.max:
            conditions.append(column < utc_boundary(end + timedelta(days=1)))
        return conditions
    except (ValueError, OverflowError):
        abort(400, "Introduce fechas válidas en el formato indicado.")

