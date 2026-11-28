"""Planificación de altas separada del alta clínica efectiva; extensión v1."""
from datetime import date, datetime, time, timedelta
import hashlib

from .db import ServiceError
from .medical_access import append_scope, patient_scope, record_scope, require_record_scope
from .read_models import _identifier, _pagination, _optional_day

VERSION = 1
COLUMN = 'fecha_prevista_alta'
HOSPITAL_COLUMNS = ('hospitalizacion_id','paciente_id','expediente_clinico','paciente','medico_id','medico',
    'fecha_ingreso','fecha_prevista_alta','fecha_alta','estado','urgencia','asignacion_id','camilla_id',
    'camilla','habitacion_id','habitacion','edificio','piso','tipo_habitacion','motivo','resumen_alta')
BED_COLUMNS = ('camilla_id','camilla','habitacion_id','habitacion','edificio','piso','tipo_habitacion',
    'departamento','estado_operativo','ocupacion','disponibilidad','hospitalizacion_id','paciente_id',
    'expediente_clinico','paciente','fecha_ingreso','fecha_prevista_alta')
_HOSP_SOURCE = ('FROM hospitalizaciones h JOIN pacientes p ON p.paciente_id=h.paciente_id '
    'JOIN personal pe ON pe.personal_id=h.medico_responsable_id '
    'LEFT JOIN asignaciones_camilla a ON a.hospitalizacion_id=h.hospitalizacion_id AND a.fin IS NULL '
    'LEFT JOIN camillas ca ON ca.camilla_id=a.camilla_id LEFT JOIN habitaciones ha ON ha.habitacion_id=ca.habitacion_id ')

def _available(cursor, service):
    cursor.execute('SELECT DATA_TYPE AS kind,IS_NULLABLE AS nullable FROM information_schema.COLUMNS '
                   'WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND COLUMN_NAME=%s',
                   (service.settings.database, 'hospitalizaciones', COLUMN))
    row = cursor.fetchone()
    if row is None:
        return False
    if row['kind'].lower() != 'datetime' or row['nullable'] != 'YES':
        raise ServiceError('La columna de planificación tiene un formato distinto. Solicita revisión antes de continuar.')
    return True

def discharge_planning_status(service):
    service._require_permission('read', 'hospitalizaciones')
    with service._connection() as connection, connection.cursor() as cursor:
        available = _available(cursor, service)
    return {'available': available, 'version': VERSION if available else 0, 'column': COLUMN}

def enable_discharge_planning(service):
    """Migración explícita e idempotente; no se llama al abrir una base existente."""
    service._require_permission('admin')
    lock = 'hospital_altas_v1_' + hashlib.sha256(service.settings.database.encode()).hexdigest()[:32]
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT GET_LOCK(%s,10) AS acquired', (lock,))
        if cursor.fetchone()['acquired'] != 1:
            raise ServiceError('Otra actualización está en curso. Espera y vuelve a intentarlo.')
        try:
            changed = not _available(cursor, service)
            if changed:
                cursor.execute('ALTER TABLE hospitalizaciones ADD COLUMN fecha_prevista_alta DATETIME NULL AFTER fecha_alta')
            if not _available(cursor, service):
                raise ServiceError('No se pudo comprobar la actualización de planificación.')
        finally:
            cursor.execute('SELECT RELEASE_LOCK(%s)', (lock,))
    service._metadata.pop('hospitalizaciones', None)
    return {'available': True, 'version': VERSION, 'column': COLUMN, 'changed': changed}

def _local_today():
    return date.today()

def _text(search):
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError('Usa una búsqueda de hasta 200 caracteres.')
    return search.strip()

def _urgency(row, today):
    if row['fecha_alta'] is not None:
        return 'CERRADA'
    planned = row['fecha_prevista_alta']
    if planned is None:
        return 'SIN_FECHA'
    planned_day = planned.date()
    if planned_day < today:
        return 'VENCIDA'
    if planned_day == today:
        return 'HOY'
    return 'PROXIMA' if planned_day <= today + timedelta(days=7) else 'POSTERIOR'

