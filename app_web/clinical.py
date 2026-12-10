"""Pantallas clínicas y operativas que reutilizan los permisos del hospital."""

from calendar import Calendar
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request

from app_hospital.db import ServiceError, _STUDY_RECORDS
from app_hospital.medical_access import append_scope, record_scope
from app_hospital.read_models import clinical_calendar_counts

from .common import GuardedRoute, allow, csv_download, form_values, local_path, page, redirect, svc

router = APIRouter(route_class=GuardedRoute)
PAGE_SIZE = 25
MONTHS = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
          'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')
APPOINTMENT_STATES = {
    'PROGRAMADA': 'Programada', 'CONFIRMADA': 'Confirmada', 'ATENDIDA': 'Atendida',
    'CANCELADA': 'Cancelada', 'NO_ASISTIO': 'No asistió',
}
CONSULTATION_TYPES = {'PROGRAMADA': 'Programada', 'URGENCIA': 'Urgencia', 'SEGUIMIENTO': 'Seguimiento'}


def _href(path, **params):
    query = urlencode({key: value for key, value in params.items() if value not in (None, '')})
    return path + ('?' + query if query else '')


def _view(request, template, title, service, **data):
    def change(**values):
        return _href(request.url.path, **(dict(request.query_params) | values))

    return page(request, template, title, service=service, href=_href, change=change,
                current=request.url.path + ('?' + request.url.query if request.url.query else ''), **data)


def _offset(value):
    return min(100000, max(0, value))


def _calendar(month, selected, count):
    try:
        focus = date.fromisoformat(month + '-01') if month else selected or date.today()
        if not 1900 <= focus.year <= 9998:
            raise ValueError
    except ValueError:
        raise HTTPException(422, 'Elige un mes válido.') from None
    first = focus.replace(day=1)
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {
        'title': f'{MONTHS[first.month-1]} de {first.year}', 'month': first.strftime('%Y-%m'),
        'prev': (first-timedelta(days=1)).strftime('%Y-%m'),
        'next': next_month.strftime('%Y-%m'), 'selected': selected,
        'weeks': [[(day, count(day)) if day.month == first.month else (None, 0) for day in week]
                  for week in Calendar(0).monthdatescalendar(first.year, first.month)],
    }


@router.get('/citas')
def appointments(request: Request, q: str = '', dia: str = '', estado: str = '',
                 medico_id: int | None = None, paciente_id: int | None = None,
                 offset: int = 0, mes: str = '', exportar: bool = False):
    service = svc(request)
    allow(service, 'read', 'citas')
    args = dict(search=q, estado=estado or None, medico_id=medico_id, paciente_id=paciente_id)
    result = service.clinical_activity('citas', desde=dia or None, hasta=dia or None,
                                       limit=PAGE_SIZE, offset=_offset(offset), **args)
    if exportar:
        return csv_download([col for col in result['columns'] if not col.endswith('_id')], result['rows'], 'citas')
    calendar_data = None
    if mes:
        count = clinical_calendar_counts(service, 'citas', **args)
        calendar_data = _calendar(mes, result['date_from'], count)
    today = date.today()
    selected_day = result['date_from']
    focus = selected_day or today
    day_links = []
    for label, target in (('Día anterior', focus-timedelta(days=1)), ('Hoy', today),
                          ('Día siguiente', focus+timedelta(days=1))):
        if date(1000, 1, 1) <= target < date.max:
            day_links.append((label, target.isoformat(), target.strftime('%Y-%m') if mes and 1900 <= target.year <= 9998 else ''))
    doctor_choices = service.reference_options('medicos', 'medico_id', limit=50, own=True) if (
        service.can('reference', 'medicos.medico_id')) else []
    return _view(request, 'clinical_activity.html', 'Citas', service, result=result, q=q,
                 q_label='Paciente, expediente o médico', kind='citas', dia=dia, medico_id=medico_id,
                 paciente_id=paciente_id, choices=doctor_choices, selected=estado,
                 labels=APPOINTMENT_STATES, calendar=calendar_data,
                 month=focus.strftime('%Y-%m'), day_links=day_links)


@router.get('/atencion')
def consultations(request: Request, q: str = '', dia: str = '', tipo: str = '',
                  paciente_id: int | None = None, offset: int = 0, exportar: bool = False):
    service = svc(request)
    allow(service, 'read', 'consultas')
    result = service.clinical_activity('consultas', search=q, desde=dia or None, hasta=dia or None,
                                       tipo=tipo or None, paciente_id=paciente_id,
                                       limit=PAGE_SIZE, offset=_offset(offset))
    if exportar:
        return csv_download([col for col in result['columns'] if not col.endswith('_id')], result['rows'], 'consultas')
    return _view(request, 'clinical_activity.html', 'Atención médica', service, result=result, q=q,
                 q_label='Paciente, expediente o motivo', kind='consultas', dia=dia,
                 paciente_id=paciente_id, labels=CONSULTATION_TYPES, selected=tipo,
                 medico_id=None, choices=[], calendar=None)


