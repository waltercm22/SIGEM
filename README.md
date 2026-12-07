# SIGEM

Sistema Inteligente de Gestión Municipal. Proyecto académico de SENATI para el caso de la Municipalidad Provincial de Yau.

SIGEM ofrece autenticación, paneles por rol, gestión de expedientes municipales, notificaciones internas y recomendaciones de prioridad mediante el Random Forest local. Los administradores pueden consultar las métricas académicas del modelo en **Evaluación del modelo**. La evaluación del modelo se realizó con datos sintéticos y las estadísticas del panel proceden de SQLite.

## Requisitos

- Windows y Python 3.12.
- Entorno virtual del proyecto con las dependencias fijadas en `requirements.txt`.
- Si trasladas el proyecto a otro equipo, instala allí las dependencias en su entorno Python 3.12 con `python -m pip install -r requirements.txt`. Con un directorio local de ruedas compatible, usa `python -m pip install --no-index --find-links wheelhouse -r requirements.txt`.

Bootstrap 5.3.8 y Chart.js 4.5.1 se sirven desde archivos locales junto con sus licencias. La aplicación funciona sin Internet una vez instaladas las dependencias.

## Inicio en PowerShell

Desde la raíz del proyecto, genera una clave local aleatoria si todavía no tienes `.env`. El comando conserva un archivo existente.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    .\.venv\Scripts\python.exe -c "from pathlib import Path; from secrets import token_urlsafe; Path('.env').open('x', encoding='utf-8').write('SIGEM_SECRET_KEY=' + token_urlsafe(48) + '\n')"
}
```

Si ya tienes un `.env`, configura allí `SIGEM_SECRET_KEY` siguiendo `.env.example`. Git excluye `.env` y `instance/`.

Inicializa SQLite, crea el administrador inicial e inicia Waitress desde la raíz del proyecto.

```powershell
.\.venv\Scripts\python.exe -B -m flask --app app:create_app init-db
.\.venv\Scripts\python.exe -B -m flask --app app:create_app create-admin
.\.venv\Scripts\python.exe -B run.py
```

`init-db` actualiza una instalación anterior agregando las tablas de esta etapa y carga las áreas y tipos de trámite del catálogo en una sola transacción. Conserva las filas y las cuentas existentes. Si detecta una tabla incompatible, se detiene antes de aplicar cambios. Conserva la base original y prepara una migración respaldada para ese esquema. `create-admin` pide los datos y confirma la contraseña sin mostrarla en pantalla. Ejecútalo únicamente en instalaciones que aún necesiten un administrador inicial.

Abre [SIGEM](http://127.0.0.1:8000/) en el navegador. Waitress escucha en la interfaz local y Flask arranca con la depuración deshabilitada. La ruta [de estado](http://127.0.0.1:8000/health) verifica la conexión a SQLite y devuelve HTTP 200 o 503 según su disponibilidad.

## Verificación desde el navegador

1. **Administrador.** Inicia sesión con la cuenta creada por CLI. Abre **Usuarios** para buscar, filtrar, crear o editar cuentas, cambiar su estado o restablecer contraseñas. Para crear un trabajador, elige el rol **Trabajador** y un área activa. En **Áreas** puedes buscar, crear, editar la descripción y cambiar el estado de un área. Para desactivar un área, primero reasigna o desactiva sus trabajadores activos.
2. **Trabajador.** Cierra sesión e ingresa con la cuenta creada. El panel muestra su área asignada. Verifica que `/admin/usuarios` y `/admin/areas` devuelvan acceso restringido.
3. **Ciudadano.** Cierra sesión y selecciona **Regístrate como ciudadano**. Utiliza información ficticia, inicia sesión y abre **Mi perfil** para editar nombres, apellidos y correo. Cambia la contraseña desde el perfil con la contraseña actual. Verifica que `/panel/trabajador` y las páginas de administración devuelvan acceso restringido.

Los nombres importados se conservan tal como figuran en `data/catalogo_tramites.json`. Las áreas nuevas quedan disponibles para asignar trabajadores y aún no pertenecen a las categorías de entrenamiento del modelo. Los plazos, requisitos y criterios iniciales del catálogo son simulados.

## Expedientes, prioridades y notificaciones

1. Como ciudadano, abre **Mis trámites → Registrar solicitud**, elige el tipo y completa asunto y descripción. Anota el código de expediente y consulta el historial. El área y los requisitos se copian del catálogo al expediente.
2. Como trabajador del área asignada o administrador, abre **Expedientes** y busca el código. Usa **Actualizar estado** para atenderlo. Las transiciones permitidas son Registrado → En revisión, En revisión → Observado o En proceso, Observado → En revisión y En proceso → Observado o Resuelto. Las observaciones y resoluciones requieren una explicación visible para el ciudadano.
3. Usa **Evaluar expediente** para registrar cuántos documentos comprobó el personal y revisar la complejidad y el impacto. En **Prioridades y estimaciones** se pueden consultar la recomendación, las probabilidades por clase, la fecha y la versión. **Validar prioridad** guarda una decisión humana. Si difiere de la recomendación, o falta una predicción vigente, requiere un motivo interno. Una reevaluación conserva la prioridad validada y el historial anterior.
4. Abre **Notificaciones** para consultar los avisos y marcarlos como leídos. El contador se actualiza cada 30 segundos con la pestaña visible. El área recibe un aviso de prioridad alta por expediente y destinatario. Si el área no tiene trabajadores activos, se avisa a los administradores activos.

El modelo se carga una vez por proceso después de comprobar las versiones instaladas y la firma de entrada. Los días se cuentan por fechas UTC y la carga del área incluye sus otros expedientes abiertos, excluyendo el expediente evaluado. El plazo simulado aparece como superado al pasar el número de días indicado y solo se contabiliza en expedientes abiertos. Si la evaluación falla, el trámite sigue registrado y la recomendación queda pendiente. Los gráficos pueden consultarse sin Internet.

## Reevaluación y demostración

```powershell
.\.venv\Scripts\python.exe -B -m flask --app app:create_app reevaluar-tramites
.\.venv\Scripts\python.exe -B -m flask --app app:create_app generar-demo
```

`reevaluar-tramites` procesa expedientes abiertos y omite predicciones duplicadas cuando se mantienen las características y la versión. Para ejecutarlo periódicamente desde el Programador de tareas de Windows, configura el directorio de inicio como la raíz del proyecto, el programa como la ruta absoluta a `.venv\Scripts\python.exe` y los argumentos como `-B -m flask --app app:create_app reevaluar-tramites`.

`generar-demo` se ejecuta por separado. Pide una contraseña sin mostrarla y crea cuentas en el dominio ficticio `example.test` y 40 expedientes identificados como demostración. Las ejecuciones posteriores conservan las cuentas y no duplican los expedientes.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -B -m pip check
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q
```

