"""Lecturas del expediente y la agenda, sin escrituras ni SQL del operador.

Cada consulta utiliza parámetros y una instantánea consistente de InnoDB.
Las secciones del expediente tienen límites y conteos explícitos. Las recetas
se muestran por medicamento; su resumen cuenta encabezados de receta.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import re

from .db import ServiceError


APPOINTMENT_STATES = ('PROGRAMADA', 'CONFIRMADA', 'ATENDIDA', 'CANCELADA', 'NO_ASISTIO')
APPOINTMENT_COLUMNS = ('cita_id', 'paciente_id', 'expediente_clinico', 'paciente',
                       'medico_id', 'medico', 'inicio', 'fin', 'motivo', 'estado')
CONSULTATION_TYPES = ('PROGRAMADA', 'URGENCIA', 'SEGUIMIENTO')
CONSULTATION_COLUMNS = ('consulta_id', 'cita_id', 'paciente_id', 'expediente_clinico',
                        'paciente', 'medico_id', 'medico', 'fecha', 'tipo', 'motivo',
                        'notas', 'peso_kg', 'talla_cm', 'temperatura_c')


def _identifier(value, label):
    if type(value) is bool or not isinstance(value, (str, int)):
        raise ServiceError('Seleccione un ' + label + ' válido.')
    text = str(value).strip()
    if not re.fullmatch(r'[0-9]{1,10}', text):
        raise ServiceError('Seleccione un ' + label + ' válido.')
    number = int(text)
    if not 1 <= number <= 4294967295:
        raise ServiceError('Seleccione un ' + label + ' válido.')
    return number


def _day(value):
    try:
        if type(value) is date:
            result = value
        elif isinstance(value, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value.strip()):
            result = date.fromisoformat(value.strip())
        else:
            raise ValueError()
        if result.year < 1000:
            raise ValueError()
        following = result + timedelta(days=1)
    except (ValueError, OverflowError):
        raise ServiceError('Escriba una fecha válida con formato AAAA-MM-DD.') from None
    return result, datetime.combine(result, time.min), datetime.combine(following, time.min)


def _pagination(service, limit, offset=0):
    for value in (limit, offset):
        if (type(value) is bool or not isinstance(value, (str, int))
                or not re.fullmatch(r'[+-]?[0-9]{1,10}', str(value).strip())):
            raise ServiceError('La paginación debe usar números enteros.')
    return service._page(limit, offset)


@dataclass(frozen=True)
class Section:
    columns: tuple[str, ...]
    select: str
    source: str
    order: str
    description: str


# Todas las cláusulas y columnas son constantes del proyecto. El único dato
# interpolado en estas consultas es el parámetro paciente_id mediante %s.
SECTIONS = {
    'contactos': Section(
        ('contacto_id', 'nombre', 'parentesco', 'telefono', 'prioridad'),
        't.contacto_id,t.nombre,t.parentesco,t.telefono,t.prioridad',
        'FROM contactos_emergencia t WHERE t.paciente_id=%s',
        't.prioridad,t.contacto_id', 'Contactos ordenados por prioridad.'),
    'alergias': Section(
        ('alergia_id', 'sustancia', 'reaccion', 'fecha_registro'),
        't.alergia_id,t.sustancia,t.reaccion,t.fecha_registro',
        'FROM alergias_paciente t WHERE t.paciente_id=%s',
        't.fecha_registro DESC,t.alergia_id DESC', 'Sustancias y reacciones registradas.'),
    'polizas': Section(
        ('poliza_id', 'aseguradora', 'numero_poliza', 'fecha_inicio', 'fecha_fin'),
        't.poliza_id,a.nombre AS aseguradora,t.numero_poliza,t.fecha_inicio,t.fecha_fin',
        'FROM polizas t JOIN aseguradoras a ON a.aseguradora_id=t.aseguradora_id WHERE t.paciente_id=%s',
        't.fecha_fin DESC,t.poliza_id DESC', 'Pólizas y periodos de cobertura registrados.'),
    'citas': Section(
        ('cita_id', 'inicio', 'fin', 'medico', 'motivo', 'estado'),
        "t.cita_id,t.inicio,t.fin,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico,t.motivo,t.estado",
        'FROM citas t JOIN personal pe ON pe.personal_id=t.medico_id WHERE t.paciente_id=%s',
        't.inicio DESC,t.cita_id DESC', 'Historial de citas, incluidas las canceladas.'),
    'consultas': Section(
        ('consulta_id', 'fecha', 'tipo', 'medico', 'motivo', 'diagnostico_principal',
         'notas', 'peso_kg', 'talla_cm', 'temperatura_c'),
        "t.consulta_id,t.fecha,t.tipo,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico,"
        't.motivo,d.descripcion AS diagnostico_principal,t.notas,t.peso_kg,t.talla_cm,t.temperatura_c',
        'FROM consultas t JOIN personal pe ON pe.personal_id=t.medico_id '
        'LEFT JOIN consulta_diagnosticos cd ON cd.consulta_id=t.consulta_id AND cd.es_principal=1 '
        'LEFT JOIN diagnosticos d ON d.diagnostico_id=cd.diagnostico_id WHERE t.paciente_id=%s',
        't.fecha DESC,t.consulta_id DESC', 'Consultas con diagnóstico principal y mediciones registradas.'),
    'recetas': Section(
        ('receta_id', 'renglon', 'fecha_prescripcion', 'medicamento', 'concentracion',
         'dosis', 'frecuencia', 'duracion_dias', 'via_administracion',
         'cantidad_prescrita', 'cantidad_entregada', 'cantidad_pendiente', 'observaciones'),
        't.receta_id,rd.renglon,t.fecha_prescripcion,m.principio_activo AS medicamento,m.concentracion,'
        'rd.dosis,rd.frecuencia,rd.duracion_dias,rd.via_administracion,rd.cantidad_prescrita,'
        'v.cantidad_entregada,v.cantidad_pendiente,t.observaciones',
        'FROM recetas t JOIN consultas c ON c.consulta_id=t.consulta_id '
        'LEFT JOIN receta_detalle rd ON rd.receta_id=t.receta_id '
        'LEFT JOIN medicamentos m ON m.medicamento_id=rd.medicamento_id '
        'LEFT JOIN v_recetas_pendientes v ON v.receta_id=rd.receta_id AND v.renglon=rd.renglon '
        'WHERE c.paciente_id=%s',
        't.fecha_prescripcion DESC,t.receta_id DESC,rd.renglon',
        'Cada fila es un medicamento; una receta puede ocupar varias filas. Una receta sin medicamentos también aparece.'),
    'estudios': Section(
        ('orden_id', 'procedimiento', 'tipo', 'fecha_solicitud', 'fecha_programada',
         'estado', 'indicaciones', 'fecha_resultado', 'informe'),
        't.orden_id,p.nombre AS procedimiento,p.tipo,t.fecha_solicitud,t.fecha_programada,'
        't.estado,t.indicaciones,r.fecha_resultado,r.informe',
        'FROM ordenes_procedimiento t JOIN consultas c ON c.consulta_id=t.consulta_id '
        'JOIN procedimientos p ON p.procedimiento_id=t.procedimiento_id '
        'LEFT JOIN resultados_procedimiento r ON r.orden_id=t.orden_id WHERE c.paciente_id=%s',
        't.fecha_solicitud DESC,t.orden_id DESC', 'Órdenes de estudios y procedimientos, con su resultado cuando existe.'),
    'hospitalizaciones': Section(
        ('hospitalizacion_id', 'fecha_ingreso', 'fecha_alta', 'medico_responsable',
         'motivo', 'resumen_alta', 'camilla_actual'),
        "t.hospitalizacion_id,t.fecha_ingreso,t.fecha_alta,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico_responsable,"
        't.motivo,t.resumen_alta,ca.codigo AS camilla_actual',
        'FROM hospitalizaciones t JOIN personal pe ON pe.personal_id=t.medico_responsable_id '
        'LEFT JOIN asignaciones_camilla a ON a.hospitalizacion_id=t.hospitalizacion_id AND a.fin IS NULL '
        'LEFT JOIN camillas ca ON ca.camilla_id=a.camilla_id WHERE t.paciente_id=%s',
        't.fecha_ingreso DESC,t.hospitalizacion_id DESC',
        'Estancias abiertas y cerradas. La camilla actual solo se muestra mientras exista una asignación abierta.'),
    'facturas': Section(
        ('factura_id', 'folio', 'fecha', 'estado', 'total', 'pagado', 'saldo'),
        't.factura_id,t.folio,f.fecha,t.estado,t.total,t.pagado,t.saldo',
        'FROM v_facturas_saldo t JOIN facturas f ON f.factura_id=t.factura_id WHERE t.paciente_id=%s',
        'f.fecha DESC,t.factura_id DESC',
        'Cuentas y pagos registrados. El resumen de saldo pendiente incluye únicamente facturas emitidas.'),
}


def patient_record(service, paciente_id, limit=50):
    patient_id = _identifier(paciente_id, 'paciente')
    limit, _ = _pagination(service, limit)
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute("SELECT p.*,CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS nombre_completo "
                           'FROM pacientes p WHERE p.paciente_id=%s', (patient_id,))
            patient = cursor.fetchone()
            if patient is None:
                raise ServiceError('No se encontró ese paciente. Actualice la lista y vuelva a seleccionarlo.')
            cursor.execute(
                'SELECT (SELECT COUNT(*) FROM consultas WHERE paciente_id=%s) AS consultas_count,'
                '(SELECT COUNT(*) FROM recetas r JOIN consultas c ON c.consulta_id=r.consulta_id WHERE c.paciente_id=%s) AS recetas_count,'
                '(SELECT COUNT(*) FROM ordenes_procedimiento o JOIN consultas c ON c.consulta_id=o.consulta_id WHERE c.paciente_id=%s) AS estudios_count,'
                '(SELECT COUNT(*) FROM hospitalizaciones WHERE paciente_id=%s AND fecha_alta IS NULL) AS hospitalizaciones_abiertas,'
                "(SELECT COALESCE(SUM(saldo),0) FROM v_facturas_saldo WHERE paciente_id=%s AND estado='EMITIDA') AS saldo_pendiente",
                (patient_id,) * 5,
            )
            summary = dict(cursor.fetchone())
            sections = {}
            for name, spec in SECTIONS.items():
                cursor.execute('SELECT COUNT(*) AS total ' + spec.source, (patient_id,))
                total = int(cursor.fetchone()['total'])
                cursor.execute('SELECT ' + spec.select + ' ' + spec.source + ' ORDER BY ' + spec.order + ' LIMIT %s',
                               (patient_id, limit))
                rows = list(cursor.fetchall())
                sections[name] = {'columns': list(spec.columns), 'rows': rows, 'total': total,
                                  'limit': limit, 'truncated': total > len(rows), 'description': spec.description}
            return {'patient': dict(patient), 'summary': summary, 'sections': sections}
        finally:
            conn.rollback()


def appointments_for_day(service, fecha, estado=None, medico_id=None, search='', limit=200, offset=0):
    day, start, end = _day(fecha)
    if estado is not None and estado not in APPOINTMENT_STATES:
        raise ServiceError('Seleccione un estado de cita válido.')
    doctor_id = _identifier(medico_id, 'médico') if medico_id is not None else None
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError('Use una búsqueda de hasta 200 caracteres.')
    limit, offset = _pagination(service, limit, offset)
    source = ('FROM citas c JOIN pacientes p ON p.paciente_id=c.paciente_id '
              'JOIN personal pe ON pe.personal_id=c.medico_id ')
    clauses, params = ['c.inicio<%s', 'c.fin>%s'], [end, start]
    if estado is not None:
        clauses.append('c.estado=%s'); params.append(estado)
    if doctor_id is not None:
        clauses.append('c.medico_id=%s'); params.append(doctor_id)
    if search:
        clauses.append("LOCATE(%s,CONCAT_WS(' ',p.expediente_clinico,p.nombre,p.apellido_paterno,p.apellido_materno,pe.nombre,pe.apellido_paterno,pe.apellido_materno))>0")
        params.append(search)
    where = ' WHERE ' + ' AND '.join(clauses)
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute('SELECT c.estado,COUNT(*) AS n ' + source + where + ' GROUP BY c.estado', tuple(params))
            counts = dict.fromkeys(APPOINTMENT_STATES, 0)
            for row in cursor.fetchall():
                counts[row['estado']] = int(row['n'])
            cursor.execute("SELECT c.cita_id,c.paciente_id,p.expediente_clinico,CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,"
                           "c.medico_id,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico,c.inicio,c.fin,c.motivo,c.estado "
                           + source + where + ' ORDER BY c.inicio,c.cita_id LIMIT %s OFFSET %s', tuple(params) + (limit, offset))
            return {'date': day, 'columns': list(APPOINTMENT_COLUMNS), 'rows': list(cursor.fetchall()),
                    'total': sum(counts.values()), 'limit': limit, 'offset': offset, 'counts': counts}
        finally:
            conn.rollback()


def _optional_day(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _day(value)


def _optional_identifier(value, label):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _identifier(value, label)


def clinical_activity(service, kind, desde=None, hasta=None, estado=None, tipo=None,
                      paciente_id=None, medico_id=None, search='', limit=200, offset=0):
    """Lista citas o consultas de todo el hospital, con filtros opcionales.

    Hasta incluye el día completo. Las citas se filtran por solapamiento del
    intervalo; las consultas, por su fecha registrada. No se limita el historial
    a personal o pacientes actualmente activos. Los conteos y la página comparten
    filtros e instantánea de lectura, incluso cuando la página está vacía.
    """
    if kind not in ('citas', 'consultas'):
        raise ServiceError('Seleccione Citas o Consultas médicas.')
    first, last = _optional_day(desde), _optional_day(hasta)
    if first is not None and last is not None and first[0] > last[0]:
        raise ServiceError('La fecha Desde debe ser anterior o igual a Hasta.')
    patient_id = _optional_identifier(paciente_id, 'paciente')
    doctor_id = _optional_identifier(medico_id, 'médico')
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError('Use una búsqueda de hasta 200 caracteres.')
    search = search.strip()
    limit, offset = _pagination(service, limit, offset)
    estado = None if estado == '' else estado
    tipo = None if tipo == '' else tipo
    if kind == 'citas':
        if estado is not None and estado not in APPOINTMENT_STATES:
            raise ServiceError('Seleccione un estado de cita válido.')
        if tipo is not None:
            raise ServiceError('Las citas se filtran por estado, no por tipo de consulta.')
        columns, group_field, groups = APPOINTMENT_COLUMNS, 'estado', APPOINTMENT_STATES
        source = ('FROM citas c JOIN pacientes p ON p.paciente_id=c.paciente_id '
                  'JOIN personal pe ON pe.personal_id=c.medico_id ')
        selection = ('c.cita_id,c.paciente_id,p.expediente_clinico,'
                     "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,"
                     "c.medico_id,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico,"
                     'c.inicio,c.fin,c.motivo,c.estado')
        order = 'c.inicio DESC,c.cita_id DESC'
        search_fields = 'c.cita_id,p.expediente_clinico,p.nombre,p.apellido_paterno,p.apellido_materno,pe.nombre,pe.apellido_paterno,pe.apellido_materno,c.motivo'
    else:
        if estado is not None:
            raise ServiceError('Las consultas médicas se filtran por tipo; no tienen un estado de cita.')
        if tipo is not None and tipo not in CONSULTATION_TYPES:
            raise ServiceError('Seleccione un tipo de consulta válido.')
        columns, group_field, groups = CONSULTATION_COLUMNS, 'tipo', CONSULTATION_TYPES
        source = ('FROM consultas c JOIN pacientes p ON p.paciente_id=c.paciente_id '
                  'JOIN personal pe ON pe.personal_id=c.medico_id ')
        selection = ('c.consulta_id,c.cita_id,c.paciente_id,p.expediente_clinico,'
                     "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente,"
                     "c.medico_id,CONCAT_WS(' ',pe.nombre,pe.apellido_paterno,pe.apellido_materno) AS medico,"
                     'c.fecha,c.tipo,c.motivo,c.notas,c.peso_kg,c.talla_cm,c.temperatura_c')
        order = 'c.fecha DESC,c.consulta_id DESC'
        search_fields = 'c.consulta_id,p.expediente_clinico,p.nombre,p.apellido_paterno,p.apellido_materno,pe.nombre,pe.apellido_paterno,pe.apellido_materno,c.motivo,c.notas'
    clauses, params = [], []
    if first is not None:
        clauses.append('c.fin>%s' if kind == 'citas' else 'c.fecha>=%s')
        params.append(first[1])
    if last is not None:
        clauses.append('c.inicio<%s' if kind == 'citas' else 'c.fecha<%s')
        params.append(last[2])
    if estado is not None:
        clauses.append('c.estado=%s'); params.append(estado)
    if tipo is not None:
        clauses.append('c.tipo=%s'); params.append(tipo)
    if patient_id is not None:
        clauses.append('c.paciente_id=%s'); params.append(patient_id)
    if doctor_id is not None:
        clauses.append('c.medico_id=%s'); params.append(doctor_id)
    if search:
        clauses.append("LOCATE(%s,CONCAT_WS(' '," + search_fields + '))>0')
        params.append(search)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute('SELECT c.' + group_field + ',COUNT(*) AS n ' + source + where
                           + ' GROUP BY c.' + group_field, tuple(params))
            counts = dict.fromkeys(groups, 0)
            for row in cursor.fetchall():
                counts[row[group_field]] = int(row['n'])
            cursor.execute('SELECT ' + selection + ' ' + source + where + ' ORDER BY '
                           + order + ' LIMIT %s OFFSET %s', tuple(params) + (limit, offset))
            return {'kind': kind, 'date_from': first[0] if first else None,
                    'date_to': last[0] if last else None,
                    'columns': list(columns), 'rows': list(cursor.fetchall()),
                    'total': sum(counts.values()), 'limit': limit, 'offset': offset,
                    'counts': counts}
        finally:
            conn.rollback()
