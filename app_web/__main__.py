"""Configura la conexión en la consola local y abre el sistema en el navegador."""
import getpass
import os
from pathlib import Path
import subprocess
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


def server_ready(url):
    try:
        with urlopen(url + '/estado-local', timeout=.4) as response:
            return response.read(128) == b'hospital-universitario-web'
    except OSError:
        return False


def start_background(url):
    if not server_ready(url):
        directory = Path(os.environ['LOCALAPPDATA']) / 'HospitalUniversitario'
        directory.mkdir(parents=True, exist_ok=True)
        log = directory / 'hospital-web.log'
        with log.open('ab') as output:
            process = subprocess.Popen([sys.executable, '-u', '-m', 'app_web', '--servidor'],
                                       stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                       creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        for _ in range(100):
            if server_ready(url):
                break
            if process.poll() is not None:
                print(f'El servidor no pudo iniciar. Consulta {log}')
                return 1
            sleep(.2)
        else:
            print(f'El servidor tardó en responder. Consulta {log}')
            return 1
    webbrowser.open(url)
    return 0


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
        args = sys.argv[1:]
        if args not in ([], ['--configurar'], ['--servidor']):
            raise ValueError('La opción disponible es --configurar.')
        host = '127.0.0.1'
        port = int(os.environ.get('HOSPITAL_WEB_PORT', '8765'))
        if not 1024 <= port <= 65535:
            raise ValueError('El puerto web debe estar entre 1024 y 65535.')
        url = f'http://{host}:{port}'
        profile = Path(os.environ.get('HOSPITAL_MYSQL_PROFILE') or desktop_profile_path()).expanduser()
        if not args and sys.platform == 'win32' and profile.is_file() and not any(
                name.startswith('HOSPITAL_DB_') for name in os.environ):
            return start_background(url)
        print('Conexión a MySQL del Hospital Universitario')
        settings = settings_from_operator(manual=args == ['--configurar'])
        service = HospitalService(settings)
        validation = service.validate_schema()
    except (ServiceError, ValueError, EOFError, OSError) as error:
        print('No se pudo iniciar el Hospital. Comprueba MySQL, la conexión y el nombre de la base.')
        print(error)
        if isinstance(error, ConnectionProfileError):
            print('Usa ABRIR_HOSPITAL_WEB.bat --configurar para usar otra conexión.')
        return 1
    app = create_app(settings, read_only=validation['read_only'])
    config = uvicorn.Config(app, host=host, port=port, access_log=False, proxy_headers=False)
    server = uvicorn.Server(config)
    if args != ['--servidor']:
        print(f'Abre {url} si el navegador no se abre automáticamente. Presiona Ctrl+C para cerrar.')
        Thread(target=open_when_ready, args=(server, url), daemon=True).start()
    server.run()
    return 0 if server.started else 1


if __name__ == '__main__':
    sys.exit(main())
