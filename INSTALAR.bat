@echo off
setlocal
cd /d "%~dp0"
if not "%~1"=="" if /i not "%~1"=="--offline" goto usage
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" || goto fail
        python -m venv .venv || goto fail
    ) else (
        py -3.12 -m venv .venv || goto fail
    )
)
set "SIGEM_PY=.venv\Scripts\python.exe"
"%SIGEM_PY%" -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" || goto fail
if /i "%~1"=="--offline" (
    "%SIGEM_PY%" -m pip install --no-index --find-links wheelhouse -r requirements.txt || goto fail
) else (
    "%SIGEM_PY%" -m pip install -r requirements.txt || goto fail
)
if not exist ".env" (
    "%SIGEM_PY%" -B -c "from pathlib import Path; from secrets import token_urlsafe; Path('.env').open('x', encoding='utf-8').write('SIGEM_SECRET_KEY=' + token_urlsafe(48) + '\n')" || goto fail
)
"%SIGEM_PY%" -B -m flask --app app:create_app init-db || goto fail
echo SIGEM instalado. Si es una instalacion nueva, crea el administrador desde la terminal.
exit /b 0
:usage
echo Uso: INSTALAR.bat [--offline]
exit /b 2
:fail
echo No se pudo completar la instalacion. Revisa el mensaje anterior y la disponibilidad de Python 3.12.
exit /b 1

