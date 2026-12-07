# SIGEM

Sistema Inteligente de Gestión Municipal. Proyecto académico de SENATI para el caso de la Municipalidad Provincial de Yau.

SIGEM ofrece autenticación, paneles por rol, expedientes municipales, revisión documental, convocatorias y currículos, reportes PDF, satisfacción ciudadana, notificaciones y auditoría. El Random Forest local emite recomendaciones sujetas a supervisión humana. Su evaluación se realizó con datos sintéticos y las estadísticas administrativas proceden de SQLite.

## Requisitos

- Windows y Python 3.12.
- Entorno virtual del proyecto con las dependencias fijadas en `requirements.txt`.
- Si trasladas el proyecto a otro equipo, instala allí las dependencias en su entorno Python 3.12 con `python -m pip install -r requirements.txt`. Con un directorio local de ruedas compatible, usa `python -m pip install --no-index --find-links wheelhouse -r requirements.txt`.

Bootstrap 5.3.8 y Chart.js 4.5.1 se sirven desde archivos locales junto con sus licencias. La aplicación funciona sin Internet una vez instaladas las dependencias.

## Instalación y actualización en Windows

En un equipo nuevo con Python 3.12, abre PowerShell en la carpeta extraída.

```powershell
.\INSTALAR.bat
.\.venv\Scripts\python.exe -B -m flask --app app:create_app create-admin
.\INICIAR.bat
```

El instalador crea el entorno virtual si falta, instala las versiones de `requirements.txt`, genera una clave local cuando falta `.env` y actualiza SQLite. Si ya tienes un administrador, conserva su cuenta y omite `create-admin`.

### Actualizar una instalación existente

Desde la raíz del proyecto, genera una clave local aleatoria si todavía no tienes `.env`. El comando conserva un archivo existente.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    .\.venv\Scripts\python.exe -c "from pathlib import Path; from secrets import token_urlsafe; Path('.env').open('x', encoding='utf-8').write('SIGEM_SECRET_KEY=' + token_urlsafe(48) + '\n')"
}
```

Si ya tienes un `.env`, configura allí `SIGEM_SECRET_KEY` siguiendo `.env.example`. Git excluye `.env` y `instance/`.

Detén Waitress y ejecuta la actualización desde la raíz del proyecto.

```powershell
.\.venv\Scripts\python.exe -B -m flask --app app:create_app init-db
.\INICIAR.bat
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
3. En **Documentos**, el ciudadano adjunta un PDF legible de hasta 10 MB por requisito. El personal puede descargarlo, validarlo u observarlo. SQLite almacena los archivos como datos privados y el conteo suma requisitos distintos, aunque existan varias versiones. La revisión actualiza la recomendación. En expedientes anteriores sin PDF se conserva la verificación manual hasta incorporar documentos. **Validar prioridad** guarda la decisión humana y las reevaluaciones conservan el historial.
4. Abre **Notificaciones** para consultar los avisos y marcarlos como leídos. El contador se actualiza cada 30 segundos con la pestaña visible. El área recibe un aviso de prioridad alta por expediente y destinatario. Si el área no tiene trabajadores activos, se avisa a los administradores activos.

El modelo se carga una vez por proceso después de comprobar las versiones instaladas y la firma de entrada. Los días se cuentan por fechas UTC y la carga del área incluye sus otros expedientes abiertos, excluyendo el expediente evaluado. El plazo simulado aparece como superado al pasar el número de días indicado y solo se contabiliza en expedientes abiertos. Si la evaluación falla, el trámite sigue registrado y la recomendación queda pendiente. Los gráficos pueden consultarse sin Internet.

## Convocatorias, reportes y satisfacción

