# SIGEM

Sistema Inteligente de Gestión Municipal. Proyecto académico de SENATI para el caso de la Municipalidad Provincial de Yau.

SIGEM ofrece una portada institucional con la evaluación académica del modelo Random Forest, registro de ciudadanos, inicio de sesión, paneles por rol, perfil, administración de usuarios y áreas, y auditoría inicial. Las métricas de la portada proceden de datos sintéticos.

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

`init-db` conserva las filas y vuelve a verificar las áreas del catálogo cada vez que se ejecuta. Si detecta una tabla incompatible, se detiene antes de aplicar cambios. Conserva la base original y prepara una migración respaldada para ese esquema. `create-admin` pide los datos y confirma la contraseña sin mostrarla en pantalla. Ejecútalo una vez para el administrador inicial.

Abre [SIGEM](http://127.0.0.1:8000/) en el navegador. Waitress escucha en la interfaz local y Flask arranca con la depuración deshabilitada. La ruta [de estado](http://127.0.0.1:8000/health) verifica la conexión a SQLite y devuelve HTTP 200 o 503 según su disponibilidad.

## Verificación desde el navegador

1. **Administrador.** Inicia sesión con la cuenta creada por CLI. Abre **Usuarios** para buscar, filtrar, crear o editar cuentas, cambiar su estado o restablecer contraseñas. Para crear un trabajador, elige el rol **Trabajador** y un área activa. En **Áreas** puedes buscar, crear, editar la descripción y cambiar el estado de un área. Para desactivar un área, primero reasigna o desactiva sus trabajadores activos.
2. **Trabajador.** Cierra sesión e ingresa con la cuenta creada. El panel muestra su área asignada. Verifica que `/admin/usuarios` y `/admin/areas` devuelvan acceso restringido.
3. **Ciudadano.** Cierra sesión y selecciona **Regístrate como ciudadano**. Utiliza información ficticia, inicia sesión y abre **Mi perfil** para editar nombres, apellidos y correo. Cambia la contraseña desde el perfil con la contraseña actual. Verifica que `/panel/trabajador` y las páginas de administración devuelvan acceso restringido.

Los nombres importados se conservan tal como figuran en `data/catalogo_tramites.json`. Las áreas nuevas quedan disponibles para asignar trabajadores y aún no pertenecen a las categorías de entrenamiento del modelo.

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
| `app/routes/`, `app/forms.py`, `app/services/accounts.py` | Autenticación, paneles, administración, perfil y validaciones |
| `app/main.py`, `app/services/metrics.py` | Portada, estado y lectura de métricas |
| `app/templates/`, `app/static/` | Plantillas en español y recursos web locales |
| `config.py`, `run.py` | Configuración portable y arranque local |
| `data/`, `modelos/`, `machine_learning/`, `resultados/` | Datos, modelo, notebook y evaluación existentes |

La gestión de trámites, documentos, convocatorias, currículos, notificaciones, reportes y predicciones web queda pendiente. El artefacto Joblib se conserva para la futura integración de predicciones.
