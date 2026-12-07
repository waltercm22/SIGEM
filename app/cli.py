from contextlib import contextmanager

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import UniqueConstraint, inspect, select, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.schema import CreateTable

from .extensions import db
from .forms import AccountForm, EmailForm
from .models import Area, Role, User, session_token
from .services.accounts import active_admin_count, audit, identity_conflicts, lock_writes
from .services.catalog import training_catalog
from .services.access import revoke
from .services.mail import fictional
from .tramite_models import TipoTramite, Tramite


def catalog_areas():
    return {entry["area"] for entry in training_catalog().values()}


def add_columns(connection, schema, existing):
    additions = {
        "users": {
            "dni": "VARCHAR(8) CHECK (dni IS NULL OR (length(dni) = 8 AND dni NOT GLOB '*[^0-9]*'))",
            "celular": "VARCHAR(9) CHECK (celular IS NULL OR (length(celular) = 9 AND substr(celular,1,1) = '9' AND celular NOT GLOB '*[^0-9]*'))",
            "foto": "BLOB",
        },
        "notificaciones": {"postulacion_id": "INTEGER REFERENCES postulaciones (id)"},
    }
    for table, fields in additions.items():
        if table not in existing:
            continue
        columns = {column["name"] for column in schema.get_columns(table)}
        for name, definition in fields.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
    schema.clear_cache()


def ensure_identity(connection):
    invalid = connection.scalar(text("""
        SELECT 1 FROM users WHERE (dni IS NOT NULL AND (length(dni) <> 8 OR dni GLOB '*[^0-9]*'))
            OR (celular IS NOT NULL AND (length(celular) <> 9 OR substr(celular,1,1) <> '9'
                OR celular GLOB '*[^0-9]*'))
        UNION ALL SELECT 1 FROM users WHERE dni IS NOT NULL GROUP BY dni HAVING count(*) > 1 LIMIT 1
    """))
    if invalid:
        raise click.ClickException("Hay identificadores duplicados o datos de contacto incompatibles. La actualización se canceló.")
    connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_dni_unique ON users (dni)"))
    connection.execute(text("""
        CREATE TRIGGER IF NOT EXISTS users_dni_immutable BEFORE UPDATE OF dni ON users
        WHEN OLD.dni IS NOT NULL AND NEW.dni IS NOT OLD.dni
        BEGIN SELECT RAISE(ABORT, 'El DNI registrado es inmutable'); END
    """))
    connection.execute(text("""
        CREATE TRIGGER IF NOT EXISTS users_dni_required BEFORE INSERT ON users
        WHEN NEW.dni IS NULL
        BEGIN SELECT RAISE(ABORT, 'Las nuevas cuentas requieren DNI'); END
    """))


@contextmanager
def migration_connection():
    with db.engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connection.commit()
        try:
            with connection.begin():
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                yield connection
                if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                    raise click.ClickException("La migración produjo referencias inválidas y se revirtió.")
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys = ON")
            connection.commit()


