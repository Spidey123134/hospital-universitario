"""Sesiones del hospital y permisos por rol, independientes de la cuenta MySQL."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import time

from .catalog import DELETE_MODES
from .db import ServiceError
from .read_models import _identifier


ROLES = frozenset(('ADMINISTRACION', 'MEDICO', 'RECEPCION', 'FARMACIA', 'LABORATORIO', 'ENFERMERIA'))
_WRITE_TABLES = {
    'MEDICO': frozenset(('consultas', 'diagnosticos', 'consulta_diagnosticos', 'alergias_paciente',
                        'recetas', 'receta_detalle', 'ordenes_procedimiento', 'hospitalizaciones')),
    'RECEPCION': frozenset(('pacientes', 'contactos_emergencia', 'polizas', 'aseguradoras',
                           'hospitalizaciones', 'facturas', 'factura_detalle')),
    'FARMACIA': frozenset(('medicamentos', 'proveedores', 'lotes_medicamento')),
    'LABORATORIO': frozenset(('ordenes_procedimiento', 'resultados_procedimiento')),
    'ENFERMERIA': frozenset(('notas_enfermeria', 'hospitalizaciones')),
}
_CREATE_ONLY_TABLES = {'LABORATORIO': frozenset(('procedimientos',))}
_DELETE_TABLES = {
    'MEDICO': frozenset(('diagnosticos',)),
    'RECEPCION': frozenset(('pacientes', 'contactos_emergencia', 'aseguradoras', 'factura_detalle')),
    'FARMACIA': frozenset(('medicamentos', 'proveedores', 'lotes_medicamento')),
    'LABORATORIO': frozenset(('procedimientos',)),
}
_WORKFLOWS = {
    'MEDICO': frozenset(('agendar_cita', 'reprogramar_cita', 'confirmar_cita', 'cancelar_cita', 'alta_hospitalaria')),
    'RECEPCION': frozenset(('agendar_cita', 'reprogramar_cita', 'confirmar_cita', 'cancelar_cita', 'asignar_camilla',
                           'emitir_factura', 'anular_factura', 'registrar_pago')),
    'FARMACIA': frozenset(('registrar_movimiento', 'dispensar')),
    'LABORATORIO': frozenset(),
    'ENFERMERIA': frozenset(('asignar_camilla',)),
}
# Reads are an explicit allowlist. Reference labels are a separate capability:
# needing a patient's name for an operation does not grant their full record.
READ_TABLES = {
    'MEDICO': frozenset(('departamentos', 'especialidades', 'medicos', 'medico_especialidad',
        'pacientes', 'contactos_emergencia', 'citas', 'consultas', 'diagnosticos',
        'consulta_diagnosticos', 'alergias_paciente', 'hospitalizaciones', 'asignaciones_camilla',
        'notas_enfermeria', 'habitaciones', 'camillas', 'medicamentos', 'recetas', 'receta_detalle',
        'dispensaciones', 'dispensacion_detalle', 'procedimientos', 'ordenes_procedimiento',
        'resultados_procedimiento')),
    'RECEPCION': frozenset(('departamentos', 'especialidades', 'medicos', 'medico_especialidad',
        'pacientes', 'contactos_emergencia', 'aseguradoras', 'polizas', 'citas',
        'hospitalizaciones', 'asignaciones_camilla', 'habitaciones', 'camillas',
        'facturas', 'factura_detalle', 'pagos')),
    'FARMACIA': frozenset(('medicamentos', 'proveedores', 'lotes_medicamento', 'recetas',
        'receta_detalle', 'dispensaciones', 'dispensacion_detalle', 'movimientos_inventario')),
    'LABORATORIO': frozenset(('procedimientos', 'ordenes_procedimiento', 'resultados_procedimiento')),
    'ENFERMERIA': frozenset(('departamentos', 'especialidades', 'medicos', 'medico_especialidad',
        'pacientes', 'contactos_emergencia', 'alergias_paciente', 'consultas', 'diagnosticos',
        'consulta_diagnosticos', 'hospitalizaciones', 'asignaciones_camilla', 'notas_enfermeria',
        'habitaciones', 'camillas', 'medicamentos', 'recetas', 'receta_detalle',
        'dispensaciones', 'dispensacion_detalle', 'procedimientos', 'ordenes_procedimiento',
        'resultados_procedimiento')),
}
READ_REPORTS = {
    'MEDICO': frozenset(('expedientes', 'medicos', 'recetas', 'camillas', 'pendientes')),
    'RECEPCION': frozenset(('medicos', 'camillas', 'saldos')),
    'FARMACIA': frozenset(('stock', 'lotes', 'pendientes')),
    'LABORATORIO': frozenset(),
    'ENFERMERIA': frozenset(('expedientes', 'medicos', 'recetas', 'camillas')),
}
REFERENCE_TABLES = {
    'MEDICO': frozenset(('pacientes', 'medicos', 'consultas', 'citas', 'diagnosticos',
        'medicamentos', 'recetas', 'procedimientos', 'hospitalizaciones', 'camillas',
        'departamentos', 'especialidades')),
    'RECEPCION': frozenset(('pacientes', 'medicos', 'aseguradoras', 'polizas',
        'hospitalizaciones', 'camillas', 'consultas', 'facturas', 'citas', 'departamentos')),
    'FARMACIA': frozenset(('medicamentos', 'proveedores', 'lotes_medicamento', 'recetas', 'personal')),
    'LABORATORIO': frozenset(('consultas', 'procedimientos', 'ordenes_procedimiento', 'personal')),
    'ENFERMERIA': frozenset(('hospitalizaciones', 'camillas', 'personal', 'consultas',
        'medicos', 'pacientes')),
}
_ACTIONS = frozenset(('read', 'reference', 'create', 'update', 'delete', 'workflow', 'users', 'admin', 'doctor', 'plan_discharge'))
_LOGIN_ERROR = 'No se pudo iniciar sesión. Revisa el usuario y la contraseña.'
_ACCOUNT_QUERY = """SELECT u.usuario_id,u.personal_id,u.nombre_usuario,u.password_hash,
    u.activo AS usuario_activo,p.activo AS personal_activo,r.nombre AS rol
    FROM usuarios u JOIN personal p ON p.personal_id=u.personal_id
    LEFT JOIN usuario_roles ur ON ur.usuario_id=u.usuario_id
    LEFT JOIN roles r ON r.rol_id=ur.rol_id """


@dataclass(frozen=True)
class Session:
    user_id: int
    username: str
    personal_id: int
    roles: frozenset[str]
    fingerprint: str = field(repr=False)

    @property
    def is_superuser(self):
        return 'ADMINISTRACION' in self.roles

    @property
    def usuario_id(self):
        return self.user_id


def _hash_tools():
    from .user_accounts import hash_password, verify_password, is_secure_hash
    return hash_password, verify_password, is_secure_hash


def _fingerprint(encoded):
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _session_from_rows(rows):
    if not rows:
        return None
    _, _, secure = _hash_tools()
    first = rows[0]
    roles = frozenset(row['rol'] for row in rows if row.get('rol') is not None)
    if (not first['usuario_activo'] or not first['personal_activo']
            or not roles or not roles.issubset(ROLES) or not secure(first['password_hash'])):
        return None
    return Session(int(first['usuario_id']), first['nombre_usuario'], int(first['personal_id']),
                   roles, _fingerprint(first['password_hash']))


def can(service, action, target=None):
    """Consulta rápida para la UI. Las operaciones revalidan la sesión en SQL."""
    if (not isinstance(action, str) or action not in _ACTIONS
            or (target is not None and not isinstance(target, str))):
        return False
    if action == 'delete' and target is not None and target not in DELETE_MODES:
        return False
    if not service.require_login:
        return True
    session = service.session
    if session is None:
        return False
    if not session.roles or not session.roles.issubset(ROLES):
        return False
    if session.is_superuser:
        return True
    if action == 'read':
        # The targetless check only validates an active session (menus, metadata,
        # own password); every method returning data must also check its target.
        if target is None:
            return True
        if target == 'patient_record':
            return bool(session.roles & {'MEDICO', 'RECEPCION', 'ENFERMERIA'})
        if target.startswith('report:'):
            return any(target[7:] in READ_REPORTS.get(role, ()) for role in session.roles)
        return any(target in READ_TABLES.get(role, ()) for role in session.roles)
    if action == 'reference':
        if not target or '.' not in target:
            return False
        from .catalog import REFERENCE_COLUMNS
        table, column = target.split('.', 1)
        return (column in REFERENCE_COLUMNS.get(table, ())
                and any(table in REFERENCE_TABLES.get(role, ()) for role in session.roles))
    if action == 'plan_discharge':
        return bool(session.roles & {'MEDICO', 'RECEPCION'})
    if action == 'delete':
        return any(target in _DELETE_TABLES.get(role, ()) if target is not None
                   else bool(_DELETE_TABLES.get(role)) for role in session.roles)
    if action in ('admin', 'users', 'doctor'):
        return False
    if action in ('create', 'update') and target is not None:
        from .catalog import ACCESS_READONLY, HISTORY_READONLY, ROUTINE_ONLY
        if target in ROUTINE_ONLY | ACCESS_READONLY or (action == 'update' and target in HISTORY_READONLY):
            return False
    maps = _WORKFLOWS if action == 'workflow' else _WRITE_TABLES
    permitted = frozenset().union(*(maps.get(role, frozenset()) for role in session.roles))
    if action == 'create':
        permitted = permitted.union(*(_CREATE_ONLY_TABLES.get(role, ()) for role in session.roles))
    elif action == 'update' and target is None:
        from .catalog import HISTORY_READONLY
        permitted -= HISTORY_READONLY
    return bool(permitted) if target is None else target in permitted


def require_permission(service, action, target=None):
    if not service.require_login:
        return
    current = service.session
    if current is None:
        raise ServiceError('Primero inicia sesión con tu usuario del hospital.')
    with service._auth_lock:
        with service._connection() as connection, connection.cursor() as cursor:
            cursor.execute(_ACCOUNT_QUERY + 'WHERE u.usuario_id=%s', (current.user_id,))
            renewed = _session_from_rows(list(cursor.fetchall()))
        if (renewed is None or renewed.personal_id != current.personal_id or renewed.roles != current.roles
                or not hmac.compare_digest(renewed.fingerprint, current.fingerprint)):
            service.session = None
            raise ServiceError('La sesión dejó de estar disponible. Inicia sesión otra vez.')
        service.session = renewed
        if not can(service, action, target):
            raise ServiceError('Tu perfil no tiene permiso para realizar esta operación.')


def login(service, username, password):
    with service._auth_lock:
        service.session = None
        now = time.monotonic()
        if now < service._login_locked_until:
            raise ServiceError('Demasiados intentos. Espera un minuto antes de volver a iniciar sesión.')
        if service._login_locked_until:
            service._login_failures = 0
            service._login_locked_until = 0.0
        valid_input = (isinstance(username, str) and 0 < len(username.strip()) <= 80
                       and isinstance(password, str) and 8 <= len(password) <= 128)
        rows = []
        if valid_input:
            with service._connection() as connection, connection.cursor() as cursor:
                cursor.execute(_ACCOUNT_QUERY + 'WHERE u.nombre_usuario=%s', (username.strip(),))
                rows = list(cursor.fetchall())
        _, verify, secure = _hash_tools()
        encoded = rows[0]['password_hash'] if rows else None
        password_ok = False
        if valid_input and secure(encoded):
            try:
                password_ok = verify(password, encoded)
            except UnicodeError:
                password_ok = False
        else:
            # Un usuario inexistente o una cuenta de demostración no obtiene una
            # respuesta inmediata que permita distinguirlo por el coste del hash.
            probe = password if isinstance(password, str) and len(password) <= 1024 else ''
            hashlib.pbkdf2_hmac('sha256', probe.encode('utf-8', errors='replace'), b'hospital-login-unavailable', 600000)
        session = _session_from_rows(rows) if password_ok else None
        if session is None:
            service._login_failures += 1
            if service._login_failures >= 5:
                service._login_locked_until = time.monotonic() + 60
            raise ServiceError(_LOGIN_ERROR)
        service._login_failures = 0
        service._login_locked_until = 0.0
        service.session = session
        return session


def logout(service):
    with service._auth_lock:
        service.session = None


def _secure_superuser_exists(cursor):
    _, _, secure = _hash_tools()
    cursor.execute("SELECT u.password_hash FROM usuarios u JOIN usuario_roles ur ON ur.usuario_id=u.usuario_id "
                   "JOIN roles r ON r.rol_id=ur.rol_id WHERE r.nombre='ADMINISTRACION'")
    # Una cuenta segura desactivada sigue contando: no se puede eludir su
    # administración creando otro superusuario desde el inicio de la aplicación.
    return any(secure(row['password_hash']) for row in cursor.fetchall())


def bootstrap_required(service):
    with service._connection() as connection, connection.cursor() as cursor:
        return not _secure_superuser_exists(cursor)


def bootstrap_options(service, search=''):
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError('Use una búsqueda de hasta 200 caracteres.')
    with service._connection() as connection, connection.cursor() as cursor:
        if _secure_superuser_exists(cursor):
            return []
        cursor.execute("SELECT p.personal_id,p.numero_empleado,p.nombre,p.apellido_paterno,p.apellido_materno,p.puesto,"
                       "u.usuario_id,u.password_hash,r.nombre AS rol FROM personal p "
                       "LEFT JOIN usuarios u ON u.personal_id=p.personal_id "
                       "LEFT JOIN usuario_roles ur ON ur.usuario_id=u.usuario_id "
                       "LEFT JOIN roles r ON r.rol_id=ur.rol_id WHERE p.activo=1 "
                       "ORDER BY p.nombre,p.apellido_paterno,p.personal_id")
        grouped = {}
        for row in cursor.fetchall():
            item = grouped.setdefault(row['personal_id'], {'row': row, 'roles': set()})
            if row['rol']:
                item['roles'].add(row['rol'])
    _, _, secure = _hash_tools()
    result = []
    for personal_id, item in grouped.items():
        row, roles = item['row'], item['roles']
        if row['usuario_id'] is not None and ('ADMINISTRACION' not in roles or not roles.issubset(ROLES)
                                              or secure(row['password_hash'])):
            continue
        name = ' '.join(str(row[key]) for key in ('nombre', 'apellido_paterno', 'apellido_materno') if row[key])
        label = ' | '.join((name, row['numero_empleado'], row['puesto']))
        if not search.strip() or search.strip().casefold() in label.casefold():
            priority = (0 if row['usuario_id'] is not None else
                        1 if row['puesto'] == 'ADMINISTRACION' else 2)
            result.append((priority, int(personal_id), label))
    # Mantener el orden alfabético del SELECT dentro de cada grupo; recuperar
    # primero una cuenta administrativa de demostración evita duplicar altas.
    return [(personal_id, label) for priority, personal_id, label in sorted(result, key=lambda item: item[0])]


def bootstrap_superuser(service, values, username=None, password=None):
    from .user_accounts import _EMAIL_UNSET, _account_email, validate_username
    email = _EMAIL_UNSET
    if isinstance(values, dict):
        if set(values) - {'personal_id', 'username', 'nombre_usuario', 'password', 'email'}:
            raise ServiceError('El alta del superusuario contiene campos no permitidos.')
        if 'username' in values and 'nombre_usuario' in values:
            raise ServiceError('Escribe un solo nombre de usuario.')
        personal_id = _identifier(values.get('personal_id'), 'empleado')
        username = values.get('username', values.get('nombre_usuario'))
        password = values.get('password')
        if 'email' in values:
            email = _account_email(values['email'])
    else:
        personal_id = _identifier(values, 'empleado')
    username = validate_username(username)
    make_hash, _, secure = _hash_tools()
    encoded = make_hash(password)
    with service._connection(transaction=True) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT rol_id FROM roles WHERE nombre='ADMINISTRACION' FOR UPDATE")
        role = cursor.fetchone()
        if role is None:
            raise ServiceError('Falta el rol de administración del proyecto. Revisa la instalación de la base.')
        if _secure_superuser_exists(cursor):
            raise ServiceError('El superusuario ya está configurado. Inicia sesión con esa cuenta.')
        cursor.execute('SELECT personal_id,activo,email FROM personal WHERE personal_id=%s FOR UPDATE', (personal_id,))
        staff = cursor.fetchone()
        if staff is None or not staff['activo']:
            raise ServiceError('Selecciona personal activo para el primer superusuario.')
        if email is _EMAIL_UNSET:
            email = _account_email(staff.get('email'))
        cursor.execute('SELECT usuario_id,password_hash FROM usuarios WHERE personal_id=%s FOR UPDATE', (personal_id,))
        existing = cursor.fetchone()
        if existing is not None:
            cursor.execute('SELECT r.nombre FROM usuario_roles ur JOIN roles r ON r.rol_id=ur.rol_id WHERE ur.usuario_id=%s',
                           (existing['usuario_id'],))
            roles = {row['nombre'] for row in cursor.fetchall()}
            if 'ADMINISTRACION' not in roles or not roles.issubset(ROLES) or secure(existing['password_hash']):
                raise ServiceError('Ese empleado ya tiene una cuenta. Selecciona otra opción del alta inicial.')
            cursor.execute('UPDATE usuarios SET nombre_usuario=%s,password_hash=%s,activo=1 WHERE usuario_id=%s',
                           (username, encoded, existing['usuario_id']))
        else:
            cursor.execute('INSERT INTO usuarios(personal_id,nombre_usuario,password_hash,activo) VALUES(%s,%s,%s,1)',
                           (personal_id, username, encoded))
            cursor.execute('INSERT INTO usuario_roles(usuario_id,rol_id) VALUES(%s,%s)', (cursor.lastrowid, role['rol_id']))
        if email != staff.get('email'):
            cursor.execute('UPDATE personal SET email=%s WHERE personal_id=%s', (email, personal_id))
    service._login_failures = 0
    service._login_locked_until = 0.0
    return login(service, username, password)
