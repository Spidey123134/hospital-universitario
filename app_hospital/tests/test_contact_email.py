"""Correos compartidos y orden de pacientes, sin servidor ni credenciales."""
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.validators import MAX_EMAIL_LENGTH, validate_email


class EmailValidationTests(TestCase):
    def column(self, nullable=True, max_length=150):
        return {'name': 'email', 'label': 'Correo electrónico', 'data_type': 'varchar',
                'nullable': nullable, 'max_length': max_length, 'editable_create': True,
                'editable_update': True, 'default': None}

    def test_common_email_formats_are_accepted_and_surrounding_space_is_trimmed(self):
        addresses = ('ana@example.com', 'juan.perez+hospital@sub.example.com',
                     'Nombre_Apellido@ejemplo.COM', "o'connor@hospital.com",
                     'ana@clínica.com', '  ana@example.com  ')
        for address in addresses:
            with self.subTest(address=address):
                self.assertEqual(validate_email(address), address.strip())
                self.assertEqual(HospitalService._coerce(address, self.column()), address.strip())

    def test_missing_at_and_other_invalid_formats_have_a_clear_email_message(self):
        addresses = ('ana.example.com', 'ana', '@example.com', 'ana@', 'ana@@example.com',
                     'ana@example', 'ana@.com', 'ana@example..com', '.ana@example.com',
                     'ana.@example.com', 'a..b@example.com', 'ana maria@example.com',
                     'ana@exam ple.com', 'ana\n@example.com', 'ana@-example.com',
                     'ana@example-.com', 'ana@exam_ple.com', 'ana@example.123',
                     'ana@example.com.', 'ana@example.c', 'ana@ejemplo.mx',
                     'ana@example.org', 'ana@example.test', 'ana@example.invalid',
                     'ana@example.com.mx', 'ana@example.com.evil', 'ana@example.comm',
                     'ana@com', 'a' * 65 + '@example.com')
        for address in addresses:
            with self.subTest(address=address):
                with self.assertRaisesRegex(ValueError, 'correo válido con @'):
                    validate_email(address)
                with self.assertRaisesRegex(ServiceError, 'correo válido con @'):
                    HospitalService._coerce(address, self.column())

    def test_optional_blank_email_keeps_existing_nullable_semantics(self):
        for value in (None, '', '   '):
            with self.subTest(value=value):
                self.assertIsNone(validate_email(value))
                self.assertIsNone(HospitalService._coerce(value, self.column(nullable=True)))
                with self.assertRaisesRegex(ServiceError, 'Complete el campo'):
                    HospitalService._coerce(value, self.column(nullable=False))

    def test_email_maximum_length_still_comes_from_column_metadata(self):
        with self.assertRaisesRegex(ServiceError, 'permite hasta 12 caracteres'):
            HospitalService._coerce('ana@example.com', self.column(max_length=12))

    def test_email_length_matches_all_three_schema_columns_and_rejects_overflow(self):
        from pathlib import Path
        import re
        schema = (Path(__file__).resolve().parents[2] / '01_esquema.sql').read_text(encoding='utf-8-sig')
        limits = [int(length) for length in re.findall(r'\bemail\s+VARCHAR\((\d+)\)', schema)]
        self.assertEqual(limits, [MAX_EMAIL_LENGTH] * 3)
        boundary = 'a' * 64 + '@' + 'b' * 60 + '.' + 'c' * 20 + '.com'
        self.assertEqual(len(boundary), MAX_EMAIL_LENGTH)
        self.assertEqual(validate_email(boundary), boundary)
        self.assertEqual(HospitalService._coerce(boundary, self.column()), boundary)
        for value in (boundary.replace('c' * 20, 'c' * 21), 'x' * 151):
            with self.subTest(length=len(value)), self.assertRaisesRegex(ValueError, 'hasta 150'):
                validate_email(value)
            with self.assertRaisesRegex(ServiceError, 'hasta 150'):
                HospitalService._coerce(value, self.column())

    def test_service_never_opens_a_write_connection_for_an_invalid_email(self):
        service = HospitalService(Settings())
        for table in ('pacientes', 'personal', 'proveedores'):
            with self.subTest(table=table), patch.object(service, 'columns', return_value=[self.column()]), \
                    patch.object(service, '_connection') as connection:
                for value in ('sin-arroba.example.com', 'ana@example.mx', 'ana@example.com.mx'):
                    with self.assertRaisesRegex(ServiceError, 'correo válido con @'):
                        service.create(table, {'email': value})
                    with self.assertRaisesRegex(ServiceError, 'correo válido con @'):
                        service.update(table, {}, {'email': value})
                connection.assert_not_called()

    def test_existing_noncom_contact_can_be_updated_to_com_without_validating_old_value(self):
        service = HospitalService(Settings())
        service._metadata['pacientes'] = [dict(self.column(), primary=False),
            dict(name='paciente_id', data_type='int', primary=True, editable_update=False)]
        connection, cursor = MagicMock(), MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchone.return_value = {'found': 1, 'email': 'anterior@example.test'}
        cursor.rowcount = 1
        with patch.object(service, '_connection') as connect:
            connect.return_value.__enter__.return_value = connection
            result = service.update('pacientes', {'paciente_id': 7}, {'email': 'actual@example.com'})
        self.assertEqual(result['affected'], 1)
        update = next(call.args for call in cursor.execute.call_args_list if call.args[0].startswith('UPDATE '))
        self.assertEqual(update[1], ['actual@example.com', 7])

    def test_login_does_not_revalidate_a_historical_noncom_contact(self):
        from app_hospital.user_accounts import hash_password
        service = HospitalService(Settings(), require_login=True)
        connection, cursor = MagicMock(), MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        password = 'Clave ficticia 19!'
        cursor.fetchall.return_value = [dict(usuario_id=7, personal_id=3, nombre_usuario='cuenta.qa',
            password_hash=hash_password(password), usuario_activo=1, personal_activo=1,
            rol='RECEPCION', email='historico@example.test')]
        with patch.object(service, '_connection') as connect:
            connect.return_value.__enter__.return_value = connection
            session = service.login('cuenta.qa', password)
        self.assertEqual(session.user_id, 7)
        self.assertNotIn('email', cursor.execute.call_args.args[0])