def hospitalization_overview(service, search='', status='internados', date_from=None, date_to=None, limit=200, offset=0):
    service._require_permission('read', 'hospitalizaciones')
    search = _text(search)
    if status not in ('internados','todas','proximas','sin_fecha','vencidas','hoy','cerradas'):
        raise ServiceError('Selecciona un filtro de hospitalización válido.')
    first, last = _optional_day(date_from), _optional_day(date_to)
    if first and last and first[0] > last[0]:
        raise ServiceError('La fecha Desde debe ser anterior o igual a Hasta.')
    limit, offset = _pagination(service, limit, offset)
    today = _local_today()
    lower, upper = datetime.combine(today, time.min), datetime.combine(today + timedelta(days=8), time.min)
    with service._connection() as connection, connection.cursor() as cursor:
        available = _available(cursor, service)
        planned = 'h.fecha_prevista_alta' if available else 'NULL'
        clauses, params = [], []
        if status == 'cerradas':
            clauses.append('h.fecha_alta IS NOT NULL')
        elif status != 'todas':
            clauses.append('h.fecha_alta IS NULL')
        if status == 'sin_fecha':
            clauses.append(planned + ' IS NULL')
        elif status == 'vencidas':
            clauses.append(planned + '<%s'); params.append(lower)
        elif status == 'hoy':
            clauses.extend((planned + '>=%s', planned + '<%s')); params.extend((lower, lower + timedelta(days=1)))
        elif status == 'proximas':
            clauses.extend((planned + '>=%s', planned + '<%s')); params.extend((lower, upper))
        if first:
            clauses.append(planned + '>=%s'); params.append(first[1])
        if last:
            clauses.append(planned + '<%s'); params.append(last[2])
        if search:
            clauses.append("LOCATE(%s,CONCAT_WS(' ',p.expediente_clinico,p.nombre,p.apellido_paterno,p.apellido_materno,pe.nombre,pe.apellido_paterno,pe.apellido_materno,ca.codigo,ha.codigo,h.motivo))>0")
            params.append(search)
        append_scope(clauses, params, patient_scope(service, 'h.paciente_id'))
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute('SELECT COUNT(*) AS total,SUM(h.fecha_alta IS NULL) AS internados,'
                'SUM(h.fecha_alta IS NOT NULL) AS cerradas,SUM(h.fecha_alta IS NULL AND ' + planned + ' IS NULL) AS sin_fecha,'
                'SUM(h.fecha_alta IS NULL AND ' + planned + ' IS NOT NULL) AS con_fecha,'
                'SUM(h.fecha_alta IS NULL AND ' + planned + '<%s) AS vencidas,'
                'SUM(h.fecha_alta IS NULL AND ' + planned + '>=%s AND ' + planned + '<%s) AS hoy,'
                'SUM(h.fecha_alta IS NULL AND ' + planned + '>=%s AND ' + planned + '<%s) AS proximas '
                + _HOSP_SOURCE + where, (lower,lower,lower+timedelta(days=1),lower,upper)+tuple(params))
            aggregate = cursor.fetchone()
            counts = {key: int(aggregate.get(key) or 0) for key in ('internados','cerradas','sin_fecha','con_fecha','vencidas','hoy','proximas')}
            date_counts = {}
            if available:
                cursor.execute('SELECT DATE(h.fecha_prevista_alta) AS day,COUNT(*) AS n ' + _HOSP_SOURCE
                    + where + (' AND ' if clauses else ' WHERE ') + 'h.fecha_prevista_alta IS NOT NULL '
                    'GROUP BY DATE(h.fecha_prevista_alta)', tuple(params))
                date_counts = {row['day'].isoformat(): int(row['n']) for row in cursor.fetchall()}
            cursor.execute("SELECT h.hospitalizacion_id,h.paciente_id,p.expediente_clinico,CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,"
                "h.medico_responsable_id AS medico_id,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico,"
                'h.fecha_ingreso,' + planned + " AS fecha_prevista_alta,h.fecha_alta,IF(h.fecha_alta IS NULL,'INTERNADO','ALTA') AS estado,"
                'a.asignacion_id,ca.camilla_id,ca.codigo AS camilla,ha.habitacion_id,ha.codigo AS habitacion,ha.edificio,ha.piso,ha.tipo AS tipo_habitacion,h.motivo,h.resumen_alta '
                + _HOSP_SOURCE + where + ' ORDER BY h.fecha_alta IS NOT NULL,' + planned + ' IS NULL,' + planned
                + ',h.fecha_ingreso DESC,h.hospitalizacion_id DESC LIMIT %s OFFSET %s', tuple(params)+(limit,offset))
            rows = list(cursor.fetchall())
            for row in rows:
                row['urgencia'] = _urgency(row, today)
            return {'available': available, 'version': VERSION if available else 0, 'columns': list(HOSPITAL_COLUMNS),
                    'rows': rows, 'total': int(aggregate['total']), 'limit': limit, 'offset': offset,
                    'counts': counts, 'date_counts': date_counts, 'today': today}
        finally:
            connection.rollback()

