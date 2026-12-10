@echo off
setlocal
cd /d "%~dp0"
set "ENTORNO=.venv_web\Scripts\python.exe"
if not exist "%ENTORNO%" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv_web
    ) else (
        py -3 -m venv .venv_web
    )
    if errorlevel 1 goto error
)
"%ENTORNO%" -c "import fastapi, uvicorn, jinja2, pymysql, python_multipart" >nul 2>nul
if errorlevel 1 (
    echo Instalando las dependencias de la interfaz web por primera vez...
    "%ENTORNO%" -m pip install -r requirements-web.txt
    if errorlevel 1 goto error
)
"%ENTORNO%" -m app_web %*
if errorlevel 1 goto error
exit /b 0

:error
echo.
echo Revisa el mensaje de arriba. Para instalar las dependencias la primera vez se requiere Python e Internet.
pause
exit /b 1
