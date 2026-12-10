"""Servidor HTTP local y pantallas de inicio de sesión."""
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from starlette.responses import PlainTextResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app_hospital.db import HospitalService, ServiceError
from app_hospital.help_content import FAQ, SCREEN_GUIDES
from app_hospital.medical_access import scoped_doctor
from app_hospital.patient_search import search_patients

from .common import COOKIE, ROLE_LABELS, ROOT, GuardedRoute, Sessions, form_values, page, redirect, require_writable, svc


ACCOUNT_ACTIONS = {
    'Pacientes': (
        ('Abrir el expediente', ('read', 'patient_record')),
        ('Registrar paciente', ('create', 'pacientes')),
        ('Editar datos y reactivar paciente', ('read', 'patient_record'), ('update', 'pacientes')),
        ('Dar de baja a un paciente', ('read', 'patient_record'), ('update', 'pacientes'), ('delete', 'pacientes')),
    ),
    'Citas': (
        ('Agendar cita', ('workflow', 'agendar_cita')),
        ('Confirmar cita', ('workflow', 'confirmar_cita')),
        ('Reprogramar cita', ('workflow', 'reprogramar_cita')),
        ('Cancelar cita', ('workflow', 'cancelar_cita')),
    ),
    'Atención médica': (
        ('Registrar consulta', ('create', 'consultas')),
        ('Añadir diagnóstico a una consulta', ('create', 'consulta_diagnosticos')),
        ('Emitir receta con medicamentos', ('create', 'recetas'), ('create', 'receta_detalle')),
        ('Solicitar estudio', ('create', 'ordenes_procedimiento')),
    ),
    'Hospitalización y enfermería': (
        ('Registrar ingreso', ('create', 'hospitalizaciones')),
        ('Asignar o cambiar cama', ('workflow', 'asignar_camilla')),
        ('Registrar nota de enfermería', ('create', 'notas_enfermeria')),
        ('Programar salida', ('plan_discharge', None)),
        ('Confirmar alta hospitalaria', ('workflow', 'alta_hospitalaria')),
    ),
    'Farmacia': (
        ('Registrar medicamento', ('create', 'medicamentos')),
        ('Entregar medicamentos de una receta', ('workflow', 'dispensar')),
    ),
    'Laboratorio': (
        ('Registrar resultado de laboratorio', ('create', 'resultados_procedimiento')),
    ),
    'Cobros': (
        ('Crear factura', ('create', 'facturas')),
        ('Emitir factura', ('workflow', 'emitir_factura')),
        ('Anular factura', ('workflow', 'anular_factura')),
        ('Registrar pago y obtener el ticket', ('workflow', 'registrar_pago')),
    ),
    'Administración': (
        ('Registrar médico', ('doctor', None)),
        ('Consultar usuarios y roles', ('users', None)),
        ('Consultar auditoría y descargar respaldos', ('admin', None)),
    ),
}
DESCRIBED_WORKFLOWS = {target for tasks in ACCOUNT_ACTIONS.values() for _, *checks in tasks
                       for action, target in checks if action == 'workflow'}


def _account_page(request, service, **context):
    actions = {area: [text for text, *checks in tasks if all(service.can(*check) for check in checks)]
               for area, tasks in ACCOUNT_ACTIONS.items()}
    if service.can('users') and not service.read_only:
        actions['Administración'].append('Crear cuentas, asignar roles y restablecer contraseñas')
    roles = [label for role, label in ROLE_LABELS.items() if service.session and role in service.session.roles]
    workflows = service.workflows() if service.session else []
    return page(request, 'own_account.html', 'Mi cuenta', actions=actions, roles=roles,
                permissions=service.tables() if service.session else [],
                workflows=[item for item in workflows if item['name'] not in DESCRIBED_WORKFLOWS],
                own_patients=scoped_doctor(service) is not None, **context)