def plan_discharge(service, hospitalizacion_id, fecha_prevista):
    service._require_permission('plan_discharge')
    identifier = _identifier(hospitalizacion_id, 'hospitalización')
    if fecha_prevista is None or (isinstance(fecha_prevista, str) and not fecha_prevista.strip()):
        planned = None
    else:
        try:
            planned = (fecha_prevista if isinstance(fecha_prevista, datetime) else
                       datetime.combine(fecha_prevista, time.min) if isinstance(fecha_prevista, date) else
                       datetime.fromisoformat(fecha_prevista))
            if planned.tzinfo is not None or planned.year < 1000:
                raise ValueError()
        except (ValueError, TypeError):
            raise ServiceError('Escribe una fecha y hora válida para el alta prevista, o déjala vacía.') from None
    with service._connection(transaction=True) as connection, connection.cursor() as cursor:
        if not _available(cursor, service):
            raise ServiceError('La planificación aún no está habilitada. El superusuario debe actualizar esta base primero.')
        require_record_scope(service, cursor, 'hospitalizaciones', 'hospitalizacion_id', identifier, own=True)
        cursor.execute('SELECT hospitalizacion_id,fecha_ingreso,fecha_alta FROM hospitalizaciones WHERE hospitalizacion_id=%s FOR UPDATE', (identifier,))
        row = cursor.fetchone()
        if row is None or row['fecha_alta'] is not None:
            raise ServiceError('Selecciona una hospitalización abierta. Las estancias cerradas conservan su historial.')
        if planned is not None and planned < row['fecha_ingreso']:
            raise ServiceError('El alta prevista no puede ser anterior al ingreso.')
        cursor.execute('UPDATE hospitalizaciones SET fecha_prevista_alta=%s WHERE hospitalizacion_id=%s', (planned,identifier))
    return {'hospitalizacion_id': identifier, 'fecha_prevista_alta': planned, 'affected': 1}

