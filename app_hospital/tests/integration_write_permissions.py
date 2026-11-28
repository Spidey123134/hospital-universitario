"""Exercise role writes and laboratory workflows in a disposable MySQL UUID.

This program refuses every endpoint except loopback port 33087, verifies the
isolated datadir before creating anything, and removes only its own database.
Application accounts are fixtures with random credentials never put in reports.
Run from the project root with: python -m app_hospital.tests.integration_write_permissions
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import uuid

import pymysql

from app_hospital.catalog import TABLES
from app_hospital.db import HospitalService, ServiceError, Settings, quote
from app_hospital.user_accounts import hash_password


PROJECT = Path(__file__).resolve().parents[2]
ROLES = ('ADMINISTRACION', 'MEDICO', 'RECEPCION', 'FARMACIA', 'LABORATORIO', 'ENFERMERIA')
# Requirements are explicit here rather than copied from the implementation.
CREATE = {
    'ADMINISTRACION': {'alergias_paciente', 'aseguradoras', 'camillas', 'consulta_diagnosticos',
        'consultas', 'contactos_emergencia', 'departamentos', 'diagnosticos', 'especialidades',
        'factura_detalle', 'facturas', 'habitaciones', 'hospitalizaciones', 'lotes_medicamento',
        'medicamentos', 'medico_especialidad', 'medicos', 'notas_enfermeria',
        'ordenes_procedimiento', 'pacientes', 'personal', 'polizas', 'procedimientos',
        'proveedores', 'receta_detalle', 'recetas', 'resultados_procedimiento'},
    'MEDICO': {'consultas', 'diagnosticos', 'consulta_diagnosticos', 'alergias_paciente',
              'recetas', 'receta_detalle', 'ordenes_procedimiento', 'hospitalizaciones'},
    'RECEPCION': {'pacientes', 'contactos_emergencia', 'polizas', 'aseguradoras',
                  'hospitalizaciones', 'facturas', 'factura_detalle'},
    'FARMACIA': {'medicamentos', 'proveedores', 'lotes_medicamento'},
    'LABORATORIO': {'procedimientos', 'ordenes_procedimiento', 'resultados_procedimiento'},
    'ENFERMERIA': {'notas_enfermeria', 'hospitalizaciones'},
}
UPDATE = {
    'ADMINISTRACION': {'alergias_paciente', 'aseguradoras', 'camillas', 'contactos_emergencia',
        'departamentos', 'diagnosticos', 'especialidades', 'factura_detalle', 'facturas',
        'habitaciones', 'medicamentos', 'medicos', 'ordenes_procedimiento', 'pacientes',
        'personal', 'polizas', 'procedimientos', 'proveedores', 'receta_detalle'},
    'MEDICO': {'alergias_paciente', 'diagnosticos', 'ordenes_procedimiento', 'receta_detalle'},
    'RECEPCION': {'aseguradoras', 'contactos_emergencia', 'factura_detalle', 'facturas', 'pacientes', 'polizas'},
    'FARMACIA': {'medicamentos', 'proveedores'},
    'LABORATORIO': {'ordenes_procedimiento'},
    'ENFERMERIA': set(),
}
FLOWS = {
    'ADMINISTRACION': {'agendar_cita', 'reprogramar_cita', 'confirmar_cita', 'cancelar_cita', 'asignar_camilla',
        'alta_hospitalaria', 'registrar_movimiento', 'dispensar', 'emitir_factura',
        'anular_factura', 'registrar_pago'},
    'MEDICO': {'agendar_cita', 'reprogramar_cita', 'confirmar_cita', 'cancelar_cita', 'alta_hospitalaria'},
    'RECEPCION': {'agendar_cita', 'reprogramar_cita', 'confirmar_cita', 'cancelar_cita', 'asignar_camilla',
                  'emitir_factura', 'anular_factura', 'registrar_pago'},
    'FARMACIA': {'registrar_movimiento', 'dispensar'},
    'LABORATORIO': set(), 'ENFERMERIA': {'asignar_camilla'},
}
IMMUTABLE = {'hospitalizaciones', 'consultas', 'notas_enfermeria', 'recetas',
             'resultados_procedimiento', 'lotes_medicamento', 'medico_especialidad',
             'consulta_diagnosticos'}


def main():
    name = 'hospital_writes_' + uuid.uuid4().hex
    tag = uuid.uuid4().hex[:8]
    settings = Settings('127.0.0.1', 33087, 'root', os.environ.get('MYSQL_PWD', ''), name)
    output = PROJECT / 'tmp' / 'validacion_escrituras_roles.json'
    report = {'status': 'FAILED', 'started_utc': datetime.now(timezone.utc).isoformat(),
              'port': 33087, 'database': name, 'checks': [], 'cleanup': False,
              'python_version': sys.version.split()[0]}
    paths = ('authentication.py', 'catalog.py', 'db.py', 'user_accounts.py', 'validators.py')
    report['source_sha256_at_start'] = {
        path: hashlib.sha256((PROJECT / 'app_hospital' / path).read_bytes()).hexdigest() for path in paths}
    connection = None
    owned = False

    def check(label, condition):
        report['checks'].append({'name': label, 'passed': bool(condition)})
        if not condition:
            raise AssertionError(label)

    def phase(label):
        report['phase'] = label

    def sql(query, parameters=()):
        with connection.cursor() as cursor:
            cursor.execute(query, parameters)
            if cursor.description:
                return list(cursor.fetchall())
            return {'lastrowid': cursor.lastrowid, 'affected': cursor.rowcount}

    def denied(label, action, permission=False):
        try:
            action()
        except ServiceError as error:
            check(label, not permission or ('perfil' in str(error).casefold() and 'permiso' in str(error).casefold()))
        else:
            check(label, False)

    def row(table, key, value):
        return sql('SELECT * FROM ' + quote(table) + ' WHERE ' + quote(key) + '=%s', (value,))[0]

    def create(actor, table, values):
        result = actor.create(table, values)
        check(actor.session.roles.__iter__().__next__() + ' persists allowed create ' + table,
              result['affected'] == 1 and bool(result['lastrowid']))
        return result['lastrowid']

    def original_patients_digest():
        rows = sql('SELECT * FROM pacientes WHERE paciente_id<=30 ORDER BY paciente_id')
        return hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()

    try:
        assert settings.host == '127.0.0.1' and settings.port == 33087
        connection = pymysql.connect(host=settings.host, port=settings.port, user=settings.user,
            password=settings.password, charset='utf8mb4', autocommit=True,
            cursorclass=pymysql.cursors.DictCursor)
        identity = sql('SELECT @@port AS port,@@datadir AS data,VERSION() AS version')[0]
        check('Guard verifies isolated port and exact datadir before any DDL',
              identity['port'] == 33087 and Path(identity['data']).resolve() == (PROJECT / '.qa/mysqlData').resolve())
        report['mysql_version'] = identity['version']
        report['datadir'] = identity['data']
        check('UUID destination is unused',
              sql('SELECT COUNT(*) AS n FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s', (name,))[0]['n'] == 0)
        owned = True
        fixture = HospitalService(settings)
        installed = fixture.install_demo()
        check('Independent demo installed', installed['table_count'] == 36 and installed['total_rows'] == 789)
        sql('USE ' + quote(name))
        before_patients = original_patients_digest()
        roles = {r['nombre']: r['rol_id'] for r in sql('SELECT rol_id,nombre FROM roles')}
        actors, people = {}, {}
        for role in ROLES:
            result = sql('INSERT INTO personal(numero_empleado,departamento_id,nombre,apellido_paterno,puesto,email,activo) '
                         'VALUES(%s,1,%s,%s,%s,%s,1)',
                         ('WR-' + role[:4] + '-' + tag, 'Prueba', role, role,
                          'prueba.' + role.lower() + '@example.com'))
            personal_id = result['lastrowid']
            people[role] = personal_id
            if role == 'MEDICO':
                sql('INSERT INTO medicos(medico_id,cedula_profesional) VALUES(%s,%s)',
                    (personal_id, 'WR-CED-' + tag))
            password = 'Qa2026' + secrets.token_hex(16)
            username = 'qa.write.' + role.lower()
            user = sql('INSERT INTO usuarios(personal_id,nombre_usuario,password_hash,activo) VALUES(%s,%s,%s,1)',
                       (personal_id, username, hash_password(password)))
            sql('INSERT INTO usuario_roles(usuario_id,rol_id) VALUES(%s,%s)', (user['lastrowid'], roles[role]))
            actor = HospitalService(settings, require_login=True)
            actor.login(username, password)
            check(role + ' authenticates with its real fixture account', actor.session.roles == frozenset((role,)))
            actors[role] = actor

        phase('Role write matrices and denials before values are processed')
        for role, actor in actors.items():
            tables = actor.tables()
            check(role + ' exact create table policy', {r['name'] for r in tables if r['can_create']} == CREATE[role])
            check(role + ' exact update table policy', {r['name'] for r in tables if r['can_update']} == UPDATE[role])
            check(role + ' exact workflow policy', {r['name'] for r in actor.workflows()} == FLOWS[role])
            if role != 'ADMINISTRACION':
                for table in TABLES:
                    if table not in CREATE[role]:
                        denied(role + ' rejects direct create ' + table,
                               lambda table=table, actor=actor: actor.create(table, {}), permission=True)
                    if table not in UPDATE[role]:
                        denied(role + ' rejects direct update ' + table,
                               lambda table=table, actor=actor: actor.update(table, {}, {}), permission=True)
                for workflow in FLOWS['ADMINISTRACION'] - FLOWS[role]:
                    denied(role + ' rejects direct workflow ' + workflow,
                           lambda workflow=workflow, actor=actor: actor.run_workflow(workflow, {}), permission=True)
                denied(role + ' cannot administer application accounts', actor.user_directory, permission=True)
                denied(role + ' cannot read audit history', actor.read_audit_log, permission=True)
            for table in CREATE[role]:
                for column in actor.columns(table):
                    if column.get('reference') and column.get('editable_create'):
                        check(role + ' FK selector reachable ' + table + '.' + column['name'],
                              isinstance(actor.fk_options(table, column['name']), list))

        administrator, doctor = actors['ADMINISTRACION'], actors['MEDICO']
        reception, pharmacy = actors['RECEPCION'], actors['FARMACIA']
        laboratory, nurse = actors['LABORATORIO'], actors['ENFERMERIA']
        stamp = datetime.now().replace(microsecond=0) - timedelta(days=2)
        phase('Positive writes for administration reception and medical staff')
        department = create(administrator, 'departamentos', {'codigo': 'WR-' + tag, 'nombre': 'Área prueba ' + tag})
        administrator.update('departamentos', {'departamento_id': department}, {'nombre': 'Área revisada ' + tag})
        check('Administration update persists', row('departamentos', 'departamento_id', department)['nombre'] == 'Área revisada ' + tag)
        patient = create(reception, 'pacientes', {'expediente_clinico': 'WR-' + tag, 'nombre': 'Paciente',
            'apellido_paterno': 'Roles', 'fecha_nacimiento': '2000-01-01', 'sexo': 'NO_ESPECIFICADO',
            'email': 'paciente.roles@example.com'})
        reception.update('pacientes', {'paciente_id': patient}, {'telefono': '5550002026'})
        check('Reception update persists', row('pacientes', 'paciente_id', patient)['telefono'] == '5550002026')
        appointment_time = datetime.now().replace(microsecond=0) + timedelta(days=100)
        appointment = reception.run_workflow('agendar_cita', {'paciente_id': patient, 'medico_id': people['MEDICO'],
            'inicio': appointment_time, 'fin': appointment_time + timedelta(minutes=20), 'motivo': 'Prueba de permisos'})['id']
        consultation = create(doctor, 'consultas', {'paciente_id': patient, 'medico_id': people['MEDICO'],
            'fecha': stamp, 'tipo': 'URGENCIA', 'motivo': 'MOTIVO_PRIVADO_NO_SELECTOR',
            'notas': 'MARCADOR_CLINICO_NO_SELECTOR'})
        diagnosis = create(doctor, 'diagnosticos', {'codigo': 'WR-' + tag, 'descripcion': 'Diagnóstico ficticio de prueba'})
        doctor.update('diagnosticos', {'diagnostico_id': diagnosis}, {'descripcion': 'Texto corregido de prueba'})
        check('Medical update persists', row('diagnosticos', 'diagnostico_id', diagnosis)['descripcion'] == 'Texto corregido de prueba')
        reception.run_workflow('cancelar_cita', {'cita_id': appointment})
        check('Reception business workflow persists cancellation', row('citas', 'cita_id', appointment)['estado'] == 'CANCELADA')

        phase('Pharmacy inventory and prescribing remain operational')
        medicine = create(pharmacy, 'medicamentos', {'codigo': 'WR-' + tag, 'principio_activo': 'Producto de prueba',
            'concentracion': 'Dato de prueba', 'presentacion': 'Presentación ficticia', 'unidad_inventario': 'unidad'})
        supplier = create(pharmacy, 'proveedores', {'nombre': 'Proveedor prueba ' + tag, 'email': 'proveedor@example.com'})
        lot = create(pharmacy, 'lotes_medicamento', {'medicamento_id': medicine, 'proveedor_id': supplier,
            'numero_lote': 'WR-' + tag, 'fecha_recepcion': stamp.date(),
            'fecha_caducidad': (stamp + timedelta(days=365)).date(), 'costo_unitario': '1.00'})
        pharmacy.run_workflow('registrar_movimiento', {'lote_id': lot, 'personal_id': people['FARMACIA'],
            'fecha': stamp + timedelta(hours=1), 'tipo': 'ENTRADA', 'cantidad': 10, 'motivo': 'Fixture de prueba'})
        prescription = create(doctor, 'recetas', {'consulta_id': consultation, 'fecha_prescripcion': stamp + timedelta(minutes=30)})
        doctor.create('receta_detalle', {'receta_id': prescription, 'renglon': 1, 'medicamento_id': medicine,
            'dosis': 'Dato ficticio de prueba', 'frecuencia': 'Dato ficticio de prueba', 'duracion_dias': 1,
            'via_administracion': 'Prueba', 'cantidad_prescrita': 5})
        pharmacy.run_workflow('dispensar', {'receta_id': prescription, 'renglon': 1, 'lote_id': lot,
            'cantidad': 2, 'personal_id': people['FARMACIA'], 'fecha': stamp + timedelta(hours=2)})
        check('Pharmacy workflow preserves exact resulting stock',
              int(sql('SELECT SUM(cantidad) AS n FROM movimientos_inventario WHERE lote_id=%s', (lot,))[0]['n']) == 8)

        phase('Nursing and billing business workflows remain operational')
        stay = create(nurse, 'hospitalizaciones', {'consulta_ingreso_id': consultation, 'paciente_id': patient,
            'medico_responsable_id': people['MEDICO'], 'fecha_ingreso': stamp + timedelta(minutes=1), 'motivo': 'Prueba'})
        note = create(nurse, 'notas_enfermeria', {'hospitalizacion_id': stay, 'personal_id': people['ENFERMERIA'],
            'fecha': stamp + timedelta(hours=1), 'observacion': 'Observación ficticia de validación'})
        check('Nursing record retains the selected active nursing author', row('notas_enfermeria', 'nota_id', note)['personal_id'] == people['ENFERMERIA'])
        bed = nurse.workflow_options('asignar_camilla', 'camilla_id')[0][0]
        nurse.run_workflow('asignar_camilla', {'hospitalizacion_id': stay, 'camilla_id': bed, 'inicio': stamp + timedelta(hours=2)})
        doctor.run_workflow('alta_hospitalaria', {'hospitalizacion_id': stay, 'fecha': stamp + timedelta(hours=3), 'resumen': 'Cierre de prueba'})
        check('Medical discharge closes the nursing-created stay', row('hospitalizaciones', 'hospitalizacion_id', stay)['fecha_alta'] == stamp + timedelta(hours=3))
        invoice = create(reception, 'facturas', {'folio': 'WR-' + tag, 'paciente_id': patient, 'fecha': stamp})
        reception.create('factura_detalle', {'factura_id': invoice, 'renglon': 1, 'descripcion': 'Cargo ficticio',
            'cantidad': '1', 'precio_unitario': '100.00', 'descuento': '0'})
        reception.run_workflow('emitir_factura', {'factura_id': invoice})
        reception.run_workflow('registrar_pago', {'factura_id': invoice, 'fecha': stamp + timedelta(hours=4),
            'monto': '20.00', 'metodo': 'EFECTIVO', 'referencia': 'Prueba'})
        check('Reception billing workflow persists permitted payment',
              str(sql('SELECT SUM(monto) AS n FROM pagos WHERE factura_id=%s', (invoice,))[0]['n']) == '20.00')

        phase('Laboratory catalog create only and minimal consultation references')
        procedure = create(laboratory, 'procedimientos', {'codigo': 'WR-LAB-' + tag, 'nombre': 'Estudio laboratorio ' + tag,
            'tipo': 'LABORATORIO', 'precio_referencia': '10.00'})
        denied('Laboratory cannot edit its catalog record', lambda: laboratory.update('procedimientos',
            {'procedimiento_id': procedure}, {'nombre': 'No autorizado'}), permission=True)
        for kind in ('IMAGEN', 'CIRUGIA', 'OTRO'):
            denied('Laboratory cannot create catalog type ' + kind, lambda kind=kind: laboratory.create('procedimientos',
                {'codigo': 'WR-' + kind + '-' + tag, 'nombre': 'No permitido', 'tipo': kind, 'precio_referencia': '1.00'}))
        check('Catalog form offers LABORATORIO only',
              next(c for c in laboratory.columns('procedimientos') if c['name'] == 'tipo')['enum_values'] == ['LABORATORIO'])
        references = laboratory.fk_options('ordenes_procedimiento', 'consulta_id', search='Paciente Roles')
        check('Laboratory consultation selector includes permitted context', consultation in {key for key, _ in references})
        check('Laboratory selector omits clinical note and reason markers',
              all('MARCADOR_CLINICO_NO_SELECTOR' not in label and 'MOTIVO_PRIVADO_NO_SELECTOR' not in label for _, label in references))
        denied('Laboratory still cannot browse full consultation records', lambda: laboratory.browse('consultas'), permission=True)
        imaging = sql("SELECT procedimiento_id FROM procedimientos WHERE tipo='IMAGEN' LIMIT 1")[0]['procedimiento_id']
        available = {key for key, _ in laboratory.fk_options('ordenes_procedimiento', 'procedimiento_id')}
        check('Laboratory may choose every existing study type for an order', imaging in available and procedure in available)

        def order(procedure_id=procedure):
            return create(laboratory, 'ordenes_procedimiento', {'consulta_id': consultation, 'procedimiento_id': procedure_id,
                'fecha_solicitud': stamp, 'indicaciones': 'Indicaciones ficticias de prueba'})

        normal_order, image_order, canceled_order, invalid_author_order = order(), order(imaging), order(), order()
        sql("UPDATE ordenes_procedimiento SET estado='CANCELADA' WHERE orden_id=%s", (canceled_order,))
        scheduled = stamp + timedelta(days=1)
        laboratory.update('ordenes_procedimiento', {'orden_id': normal_order},
                          {'fecha_programada': scheduled, 'indicaciones': 'Indicaciones corregidas'})
        check('Laboratory order date and instructions persist',
              row('ordenes_procedimiento', 'orden_id', normal_order)['fecha_programada'] == scheduled
              and row('ordenes_procedimiento', 'orden_id', normal_order)['indicaciones'] == 'Indicaciones corregidas')
        fields = {c['name'] for c in laboratory.columns('ordenes_procedimiento') if c['editable_update']}
        check('Order form edit fields are date and instructions only', fields == {'fecha_programada', 'indicaciones'})
        for field, value in [('consulta_id', consultation), ('procedimiento_id', imaging), ('estado', 'REALIZADA'),
                             ('fecha_solicitud', stamp + timedelta(hours=1))]:
            denied('Laboratory cannot bypass order field restriction ' + field,
                   lambda field=field, value=value: laboratory.update('ordenes_procedimiento', {'orden_id': normal_order}, {field: value}))
        result_browse = laboratory.browse('ordenes_procedimiento', search='Paciente Roles')
        check('Order browse searches patient names and shows study and expediente',
              {normal_order, image_order}.issubset({r['orden_id'] for r in result_browse['rows']})
              and {'estudio', 'paciente', 'expediente_clinico'}.issubset(result_browse['columns']))

        phase('Laboratory result author filters persistence triggers and immutability')
        another_lab = sql("INSERT INTO personal(numero_empleado,departamento_id,nombre,apellido_paterno,puesto,activo) "
                         "VALUES(%s,1,'Autor','Laboratorio','LABORATORIO',1)", ('WR-LAB2-' + tag,))['lastrowid']
        inactive_lab = sql("INSERT INTO personal(numero_empleado,departamento_id,nombre,apellido_paterno,puesto,activo) "
                          "VALUES(%s,1,'Autor','Inactivo','LABORATORIO',0)", ('WR-LABI-' + tag,))['lastrowid']
        authors = {key for key, _ in laboratory.fk_options('resultados_procedimiento', 'personal_id')}
        check('Result author picker includes active laboratory personnel only',
              people['LABORATORIO'] in authors and another_lab in authors and inactive_lab not in authors
              and people['MEDICO'] not in authors)
        for author in (inactive_lab, people['MEDICO']):
            denied('Result rejects inactive or non-laboratory author ' + str(author), lambda author=author: laboratory.create(
                'resultados_procedimiento', {'orden_id': invalid_author_order, 'personal_id': author,
                'fecha_resultado': stamp + timedelta(hours=1), 'informe': 'Resultado ficticio'}))
        check('Rejected authors do not persist results',
              sql('SELECT COUNT(*) AS n FROM resultados_procedimiento WHERE orden_id=%s', (invalid_author_order,))[0]['n'] == 0)
        denied('Result rejects canceled order', lambda: laboratory.create('resultados_procedimiento',
            {'orden_id': canceled_order, 'personal_id': another_lab, 'fecha_resultado': stamp + timedelta(hours=1), 'informe': 'Prueba'}))
        denied('Result rejects date before request', lambda: laboratory.create('resultados_procedimiento',
            {'orden_id': normal_order, 'personal_id': another_lab, 'fecha_resultado': stamp - timedelta(minutes=1), 'informe': 'Prueba'}))
        candidates = {key for key, _ in laboratory.fk_options('resultados_procedimiento', 'orden_id')}
        check('Pending order selector excludes canceled orders', normal_order in candidates and image_order in candidates and canceled_order not in candidates)
        result = create(laboratory, 'resultados_procedimiento', {'orden_id': normal_order,
            'personal_id': another_lab, 'fecha_resultado': stamp + timedelta(hours=1), 'informe': 'Informe ficticio comprobado'})
        check('Result retains the selected active author without rewriting it to the login',
              row('resultados_procedimiento', 'resultado_id', result)['personal_id'] == another_lab)
        check('SQL trigger marks the order REALIZADA', row('ordenes_procedimiento', 'orden_id', normal_order)['estado'] == 'REALIZADA')
        check('Pending picker excludes an order after its result is stored', normal_order not in
              {key for key, _ in laboratory.fk_options('resultados_procedimiento', 'orden_id')})
        denied('Duplicate result is rejected', lambda: laboratory.create('resultados_procedimiento',
            {'orden_id': normal_order, 'personal_id': another_lab, 'fecha_resultado': stamp + timedelta(hours=2), 'informe': 'Duplicado'}))
        denied('Application cannot edit an existing result', lambda: laboratory.update('resultados_procedimiento',
            {'resultado_id': result}, {'informe': 'Cambio no permitido'}), permission=True)
        try:
            sql('UPDATE resultados_procedimiento SET informe=%s WHERE resultado_id=%s', ('Cambio SQL no permitido', result))
        except pymysql.MySQLError as error:
            check('SQL trigger independently rejects result mutation', error.args[0] == 1644)
        else:
            check('SQL trigger independently rejects result mutation', False)
        check('Result remains unchanged after application and SQL rejections',
              row('resultados_procedimiento', 'resultado_id', result)['informe'] == 'Informe ficticio comprobado')
        displayed = laboratory.browse('resultados_procedimiento', search='WR-' + tag)
        check('Result browse searches expediente and shows readable study context',
              result in {r['resultado_id'] for r in displayed['rows']}
              and {'estudio', 'paciente', 'expediente_clinico'}.issubset(displayed['columns']))
        check('All original demo patients remain byte-for-byte equivalent', original_patients_digest() == before_patients)
        report['status'] = 'PASSED'
    except Exception as error:
        report['error_type'] = type(error).__name__
        if isinstance(error, (AssertionError, ServiceError)):
            report['failure'] = str(error)
        raise
    finally:
        if connection is not None:
            if owned:
                assert name.startswith('hospital_writes_') and len(name) == len('hospital_writes_') + 32
                sql('DROP DATABASE ' + quote(name))
                report['cleanup'] = True
            connection.close()
        report['finished_utc'] = datetime.now(timezone.utc).isoformat()
        report['source_sha256'] = {path: hashlib.sha256((PROJECT / 'app_hospital' / path).read_bytes()).hexdigest() for path in paths}
        report['sources_stable'] = report['source_sha256'] == report['source_sha256_at_start']
        if not report['sources_stable']:
            report['status'] = 'FAILED'
            report['source_changes_during_run'] = [path for path in paths
                if report['source_sha256'][path] != report['source_sha256_at_start'][path]]
        report['test_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        report['summary'] = {'total': len(report['checks']), 'passed': sum(r['passed'] for r in report['checks']),
                             'failed': sum(not r['passed'] for r in report['checks'])}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(report['status'], report['summary'], 'cleanup', report['cleanup'])
        if report['status'] != 'PASSED' and sys.exc_info()[0] is None:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
