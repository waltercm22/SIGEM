# SIGEM

Sistema Inteligente de Gestión Municipal. Proyecto académico de SENATI para el caso de la Municipalidad Provincial de Yau.

La primera etapa ofrece una portada institucional, navegación inicial y la evaluación del modelo Random Forest con datos sintéticos. La gestión administrativa, la autenticación y la recomendación de prioridades figuran como pendientes.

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
.\.venv\Scripts\python.exe -B run.py
```

Si ya tienes un `.env`, configura allí `SIGEM_SECRET_KEY` siguiendo `.env.example`. Git excluye `.env` y `instance/`.

Abre [SIGEM](http://127.0.0.1:8000/) en el navegador. Waitress escucha en la interfaz local y Flask arranca con la depuración deshabilitada. La ruta [de estado](http://127.0.0.1:8000/health) verifica la conexión a SQLite y devuelve HTTP 200 o 503 según su disponibilidad. SQLite abre o crea `instance/sigem.db` en la primera conexión.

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
| `app/extensions.py`, `app/models.py` | SQLAlchemy, Flask-Login, CSRF y modelo base de usuario con roles |
| `app/main.py`, `app/services/metrics.py` | Portada, estado y lectura de métricas |
| `app/templates/`, `app/static/` | Plantillas en español y recursos web locales |
| `config.py`, `run.py` | Configuración portable y arranque local |
| `data/`, `modelos/`, `machine_learning/`, `resultados/` | Datos, modelo, notebook y evaluación existentes |

La creación del esquema de usuarios queda para la etapa de autenticación. El artefacto Joblib se conserva para la futura integración de predicciones.