class NewPatientOrderTests(TestCase):
    def test_patient_pages_are_sorted_by_registration_date_then_latest_identifier(self):
        service = HospitalService(Settings())
        metadata = [{'name': 'paciente_id', 'primary': True},
                    {'name': 'fecha_registro', 'primary': False},
                    {'name': 'nombre', 'primary': False}]
        connection, cursor = MagicMock(), MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchone.return_value = {'n': 201}
        cursor.fetchall.return_value = [{'paciente_id': 201, 'nombre': 'Nueva paciente'}]
        with patch.object(service, 'columns', return_value=metadata), \
                patch.object(service, '_connection') as open_connection:
            open_connection.return_value.__enter__.return_value = connection
            result = service.browse('pacientes', limit=200, offset=0)
        query, params = cursor.execute.call_args_list[-1].args
        self.assertIn('ORDER BY `fecha_registro` DESC,`paciente_id` DESC', query)
        self.assertEqual(params, [200, 0])
        self.assertEqual(result['total'], 201)
        self.assertEqual(result['rows'][0]['paciente_id'], 201)

    def test_other_tables_keep_their_primary_key_order(self):
        service = HospitalService(Settings())
        metadata = [{'name': 'departamento_id', 'primary': True}]
        connection, cursor = MagicMock(), MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchone.return_value = {'n': 0}
        cursor.fetchall.return_value = []
        with patch.object(service, 'columns', return_value=metadata), \
                patch.object(service, '_connection') as open_connection:
            open_connection.return_value.__enter__.return_value = connection
            service.browse('departamentos')
        self.assertIn('ORDER BY `departamento_id` LIMIT', cursor.execute.call_args_list[-1].args[0])


if __name__ == '__main__':
    main()