def create_app(settings, *, read_only=None):
    app = FastAPI(title='Hospital Universitario', docs_url=None, redoc_url=None, openapi_url=None)
    app.state.sessions = Sessions()
    app.state.settings = settings
    app.state.read_only = HospitalService(settings).validate_schema()['read_only'] if read_only is None else read_only
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])
    app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')

    @app.get('/estado-local')
    def estado_local():
        return PlainTextResponse('hospital-universitario-web', headers={'Cache-Control': 'no-store'})

    @app.middleware('http')
    async def session_cookie(request, call_next):
        if request.url.path == '/estado-local' or request.url.path.startswith('/static/'):
            return await call_next(request)
        cookie = request.cookies.get(COOKIE)
        request.state.web = app.state.sessions.get(cookie)
        response = await call_next(request)
        active = request.state.web
        if active.token != cookie:
            response.set_cookie(COOKIE, active.token, httponly=True, samesite='strict',
                                secure=request.url.scheme == 'https')
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(StarletteHTTPException)
    async def handled(request, exc):
        if exc.status_code == 401:
            return redirect('/entrar')
        return page(request, 'message.html', 'No se pudo abrir', status_code=exc.status_code, error=exc.detail)

    @app.exception_handler(ServiceError)
    async def service_error(request, exc):
        service = getattr(request.state, 'service', None)
        if service is not None and service.session is None:
            app.state.sessions.rotate(request)
            return redirect('/entrar')
        return page(request, 'message.html', 'Revisa esta operación', status_code=422, error=str(exc))

    access = APIRouter(route_class=GuardedRoute)

    @access.get('/entrar')
    def login_screen(request: Request):
        if request.state.web.identity is not None:
            return redirect('/')
        bootstrap = not app.state.read_only and HospitalService(settings).bootstrap_required()
        return page(request, 'login.html', 'Iniciar sesión', setup=bootstrap)

    @access.post('/entrar')
    def login(request: Request):
        if request.state.web.identity is not None:
            return redirect('/')
        if not app.state.sessions.login_allowed(request.client.host):
            return page(request, 'login.html', 'Iniciar sesión', status_code=429,
                        error='Espera un minuto para volver a intentar.')
        values = form_values(request)
        service = HospitalService(settings, require_login=True)
        try:
            identity = service.login(values.get('username'), values.get('password'))
        except ServiceError as error:
            return page(request, 'login.html', 'Iniciar sesión', error=str(error), status_code=401,
                        username=values.get('username', ''))
        app.state.sessions.rotate(request, identity)
        return redirect('/')

    @access.get('/primera-cuenta')
    def bootstrap_screen(request: Request):
        require_writable(request)
        service = HospitalService(settings)
        if not service.bootstrap_required():
            return redirect('/entrar')
        return page(request, 'account_initial.html', 'Configurar superusuario', people=service.bootstrap_options())

    @access.post('/primera-cuenta')
    def bootstrap(request: Request):
        values = form_values(request)
        service = HospitalService(settings, require_login=True)
        if not service.bootstrap_required():
            return redirect('/entrar')
        fields = {name: values.get(name) for name in ('personal_id', 'username', 'password', 'email')}
        try:
            if fields['password'] != values.get('confirm'):
                raise ServiceError('Las contraseñas deben coincidir.')
            identity = service.bootstrap_superuser(fields)
        except ServiceError as error:
            return page(request, 'account_initial.html', 'Configurar superusuario', error=str(error),
                        people=service.bootstrap_options(), status_code=422)
        app.state.sessions.rotate(request, identity)
        return redirect('/')

    @access.post('/salir')
    def logout(request: Request):
        app.state.sessions.rotate(request)
        return redirect('/entrar')

    @access.get('/')
    def home(request: Request):
        service = svc(request)
        choices = (search_patients(service, limit=100)['rows']
                   if service.can('read', 'pacientes') and service.can('read', 'patient_record') else [])
        return page(request, 'home.html', 'Inicio', patient_choices=choices)

    @access.get('/ayuda')
    def help_screen(request: Request):
        svc(request)
        return page(request, 'help.html', 'Ayuda', faq=FAQ, screen_guides=SCREEN_GUIDES)

    @access.get('/cuenta')
    def own_account(request: Request):
        return _account_page(request, svc(request))

    @access.post('/cuenta')
    def password(request: Request):
        service = svc(request)
        if not app.state.sessions.login_allowed(request.client.host):
            raise HTTPException(429, 'Espera un minuto para volver a intentar.')
        values = form_values(request)
        try:
            if values.get('new_password') != values.get('confirm'):
                raise ServiceError('Las contraseñas deben coincidir.')
            service.change_own_password(values.get('current_password'), values.get('new_password'))
        except ServiceError as error:
            return _account_page(request, service, status_code=422, error=str(error))
        new = app.state.sessions.rotate(request)
        new.message = 'Contraseña actualizada. Inicia sesión nuevamente.'
        return redirect('/entrar')

    from .patients import router as patients
    from .records import router as records
    from .clinical import router as clinical
    from .admin import router as admin
    for module in (access, patients, records, clinical, admin):
        for route in module.routes:
            if 'POST' in getattr(route, 'methods', ()) and not isinstance(route, GuardedRoute):
                raise RuntimeError(f'Falta protección de formulario en {route.path}')
        app.include_router(module)
    return app