def _appointment(service, appointment_id):
    allow(service, 'read', 'citas')
    allow(service, 'workflow', 'reprogramar_cita')
    terms, params = ['c.cita_id=%s', "c.estado IN ('PROGRAMADA','CONFIRMADA')"], [appointment_id]
    append_scope(terms, params, record_scope(service, 'citas', 'c', own=True))
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT c.inicio,c.fin,CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,"
                       "CONCAT_WS(' ',m.nombre,m.apellido_paterno,m.apellido_materno) AS medico FROM citas c "
                       "JOIN pacientes p ON p.paciente_id=c.paciente_id JOIN personal m ON m.personal_id=c.medico_id "
                       "WHERE " + ' AND '.join(terms), params)
        appointment = cursor.fetchone()
    if not appointment:
        raise HTTPException(404, 'La cita pendiente no está disponible.')
    return appointment


@router.get('/citas/{appointment_id}/reprogramar')
def reschedule(request: Request, appointment_id: int, volver: str = '/citas'):
    service = svc(request)
    appointment = _appointment(service, appointment_id)
    return _view(request, 'clinical_reschedule.html', 'Reprogramar cita', service,
                 appointment=appointment, new_start=appointment['inicio'].isoformat(timespec='seconds'),
                 back=local_path(volver, '/citas'))


@router.post('/citas/{appointment_id}/reprogramar')
def save_reschedule(request: Request, appointment_id: int):
    service = svc(request)
    appointment = _appointment(service, appointment_id)
    values = form_values(request)
    new_start = values.get('inicio', '')
    back = local_path(values.get('volver'), '/citas')
    try:
        start = datetime.fromisoformat(new_start)
        if start.tzinfo is not None:
            raise ValueError
        end = start + (appointment['fin'] - appointment['inicio'])
        service.run_workflow('reprogramar_cita', {'cita_id': appointment_id, 'inicio': start, 'fin': end})
    except (TypeError, ValueError, OverflowError, ServiceError) as error:
        message = str(error) if isinstance(error, ServiceError) else 'Revisa la nueva fecha y hora.'
        return _view(request, 'clinical_reschedule.html', 'Reprogramar cita', service,
                     appointment=appointment, new_start=new_start, back=back, form_error=message, status_code=422)
    request.state.web.message = 'Cita reprogramada.'
    return redirect(back)


def _notes(service, q, offset):
    allow(service, 'read', 'notas_enfermeria')
    if len(q) > 200:
        raise ServiceError('Usa una búsqueda de hasta 200 caracteres.')
    terms, params = [], []
    if q:
        terms.append("LOCATE(%s,CONCAT_WS(' ',p.expediente_clinico,p.nombre,p.apellido_paterno,"
                     "p.apellido_materno,n.observacion))>0")
        params.append(q)
    append_scope(terms, params, record_scope(service, 'notas_enfermeria', 'n'))
    sql = (' FROM notas_enfermeria n JOIN hospitalizaciones h ON h.hospitalizacion_id=n.hospitalizacion_id '
           'JOIN pacientes p ON p.paciente_id=h.paciente_id'
           + (' WHERE ' + ' AND '.join(terms) if terms else ''))
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT COUNT(*) AS total' + sql, params)
        total = cursor.fetchone()['total']
        cursor.execute("SELECT n.nota_id,n.fecha,n.observacion,p.paciente_id,p.expediente_clinico,"
                       "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente"
                       + sql + ' ORDER BY n.fecha DESC,n.nota_id DESC LIMIT %s OFFSET %s',
                       params + [PAGE_SIZE, offset])
        rows = list(cursor.fetchall())
    return {'rows': rows, 'total': total, 'limit': PAGE_SIZE, 'offset': offset}