def bed_overview(service, search='', status='todas', limit=200, offset=0):
    service._require_permission('read', 'camillas')
    search = _text(search)
    if status not in ('todas','disponibles','ocupadas','mantenimiento','fuera_servicio'):
        raise ServiceError('Selecciona un filtro de camillas válido.')
    limit, offset = _pagination(service, limit, offset)
    scope, scope_params = patient_scope(service, 'h.paciente_id')
    source = ('FROM camillas ca JOIN habitaciones ha ON ha.habitacion_id=ca.habitacion_id '
        'JOIN departamentos d ON d.departamento_id=ha.departamento_id LEFT JOIN asignaciones_camilla a ON a.camilla_id=ca.camilla_id AND a.fin IS NULL '
        'LEFT JOIN hospitalizaciones h ON h.hospitalizacion_id=a.hospitalizacion_id '
        + ('AND ' + scope + ' ' if scope else '') + 'LEFT JOIN pacientes p ON p.paciente_id=h.paciente_id ')
    clauses, params = [], list(scope_params)
    if status == 'disponibles':
        clauses.extend(('a.asignacion_id IS NULL', "ca.estado_operativo='OPERATIVA'"))
    elif status == 'ocupadas':
        clauses.append('a.asignacion_id IS NOT NULL')
    elif status in ('mantenimiento','fuera_servicio'):
        clauses.append('ca.estado_operativo=%s'); params.append(status.upper())
    if search:
        clauses.append("LOCATE(%s,CONCAT_WS(' ',ca.codigo,ha.codigo,ha.edificio,d.nombre,p.expediente_clinico,p.nombre,p.apellido_paterno,p.apellido_materno))>0")
        params.append(search)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    with service._connection() as connection, connection.cursor() as cursor:
        available = _available(cursor, service)
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute('SELECT COUNT(*) AS total,SUM(a.asignacion_id IS NOT NULL) AS ocupadas,'
                "SUM(a.asignacion_id IS NULL AND ca.estado_operativo='OPERATIVA') AS disponibles,"
                "SUM(ca.estado_operativo='MANTENIMIENTO') AS mantenimiento,SUM(ca.estado_operativo='FUERA_SERVICIO') AS fuera_servicio " + source + where, tuple(params))
            counts = {key:int(value or 0) for key,value in cursor.fetchone().items()}
            planned = 'h.fecha_prevista_alta' if available else 'NULL'
            cursor.execute('SELECT ca.camilla_id,ca.codigo AS camilla,ha.habitacion_id,ha.codigo AS habitacion,ha.edificio,ha.piso,ha.tipo AS tipo_habitacion,'
                "d.nombre AS departamento,ca.estado_operativo,IF(a.asignacion_id IS NULL,'LIBRE','OCUPADA') AS ocupacion,"
                "IF(a.asignacion_id IS NOT NULL,'OCUPADA',IF(ca.estado_operativo='OPERATIVA','DISPONIBLE',ca.estado_operativo)) AS disponibilidad,"
                'h.hospitalizacion_id,h.paciente_id,p.expediente_clinico,CONCAT_WS(\' \',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,h.fecha_ingreso,'
                + planned + ' AS fecha_prevista_alta ' + source + where + ' ORDER BY ha.codigo,ca.codigo,ca.camilla_id LIMIT %s OFFSET %s', tuple(params)+(limit,offset))
            return {'available':available,'columns':list(BED_COLUMNS),'rows':list(cursor.fetchall()),
                    'total':counts['total'],'limit':limit,'offset':offset,'counts':counts}
        finally:
            connection.rollback()

def hospitalization_admission_options(service, search='', limit=500):
    service._require_permission('create', 'hospitalizaciones')
    clinical = service.can('read', 'consultas')
    search = _text(search)
    limit, _ = _pagination(service, limit)
    source = ('FROM consultas c JOIN pacientes p ON p.paciente_id=c.paciente_id JOIN personal pe ON pe.personal_id=c.medico_id '
        'WHERE p.activo=1 AND pe.activo=1 AND NOT EXISTS (SELECT 1 FROM hospitalizaciones h WHERE h.consulta_ingreso_id=c.consulta_id) '
        'AND NOT EXISTS (SELECT 1 FROM hospitalizaciones h WHERE h.paciente_id=c.paciente_id AND h.fecha_alta IS NULL)')
    params = []
    scope, scope_params = record_scope(service, 'consultas', 'c', own=True)
    if scope:
        source += ' AND ' + scope
        params.extend(scope_params)
    if search:
        fields = 'p.expediente_clinico,p.nombre,p.apellido_paterno,p.apellido_materno,pe.nombre,pe.apellido_paterno,pe.apellido_materno'
        if clinical:
            fields += ',c.motivo'
        source += " AND LOCATE(%s,CONCAT_WS(' '," + fields + "))>0"
        params.append(search)
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT c.consulta_id,c.paciente_id,c.medico_id,c.fecha AS fecha_consulta,CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,"
                       "p.expediente_clinico,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico," + ('c.motivo ' if clinical else 'NULL AS motivo ')
                       + source + ' ORDER BY c.fecha DESC,c.consulta_id DESC LIMIT %s', tuple(params)+(limit,))
        rows = list(cursor.fetchall())
    for row in rows:
        row['label'] = ' | '.join(str(value) for value in (row['paciente'], row['expediente_clinico'], row['fecha_consulta'], row['medico'], row.get('motivo')) if value is not None)
    return rows
