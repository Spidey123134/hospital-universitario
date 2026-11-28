"""Correo y cambios de contraseña aislados de las cuentas y del servidor reales."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from app_hospital.authentication import _session_from_rows
from app_hospital.db import HospitalService, ServiceError, Settings, pymysql
from app_hospital.tests.test_doctor_registration import metadata_field
from app_hospital.user_accounts import hash_password, is_secure_hash, verify_password


class AccountEmailTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.service._metadata['usuarios'] = [metadata_field('nombre_usuario', max_length=80)]
        self.connection, self.cursor = MagicMock(), MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.connect = patch('app_hospital.db.pymysql.connect', return_value=self.connection).start()
        self.addCleanup(patch.stopall)
        self.cursor.lastrowid = 7
        self.cursor.fetchone.return_value = {'personal_id': 3, 'email': 'previo@example.com'}
        self.cursor.fetchall.return_value = [{'rol_id': 2, 'nombre': 'MEDICO'}]
        self.values = dict(personal_id=3, username='cuenta.qa', password='Clave ficticia9!', roles=[2])

    def writes(self):
        return [call.args for call in self.cursor.execute.call_args_list
                if call.args[0].startswith(('INSERT', 'UPDATE', 'DELETE'))]

    def test_explicit_invalid_or_empty_email_is_rejected_before_connecting(self):
        for email in (None, '', '  ', 'sin-arroba', 'uno@@example.com', 'uno@example', 'uno @example.com',
                      'uno@-example.com', 'uno@example.mx', 'uno@example.org',
                      'uno@example.com.mx', 'x' * 145 + '@example.com'):
            with self.subTest(email=bool(email)), self.assertRaisesRegex(ServiceError, 'correo'):
                self.service.create_user_account(dict(self.values, email=email))
        self.connect.assert_not_called()

    def test_legacy_caller_can_reuse_valid_staff_email_without_rewriting_it(self):
        result = self.service.create_user_account(self.values)
        self.assertEqual(result['usuario_id'], 7)
        self.assertFalse(any(query.startswith('UPDATE personal') for query, *rest in self.writes()))
        self.connection.begin.assert_called_once()
        self.connection.commit.assert_called_once()

    def test_missing_saved_email_is_rejected_before_creating_account(self):
        self.cursor.fetchone.return_value = {'personal_id': 3, 'email': None}
        with self.assertRaisesRegex(ServiceError, 'correo'):
            self.service.create_user_account(self.values)
        self.assertEqual(self.writes(), [])
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_saved_noncom_email_requires_replacement_when_creating_a_new_account(self):
        self.cursor.fetchone.return_value = {'personal_id': 3, 'email': 'anterior@example.test'}
        with self.assertRaisesRegex(ServiceError, 'terminado en .com'):
            self.service.create_user_account(self.values)
        self.assertEqual(self.writes(), [])
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_new_email_and_roles_commit_in_the_same_transaction(self):
        self.service.create_user_account(dict(self.values, email='  nuevo+rol@example.com  '))
        email_writes = [args for args in self.writes() if args[0].startswith('UPDATE personal')]
        self.assertEqual(email_writes[0][1], ('nuevo+rol@example.com', 3))
        self.connect.assert_called_once()
        self.connection.begin.assert_called_once()
        self.connection.commit.assert_called_once()

    def test_email_write_failure_rolls_back_account_and_roles(self):
        def fail_email(query, params=None):
            if query.startswith('UPDATE personal'):
                raise pymysql.IntegrityError(1048, 'test constraint')
        self.cursor.execute.side_effect = fail_email
        with self.assertRaises(ServiceError):
            self.service.create_user_account(dict(self.values, email='nuevo@example.com'))
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_edit_validates_email_before_any_account_mutation(self):
        with self.assertRaisesRegex(ServiceError, 'correo'):
            self.service.update_user_account(7, [2], 1, email='invalido')
        self.connect.assert_not_called()

    def test_edit_email_is_saved_with_roles_in_one_transaction(self):
        self.cursor.fetchone.return_value = {'usuario_id': 7, 'personal_id': 3, 'personal_activo': 1}
        self.cursor.fetchall.side_effect = [[], [{'rol_id': 2, 'nombre': 'MEDICO'}]]
        self.service.update_user_account(7, [2], 1, email='nuevo@example.com')
        email_writes = [args for args in self.writes() if args[0].startswith('UPDATE personal')]
        self.assertEqual(email_writes[0][1], ('nuevo@example.com', 3))
        self.connect.assert_called_once()
        self.connection.commit.assert_called_once()

    def test_bootstrap_rejects_explicit_invalid_email_without_database_writes(self):
        values = {key: value for key, value in self.values.items() if key != 'roles'}
        with self.assertRaisesRegex(ServiceError, 'correo'):
            self.service.bootstrap_superuser(dict(values, email='sin-arroba'))
        self.connect.assert_not_called()

    def test_bootstrap_requires_valid_saved_email_when_omitted(self):
        self.cursor.fetchone.side_effect = [{'rol_id': 1}, {'personal_id': 3, 'activo': 1, 'email': None}]
        self.cursor.fetchall.return_value = []
        with self.assertRaisesRegex(ServiceError, 'correo'):
            self.service.bootstrap_superuser(3, 'cuenta.qa', 'Clave ficticia9!')
        self.assertEqual(self.writes(), [])
        self.connection.rollback.assert_called_once()

    def test_bootstrap_new_email_commits_before_login(self):
        self.cursor.fetchone.side_effect = [{'rol_id': 1}, {'personal_id': 3, 'activo': 1, 'email': None}, None]
        self.cursor.fetchall.return_value = []
        values = {key: value for key, value in self.values.items() if key != 'roles'}
        with patch('app_hospital.authentication.login') as login:
            login.side_effect = lambda *args: self.assertTrue(self.connection.commit.called)
            self.service.bootstrap_superuser(dict(values, email='admin@example.com'))
        email_writes = [args for args in self.writes() if args[0].startswith('UPDATE personal')]
        self.assertEqual(email_writes[0][1], ('admin@example.com', 3))
        self.connection.commit.assert_called_once()


class OwnPasswordTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current_secret = 'Clave ficticia actual9! '
        cls.encoded = hash_password(cls.current_secret)

    def setUp(self):
        self.service = HospitalService(Settings(), require_login=True)
        self.connection, self.cursor = MagicMock(), MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.cursor.rowcount = 1
        self.connect = patch('app_hospital.db.pymysql.connect', return_value=self.connection).start()
        self.addCleanup(patch.stopall)
        self.rows = [dict(usuario_id=42, personal_id=5, nombre_usuario='cuenta.qa', password_hash=self.encoded,
                          usuario_activo=1, personal_activo=1, rol='RECEPCION')]
        self.cursor.fetchall.return_value = self.rows
        self.service.session = _session_from_rows(self.rows)

    def writes(self):
        return [call.args for call in self.cursor.execute.call_args_list if call.args[0].startswith('UPDATE')]

    def test_change_locks_only_authenticated_account_hashes_new_secret_and_logs_out(self):
        result = self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
        self.assertEqual(result, {'changed': True, 'reauthenticate': True})
        self.assertIsNone(self.service.session)
        writes = self.writes()
        self.assertEqual(len(writes), 1)
        encoded, identifier, previous = writes[0][1]
        self.assertEqual(identifier, 42)
        self.assertTrue(is_secure_hash(encoded))
        self.assertTrue(verify_password('Nueva clave ficticia9!', encoded))
        self.assertFalse(verify_password(self.current_secret, encoded))
        self.assertTrue(any(call.args[0].endswith('FOR UPDATE') and call.args[1] == (42,)
                            for call in self.cursor.execute.call_args_list))
        self.connection.commit.assert_called_once()

    def test_every_supported_role_can_change_own_password_without_admin_permission(self):
        from app_hospital.authentication import ROLES
        with patch('app_hospital.user_accounts.hash_password', return_value=self.encoded):
            for role in sorted(ROLES):
                self.rows[0]['rol'] = role
                self.service.session = _session_from_rows(self.rows)
                self.service.change_own_password(self.current_secret, 'Otra clave ficticia9!')
        self.assertEqual(len(self.writes()), len(ROLES))

    def test_no_session_or_fake_session_cannot_write_even_for_noninteractive_service(self):
        self.service.require_login = False
        for session in (None, SimpleNamespace(user_id=42)):
            self.service.session = session
            with self.assertRaisesRegex(ServiceError, 'Inicia sesión'):
                self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
        self.connect.assert_not_called()

    def test_wrong_current_password_preserves_session_and_rolls_back(self):
        with self.assertRaisesRegex(ServiceError, 'actual no es correcta'):
            self.service.change_own_password('No es mi clave9!', 'Nueva clave ficticia9!')
        self.assertIsNotNone(self.service.session)
        self.assertEqual(self.writes(), [])
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_same_secret_and_invalid_new_secret_do_not_write(self):
        for new_secret in ('corta', self.current_secret):
            with self.assertRaises(ServiceError):
                self.service.change_own_password(self.current_secret, new_secret)
        self.assertEqual(self.writes(), [])
        self.assertIsNotNone(self.service.session)

    def test_revoked_account_or_roles_between_check_and_lock_abort_and_clear_session(self):
        for changed in ({'usuario_activo': 0}, {'personal_activo': 0}, {'rol': 'MEDICO'}):
            self.service.session = _session_from_rows(self.rows)
            revoked = [dict(self.rows[0], **changed)]
            self.cursor.fetchall.side_effect = [self.rows, revoked]
            with self.subTest(changed=list(changed)), self.assertRaisesRegex(ServiceError, 'sesión cambió'):
                self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
            self.assertIsNone(self.service.session)
        self.assertEqual(self.writes(), [])

    def test_concurrent_password_reset_is_detected_before_writing(self):
        replacement = hash_password('Clave de reemplazo9!')
        self.cursor.fetchall.side_effect = [self.rows, [dict(self.rows[0], password_hash=replacement)]]
        with self.assertRaisesRegex(ServiceError, 'sesión cambió'):
            self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
        self.assertIsNone(self.service.session)
        self.assertEqual(self.writes(), [])

    def test_zero_affected_rows_invalidates_session_and_does_not_commit(self):
        self.cursor.rowcount = 0
        with self.assertRaisesRegex(ServiceError, 'sesión cambió'):
            self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
        self.assertIsNone(self.service.session)
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_five_wrong_current_secrets_block_temporarily_without_more_queries(self):
        with patch('app_hospital.user_accounts.time.monotonic', return_value=100):
            for _ in range(5):
                with self.assertRaisesRegex(ServiceError, 'actual no es correcta'):
                    self.service.change_own_password('No es mi clave9!', 'Nueva clave ficticia9!')
        calls = self.cursor.execute.call_count
        with patch('app_hospital.user_accounts.time.monotonic', return_value=110):
            with self.assertRaisesRegex(ServiceError, 'Espera un minuto'):
                self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
        self.assertEqual(self.cursor.execute.call_count, calls)
        with patch('app_hospital.user_accounts.time.monotonic', return_value=161):
            self.service.change_own_password(self.current_secret, 'Nueva clave ficticia9!')
        self.assertIsNone(self.service.session)
        self.assertEqual(self.service._password_change_attempts, {})
