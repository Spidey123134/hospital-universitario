"""Permission checks on a new UUID database in the isolated MySQL test server.

Never opens the user's port 3306. Credentials come from MYSQL_PWD and are not
included in the report. Only this run's UUID database may be removed.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import uuid

import pymysql

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))
from app_hospital.authentication import READ_REPORTS, READ_TABLES
from app_hospital.catalog import REPORTS, TABLES
from app_hospital.db import HospitalService, ServiceError, Settings, quote
from app_hospital.user_accounts import hash_password


def main(output=None):
    database = 'hospital_perm_' + uuid.uuid4().hex
    settings = Settings('127.0.0.1', 33087, 'root', os.environ.get('MYSQL_PWD', ''), database)
    report = {'started_utc': datetime.now(timezone.utc).isoformat(), 'host': settings.host,
              'port': settings.port, 'database': database, 'checks': [], 'cleanup': False}
    if output is None:
        output = PROJECT / 'tmp' / 'validacion_lectura_perfiles.json'
    owner = False
    connection = pymysql.connect(host=settings.host, port=settings.port, user=settings.user,
        password=settings.password, autocommit=True, charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor)

    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        if not condition:
            raise AssertionError(name)

    def denied(name, operation):
        try:
            operation()
        except ServiceError:
            check(name, True)
        else:
            check(name, False)

    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) AS n FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s', (database,))
            check('UUID destination does not exist', cursor.fetchone()['n'] == 0)
        owner = True
        service = HospitalService(settings)
        result = service.install_demo()
        check('Independent demonstration installed', result['table_count'] == 36 and result['total_rows'] == 789)
        with connection.cursor() as cursor:
            cursor.execute('USE ' + quote(database))
            cursor.execute('SELECT rol_id,nombre FROM roles')
            roles = {row['nombre']: row['rol_id'] for row in cursor.fetchall()}
            credentials = {}
            for role in sorted(roles):
                medical_person = (
                    'AND EXISTS (SELECT 1 FROM consultas c WHERE c.medico_id=p.personal_id) '
                    if role == 'MEDICO' else ''
                )
                cursor.execute('SELECT p.personal_id FROM personal p LEFT JOIN usuarios u '
                               'ON u.personal_id=p.personal_id WHERE u.usuario_id IS NULL '
                               'AND p.activo=1 ' + medical_person + 'ORDER BY p.personal_id LIMIT 1')
                person = cursor.fetchone()
                assert person is not None, 'Each isolated fixture needs unused active staff'
                username = 'qa.scope.' + role.lower()
                password = secrets.token_urlsafe(24)
                cursor.execute('INSERT INTO usuarios(personal_id,nombre_usuario,password_hash,activo) '
                               'VALUES(%s,%s,%s,1)', (person['personal_id'],username,hash_password(password)))
                cursor.execute('INSERT INTO usuario_roles(usuario_id,rol_id) VALUES(%s,%s)',
                               (cursor.lastrowid,roles[role]))
                credentials[role] = (username, password)
        check('Each of the six roles has a fixture account', len(credentials) == 6)
        fk_examples = {'MEDICO': ('consultas', 'paciente_id'), 'RECEPCION': ('polizas', 'paciente_id'),
                       'FARMACIA': ('lotes_medicamento', 'medicamento_id'),
                       'LABORATORIO': ('resultados_procedimiento', 'orden_id'),
                       'ENFERMERIA': ('notas_enfermeria', 'personal_id')}
        for role in ('ADMINISTRACION', 'MEDICO', 'RECEPCION', 'FARMACIA', 'LABORATORIO', 'ENFERMERIA'):
            active = HospitalService(settings, require_login=True)
            active.login(*credentials[role])
            check(role + ' real login', active.session.roles == frozenset((role,)))
            expected_tables = set(TABLES) if role == 'ADMINISTRACION' else set(READ_TABLES[role])
            check(role + ' table catalog', {row['name'] for row in active.tables()} == expected_tables)
            check(role + ' count scope', set(active.counts()) == expected_tables)
            for table in TABLES:
                if table in expected_tables:
                    result = active.browse(table, limit=1)
                    check(role + ' browse allowed ' + table,
                          isinstance(result['rows'], list) and (role == 'MEDICO' or result['total'] > 0))
                else:
                    denied(role + ' browse denied ' + table, lambda table=table: active.browse(table, limit=1))
            expected_reports = set(REPORTS) if role == 'ADMINISTRACION' else set(READ_REPORTS[role])
            check(role + ' report catalog', {row['name'] for row in active.list_reports()} == expected_reports)
            for name in REPORTS:
                if name in expected_reports:
                    check(role + ' report allowed ' + name, isinstance(active.report(name, limit=1)['rows'], list))
                else:
                    denied(role + ' report denied ' + name, lambda name=name: active.report(name, limit=1))
            for table, column in (('usuarios', 'password_hash'), ('pacientes', 'email'), ('consultas', 'notas')):
                denied(role + ' arbitrary reference denied ' + table + '.' + column,
                       lambda table=table, column=column: active.reference_options(table, column))
            if role in fk_examples:
                table, column = fk_examples[role]
                check(role + ' operational selector remains usable', bool(active.fk_options(table, column)))
            if role == 'RECEPCION':
                record = active.patient_record(1)
                check('Reception record omits clinical sections', set(record['sections']) ==
                      {'contactos', 'polizas', 'citas', 'hospitalizaciones', 'facturas'})
                check('Reception record omits clinical aggregate values', set(record['summary']) ==
                      {'hospitalizaciones_abiertas', 'saldo_pendiente'})
                check('Reception admission picker remains usable', bool(active.hospitalization_admission_options()))
                check('Reception admission picker omits clinical reason', all(row['motivo'] is None for row in active.hospitalization_admission_options()))
                denied('Reference filter cannot infer clinical notes', lambda: active.reference_options(
                    'consultas', 'consulta_id', filters={'notas': 'texto reservado'}))
            elif role in ('MEDICO', 'ENFERMERIA'):
                patient_id = active.browse('pacientes', limit=1)['rows'][0]['paciente_id']
                record = active.patient_record(patient_id)
                check(role + ' record omits billing sections', 'facturas' not in record['sections'] and 'polizas' not in record['sections'])
                check(role + ' record omits billing aggregate', 'saldo_pendiente' not in record['summary'])
            elif role in ('FARMACIA', 'LABORATORIO'):
                denied(role + ' general patient record denied', lambda: active.patient_record(1))
                denied(role + ' clinical list denied', lambda: active.clinical_activity('consultas'))
                denied(role + ' hospitalization list denied', active.hospitalization_overview)
        report['status'] = 'PASSED'
    except Exception as error:
        report['status'] = 'FAILED'
        report['error_type'] = type(error).__name__
        # Avoid writing raw connection exceptions or credentials to the report.
        if isinstance(error, AssertionError):
            report['failed_check'] = str(error)
        raise
    finally:
        if owner:
            assert database.startswith('hospital_perm_') and len(database) == len('hospital_perm_') + 32
            with connection.cursor() as cursor:
                cursor.execute('DROP DATABASE ' + quote(database))
            report['cleanup'] = True
        connection.close()
        report['finished_utc'] = datetime.now(timezone.utc).isoformat()
        paths = ('authentication.py', 'catalog.py', 'db.py', 'read_models.py', 'discharge_planning.py')
        report['source_sha256'] = {name: hashlib.sha256((PROJECT / 'app_hospital' / name).read_bytes()).hexdigest() for name in paths}
        report['summary'] = {'total': len(report['checks']), 'passed': sum(row['passed'] for row in report['checks'])}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(report['status'], report['summary'], 'cleanup', report['cleanup'])


if __name__ == '__main__':
    main()
