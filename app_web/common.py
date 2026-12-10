"""Sesiones, permisos, respuestas y protección común de formularios."""
from collections import OrderedDict
import csv
from dataclasses import dataclass, field
from hmac import compare_digest
from io import StringIO
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from markupsafe import Markup
from starlette.responses import RedirectResponse, Response

from app_hospital.db import HospitalService, ServiceError

ROOT = Path(__file__).parent
COOKIE = 'hospital_web'
LIFETIME = 2 * 60 * 60
ROLE_LABELS = {
    'ADMINISTRACION': 'Superusuario', 'MEDICO': 'Médico', 'RECEPCION': 'Recepción',
    'FARMACIA': 'Farmacia', 'LABORATORIO': 'Laboratorio', 'ENFERMERIA': 'Enfermería',
}
SECTIONS = (
    ('/', 'Inicio', None),
    ('/pacientes', 'Pacientes', 'pacientes'),
    ('/citas', 'Citas', 'citas'),
    ('/atencion', 'Atención médica', 'consultas'),
    ('/hospitalizacion', 'Hospitalización', 'hospitalizaciones'),
    ('/enfermeria', 'Enfermería', 'notas_enfermeria'),
    ('/farmacia', 'Farmacia', 'medicamentos'),
    ('/laboratorio', 'Estudios', 'ordenes_procedimiento'),
    ('/cobros', 'Cobros', 'facturas'),
    ('/registros', 'Registros e informes', None),
    ('/administracion', 'Administración', 'admin'),
)
READ_ONLY_POSTS = frozenset(('/entrar', '/salir', '/administracion/respaldos/descargar'))
WRITE_ACTIONS = frozenset(('create', 'update', 'delete', 'workflow', 'doctor', 'plan_discharge'))
templates = Jinja2Templates(directory=str(ROOT / 'templates'))


@dataclass
class BrowserSession:
    token: str = field(default_factory=token_urlsafe)
    csrf: str = field(default_factory=token_urlsafe)
    identity: object = None
    expires: float = field(default_factory=lambda: monotonic() + LIFETIME)
    actions: OrderedDict = field(default_factory=OrderedDict, repr=False)
    message: str = ''


class Sessions:
    def __init__(self):
        self.entries = {}
        self.lock = Lock()
        self.attempts = OrderedDict()

    def get(self, token):
        now = monotonic()
        with self.lock:
            self.entries = {key: item for key, item in self.entries.items() if item.expires > now}
            item = self.entries.get(token)
            if item is None:
                if len(self.entries) >= 512:
                    self.entries.pop(next(iter(self.entries)))
                item = BrowserSession()
                self.entries[item.token] = item
            item.expires = now + LIFETIME
            return item

    def rotate(self, request, identity=None):
        old = request.state.web
        new = BrowserSession(identity=identity)
        with self.lock:
            self.entries.pop(old.token, None)
            self.entries[new.token] = new
        request.state.web = new
        request.state.service = None
        return new

    def consume(self, session, nonce):
        with self.lock:
            if session.token not in self.entries or nonce in session.actions or len(session.actions) >= 4096:
                return False
            session.actions[nonce] = True
            return True

    def login_allowed(self, address):
        now = monotonic()
        with self.lock:
            attempts = [when for when in self.attempts.get(address, ()) if now - when < 60]
            self.attempts[address] = attempts
            if len(attempts) >= 10:
                return False
            attempts.append(now)
            return True


class WebHospitalService(HospitalService):
    def __init__(self, settings, *, read_only):
        super().__init__(settings, require_login=True)
        self.read_only = read_only

    def can(self, action, target=None):
        return not (self.read_only and action in WRITE_ACTIONS) and super().can(action, target)


def require_writable(request):
    if request.app.state.read_only:
        raise HTTPException(403, 'La conexión de MySQL es de solo consulta.')


class GuardedRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request: Request):
            if request.method == 'POST':
                if request.url.path not in READ_ONLY_POSTS:
                    require_writable(request)
                origin = request.headers.get('origin')
                expected = str(request.base_url).rstrip('/')
                if origin and origin != expected:
                    raise HTTPException(403, 'La solicitud debe venir de esta aplicación.')
                length = request.headers.get('content-length', '')
                limit = 51 if request.url.path == '/administracion/respaldos/restaurar' else 2
                if not length.isdigit() or int(length) > limit * 1024 * 1024:
                    raise HTTPException(413, 'La solicitud supera el tamaño admitido.')
                if request.headers.get('transfer-encoding'):
                    raise HTTPException(400, 'Formato de solicitud no admitido.')
                async with request.form(max_files=1, max_fields=120, max_part_size=1024 * 1024) as values:
                    request.state.form = values
                    csrf, action = values.get('_csrf'), values.get('_accion')
                    current = request.state.web
                    if not isinstance(csrf, str) or not compare_digest(csrf.encode(), current.csrf.encode()):
                        raise HTTPException(403, 'La sesión del formulario caducó. Vuelve a abrir la página.')
                    if not isinstance(action, str) or len(action) != 43:
                        raise HTTPException(403, 'Vuelve a abrir el formulario.')
                    if not request.app.state.sessions.consume(current, action):
                        raise HTTPException(409, 'Este formulario ya se envió. Revisa el registro antes de repetir la operación.')
                    return await handler(request)
            return await handler(request)

        return guarded


@pass_context
def guard(context):
    request = context['request']
    return Markup('<input type="hidden" name="_csrf" value="{}"><input type="hidden" name="_accion" value="{}">').format(
        request.state.web.csrf, token_urlsafe(32))


def label(value):
    names = {'paciente_id': 'Paciente', 'medico_id': 'Médico', 'personal_id': 'Empleado',
             'consulta_id': 'Consulta', 'cita_id': 'Cita', 'diagnostico_id': 'Diagnóstico', 'receta_id': 'Receta',
             'medicamento_id': 'Medicamento', 'orden_id': 'Orden', 'procedimiento_id': 'Estudio',
             'camilla_id': 'Camilla', 'poliza_id': 'Póliza', 'departamento_id': 'Departamento',
             'hospitalizacion_id': 'Estancia', 'fecha_prevista_alta': 'Salida prevista',
             'email': 'Correo electrónico', 'telefono': 'Teléfono'}
    return names.get(value, str(value).replace('_', ' ').capitalize())


def display(value):
    if value is None or value == '':
        return '—'
    if hasattr(value, 'strftime'):
        from datetime import datetime
        return value.strftime('%d/%m/%Y %H:%M' if isinstance(value, datetime) else '%d/%m/%Y')
    return value


def csv_download(columns, rows, title):
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow([label(name) for name in columns])
    for row in rows:
        cells = []
        for name in columns:
            value = row.get(name)
            if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
                value = "'"+value
            cells.append(value)
        writer.writerow(cells)
    return Response('\ufeff'+stream.getvalue(), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{title}.csv"'})


templates.env.globals.update(guard=guard, label=label, display=display, urlencode=urlencode, role_labels=ROLE_LABELS)


def form_values(request):
    return request.state.form


def svc(request):
    session = request.state.web.identity
    if session is None:
        raise HTTPException(401, 'Inicia sesión para continuar.')
    service = getattr(request.state, 'service', None)
    if service is None:
        service = WebHospitalService(request.app.state.settings, read_only=request.app.state.read_only)
        service.session = session
        try:
            service._authorize('read')
        except ServiceError as error:
            if service.session is None:
                request.app.state.sessions.rotate(request)
                raise HTTPException(401, str(error)) from error
            raise
        request.state.service = service
    return service


def allow(service, action, target=None):
    if not service.can(action, target):
        raise HTTPException(403, 'Tu cuenta no tiene permiso para realizar esta acción.')


def navigation(service):
    return [{'href': url, 'label': name} for url, name, target in SECTIONS
            if target is None or service.can('admin' if target == 'admin' else 'read',
                                             None if target == 'admin' else target)]


def page(request, template, title, status_code=200, **context):
    session = request.state.web
    service = getattr(request.state, 'service', None)
    if session.identity is not None and service is None:
        service = WebHospitalService(request.app.state.settings, read_only=request.app.state.read_only)
        service.session = session.identity
    notice = session.message
    session.message = ''
    return templates.TemplateResponse(request, template, {
        'title': title, 'nav': navigation(service) if service else [], 'user': session.identity,
        'read_only': request.app.state.read_only, 'message': notice, 'error': '', **context,
    }, status_code=status_code)


def redirect(path):
    return RedirectResponse(path, status_code=303)


def local_path(value, default='/'):
    if not isinstance(value, str) or not value.startswith('/') or value.startswith('//') or '\\' in value:
        return default
    if any(ord(char) < 32 for char in value) or '%' in value.partition('?')[0]:
        return default
    try:
        path = urlsplit(value)
    except ValueError:
        return default
    return value if not path.scheme and not path.netloc else default
