"""Lectura de recetas para Farmacia. La entrega sigue usando sp_dispensar."""
from .db import ServiceError
from .medical_access import append_scope, record_scope, require_record_scope
from .read_models import _identifier, _pagination


RECIPE_PERMISSIONS = ('recetas', 'receta_detalle', 'medicamentos')
FILTERS = {
    'Pendientes': 'v.cantidad_pendiente > 0',
    'Parciales': 'v.cantidad_entregada > 0 AND v.cantidad_pendiente > 0',
    'Entregados': 'v.cantidad_pendiente = 0',
    'Todos': '',
}
HISTORY_PERMISSIONS = (
    ('read', 'dispensaciones'), ('read', 'dispensacion_detalle'),
    ('read', 'lotes_medicamento'), ('reference', 'personal.personal_id'),
)


def recipes(service, search='', state='Pendientes', limit=50, offset=0, *, recipe_id=None):
    for table in RECIPE_PERMISSIONS:
        service._require_permission('read', table)
    service._require_permission('read', 'report:pendientes')
    if not isinstance(search, str) or len(search) > 200 or not isinstance(state, str) or state not in FILTERS:
        raise ServiceError('Revisa el filtro y usa una búsqueda de hasta 200 caracteres.')
    limit, offset = _pagination(service, limit, offset)
    source = (
        ' FROM recetas r JOIN consultas c ON c.consulta_id=r.consulta_id'
        ' JOIN pacientes p ON p.paciente_id=c.paciente_id'
        ' JOIN personal pe ON pe.personal_id=c.medico_id'
        ' LEFT JOIN receta_detalle rd ON rd.receta_id=r.receta_id'
        ' LEFT JOIN medicamentos m ON m.medicamento_id=rd.medicamento_id'
        ' LEFT JOIN v_recetas_pendientes v ON v.receta_id=rd.receta_id AND v.renglon=rd.renglon'
    )
    terms, params = ([FILTERS[state]] if FILTERS[state] else []), []
    if recipe_id is not None:
        terms.append('r.receta_id=%s')
        params.append(_identifier(recipe_id, 'receta'))
    search = search.strip()
    if search.startswith('#'):
        terms.append('r.receta_id=%s')
        params.append(_identifier(search[1:], 'receta'))
    elif search:
        terms.append("LOCATE(%s, CONCAT_WS(' ', r.receta_id, p.expediente_clinico, p.nombre,"
                     " p.apellido_paterno, p.apellido_materno, m.principio_activo, m.codigo)) > 0")
        params.append(search)
    append_scope(terms, params, record_scope(service, 'recetas', 'r'))
    where = ' WHERE ' + ' AND '.join(terms) if terms else ''
    fields = (
        "r.receta_id, rd.renglon, c.paciente_id, rd.medicamento_id, p.expediente_clinico,"
        " CONCAT_WS(' ', p.nombre, p.apellido_paterno, p.apellido_materno) AS paciente,"
        " CONCAT_WS(' ', pe.nombre, pe.apellido_paterno, pe.apellido_materno) AS medico,"
        " r.fecha_prescripcion, NULLIF(CONCAT_WS(' · ', m.principio_activo, m.concentracion, m.presentacion), '') AS medicamento,"
        " rd.dosis, rd.frecuencia, rd.duracion_dias, rd.via_administracion, r.observaciones,"
        " v.cantidad_prescrita, v.cantidad_entregada, v.cantidad_pendiente"
    )
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute('SELECT COUNT(*) AS total' + source + where, params)
            total = int(cursor.fetchone()['total'])
            cursor.execute('SELECT ' + fields + source + where
                           + ' ORDER BY r.fecha_prescripcion DESC, r.receta_id DESC, rd.renglon LIMIT %s OFFSET %s',
                           (*params, limit, offset))
            return {'total': total, 'rows': list(cursor.fetchall()), 'offset': offset}
        finally:
            conn.rollback()


def delivery_history(service, recipe_id, line, limit=25, offset=0):
    for action, target in HISTORY_PERMISSIONS:
        service._require_permission(action, target)
    keys = (_identifier(recipe_id, 'receta'), _identifier(line, 'renglón'))
    limit, offset = _pagination(service, limit, offset)
    clauses, params = ['dd.receta_id=%s', 'dd.renglon=%s'], list(keys)
    append_scope(clauses, params, record_scope(service, 'dispensacion_detalle', 'dd'))
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT d.dispensacion_id, d.fecha, l.numero_lote, dd.cantidad,"
            " CONCAT_WS(' ', p.nombre, p.apellido_paterno, p.apellido_materno) AS responsable"
            " FROM dispensacion_detalle dd JOIN dispensaciones d ON d.dispensacion_id=dd.dispensacion_id"
            " JOIN lotes_medicamento l ON l.lote_id=dd.lote_id JOIN personal p ON p.personal_id=d.personal_id"
            " WHERE " + ' AND '.join(clauses) +
            " ORDER BY d.fecha DESC, dd.dispensacion_detalle_id DESC LIMIT %s OFFSET %s",
            (*params, limit + 1, offset))
        rows = list(cursor.fetchall())
    return rows[:limit], len(rows) > limit


def delivery_options(service, recipe_id, line):
    service._require_permission('workflow', 'dispensar')
    service._require_permission('read', 'report:lotes')
    keys = (_identifier(recipe_id, 'receta'), _identifier(line, 'renglón'))
    with service._connection() as conn, conn.cursor() as cursor:
        require_record_scope(service, cursor, 'recetas', 'receta_id', keys[0])
        cursor.execute(
            'SELECT v.cantidad_pendiente FROM v_recetas_pendientes v JOIN recetas r USING (receta_id)'
            ' WHERE v.receta_id=%s AND v.renglon=%s AND r.fecha_prescripcion<=CURRENT_TIMESTAMP', keys)
        row = cursor.fetchone()
        if not row or row['cantidad_pendiente'] <= 0:
            raise ServiceError('La línea ya no está disponible para entrega. Actualiza la lista.')
        cursor.execute(
            'SELECT s.lote_id, s.numero_lote, s.fecha_caducidad, s.stock'
            ' FROM v_recetas_pendientes v JOIN v_stock_lotes s USING (medicamento_id)'
            ' JOIN lotes_medicamento l ON l.lote_id=s.lote_id'
            ' WHERE v.receta_id=%s AND v.renglon=%s AND s.stock>0'
            ' AND l.fecha_recepcion<=CURRENT_DATE AND s.fecha_caducidad>=CURRENT_DATE'
            ' AND NOT EXISTS (SELECT 1 FROM movimientos_inventario mi'
            ' WHERE mi.lote_id=s.lote_id AND mi.fecha>CURRENT_TIMESTAMP)'
            ' ORDER BY s.fecha_caducidad, s.lote_id', keys)
        lots = list(cursor.fetchall())
    staff = service.workflow_options('dispensar', 'personal_id') if lots else []
    return int(row['cantidad_pendiente']), lots, staff