- **Convocatorias.** El administrador publica una convocatoria con requisitos profesionales objetivos y fechas. El ciudadano adjunta un currículo PDF y ve su estado en la convocatoria. PyPDF extrae texto para detectar coincidencias de frases. Las coincidencias se muestran junto a la lista que marca el revisor. Los documentos escaneados sin texto seleccionable requieren revisión visual. La decisión corresponde al personal.
- **Reportes.** Aplica filtros en el listado de expedientes y selecciona **Exportar resultados a PDF**. Cada expediente ofrece una ficha y el módulo **Evaluación del modelo** ofrece su propio PDF. Los reportes respetan los permisos del usuario y la ficha del ciudadano utiliza el historial que puede consultar.
- **Satisfacción.** En un expediente resuelto, el ciudadano puede valorar una sola vez la atención de 1 a 5 y dejar un comentario. El administrador puede ver la distribución, el promedio y los comentarios en **Satisfacción**.
- **Auditoría.** El administrador puede buscar eventos por acción, usuario, texto y fechas. El registro de cada operación utiliza identificadores internos y omite contenidos de documentos, contraseñas y tokens.

## Reevaluación y demostración

```powershell
.\.venv\Scripts\python.exe -B -m flask --app app:create_app reevaluar-tramites
.\.venv\Scripts\python.exe -B -m flask --app app:create_app generar-demo
```

`reevaluar-tramites` procesa expedientes abiertos y omite predicciones duplicadas cuando se mantienen las características y la versión. Para ejecutarlo periódicamente desde el Programador de tareas de Windows, configura el directorio de inicio como la raíz del proyecto, el programa como la ruta absoluta a `.venv\Scripts\python.exe` y los argumentos como `-B -m flask --app app:create_app reevaluar-tramites`.

`generar-demo` se ejecuta por separado. Pide una contraseña sin mostrarla y crea cuentas en el dominio ficticio `example.test`, 40 expedientes, documentos, una convocatoria, postulaciones, avisos y valoraciones. Repetir el comando conserva los datos y agrega los ejemplos complementarios que falten en una demostración anterior.

## Exportación portable e instalación sin Internet

Para exportar el código, el modelo y los recursos locales sin datos de la instalación:

```powershell
.\EXPORTAR_PROYECTO.ps1
```

Para preparar la instalación sin Internet, usa un equipo conectado con Python 3.12 y arquitectura de Windows compatible con el destino.

```powershell
.\PREPARAR_OFFLINE.bat
.\EXPORTAR_PROYECTO.ps1 -IncluirWheelhouse
```

Copia el ZIP a la otra computadora, extráelo y ejecuta `.\INSTALAR.bat --offline` desde la carpeta extraída. Si es una base nueva, crea el administrador antes de ejecutar `.\INICIAR.bat`. El ZIP predeterminado excluye la base local, `.env`, `.venv`, Git y archivos temporales. Para incluir una base que ya esté cerrada y contenga exclusivamente cuentas, documentos y datos ficticios autorizados:

```powershell
.\EXPORTAR_PROYECTO.ps1 -BaseFicticia .\copia-demo.db -ConfirmarDatosFicticios
```

Esta opción conserva los datos de la copia suministrada, incluidas sus cuentas ficticias. Los PDF ya están dentro de SQLite. Mantén los datos reales fuera del paquete.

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
| `app/cli_tramites.py`, `app/tramite_models.py`, `app/completion_models.py` | Demostración, reevaluación y entidades de los módulos |
| `app/services/prediction.py`, `app/services/tramites.py` | Inferencia, historial y alertas de expedientes |
| `app/routes/`, `app/forms.py`, `app/services/accounts.py` | Autenticación, paneles, administración, perfil y validaciones |
| `app/main.py`, `app/services/metrics.py` | Portada, estado y lectura de métricas |
| `app/templates/`, `app/static/` | Plantillas en español y recursos web locales |
| `config.py`, `run.py` | Configuración portable y arranque local |
| `data/`, `modelos/`, `machine_learning/`, `resultados/` | Datos, modelo, notebook y evaluación existentes |
