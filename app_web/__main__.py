"""Configura la conexión en la consola local y abre el sistema en el navegador."""
import getpass
import os
import sys
from threading import Thread
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

import uvicorn

from app_hospital.db import HospitalService, ServiceError, Settings

from .app import create_app


def configured(name, prompt, default):
    value = os.environ.get(name)
    if value is not None:
        return value
    return input(f'{prompt} [{default}]: ').strip() or default


def settings_from_operator():
    host = configured('HOSPITAL_DB_HOST', 'Servidor MySQL', '127.0.0.1')
    port = int(configured('HOSPITAL_DB_PORT', 'Puerto MySQL', '3306'))
    database = configured('HOSPITAL_DB_NAME', 'Base de datos existente', 'hospital_universitario')
    user = configured('HOSPITAL_DB_USER', 'Usuario de MySQL', 'root')
    password = os.environ.get('HOSPITAL_DB_PASSWORD')
    if password is None:
        password = getpass.getpass('Contraseña de MySQL: ')
    return Settings(host=host, port=port, user=user, password=password, database=database)


def open_when_ready(url):
    for _ in range(50):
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
        print('Conexión a MySQL del Hospital Universitario')
        settings = settings_from_operator()
        service = HospitalService(settings)
        service.validate_schema()
        port = int(os.environ.get('HOSPITAL_WEB_PORT', '8765'))
        if not 1024 <= port <= 65535:
            raise ValueError('El puerto web debe estar entre 1024 y 65535.')
    except (ServiceError, ValueError, EOFError) as error:
        print('No se pudo iniciar el Hospital. Comprueba MySQL, la conexión y el nombre de la base.')
        print(error)
        return 1
    host = '127.0.0.1'
    url = f'http://{host}:{port}'
    print(f'Abre {url} si el navegador no se abre automáticamente. Presiona Ctrl+C para cerrar.')
    config = uvicorn.Config(create_app(settings), host=host, port=port, access_log=False, proxy_headers=False)
    server = uvicorn.Server(config)
    Thread(target=open_when_ready, args=(url,), daemon=True).start()
    server.run()
    return 0 if server.started else 1


if __name__ == '__main__':
    sys.exit(main())
