from datetime import timedelta

import click
from flask.cli import with_appcontext
from sqlalchemy import func, select

from .extensions import db
from .models import Role, User, utc_now
from .services.accounts import identity_conflicts, lock_writes
from .services.demo_extras import supplement_demo
from .services.deadlines import notify_deadlines
from .services.tramites import alert_high, change_state, evaluate, register
from .tramite_models import COMPLEXITIES, IMPACTS, TERMINAL, TipoTramite, Tramite


@click.command("reevaluar-tramites")
@with_appcontext
def reevaluate_open():
    notify_deadlines()
    ids = db.session.scalars(select(Tramite.id).where(Tramite.estado.not_in(TERMINAL))).all()
    db.session.rollback()
    created = pending = 0
    for item_id in ids:
        lock_writes()
        item = db.session.get(Tramite, item_id)
        if not item.finalizado:
            created += evaluate(item, "Reevaluación periódica")
            pending += item.prediccion_pendiente
        db.session.commit()
    click.echo(f"Expedientes revisados: {len(ids)}. Predicciones nuevas: {created}. Pendientes: {pending}.")


def demo_count():
    return db.session.scalar(select(func.count(Tramite.id)).where(
        Tramite.demo_key.startswith("sigem-demo-")
    ))


@click.command("generar-demo")
@with_appcontext
def demo_data():
    if demo_count():
        lock_writes()
        added = supplement_demo()
        db.session.commit()
        click.echo(f"Expedientes de demostración conservados. Ejemplos complementarios agregados: {added}.")
        return
    db.session.rollback()
    password = click.prompt("Contraseña para las cuentas ficticias (12 a 128 caracteres)",
                            hide_input=True, confirmation_prompt=True)
    if not 12 <= len(password) <= 128 or not password.strip():
        raise click.ClickException("Usa una contraseña de 12 a 128 caracteres.")
    lock_writes()
    if demo_count():
        db.session.rollback()
        click.echo("La demostración ya fue cargada.")
        return
    kinds = db.session.scalars(select(TipoTramite).where(TipoTramite.activo.is_(True))
                               .order_by(TipoTramite.id)).all()
    kinds = [kind for kind in kinds if kind.area.activo]
    if not kinds:
        raise click.ClickException("Inicializa el catálogo y activa sus áreas primero.")

    def new_account(username, role, area_id=None):
        email = f"{username}@example.test"
        if identity_conflicts(email, username):
            raise click.ClickException("Existe una cuenta con un identificador reservado para la demostración.")
        demo_dni = f"{(98000000 if role == Role.TRABAJADOR else 99000000) + int(username.rsplit('.', 1)[-1][1:]):08d}"
        if db.session.scalar(select(User.id).where(User.dni == demo_dni)):
            raise click.ClickException("Un identificador de prueba ya está en uso.")
        user = User(username=username, nombres="Cuenta de prueba", apellidos="Demostración", dni=demo_dni,
                    email=email, role=role, area_id=area_id)
        user.set_password(password)
        db.session.add(user)
        return user

    citizens = [new_account(f"sigem.demo.c{i}", Role.CIUDADANO) for i in range(1, 5)]
    workers = {area_id: new_account(f"sigem.demo.t{i}", Role.TRABAJADOR, area_id)
               for i, area_id in enumerate(sorted({kind.area_id for kind in kinds}), 1)}
    db.session.flush()
    items = []
    for index in range(40):
        kind = kinds[index % len(kinds)]
        item = register(
            citizens[(index // 3) % len(citizens)], kind, f"Solicitud de muestra {index + 1:02d}",
            "Expediente simulado para fines académicos.",
            registered=utc_now() - timedelta(days=(index * 3) % 49),
            demo_key=f"sigem-demo-{index + 1:02d}",
        )
        items.append(item)
        worker = workers[kind.area_id]
        states = (
            (), ("En revisión",), ("En revisión", "Observado"),
            ("En revisión", "En proceso"), ("En revisión", "En proceso", "Resuelto"),
        )[index % 5]
        item.documentos_entregados = index % (item.documentos_requeridos + 1)
        item.nivel_complejidad = COMPLEXITIES[index % len(COMPLEXITIES)]
        item.impacto_servicio = IMPACTS[(index + 1) % len(IMPACTS)]
        for state in states:
            if state == "Resuelto":
                evaluate(item, "Revisión de demostración", worker)
            change_state(item, state, "Actualización ficticia de demostración.", worker)
    for item in items:
        evaluate(item, "Revisión de demostración")
        alert_high(item)
    supplement_demo()
    db.session.commit()
    click.echo("40 expedientes ficticios creados.")
    click.echo("Ciudadanos: sigem.demo.c1 a sigem.demo.c4 @example.test.")
    click.echo(f"Trabajadores: sigem.demo.t1 a sigem.demo.t{len(workers)} @example.test.")

