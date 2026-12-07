@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Ejecuta INSTALAR.bat primero.
    exit /b 1
)
echo Abre http://127.0.0.1:8000/ en el navegador.
".venv\Scripts\python.exe" -B run.py
exit /b %errorlevel%