def _stay_page(request, service, q, ver, estado, dia, mes, offset, nursing):
    if ver not in {'estancias', 'camas', 'salidas', 'notas'} or (ver == 'notas' and not nursing):
        raise HTTPException(404)
    allow(service, 'read', 'hospitalizaciones')
    if nursing:
        allow(service, 'read', 'notas_enfermeria')
    planning = False
    calendar_data = None
    if ver == 'camas':
        result = service.bed_overview(search=q, status=estado or 'todas',
                                      limit=PAGE_SIZE, offset=_offset(offset))
        labels = {'disponibles': 'Disponibles', 'ocupadas': 'Ocupadas',
                  'mantenimiento': 'En mantenimiento', 'fuera_servicio': 'Fuera de servicio'}
    elif ver == 'notas':
        result = _notes(service, q, _offset(offset))
        labels = {}
    else:
        labels = ({'proximas': 'Próximas', 'hoy': 'Hoy', 'sin_fecha': 'Sin fecha', 'vencidas': 'Vencidas'} if ver == 'salidas'
                  else {'internados': 'Internados', 'cerradas': 'Altas confirmadas', 'todas': 'Todas'})
        result = service.hospitalization_overview(search=q, status=estado or 'internados',
                                                  date_from=dia or None, date_to=dia or None,
                                                  limit=PAGE_SIZE, offset=_offset(offset))
        planning = result['available']
        if mes and ver == 'salidas' and planning:
            dates = result['date_counts'] if not dia else service.hospitalization_overview(
                search=q, status=estado or 'internados', limit=1)['date_counts']
            calendar_data = _calendar(mes, date.fromisoformat(dia) if dia else None,
                                      lambda day: dates.get(day.isoformat(), 0))
    return _view(request, 'clinical_stays.html', 'Enfermería' if nursing else 'Hospitalización',
                 service, nursing=nursing, result=result, q=q, ver=ver,
                 labels=labels, estado=estado, planning=planning, calendar=calendar_data,
                 dia=dia, month=date.today().strftime('%Y-%m'))


@router.get('/hospitalizacion')
def hospital(request: Request, q: str = '', ver: str = 'estancias', estado: str = '',
             dia: str = '', mes: str = '', offset: int = 0):
    return _stay_page(request, svc(request), q, ver, estado, dia, mes, offset, nursing=False)


@router.get('/enfermeria')
def nursing(request: Request, q: str = '', ver: str = 'estancias', estado: str = '',
            offset: int = 0):
    return _stay_page(request, svc(request), q, ver, estado, '', '', offset, nursing=True)


def _admission_choices(service, q):
    allow(service, 'create', 'hospitalizaciones')
    return service.hospitalization_admission_options(search=q, limit=500)


@router.get('/hospitalizacion/ingreso')
def admission(request: Request, q: str = '', consulta_id: int | None = None, volver: str = '/hospitalizacion'):
    service = svc(request)
    choices = _admission_choices(service, q)
    selection = next((item for item in choices if item['consulta_id'] == consulta_id), None)
    values = {'consulta_id': consulta_id, 'fecha_ingreso': datetime.now().isoformat(timespec='minutes'),
              'motivo': (selection.get('motivo') or '') if selection else ''}
    return _view(request, 'clinical_admission.html', 'Registrar ingreso', service,
                 choices=choices, values=values, q=q, back=local_path(volver, '/hospitalizacion'))


@router.post('/hospitalizacion/ingreso')
def save_admission(request: Request):
    service = svc(request)
    values = dict(form_values(request))
    q = values.get('q', '')
    back = local_path(values.get('volver'), '/hospitalizacion')
    choices = _admission_choices(service, q)
    selection = next((item for item in choices if str(item['consulta_id']) == values.get('consulta_id')), None)
    try:
        if not selection:
            raise ServiceError('Elige una consulta que siga disponible para el ingreso.')
        service.create('hospitalizaciones', {'consulta_ingreso_id': selection['consulta_id'],
                       'paciente_id': selection['paciente_id'], 'medico_responsable_id': selection['medico_id'],
                       'fecha_ingreso': values.get('fecha_ingreso'), 'motivo': values.get('motivo')})
    except ServiceError as error:
        return _view(request, 'clinical_admission.html', 'Registrar ingreso', service,
                     choices=choices, q=q, values=values, back=back, error=str(error), status_code=422)
    request.state.web.message = 'Ingreso registrado. Ya puedes asignar una cama.'
    return redirect(_href('/hospitalizacion', q=selection['expediente_clinico']))


def _open_stay(service, stay_id):
    allow(service, 'read', 'hospitalizaciones')
    allow(service, 'plan_discharge')
    if not service.discharge_planning_status()['available']:
        raise HTTPException(409, 'La planificación de salidas todavía no está habilitada en esta base.')
    clauses, params = ['h.hospitalizacion_id=%s', 'h.fecha_alta IS NULL'], [stay_id]
    append_scope(clauses, params, record_scope(service, 'hospitalizaciones', 'h', own=True))
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente, "
                       "h.fecha_ingreso,h.fecha_prevista_alta FROM hospitalizaciones h "
                       "JOIN pacientes p ON p.paciente_id=h.paciente_id WHERE " + ' AND '.join(clauses), params)
        stay = cursor.fetchone()
    if not stay:
        raise HTTPException(404, 'Esta hospitalización abierta no está disponible.')
    return stay


