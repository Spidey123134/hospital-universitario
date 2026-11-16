"""Contraseñas y cuentas del hospital sin usar credenciales ni servidores reales."""
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.user_accounts import (create_user_account, guard_personnel_deactivation, hash_password, is_secure_hash,
    update_user_account, user_account_options, user_directory, validate_username, verify_password)
from app_hospital.tests.test_doctor_registration import metadata_field


class PasswordTests(TestCase):
    def test_hashes_use_random_salts_and_verify_the_exact_password(self):
        password = " Una frase de prueba 9 "
        first, second = hash_password(password), hash_password(password)
        self.assertNotEqual(first, second)
        self.assertTrue(is_secure_hash(first))
        self.assertLess(len(first), 255)
        self.assertNotIn(password, first)
        self.assertTrue(verify_password(password, first))
        self.assertFalse(verify_password(password.strip(), first))

    def test_malformed_and_demonstration_hashes_are_never_accepted(self):
        for encoded in (None, "", "hash_demo", "pbkdf2_sha256$120000$demo$demo",
                        "pbkdf2_sha256$999999999999$demo$demo", "x" * 256):
            self.assertFalse(is_secure_hash(encoded))
            self.assertFalse(verify_password("Una frase de prueba", encoded))

    def test_password_bounds_and_username_validation_do_not_echo_input(self):
        for value in (None, "corta", " " * 8, "x" * 129):
            with self.assertRaises(ServiceError) as result:
                hash_password(value)
            if isinstance(value, str) and value.strip():
                self.assertNotIn(value, str(result.exception))
        self.assertEqual(validate_username(" cuenta.qa "), "cuenta.qa")
        for value in (None, "", "x" * 81, "usuario\ncontrol"):
            with self.assertRaises(ServiceError):
                validate_username(value)


class UserAccountTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoded = hash_password("Una contraseña de prueba")

    def setUp(self):
        self.service = HospitalService(Settings())
        self.service.session = SimpleNamespace(user_id=99)
        self.permission = patch.object(self.service, "_require_permission").start()
        self.addCleanup(patch.stopall)
        self.service._metadata["usuarios"] = [metadata_field("nombre_usuario", max_length=80)]
        self.connection, self.cursor = MagicMock(), MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.open_connection = patch.object(self.service, "_connection").start()
        self.open_connection.return_value.__enter__.return_value = self.connection
        self.cursor.lastrowid = 7
        self.values = {"personal_id": 3, "nombre_usuario": "cuenta.qa", "password": "Una contraseña de prueba",
                       "roles": [1, 2], "activo": 1, "email": "cuenta.qa@example.com"}

    def test_new_account_and_roles_use_one_transaction_and_return_no_hash(self):
        self.cursor.fetchone.return_value = {"personal_id": 3}
        self.cursor.fetchall.return_value = [{"rol_id": 1, "nombre": "ADMINISTRACION"}, {"rol_id": 2, "nombre": "MEDICO"}]
        result = create_user_account(self.service, self.values)
        self.open_connection.assert_called_once_with(transaction=True)
        self.permission.assert_called_once_with("users")
        self.assertEqual(result, {"usuario_id": 7, "affected": 1, "roles_asignados": 2})
        inserts = [call.args for call in self.cursor.execute.call_args_list if call.args[0].startswith("INSERT")]
        self.assertEqual(len(inserts), 3)
        encoded = inserts[0][1][2]
        self.assertTrue(is_secure_hash(encoded))
        self.assertNotIn(self.values["password"], str(inserts))
        self.assertNotIn("password", str(result))

    def test_users_permission_is_required_before_any_metadata_or_connection(self):
        self.permission.side_effect = ServiceError("Acceso restringido")
        for call in (lambda: create_user_account(self.service, self.values),
                     lambda: update_user_account(self.service, 7, [1], 1),
                     lambda: user_directory(self.service), lambda: user_account_options(self.service)):
            with self.assertRaises(ServiceError):
                call()
        self.open_connection.assert_not_called()

    def test_unknown_role_prevents_any_insert(self):
        self.cursor.fetchone.return_value = {"personal_id": 3}
        self.cursor.fetchall.return_value = [{"rol_id": 1, "nombre": "ADMINISTRACION"}]
        with self.assertRaisesRegex(ServiceError, "roles"):
            create_user_account(self.service, self.values)
        self.assertFalse(any(call.args[0].startswith("INSERT") for call in self.cursor.execute.call_args_list))

    def test_current_user_cannot_be_deactivated(self):
        with self.assertRaisesRegex(ServiceError, "cuenta actual"):
            update_user_account(self.service, 99, [1], 0)
        self.open_connection.assert_not_called()

    def test_last_secure_active_superuser_cannot_lose_the_role(self):
        self.cursor.fetchall.side_effect = [
            [{"usuario_id": 7, "activo": 1, "personal_activo": 1, "password_hash": self.encoded}],
            [{"rol_id": 2, "nombre": "MEDICO"}],
        ]
        self.cursor.fetchone.return_value = {"usuario_id": 7, "personal_activo": 1}
        with self.assertRaisesRegex(ServiceError, "superusuario activo"):
            update_user_account(self.service, 7, [2], 1)
        self.assertFalse(any(call.args[0].startswith(("UPDATE", "DELETE")) for call in self.cursor.execute.call_args_list))

    def test_another_secure_active_superuser_allows_role_changes(self):
        self.cursor.fetchall.side_effect = [
            [{"usuario_id": user_id, "activo": 1, "personal_activo": 1, "password_hash": self.encoded} for user_id in (7, 8)],
            [{"rol_id": 2, "nombre": "MEDICO"}],
        ]
        self.cursor.fetchone.return_value = {"usuario_id": 7, "personal_activo": 1}
        update_user_account(self.service, 7, [2], 1)
        writes = [call.args[0] for call in self.cursor.execute.call_args_list if call.args[0].startswith(("UPDATE", "DELETE", "INSERT"))]
        self.assertEqual(len(writes), 3)
        self.assertNotIn("password_hash", writes[0])

    def test_directory_never_selects_passwords_or_hashes(self):
        self.cursor.fetchone.return_value = {"total": 1}
        self.cursor.fetchall.return_value = [{"usuario_id": 7, "nombre_usuario": "cuenta.qa", "roles": "MEDICO", "rol_ids": "2"}]
        result = user_directory(self.service, search="%_' OR 1=1")
        for call in self.cursor.execute.call_args_list:
            self.assertNotIn("password", call.args[0].lower())
        self.assertNotIn("password", str(result))
        self.connection.rollback.assert_called_once()

    def test_staff_options_exclude_inactive_and_existing_accounts(self):
        self.cursor.fetchall.side_effect = [[{"personal_id": 3, "label": "Ana Soto | MEDICO", "email": "ana@example.com"}],
                                           [{"rol_id": 1, "nombre": "ADMINISTRACION", "descripcion": "Administración"}]]
        result = user_account_options(self.service)
        query = self.cursor.execute.call_args_list[0].args[0]
        self.assertIn("p.activo=1", query)
        self.assertIn("NOT EXISTS", query)
        self.assertEqual(result["roles"][0][1], "ADMINISTRACION")
        self.assertEqual(result["emails"], {3: "ana@example.com"})

    def test_personal_deactivation_protects_the_current_session(self):
        self.service.require_login = True
        self.service.session = SimpleNamespace(user_id=99, personal_id=3)
        with self.assertRaisesRegex(ServiceError, "registro personal actual"):
            guard_personnel_deactivation(self.service, self.cursor, 3)
        self.cursor.execute.assert_not_called()

    def test_personal_deactivation_cannot_remove_the_last_superuser(self):
        self.service.require_login = True
        self.service.session = SimpleNamespace(user_id=99, personal_id=10)
        self.cursor.fetchall.return_value = [{"usuario_id": 7, "personal_id": 3, "activo": 1,
                                             "personal_activo": 1, "password_hash": self.encoded}]
        with self.assertRaisesRegex(ServiceError, "superusuario activo"):
            guard_personnel_deactivation(self.service, self.cursor, 3)

    def test_other_person_can_be_deactivated_when_another_superuser_remains(self):
        self.service.require_login = True
        self.service.session = SimpleNamespace(user_id=99, personal_id=10)
        self.cursor.fetchall.return_value = [{"usuario_id": user_id, "personal_id": person_id, "activo": 1,
                                             "personal_activo": 1, "password_hash": self.encoded}
                                            for user_id, person_id in ((7, 3), (8, 4))]
        guard_personnel_deactivation(self.service, self.cursor, 3)

    def test_personal_guard_keeps_the_explicit_developer_session_compatible(self):
        guard_personnel_deactivation(self.service, self.cursor, 3)
        self.cursor.execute.assert_not_called()


if __name__ == "__main__":
    main()