Las pruebas usan una base temporal y datos ficticios.

## Estructura

| Ruta | Contenido |
|---|---|
| `app/__init__.py` | Application Factory y registro del Blueprint |
| `app/extensions.py`, `app/models.py` | SQLAlchemy, claves foráneas SQLite, Flask-Login, CSRF, usuarios, áreas y auditoría |
| `app/cli.py` | Inicialización de SQLite, carga de áreas y administrador inicial |
| `app/cli_tramites.py`, `app/tramite_models.py` | Demostración, reevaluación y entidades de expedientes |
| `app/services/prediction.py`, `app/services/tramites.py` | Inferencia, historial y alertas de expedientes |
| `app/routes/`, `app/forms.py`, `app/services/accounts.py` | Autenticación, paneles, administración, perfil y validaciones |
| `app/main.py`, `app/services/metrics.py` | Portada, estado y lectura de métricas |
| `app/templates/`, `app/static/` | Plantillas en español y recursos web locales |
| `config.py`, `run.py` | Configuración portable y arranque local |
| `data/`, `modelos/`, `machine_learning/`, `resultados/` | Datos, modelo, notebook y evaluación existentes |

Quedan pendientes los archivos PDF, la gestión documental avanzada, las convocatorias, los currículos, los reportes PDF y las encuestas de satisfacción.
