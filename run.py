from waitress import serve
from sqlalchemy import inspect
from app import create_app
from app.extensions import db
from app.services.deadlines import start_deadline_monitor


if __name__ == "__main__":

    app = create_app()
    with app.app_context():
        schema = inspect(db.engine)
        installed = set(schema.get_table_names())
        if any(table.name not in installed or
               {column.name for column in table.columns} - {column["name"] for column in schema.get_columns(table.name)}
               for table in db.metadata.sorted_tables) or not any(
                   "'Rechazado'" in check["sqltext"] for check in schema.get_check_constraints("tramites")
               ):
            raise SystemExit(r"Actualiza SQLite con .\.venv\Scripts\python.exe -B -m flask --app app:create_app init-db")

    print("=" * 60, flush=True)
    print("SIGEM - SISTEMA INTELIGENTE DE GESTION MUNICIPAL")
    print("=" * 60)

    print("Servidor: Waitress")
    print("Host: 127.0.0.1")
    print("Puerto: 8000")
    print("Modo depuracion: Desactivado")

    print("\nSistema web:")
    print("http://127.0.0.1:8000/")

    print("\nEstado del servidor:")
    print("http://127.0.0.1:8000/health")

    print("\nPresiona Ctrl + C para detener el servidor.")
    print("=" * 60, flush=True)

    start_deadline_monitor(app)
    serve(app, host="127.0.0.1", port=8000)
