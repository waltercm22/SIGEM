@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    set "SIGEM_PY=.venv\Scripts\python.exe"
) else (
    where py >nul 2>&1
    if errorlevel 1 (set "SIGEM_PY=python") else (set "SIGEM_PY=py -3.12")
)
%SIGEM_PY% -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" || exit /b 1
%SIGEM_PY% -m pip download --only-binary=:all: --dest wheelhouse -r requirements.txt
exit /b %errorlevel%

