import click
from flask.cli import with_appcontext
from sqlalchemy import UniqueConstraint, inspect, select, text
from sqlalchemy.dialects.sqlite import insert

from .extensions import db
from .forms import AccountForm
from .models import Area, Role, User
from .services.accounts import active_admin_count, audit, identity_conflicts, lock_writes
from .services.catalog import training_catalog
from .tramite_models import TipoTramite


def catalog_areas():
    return {entry["area"] for entry in training_catalog().values()}


@click.command("init-db")
@with_appcontext
def init_db():
    names = catalog_areas()
    with db.engine.begin() as connection:
        connection.execute(text("BEGIN IMMEDIATE"))
        schema = inspect(connection)
        existing = set(schema.get_table_names())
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
        db.metadata.create_all(connection)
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
        email=click.prompt("Correo electrónico"),
    )
    if not form.validate():
        raise click.ClickException(" ".join(message for errors in form.errors.values() for message in errors))
    password = click.prompt("Contraseña (12 a 128 caracteres)", hide_input=True, confirmation_prompt=True)
    if not 12 <= len(password) <= 128:
        raise click.ClickException("La contraseña debe tener entre 12 y 128 caracteres.")
    user = User(username=form.username.data, nombres=form.nombres.data, apellidos=form.apellidos.data,
                email=form.email.data, role=Role.ADMINISTRADOR)
    user.set_password(password)
    lock_writes()
    if active_admin_count():
        raise click.ClickException("Ya existe un administrador activo.")
    conflicts = identity_conflicts(user.email, user.username)
    if conflicts:
        raise click.ClickException(" ".join(conflicts.values()))
    db.session.add(user)
    db.session.flush()
    audit("crear_usuario", "usuarios", f"Administrador inicial #{user.id}.")
    db.session.commit()
    click.echo("Administrador creado.")

