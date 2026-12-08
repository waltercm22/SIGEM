# SIGEM

Sistema Inteligente de Gestión Municipal. Proyecto académico de SENATI para el caso de la Municipalidad Provincial de Yau.

SIGEM ofrece autenticación con verificación por correo, paneles por rol, expedientes municipales, revisión documental, convocatorias y currículos, reportes PDF, satisfacción ciudadana, notificaciones y auditoría. El Random Forest local emite recomendaciones sujetas a supervisión humana. Su evaluación se realizó con datos sintéticos y las estadísticas administrativas proceden de SQLite.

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

### Configuración y prueba de Mailjet

Edita `.env` localmente. Conserva `SIGEM_SECRET_KEY` y las credenciales que ya tengas. Configura `MAIL_PROVIDER=mailjet`, `MAIL_MODE=real`, `MAILJET_API_KEY`, `MAILJET_SECRET_KEY`, `MAILJET_FROM_EMAIL` con un remitente verificado, `MAILJET_FROM_NAME=SIGEM`, `MAILJET_API_URL=https://api.mailjet.com/v3.1/send` y `MAIL_TIMEOUT_SECONDS=15`. Los valores de OTP y sesión de `.env.example` también son los valores predeterminados. [Documentación de Mailjet Send API](https://dev.mailjet.com/docs/email-api/send-api-v31/send-basic-email)

Inicia SIGEM, ingresa el correo de una cuenta propia que puedas consultar y su contraseña, y copia los seis dígitos del mensaje **SIGEM | Código de verificación de acceso**. Si necesitas probar el reenvío, espera 30 segundos y usa solo el código más reciente. Revisa el estado del remitente en Mailjet y la carpeta de correo no deseado si no llega. Un fallo de envío mantiene bloqueado el acceso.

Las cuentas `@example.test` se reservan para demostración sin Internet. Para habilitar una cuenta de prueba que ya existe en la base habitual con una dirección real que controlas, detén SIGEM, actualiza SQLite y ejecuta:

```powershell
.\.venv\Scripts\python.exe -B -m flask --app app:create_app cambiar-correo-demo
```

El comando solicita el nombre de usuario y el nuevo correo, comprueba duplicados y revoca sesiones anteriores. Utiliza una dirección distinta y accesible para cada cuenta.

### Demostración sin Internet

Abre PowerShell en la carpeta del proyecto y usa una ventana exclusiva para la demostración:

```powershell
$env:MAIL_MODE = 'demo'
.\.venv\Scripts\python.exe -B -m flask --app app:create_app init-db
.\.venv\Scripts\python.exe -B -m flask --app app:create_app create-admin
.\.venv\Scripts\python.exe -B -m flask --app app:create_app generar-demo
.\INICIAR.bat
```

En esa ventana se usa `instance/sigem-demo.db`. Crea el administrador ficticio con una dirección `@example.test` y una contraseña propia. El código se deposita en `%LOCALAPPDATA%\SIGEM\demo-mail`, accesible desde la cuenta de Windows del operador. Abre allí el archivo de la cuenta ficticia que estás probando. Mantén ese perfil de Windows bajo tu control. No hay una ruta web para el buzón y el modo real nunca cambia a demostración al fallar Mailjet. Tras detener Waitress, cierra esa ventana o ejecuta `Remove-Item Env:MAIL_MODE` para volver a la configuración habitual.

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

`init-db` agrega las columnas y tablas requeridas, actualiza la restricción de estados de expedientes y comprueba las claves foráneas antes de confirmar la transacción. Ejecuta la actualización con Waitress detenido. El comando conserva los datos y se puede repetir.

### Duración de sesión para la exposición

La sesión tiene un máximo de tres minutos desde que se verifica el OTP y vence también tras un minuto sin actividad. El encabezado muestra el límite absoluto y, cuando vence antes, el tiempo por inactividad. A los 15 segundos del vencimiento se avisa del motivo. El navegador sincroniza estado y notificaciones en una consulta cada 20 segundos con la pestaña visible, sin prolongar la sesión. El OTP conserva sus cinco minutos de vigencia, tres intentos y espera de 30 segundos para reenviar.

Waitress utiliza un solo monitor de vencimientos y conserva la configuración de hilos. Los recursos públicos versionados aprovechan la caché del navegador entre módulos. Las páginas y fotografías privadas mantienen `no-store`.

Para volver a la duración anterior, cambia únicamente estos valores en `.env` y reinicia Waitress:

```dotenv
SESSION_IDLE_SECONDS=900
SESSION_ABSOLUTE_SECONDS=3600
SESSION_WARNING_SECONDS=60
```

La actualización agrega DNI y celular como cadenas, un índice único para el DNI y un vínculo entre avisos y postulaciones. Los usuarios anteriores conservan su cuenta y pueden iniciar sesión con el DNI pendiente. Para completarlo, un administrador abre **Usuarios → Registrar DNI**, identifica la cuenta correcta y registra sus ocho dígitos una sola vez. El DNI aparece enmascarado en el listado y en **Mi perfil**. El celular es opcional y se puede mantener desde el perfil. Las validaciones son locales de formato y unicidad.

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
4. Abre **Notificaciones** para consultar el expediente o la postulación vinculados y marcar un aviso o todos como leídos. El contador se actualiza cada 30 segundos con la pestaña visible. El área recibe un aviso de prioridad alta por expediente y destinatario. Si el área no tiene trabajadores activos, se avisa a los administradores activos.

El modelo se carga una vez por proceso después de comprobar las versiones instaladas y la firma de entrada. Los días se cuentan por fechas UTC y la carga del área incluye sus otros expedientes abiertos, excluyendo el expediente evaluado. Los plazos de referencia son simulados. Al ejecutar `INICIAR.bat`, un único monitor de Waitress comprueba cada minuto los expedientes abiertos que superaron su plazo y emite un aviso por destinatario, sin ejecutar inferencias. El comando `reevaluar-tramites` también realiza esta comprobación. Con el servidor apagado no se generan avisos; los expedientes aún abiertos se comprueban al volver a iniciarlo. Si la evaluación falla, el trámite sigue registrado y la recomendación queda pendiente.

## Convocatorias, reportes y satisfacción

- **Convocatorias.** El administrador publica convocatorias y puede asignar una revisión a un trabajador. El ciudadano adjunta el currículo PDF, confirma la postulación y consulta **Mis postulaciones**. Desde ahí puede revisar el historial, consultar o descargar el PDF y subsanar una observación con un nuevo archivo. PyPDF detecta coincidencias de frases junto a la lista de requisitos que marca el revisor. Los documentos escaneados sin texto seleccionable requieren revisión visual. La decisión corresponde al personal.
- **Reportes.** Aplica filtros en el listado de expedientes y selecciona **Exportar resultados a PDF**. Cada expediente ofrece una ficha y el módulo **Evaluación del modelo** ofrece su propio PDF. Los reportes respetan los permisos del usuario y la ficha del ciudadano utiliza el historial que puede consultar.
- **Satisfacción.** En un expediente resuelto, el ciudadano puede valorar una sola vez la atención de 1 a 5 y dejar un comentario. El administrador puede ver la distribución, el promedio y los comentarios en **Satisfacción**.
- **Auditoría.** El administrador puede buscar eventos por acción, usuario, texto y fechas. El registro de cada operación utiliza identificadores internos y omite contenidos de documentos, contraseñas y tokens.

## Reevaluación y demostración

- **Rechazo.** El trabajador del área puede proponer una decisión desfavorable. Un administrador revisa la propuesta y debe confirmar su propia justificación. SIGEM registra ambas acciones y avisa al ciudadano de la decisión final. **Observado** permite subsanar. **Resuelto** y **Rechazado** cierran el trámite y permiten calificar la atención. El sistema excluye ambos estados de la carga activa, las alertas nuevas de vencimiento y la reevaluación periódica.
- **Prioridades.** Solo el personal con acceso al expediente puede consultar recomendaciones, probabilidades y prioridades validadas. En **Evaluación del modelo → Simulador de prioridades**, carga cada caso y pulsa **Calcular prioridad**. Los casos 1, 2 y 3 dieron, respectivamente, Baja, Media y Alta en la verificación con el Pipeline local. La herramienta no modifica expedientes. Para ejemplos existentes, entra como administrador y usa el filtro **Prioridad operativa** en Expedientes. Busca los asuntos **Solicitud de muestra**. La base inspeccionada tenía 8 ejemplos Baja, 17 Media y 15 Alta.
- **Fotografías.** En **Mi perfil**, elige un JPEG, PNG o WebP de hasta 2 MB. La vista previa es local. SIGEM guarda una copia privada de 256 × 256, recortada sin deformación y sin metadatos. Solo la propia cuenta puede consultar, reemplazar o eliminar su fotografía. Al eliminarla vuelven las iniciales.

El escudo de Yau es una identidad gráfica creada para este prototipo académico. Se utiliza localmente en la interfaz, el favicon y los reportes.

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

Copia el ZIP a la otra computadora, extráelo y ejecuta `.\INSTALAR.bat --offline` desde la carpeta extraída. Para una demostración desconectada, sigue la sección de demostración y crea los datos en destino. El ZIP excluye todas las bases, los PDF privados, las sesiones, los desafíos, `.env`, `.venv`, Git y archivos temporales.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -B -m pip check
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q
```

Las pruebas usan bases temporales, cuentas ficticias y un transporte de Mailjet simulado. Las fechas y horas visibles usan `America/Lima`. El almacenamiento de instantes y los cálculos existentes del modelo conservan UTC. `tzdata` ya está declarado en las dependencias para Windows.

## Modelos de Machine Learning

SIGEM usa dos Pipelines locales. **Random Forest** estima la prioridad de expedientes y su evaluación académica muestra una exactitud de 82,40 %. **TF-IDF + Complement Naïve Bayes** clasifica fragmentos de texto curricular en seis categorías. Sobre 120 fragmentos sintéticos de evaluación obtuvo 96,67 % de exactitud, 96,63 % de F1 macro y 10 de 12 aciertos en una prueba independiente. La interfaz lee los resultados de los archivos exportados.

1. Inicia SIGEM con `.\INICIAR.bat`. Como administrador, abre **Evaluación del modelo → Evaluación curricular**. Introduce un fragmento ficticio en el simulador y pulsa **Clasificar fragmento**.
2. Como administrador o trabajador asignado, abre una postulación con un PDF ficticio y selecciona **Revisar postulación → Analizar PDF**. Consulta la distribución de categorías, filtra los fragmentos y comprueba manualmente los requisitos usando el PDF original.
3. Si el ciudadano subsana el archivo, vuelve a pulsar **Analizar PDF**. Cada ejecución usa el PDF vigente. El análisis no se guarda ni requiere cambios en SQLite.

Los PDF conservan su límite de carga de 10 MB. El análisis examina hasta 20 páginas, 24 000 caracteres y 60 fragmentos distintos de hasta 800 caracteres. Los PDF escaneados sin texto seleccionable necesitan revisión visual. El vocabulario sintético puede dar lugar a errores de clasificación y el umbral orientativo del 60 % no está calibrado. Las probabilidades describen categorías textuales. La autenticidad de los documentos, el cumplimiento de requisitos y la selección de personas requieren revisión humana.

El exportador ya incluye los directorios `modelos/`, `data/`, `machine_learning/` y `resultados/`, donde residen los recursos de ambos modelos. La instalación con `INSTALAR.bat --offline` utiliza el `wheelhouse` existente. El análisis curricular funciona localmente con las dependencias ya fijadas.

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
