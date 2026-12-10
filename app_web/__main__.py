"""Configura la conexión en la consola local y abre el sistema en el navegador."""
import getpass
import os
from pathlib import Path
import sys
from threading import Thread
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

import uvicorn

from app_hospital.db import HospitalService, ServiceError, Settings

from .app import create_app
from .local_connection import ConnectionProfileError, desktop_profile_path, read_profile


def configured(name, prompt, default):
    value = os.environ.get(name)
    if value is not None:
        return value
    return input(f'{prompt} [{default}]: ').strip() or default


def settings_from_operator(manual=False):
    fields = ('HOST', 'PORT', 'NAME', 'USER', 'PASSWORD')
    if not manual and not any('HOSPITAL_DB_' + field in os.environ for field in fields):
        explicit = os.environ.get('HOSPITAL_MYSQL_PROFILE')
        profile = read_profile(Path(explicit).expanduser() if explicit else desktop_profile_path())
        if profile is not None:
            return profile
        if explicit:
            raise ConnectionProfileError('No se encontró el archivo protegido indicado.')
    host = configured('HOSPITAL_DB_HOST', 'Servidor MySQL', '127.0.0.1')
    port = int(configured('HOSPITAL_DB_PORT', 'Puerto MySQL', '3306'))
    database = configured('HOSPITAL_DB_NAME', 'Base de datos existente', 'hospital_universitario')
    user = configured('HOSPITAL_DB_USER', 'Usuario de MySQL', 'root')
    password = os.environ.get('HOSPITAL_DB_PASSWORD')
    if password is None:
        password = getpass.getpass('Contraseña de MySQL: ')
    return Settings(host=host, port=port, user=user, password=password, database=database)


def open_when_ready(server, url):
    for _ in range(50):
        if not server.started:
            sleep(.2)
            continue
        try:
            with urlopen(url + '/static/site.css', timeout=.4):
                pass
        except (OSError, URLError):
            sleep(.2)
        else:
            webbrowser.open(url)
            return


def main():
    try:
        if sys.argv[1:] not in ([], ['--configurar']):
            raise ValueError('La opción disponible es --configurar.')
        print('Conexión a MySQL del Hospital Universitario')
        settings = settings_from_operator(manual='--configurar' in sys.argv)
        service = HospitalService(settings)
        service.validate_schema()
        port = int(os.environ.get('HOSPITAL_WEB_PORT', '8765'))
        if not 1024 <= port <= 65535:
            raise ValueError('El puerto web debe estar entre 1024 y 65535.')
    except (ServiceError, ValueError, EOFError) as error:
        print('No se pudo iniciar el Hospital. Comprueba MySQL, la conexión y el nombre de la base.')
        print(error)
        if isinstance(error, ConnectionProfileError):
            print('Usa ABRIR_HOSPITAL_WEB.bat --configurar para usar otra conexión.')
        return 1
    host = '127.0.0.1'
    url = f'http://{host}:{port}'
    print(f'Abre {url} si el navegador no se abre automáticamente. Presiona Ctrl+C para cerrar.')
    config = uvicorn.Config(create_app(settings), host=host, port=port, access_log=False, proxy_headers=False)
    server = uvicorn.Server(config)
    Thread(target=open_when_ready, args=(server, url), daemon=True).start()
    server.run()
    return 0 if server.started else 1


if __name__ == '__main__':
    sys.exit(main())
