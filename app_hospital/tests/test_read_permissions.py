"""Read privacy at the service boundary, using simulated database responses."""
import hashlib
from unittest import TestCase
from unittest.mock import MagicMock, patch

from app_hospital.authentication import READ_TABLES, Session
from app_hospital.catalog import REPORTS, TABLES
from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.read_models import patient_record, clinical_activity
from app_hospital.task_navigation import TASK_AREAS
from app_hospital.user_accounts import hash_password


class ReadPermissionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoded = hash_password('Clave exclusiva de pruebas 26')

    def setUp(self):
        self.service = HospitalService(Settings(), require_login=True)
        self.connection, self.cursor = MagicMock(), MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.last_query = ''
        self.queries = []
        self.cursor.execute.side_effect = self.execute
        self.cursor.fetchall.side_effect = self.fetchall
        self.cursor.fetchone.side_effect = self.fetchone
        self.connection_patch = patch.object(self.service, '_connection')
        self.open = self.connection_patch.start()
        self.open.return_value.__enter__.return_value = self.connection
        self.addCleanup(self.connection_patch.stop)
        self.as_role('RECEPCION')

    def as_role(self, *roles):
        self.roles = roles
        self.service.session = Session(1, 'prueba.privacidad', 3, frozenset(roles),
                                      hashlib.sha256(self.encoded.encode()).hexdigest())
        self.queries.clear()

    def execute(self, query, params=None):
        self.last_query = query
        self.queries.append((query, params))

    def fetchall(self):
        if 'FROM usuarios u JOIN personal p' in self.last_query:
            return [dict(usuario_id=1, personal_id=3, nombre_usuario='prueba.privacidad',
                         password_hash=self.encoded, usuario_activo=1, personal_activo=1,
                         rol=role) for role in self.roles]
        return []

    def fetchone(self):
        if 'FROM pacientes p WHERE p.paciente_id=' in self.last_query:
            return dict(paciente_id=1, expediente_clinico='EXP-PRUEBA', nombre='Prueba', activo=1)
        if self.last_query.startswith('SELECT (SELECT'):
            return {name: 0 for name in ('consultas_count', 'recetas_count', 'estudios_count',
                    'hospitalizaciones_abiertas', 'saldo_pendiente') if ' AS ' + name in self.last_query}
        return {'total': 0, 'n': 0}

    def data_queries(self):
        return [query for query, _ in self.queries if 'FROM usuarios u JOIN personal p' not in query]

    def test_table_matrix_is_closed_and_multiple_roles_only_add_their_permissions(self):
        for role, expected in READ_TABLES.items():
            self.as_role(role)
            actual = {table for table in TABLES if self.service.can('read', table)}
            self.assertEqual(actual, set(expected))
            self.assertFalse(self.service.can('read', 'tabla_inventada'))
            self.assertFalse(self.service.can('read', 'usuarios'))
            self.assertFalse(self.service.can('read', 'usuario_roles'))
        self.as_role('RECEPCION', 'LABORATORIO')
        self.assertTrue(self.service.can('read', 'resultados_procedimiento'))
        self.assertTrue(self.service.can('read', 'facturas'))
        self.assertFalse(self.service.can('read', 'consultas'))
        self.as_role('ADMINISTRACION')
        self.assertTrue(all(self.service.can('read', table) for table in TABLES))
        self.assertTrue(all(self.service.can('read', 'report:' + name) for name in REPORTS))

    def test_forbidden_public_and_direct_read_models_stop_before_data_queries(self):
        cases = {
            'RECEPCION': [lambda: self.service.browse('consultas'),
                          lambda: self.service.report('expedientes'),
                          lambda: self.service.clinical_activity('consultas'),
                          lambda: clinical_activity(self.service, 'consultas')],
            'MEDICO': [lambda: self.service.browse('pagos'), lambda: self.service.report('saldos')],
            'ENFERMERIA': [lambda: self.service.browse('facturas'), lambda: self.service.report('lotes')],
            'FARMACIA': [lambda: self.service.browse('pacientes'), lambda: self.service.patient_record(1),
                         lambda: patient_record(self.service, 1), self.service.doctor_directory,
                         self.service.hospitalization_overview, self.service.bed_overview],
            'LABORATORIO': [lambda: self.service.browse('recetas'),
                            lambda: self.service.appointments_for_day('2026-11-16'),
                            lambda: self.service.report('saldos'), self.service.hospitalization_admission_options],
        }
        for role, tasks in cases.items():
            for task in tasks:
                self.as_role(role)
                with self.subTest(role=role, task=task), self.assertRaisesRegex(ServiceError, 'perfil no tiene permiso'):
                    task()
                self.assertEqual(self.data_queries(), [])

    def test_catalog_counts_and_report_lists_exclude_forbidden_domains(self):
        self.as_role('FARMACIA')
        self.assertEqual({row['name'] for row in self.service.tables()}, set(READ_TABLES['FARMACIA']))
        self.assertEqual(set(self.service.counts()), set(READ_TABLES['FARMACIA']))
        self.assertEqual({row['name'] for row in self.service.list_reports()}, {'stock', 'lotes', 'pendientes'})
        queries = ' '.join(self.data_queries())
        for table in ('pacientes', 'consultas', 'facturas', 'pagos', 'usuarios'):
            self.assertNotIn('FROM `' + table + '`', queries)

    def test_reception_record_omits_clinical_details_and_even_their_counts(self):
        result = self.service.patient_record(1)
        self.assertEqual(set(result['sections']), {'contactos', 'polizas', 'citas', 'hospitalizaciones', 'facturas'})
        self.assertEqual(set(result['summary']), {'hospitalizaciones_abiertas', 'saldo_pendiente'})
        queries = ' '.join(self.data_queries())
        for forbidden in ('FROM consultas', 'FROM recetas', 'FROM ordenes_procedimiento', 'FROM alergias_paciente'):
            self.assertNotIn(forbidden, queries)

    def test_doctor_record_omits_financial_data_and_balance_queries(self):
        self.as_role('MEDICO')
        result = self.service.patient_record(1)
        self.assertNotIn('facturas', result['sections'])
        self.assertNotIn('polizas', result['sections'])
        self.assertNotIn('saldo_pendiente', result['summary'])
        queries = ' '.join(self.data_queries())
        self.assertNotIn('v_facturas_saldo', queries)
        self.assertNotIn('FROM polizas', queries)

    def test_reference_labels_do_not_grant_raw_records_or_arbitrary_values(self):
        self.assertTrue(self.service.can('reference', 'consultas.consulta_id'))
        self.assertFalse(self.service.can('read', 'consultas'))
        with patch.object(self.service, 'columns', return_value=[{'name': 'consulta_id'}]):
            self.assertEqual(self.service.reference_options('consultas', 'consulta_id'), [])
        self.assertTrue(any('SELECT value,label' in query for query in self.data_queries()))
        self.assertFalse(any('c.notas' in query or 't.notas' in query or 't.motivo' in query for query in self.data_queries()))
        for role in ('RECEPCION', 'FARMACIA', 'LABORATORIO', 'ENFERMERIA', 'MEDICO', 'ADMINISTRACION'):
            for table, column in [('usuarios', 'password_hash'), ('pacientes', 'email'), ('consultas', 'notas')]:
                self.as_role(role)
                with self.subTest(role=role, column=column), self.assertRaises(ServiceError):
                    self.service.reference_options(table, column)
                self.assertEqual(self.data_queries(), [])

    def test_reference_filters_cannot_infer_hidden_clinical_fields(self):
        with self.assertRaises(ServiceError):
            self.service.reference_options('consultas', 'consulta_id', filters={'notas': 'dato reservado'})
        self.assertEqual(self.data_queries(), [])

    def test_admission_picker_does_not_query_or_search_clinical_reason_for_reception(self):
        self.service.hospitalization_admission_options(search='Prueba')
        queries = ' '.join(self.data_queries())
        self.assertIn('NULL AS motivo', queries)
        self.assertNotIn('c.motivo', queries)

    def test_read_tasks_have_the_same_target_as_the_service(self):
        for tasks in TASK_AREAS.values():
            for task in tasks:
                if task.permission == 'read':
                    self.assertIsNotNone(task.target, task.key)
