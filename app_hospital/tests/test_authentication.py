"""Sesiones, permisos y alta inicial; sin servidor ni credenciales del usuario."""
from contextlib import contextmanager
import hashlib
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.authentication import Session
from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.user_accounts import hash_password


class AuthenticationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = 'Una clave exacta 9! '
        cls.encoded = hash_password(cls.password)

    def setUp(self):
        self.service = HospitalService(Settings(), require_login=True)
        self.connection, self.cursor = MagicMock(), MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.open_patch = patch.object(self.service, '_connection')
        self.open_connection = self.open_patch.start()
        self.open_connection.return_value.__enter__.return_value = self.connection
        self.addCleanup(self.open_patch.stop)

    def rows(self, role='MEDICO', **changes):
        row = dict(usuario_id=42, personal_id=5, nombre_usuario='cuenta.qa', password_hash=self.encoded,
                   usuario_activo=1, personal_activo=1, rol=role)
        row.update(changes)
        return [row]

    def session(self, *roles):
        return Session(42, 'cuenta.qa', 5, frozenset(roles), hashlib.sha256(self.encoded.encode()).hexdigest())

    def test_secure_login_preserves_exact_password_and_session_hides_fingerprint(self):
        self.cursor.fetchall.return_value = self.rows()
        session = self.service.login('  cuenta.qa  ', self.password)
        self.assertEqual((session.user_id, session.personal_id, session.username), (42, 5, 'cuenta.qa'))
        self.assertEqual(session.roles, frozenset(('MEDICO',)))
        self.assertNotIn(session.fingerprint, repr(session))
        self.assertNotIn(self.password, repr(session))
        self.assertNotIn(self.encoded, repr(session))
        with self.assertRaisesRegex(ServiceError, 'Revisa el usuario y la contraseña'):
            self.service.login('cuenta.qa', self.password.strip())
        self.assertIsNone(self.service.session)

    def test_missing_disabled_legacy_and_unknown_roles_share_one_login_error(self):
        cases = [[], self.rows(usuario_activo=0), self.rows(personal_activo=0),
                 self.rows(password_hash='pbkdf2_sha256$120000$legacy$demo'),
                 self.rows(role='ROL_DESCONOCIDO'), self.rows(role=None)]
        messages = []
        for rows in cases:
            with self.subTest(rows=bool(rows)):
                service = HospitalService(Settings(), require_login=True)
                with patch.object(service, '_connection') as connection:
                    connection.return_value.__enter__.return_value = self.connection
                    self.cursor.fetchall.return_value = rows
                    with self.assertRaises(ServiceError) as error:
                        service.login('cuenta.qa', self.password)
                    messages.append(str(error.exception))
                    self.assertIsNone(service.session)
        self.assertEqual(len(set(messages)), 1)

    def test_five_failed_attempts_block_temporarily_without_more_database_queries(self):
        self.cursor.fetchall.return_value = []
        with patch('app_hospital.authentication.time.monotonic', return_value=100):
            for _ in range(5):
                with self.assertRaises(ServiceError):
                    self.service.login('inexistente', self.password)
        calls = self.cursor.execute.call_count
        with patch('app_hospital.authentication.time.monotonic', return_value=110):
            with self.assertRaisesRegex(ServiceError, 'Espera un minuto'):
                self.service.login('cuenta.qa', self.password)
        self.assertEqual(self.cursor.execute.call_count, calls)
        self.cursor.fetchall.return_value = self.rows()
        with patch('app_hospital.authentication.time.monotonic', return_value=161):
            self.assertEqual(self.service.login('cuenta.qa', self.password).user_id, 42)
        self.assertEqual(self.service._login_failures, 0)

    def test_can_is_pure_and_role_permissions_are_combined_without_admin_escalation(self):
        self.service.session = self.session('MEDICO', 'FARMACIA')
        for action, target in [('read', None), ('create', 'consultas'), ('create', 'medicamentos'),
                               ('workflow', 'dispensar'), ('workflow', 'alta_hospitalaria')]:
            self.assertTrue(self.service.can(action, target))
        for action, target in [('users', None), ('doctor', None), ('admin', None),
                               ('create', 'personal'), ('workflow', 'registrar_pago')]:
            self.assertFalse(self.service.can(action, target))
        self.open_connection.assert_not_called()

    def test_superuser_is_existing_admin_role_and_unknown_roles_fail_closed(self):
        self.service.session = self.session('ADMINISTRACION')
        self.assertTrue(self.service.session.is_superuser)
        self.assertTrue(self.service.can('users'))
        self.assertTrue(self.service.can('doctor'))
        self.service.session = self.session('ADMINISTRACION', 'OTRO')
        self.assertFalse(self.service.can('users'))

    def test_each_profile_has_only_its_agreed_write_targets(self):
        examples = [('RECEPCION', 'pacientes', 'asignar_camilla'),
                    ('FARMACIA', 'lotes_medicamento', 'registrar_movimiento'),
                    ('ENFERMERIA', 'notas_enfermeria', 'asignar_camilla')]
        for role, table, workflow in examples:
            self.service.session = self.session(role)
            self.assertTrue(self.service.can('create', table))
            self.assertTrue(self.service.can('workflow', workflow))
            self.assertFalse(self.service.can('users'))
        self.service.session = self.session('LABORATORIO')
        self.assertTrue(self.service.can('create', 'resultados_procedimiento'))
        self.assertFalse(self.service.can('workflow'))

    def test_protected_reads_and_writes_require_login_before_any_data_connection(self):
        calls = [lambda: self.service.browse('pacientes'), self.service.counts,
                 lambda: self.service.report('medicos'), lambda: self.service.patient_record(1),
                 lambda: self.service.clinical_activity('citas'), self.service.doctor_directory,
                 lambda: self.service.reference_options('pacientes', 'paciente_id'),
                 lambda: self.service.fk_options('medicos', 'medico_id'), self.service.tables,
                 self.service.workflows, self.service.list_reports,
                 lambda: self.service.create('pacientes', {}), lambda: self.service.update('personal', {}, {}),
                 lambda: self.service.run_workflow('agendar_cita', {}), lambda: self.service.create_doctor({}),
                 self.service.user_directory, lambda: self.service.create_user_account({}),
                 lambda: self.service.update_user_account(1, [1], 1), self.service.user_account_options,
                 lambda: self.service.export_backup('no-se-crea.json'),
                 lambda: self.service.restore_backup('no-se-lee.json'), self.service.install_demo]
        for task in calls:
            with self.subTest(task=task), self.assertRaisesRegex(ServiceError, 'Primero inicia sesión'):
                task()
        self.open_connection.assert_not_called()

    def test_account_and_personal_deactivation_invalidate_a_running_session(self):
        for field in ('usuario_activo', 'personal_activo'):
            self.service.session = self.session('MEDICO')
            self.cursor.fetchall.return_value = self.rows(**{field: 0})
            with self.subTest(field=field), self.assertRaisesRegex(ServiceError, 'sesión dejó'):
                self.service._require_permission('read')
            self.assertIsNone(self.service.session)

    def test_hash_or_role_change_invalidates_session_before_using_cached_permissions(self):
        self.service.session = self.session('ADMINISTRACION')
        self.cursor.fetchall.return_value = self.rows('MEDICO')
        with self.assertRaisesRegex(ServiceError, 'sesión dejó'):
            self.service._require_permission('users')
        self.assertIsNone(self.service.session)
        self.service.session = self.session('MEDICO')
        self.cursor.fetchall.return_value = self.rows(password_hash=hash_password('Una clave distinta9!'))
        with self.assertRaisesRegex(ServiceError, 'sesión dejó'):
            self.service._require_permission('read')
        self.assertIsNone(self.service.session)

    def test_doctor_cannot_use_service_methods_to_write_staff_or_manage_accounts(self):
        self.service.session = self.session('MEDICO')
        self.cursor.fetchall.return_value = self.rows('MEDICO')
        with patch.object(self.service, '_values') as values:
            with self.assertRaisesRegex(ServiceError, 'perfil no tiene permiso'):
                self.service.create('personal', {})
            with self.assertRaisesRegex(ServiceError, 'perfil no tiene permiso'):
                self.service.create_user_account({})
            with self.assertRaisesRegex(ServiceError, 'perfil no tiene permiso'):
                self.service.run_workflow('registrar_pago', {})
        values.assert_not_called()
        self.assertTrue(all(call.args[0].startswith('SELECT ') for call in self.cursor.execute.call_args_list))

    def test_catalog_flags_and_operations_are_filtered_for_the_authenticated_role(self):
        self.service.session = self.session('MEDICO')
        self.cursor.fetchall.return_value = self.rows('MEDICO')
        tables = {table['name']: table for table in self.service.tables()}
        self.assertTrue(tables['consultas']['can_create'])
        self.assertFalse(tables['personal']['can_create'])
        self.assertFalse(tables['facturas']['can_create'])
        self.assertEqual({item['name'] for item in self.service.workflows()},
                         {'agendar_cita', 'confirmar_cita', 'cancelar_cita', 'alta_hospitalaria'})

    def test_secure_admin_blocks_bootstrap_even_if_that_account_is_inactive(self):
        self.cursor.fetchall.return_value = [{'password_hash': self.encoded}]
        self.assertFalse(self.service.bootstrap_required())
        self.assertEqual(self.service.bootstrap_options(), [])
        self.cursor.fetchone.return_value = {'rol_id': 1}
        with self.assertRaisesRegex(ServiceError, 'ya está configurado'):
            self.service.bootstrap_superuser({'personal_id': 5, 'username': 'admin.qa', 'password': self.password})
        self.assertFalse(any('INSERT' in call.args[0] or 'UPDATE usuarios' in call.args[0]
                             for call in self.cursor.execute.call_args_list))

    def test_bootstrap_options_include_only_free_staff_and_legacy_admin_accounts(self):
        def staff(identifier, account=None, role=None, encoded=None):
            return dict(personal_id=identifier, numero_empleado='EMP-' + str(identifier), nombre='Nombre',
                        apellido_paterno=str(identifier), apellido_materno=None, puesto='ADMINISTRACION',
                        usuario_id=account, password_hash=encoded, rol=role)
        self.cursor.fetchall.side_effect = [[], [staff(1), staff(2, 2, 'ADMINISTRACION', 'demo'),
                                                 staff(3, 3, 'MEDICO', 'demo')]]
        self.assertEqual([identifier for identifier, label in self.service.bootstrap_options()], [2, 1])

    def test_bootstrap_prefers_legacy_admin_then_administrative_staff_then_others(self):
        def staff(identifier, name, position, account=None, role=None):
            return dict(personal_id=identifier, numero_empleado='EMP-' + str(identifier), nombre=name,
                        apellido_paterno='Prueba', apellido_materno=None, puesto=position,
                        usuario_id=account, password_hash='legacy-demo' if account else None, rol=role)
        self.cursor.fetchall.side_effect = [[], [staff(1, 'Ana', 'MEDICO'),
                                                 staff(2, 'Beatriz', 'ADMINISTRACION'),
                                                 staff(3, 'Carlos', 'MEDICO'),
                                                 staff(4, 'Zoe', 'MEDICO', 7, 'ADMINISTRACION')]]
        self.assertEqual([identifier for identifier, label in self.service.bootstrap_options()], [4, 2, 1, 3])

    def test_bootstrap_locks_admin_role_and_commits_before_authenticating_new_account(self):
        events = []
        @contextmanager
        def connection(transaction=False):
            yield self.connection
            if transaction:
                events.append('commit')
        self.open_connection.side_effect = connection
        self.cursor.fetchone.side_effect = [{'rol_id': 1}, {'personal_id': 5, 'activo': 1, 'email': 'cuenta.qa@example.com'}, None]
        self.cursor.fetchall.side_effect = [[], self.rows('ADMINISTRACION')]
        self.cursor.lastrowid = 42
        def execute(query, params=None):
            events.append('login-query' if 'WHERE u.nombre_usuario=' in query else query)
        self.cursor.execute.side_effect = execute
        session = self.service.bootstrap_superuser(5, 'cuenta.qa', self.password)
        self.assertTrue(session.is_superuser)
        self.assertIn("SELECT rol_id FROM roles WHERE nombre='ADMINISTRACION' FOR UPDATE", events)
        self.assertLess(events.index('commit'), events.index('login-query'))
        inserted = [call for call in self.cursor.execute.call_args_list if call.args[0].startswith('INSERT INTO usuarios(')]
        self.assertEqual(len(inserted), 1)
        self.assertNotIn(self.password, inserted[0].args[1])
        self.assertTrue(inserted[0].args[1][2].startswith('pbkdf2_sha256$600000$'))

    def test_logout_clears_session_and_default_noninteractive_service_is_compatible(self):
        self.service.session = self.session('MEDICO')
        self.service.logout()
        self.assertIsNone(self.service.session)
        self.assertFalse(self.service.can('read'))
        compatible = HospitalService(Settings())
        self.assertTrue(compatible.can('admin'))
        compatible._require_permission('read')


if __name__ == '__main__':
    main()