def migrate_tramite_states(connection):
    current = connection.scalar(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='tramites'"))
    if "'Rechazado'" in current:
        return
    indexes_and_triggers = connection.scalars(text("""
        SELECT sql FROM sqlite_master WHERE tbl_name='tramites'
        AND type IN ('index','trigger') AND sql IS NOT NULL
    """)).all()
    table = Tramite.__table__
    ddl = str(CreateTable(table).compile(connection)).replace("CREATE TABLE tramites", "CREATE TABLE tramites_migracion", 1)
    fields = ", ".join(f'"{column.name}"' for column in table.columns)
    connection.exec_driver_sql(ddl)
    connection.exec_driver_sql(f"INSERT INTO tramites_migracion ({fields}) SELECT {fields} FROM tramites")
    connection.exec_driver_sql("DROP TABLE tramites")
    connection.exec_driver_sql("ALTER TABLE tramites_migracion RENAME TO tramites")
    for sql in indexes_and_triggers:
        connection.exec_driver_sql(sql)
    for index in table.indexes:
        index.create(connection, checkfirst=True)


@click.command("init-db")
@with_appcontext
def init_db():
    names = catalog_areas()
    with migration_connection() as connection:
        schema = inspect(connection)
        existing = set(schema.get_table_names())
        add_columns(connection, schema, existing)
        for table in db.metadata.sorted_tables:
            if table.name not in existing:
                continue
            columns = {column["name"]: column for column in schema.get_columns(table.name)}
            foreign_keys = {
                (tuple(key["constrained_columns"]), key["referred_table"], tuple(key["referred_columns"]))
                for key in schema.get_foreign_keys(table.name)
            }
            expected_keys = {
                ((key.parent.name,), key.column.table.name, (key.column.name,))
                for key in table.foreign_keys
            }
            if (set(columns) != set(table.columns.keys()) or foreign_keys != expected_keys
                    or any(columns[col.name]["nullable"] != col.nullable for col in table.columns)
                    or schema.get_pk_constraint(table.name)["constrained_columns"]
                    != list(table.primary_key.columns.keys())
                    or {tuple(constraint["column_names"]) for constraint in schema.get_unique_constraints(table.name)}
                    != {tuple(key.columns.keys()) for key in table.constraints
                        if isinstance(key, UniqueConstraint)}):
                raise click.ClickException(
                    f"Esquema incompatible en {table.name}. Conserva la base y prepara una migración "
                    "con respaldo antes de continuar."
                )
        if "tramites" in existing:
            migrate_tramite_states(connection)
        db.metadata.create_all(connection)
        ensure_identity(connection)
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_notificaciones_postulacion_id ON notificaciones (postulacion_id)"))
        connection.execute(text("""
            UPDATE notificaciones AS n SET postulacion_id = (
                SELECT p.id FROM postulaciones p WHERE n.clave LIKE 'cv:' || p.id || ':%'
            ) WHERE n.postulacion_id IS NULL AND n.tipo = 'convocatoria' AND n.clave LIKE 'cv:%'
        """))
        connection.execute(text("""
            INSERT INTO postulacion_flujo (postulacion_id, estado)
            SELECT id, CASE estado WHEN 'Recibida' THEN 'Presentado'
                WHEN 'Observada' THEN 'Observado'
                WHEN 'Revisión concluida' THEN 'Revisión finalizada' ELSE estado END
            FROM postulaciones WHERE id NOT IN (SELECT postulacion_id FROM postulacion_flujo)
        """))
        connection.execute(text("""
            INSERT INTO postulacion_historial (postulacion_id, accion, estado, observacion, fecha)
            SELECT p.id, 'Estado importado', f.estado, p.observacion, p.fecha
            FROM postulaciones p JOIN postulacion_flujo f ON f.postulacion_id = p.id
            WHERE p.id NOT IN (SELECT postulacion_id FROM postulacion_historial)
        """))
        for name in sorted(names):
            connection.execute(insert(Area).values(nombre=name).on_conflict_do_nothing(
                index_elements=[Area.nombre]
            ))
        areas = dict(connection.execute(select(Area.nombre, Area.id)).all())
        for name, item in training_catalog().items():
            connection.execute(insert(TipoTramite).values(
                nombre=name, area_id=areas[item["area"]], plazo_maximo=item["plazo"],
                documentos_requeridos=item["documentos"],
                descripcion="Tipo del catálogo académico de SIGEM.",
            ).on_conflict_do_nothing(index_elements=[TipoTramite.nombre]))
    click.echo(f"Base inicializada. Áreas: {len(names)}. Tipos del catálogo: {len(training_catalog())}.")


@click.command("create-admin")
@with_appcontext
def create_admin():
    if not {"users", "areas", "auditoria"}.issubset(inspect(db.engine).get_table_names()):
        raise click.ClickException("Ejecuta init-db primero.")
    if active_admin_count():
        raise click.ClickException("Ya existe un administrador activo. Usa la administración de usuarios.")
    db.session.rollback()

    form = AccountForm(
        meta={"csrf": False}, username=click.prompt("Nombre de usuario"),
        nombres=click.prompt("Nombres"), apellidos=click.prompt("Apellidos"),
        email=click.prompt("Correo electrónico"), dni=click.prompt("DNI (8 dígitos)", hide_input=True),
    )
    if not form.validate():
        raise click.ClickException(" ".join(message for errors in form.errors.values() for message in errors))
    password = click.prompt("Contraseña (12 a 128 caracteres)", hide_input=True, confirmation_prompt=True)
    if not 12 <= len(password) <= 128:
        raise click.ClickException("La contraseña debe tener entre 12 y 128 caracteres.")
    user = User(username=form.username.data, nombres=form.nombres.data, apellidos=form.apellidos.data,
                email=form.email.data, dni=form.dni.data, role=Role.ADMINISTRADOR)
    user.set_password(password)
    lock_writes()
    if active_admin_count():
        raise click.ClickException("Ya existe un administrador activo.")
    conflicts = identity_conflicts(user.email, user.username, dni=user.dni)
    if conflicts:
        raise click.ClickException(" ".join(conflicts.values()))
    db.session.add(user)
    db.session.flush()
    audit("crear_usuario", "usuarios", f"Administrador inicial #{user.id}.")
    db.session.commit()
    click.echo("Administrador creado.")


@click.command("cambiar-correo-demo")
@with_appcontext
def change_demo_email():
    if current_app.config["MAIL_MODE"] != "real":
        raise click.ClickException("Usa MAIL_MODE=real para actualizar una cuenta ficticia de la base habitual.")
    username = click.prompt("Nombre de usuario existente").strip().lower()
    email = click.prompt("Nuevo correo propio y accesible", confirmation_prompt=True).strip().lower()
    form = EmailForm(meta={"csrf": False}, email=email)
    if fictional(email) or not form.validate():
        raise click.ClickException("Indica una dirección válida que puedas consultar.")
    lock_writes()
    user = db.session.scalar(select(User).where(User.username == username))
    if not user or not fictional(user.email):
        raise click.ClickException("Este comando solo cambia correos de cuentas ficticias existentes.")
    if identity_conflicts(email, exclude_id=user.id):
        raise click.ClickException("El correo ya pertenece a una cuenta.")
    user.email = email
    user.session_id = session_token()
    revoke(user.id, all_sessions=True)
    audit("cambiar_correo_demo", "usuarios", f"Cuenta #{user.id}.")
    db.session.commit()
    click.echo("Correo actualizado. Prueba el acceso con contraseña y código.")