@router.get('/hospitalizacion/{stay_id}/salida')
def departure(request: Request, stay_id: int):
    service = svc(request)
    stay = _open_stay(service, stay_id)
    planned = stay['fecha_prevista_alta']
    return _view(request, 'clinical_departure.html', 'Programar salida', service,
                 stay=stay, planned=planned.isoformat(timespec='minutes') if planned else '')


@router.post('/hospitalizacion/{stay_id}/salida')
def save_departure(request: Request, stay_id: int):
    service = svc(request)
    stay = _open_stay(service, stay_id)
    planned = form_values(request).get('fecha_prevista_alta', '')
    try:
        service.plan_discharge(stay_id, planned)
    except ServiceError as error:
        return _view(request, 'clinical_departure.html', 'Programar salida', service,
                     stay=stay, planned=planned, form_error=str(error), status_code=422)
    request.state.web.message = 'Fecha de salida actualizada.'
    return redirect('/hospitalizacion?ver=salidas')


def _dispensing(service, q='', offset=0, *, recipe_id=None, line=None):
    """Lista renglones de la vista existente y los nombres que usa el selector de farmacia."""
    allow(service, 'read', 'report:pendientes')
    if len(q) > 200:
        raise ServiceError('Usa una búsqueda de hasta 200 caracteres.')
    show_chart = service.can('read', 'pacientes')
    clauses, params = ['v.cantidad_pendiente>0'], []
    if recipe_id is not None:
        clauses.extend(('v.receta_id=%s', 'v.renglon=%s'))
        params.extend((recipe_id, line))
    if q:
        chart_search = 'p.expediente_clinico,' if show_chart else ''
        clauses.append("LOCATE(%s,CONCAT_WS(' ',v.receta_id," + chart_search + "p.nombre,"
                       "p.apellido_paterno,p.apellido_materno,m.principio_activo,m.codigo))>0")
        params.append(q)
    append_scope(clauses, params, record_scope(service, 'receta_detalle', 'v'))
    sql = (' FROM v_recetas_pendientes v JOIN recetas r ON r.receta_id=v.receta_id '
           'JOIN consultas c ON c.consulta_id=r.consulta_id JOIN pacientes p ON p.paciente_id=c.paciente_id '
           'JOIN medicamentos m ON m.medicamento_id=v.medicamento_id WHERE ' + ' AND '.join(clauses))
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT COUNT(*) AS total' + sql, params)
        total = cursor.fetchone()['total']
        chart = ',p.expediente_clinico' if show_chart else ''
        cursor.execute("SELECT v.*,m.principio_activo AS medicamento,m.concentracion,"
                       "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente" + chart
                       + sql + ' ORDER BY r.fecha_prescripcion DESC,v.receta_id DESC,v.renglon LIMIT %s OFFSET %s',
                       params + [PAGE_SIZE, offset])
        rows = list(cursor.fetchall())
    return {'rows': rows, 'total': total, 'limit': PAGE_SIZE, 'offset': offset}


@router.get('/farmacia')
def pharmacy(request: Request, q: str = '', ver: str = '', offset: int = 0):
    service = svc(request)
    allow(service, 'read', 'medicamentos')
    if not ver:
        ver = 'pendientes' if service.can('read', 'report:pendientes') else 'stock'
    if ver == 'pendientes':
        result = _dispensing(service, q, _offset(offset))
    elif ver == 'stock':
        result = (service.report('stock', search=q, limit=PAGE_SIZE, offset=_offset(offset))
                  if service.can('read', 'report:stock') else
                  service.browse('medicamentos', search=q, limit=PAGE_SIZE, offset=_offset(offset)))
    else:
        raise HTTPException(404)
    return _view(request, 'clinical_pharmacy.html', 'Farmacia', service, result=result, q=q, ver=ver)


