"""Alcance de las sesiones médicas según las relaciones del esquema actual."""
from __future__ import annotations


_PATIENT = dict.fromkeys((
    'pacientes', 'contactos_emergencia', 'polizas', 'citas', 'consultas',
    'alergias_paciente', 'hospitalizaciones', 'facturas',
), '{row}.paciente_id')
_CONSULTATION = (
    'SELECT sc.paciente_id FROM consultas sc WHERE sc.consulta_id={row}.consulta_id'
)
_HOSPITALIZATION = (
    'SELECT sh.paciente_id FROM hospitalizaciones sh WHERE sh.hospitalizacion_id={row}.hospitalizacion_id'
)
_RECIPE = (
    'SELECT sc.paciente_id FROM recetas sr JOIN consultas sc ON sc.consulta_id=sr.consulta_id '
    'WHERE sr.receta_id={row}.receta_id'
)
_INVOICE = 'SELECT sf.paciente_id FROM facturas sf WHERE sf.factura_id={row}.factura_id'
_PATIENT.update(dict.fromkeys(('consulta_diagnosticos', 'recetas', 'ordenes_procedimiento'), _CONSULTATION))
_PATIENT.update(dict.fromkeys(('asignaciones_camilla', 'notas_enfermeria'), _HOSPITALIZATION))
_PATIENT.update(dict.fromkeys(('receta_detalle', 'dispensaciones', 'dispensacion_detalle'), _RECIPE))
_PATIENT.update(dict.fromkeys(('factura_detalle', 'pagos'), _INVOICE))
_PATIENT['resultados_procedimiento'] = (
    'SELECT sc.paciente_id FROM ordenes_procedimiento so JOIN consultas sc ON sc.consulta_id=so.consulta_id '
    'WHERE so.orden_id={row}.orden_id'
)
_PATIENT['movimientos_inventario'] = (
    'SELECT sc.paciente_id FROM dispensacion_detalle sd JOIN recetas sr ON sr.receta_id=sd.receta_id '
    'JOIN consultas sc ON sc.consulta_id=sr.consulta_id WHERE sd.dispensacion_detalle_id={row}.dispensacion_detalle_id'
)
_OWNER = {
    'citas': '{row}.medico_id', 'consultas': '{row}.medico_id',
    'hospitalizaciones': '{row}.medico_responsable_id',
    **dict.fromkeys(('consulta_diagnosticos', 'recetas', 'ordenes_procedimiento'),
                   _CONSULTATION.replace('sc.paciente_id', 'sc.medico_id')),
    'receta_detalle': _RECIPE.replace('sc.paciente_id', 'sc.medico_id'),
}
_PARENT = {
    'consulta_diagnosticos': ('consultas', 'consulta_id'),
    'recetas': ('consultas', 'consulta_id'),
    'ordenes_procedimiento': ('consultas', 'consulta_id'),
    'receta_detalle': ('recetas', 'receta_id'),
    'resultados_procedimiento': ('ordenes_procedimiento', 'orden_id'),
    'notas_enfermeria': ('hospitalizaciones', 'hospitalizacion_id'),
    'factura_detalle': ('facturas', 'factura_id'),
}


def scoped_doctor(service):
    """Devuelve el identificador de médico para una sesión con alcance individual."""
    session = getattr(service, 'session', None)
    if getattr(service, 'require_login', False) is not True or session is None:
        return None
    roles = getattr(session, 'roles', ())
    if 'MEDICO' in roles and 'ADMINISTRACION' not in roles:
        return session.personal_id
    return None


def patient_scope(service, patient_sql_expression):
    """Devuelve una condición y parámetros, sin prefijo WHERE ni AND."""
    doctor_id = scoped_doctor(service)
    if doctor_id is None:
        return '', ()
    patient = patient_sql_expression
    return (
        '(EXISTS (SELECT 1 FROM citas visible_appointment '
        f'WHERE visible_appointment.paciente_id={patient} '
        "AND visible_appointment.medico_id=%s AND visible_appointment.estado<>'CANCELADA') "
        'OR EXISTS (SELECT 1 FROM consultas visible_consultation '
        f'WHERE visible_consultation.paciente_id={patient} AND visible_consultation.medico_id=%s) '
        'OR EXISTS (SELECT 1 FROM hospitalizaciones visible_stay '
        f'WHERE visible_stay.paciente_id={patient} AND visible_stay.medico_responsable_id=%s))',
        (doctor_id, doctor_id, doctor_id),
    )


def _expression(template, alias):
    expression = template.format(row=alias)
    return f'({expression})' if expression.startswith('SELECT ') else expression


def record_scope(service, table, alias, *, own=False):
    doctor_id = scoped_doctor(service)
    if doctor_id is None or table not in _PATIENT:
        return '', ()
    clause, params = patient_scope(service, _expression(_PATIENT[table], alias))
    if table == 'movimientos_inventario':
        clause = f'({alias}.dispensacion_detalle_id IS NULL OR {clause})'
    if own and table in _OWNER:
        clause += f' AND {_expression(_OWNER[table], alias)}=%s'
        params += (doctor_id,)
    return clause, params


def append_scope(clauses, params, scope):
    condition, values = scope
    if condition:
        clauses.append(condition)
        params.extend(values)


def require_record_scope(service, cursor, table, key, value, *, own=False):
    scope, params = record_scope(service, table, 'scope_row', own=own)
    if not scope:
        return
    from .db import ServiceError, quote
    cursor.execute(f'SELECT 1 FROM {quote(table)} scope_row WHERE scope_row.{quote(key)}=%s AND {scope} FOR SHARE',
                   (value,) + params)
    if not cursor.fetchone():
        raise ServiceError('El registro no está disponible para tu perfil.')


def require_patient_scope(service, cursor, patient_id):
    require_record_scope(service, cursor, 'pacientes', 'paciente_id', patient_id)


def require_doctor_identity(service, doctor_id):
    owner = scoped_doctor(service)
    if owner is not None and doctor_id != owner:
        from .db import ServiceError
        raise ServiceError('Selecciona tu propio perfil médico para registrar esta atención.')


def require_write_scope(service, cursor, table, values):
    """Valida los destinos de una edición, incluyendo cambios en las relaciones."""
    if scoped_doctor(service) is None:
        return
    if 'paciente_id' in values and table in _PATIENT:
        require_patient_scope(service, cursor, values['paciente_id'])
    if table == 'consultas':
        if 'medico_id' in values:
            require_doctor_identity(service, values['medico_id'])
        if values.get('cita_id'):
            require_record_scope(service, cursor, 'citas', 'cita_id', values['cita_id'], own=True)
    elif table == 'hospitalizaciones':
        require_doctor_identity(service, values.get('medico_responsable_id'))
        require_record_scope(service, cursor, 'consultas', 'consulta_id', values.get('consulta_ingreso_id'), own=True)
    parent = _PARENT.get(table)
    if parent and parent[1] in values:
        target, key = parent
        require_record_scope(service, cursor, target, key, values[key], own=table in _OWNER)