def _dispense_page(request, service, recipe_id, line, values=None, error=None):
    allow(service, 'workflow', 'dispensar')
    allow(service, 'read', 'report:lotes')
    result = _dispensing(service, recipe_id=recipe_id, line=line)
    if not result['rows']:
        raise HTTPException(404, 'El renglón no está disponible o ya fue entregado.')
    row = result['rows'][0]
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT l.lote_id,l.numero_lote,l.fecha_caducidad,v.stock FROM lotes_medicamento l '
                       'JOIN v_stock_lotes v ON v.lote_id=l.lote_id WHERE l.medicamento_id=%s '
                       'AND l.fecha_caducidad>=CURRENT_DATE AND v.stock>0 ORDER BY l.fecha_caducidad,l.lote_id',
                       (row['medicamento_id'],))
        lots = list(cursor.fetchall())
    staff = service.workflow_options('dispensar', 'personal_id')
    values = values or {'fecha': datetime.now().isoformat(timespec='minutes'),
                        'cantidad': row['cantidad_pendiente'],
                        'personal_id': next((person for person, _ in staff if person == service.session.personal_id), '')}
    return _view(request, 'clinical_dispense.html', 'Entregar medicamento', service,
                 row=row, lots=lots, staff=staff, values=values, error=error)


@router.get('/farmacia/recetas/{recipe_id}/{line}/entregar')
def dispense(request: Request, recipe_id: int, line: int):
    return _dispense_page(request, svc(request), recipe_id, line)


@router.post('/farmacia/recetas/{recipe_id}/{line}/entregar')
def save_dispense(request: Request, recipe_id: int, line: int):
    service = svc(request)
    allow(service, 'workflow', 'dispensar')
    values = form_values(request)
    try:
        service.run_workflow('dispensar', {**{key: values.get(key) for key in
                                             ('lote_id', 'cantidad', 'personal_id', 'fecha')},
                                         'receta_id': recipe_id, 'renglon': line})
    except ServiceError as error:
        return _dispense_page(request, service, recipe_id, line, values, str(error))
    request.state.web.message = 'Entrega registrada.'
    return redirect('/farmacia')


def _lab_orders(service, q, state, offset):
    allow(service, 'read', 'ordenes_procedimiento')
    if len(q) > 200:
        raise ServiceError('Usa una búsqueda de hasta 200 caracteres.')
    terms, params = [], []
    if state == 'pendientes':
        terms.append("r.estado IN ('SOLICITADA','PROGRAMADA')")
    elif state in ('SOLICITADA', 'PROGRAMADA', 'REALIZADA', 'CANCELADA'):
        terms.append('r.estado=%s')
        params.append(state)
    elif state != 'todos':
        raise HTTPException(422, 'Selecciona un estado de orden válido.')
    if q:
        terms.append("LOCATE(%s,CONCAT_WS(' ',r.orden_id,r.estudio,r.paciente,r.expediente_clinico,r.indicaciones))>0")
        params.append(q)
    append_scope(terms, params, record_scope(service, 'ordenes_procedimiento', 'r'))
    sql = (' FROM (' + _STUDY_RECORDS['ordenes_procedimiento'] + ') r'
           + (' WHERE ' + ' AND '.join(terms) if terms else ''))
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT COUNT(*) AS total' + sql, params)
        total = cursor.fetchone()['total']
        cursor.execute('SELECT r.*' + sql + ' ORDER BY r.fecha_solicitud DESC,r.orden_id DESC LIMIT %s OFFSET %s',
                       params + [PAGE_SIZE, offset])
        rows = list(cursor.fetchall())
    return {'rows': rows, 'total': total, 'limit': PAGE_SIZE, 'offset': offset}


@router.get('/laboratorio')
def laboratory(request: Request, q: str = '', ver: str = 'ordenes', offset: int = 0,
               orden_id: int | None = None, estado: str = 'pendientes'):
    service = svc(request)
    tables = {'ordenes': 'ordenes_procedimiento', 'resultados': 'resultados_procedimiento',
              'catalogo': 'procedimientos'}
    if ver not in tables:
        raise HTTPException(404)
    target = tables[ver]
    allow(service, 'read', target)
    if ver == 'resultados' and orden_id is not None:
        terms, params = ['r.orden_id=%s'], [orden_id]
        append_scope(terms, params, record_scope(service, target, 'r'))
        with service._connection() as connection, connection.cursor() as cursor:
            cursor.execute('SELECT r.* FROM (' + _STUDY_RECORDS[target] + ') r WHERE ' + ' AND '.join(terms), params)
            rows = list(cursor.fetchall())
        if not rows:
            raise HTTPException(404, 'El resultado no está disponible.')
        result = {'rows': rows, 'total': len(rows), 'limit': PAGE_SIZE, 'offset': 0}
    elif ver == 'ordenes':
        result = _lab_orders(service, q, estado, _offset(offset))
    else:
        result = service.browse(target, search=q, limit=PAGE_SIZE, offset=_offset(offset))
    return _view(request, 'clinical_lab.html', 'Laboratorio y estudios', service,
                 ver=ver, result=result, q=q, target=target, estado=estado)
