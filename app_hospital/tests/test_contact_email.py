"""Correos compartidos y orden de pacientes, sin servidor ni credenciales."""
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.validators import validate_email


class EmailValidationTests(TestCase):
    def column(self, nullable=True, max_length=150):
        return {'name': 'email', 'label': 'Correo electrónico', 'data_type': 'varchar',
                'nullable': nullable, 'max_length': max_length, 'editable_create': True,
                'editable_update': True, 'default': None}

    def test_common_email_formats_are_accepted_and_surrounding_space_is_trimmed(self):
        addresses = ('ana@example.com', 'juan.perez+hospital@sub.example.com',
                     'Nombre_Apellido@ejemplo.mx', "o'connor@hospital.example",
                     'ana@clínica.example', '  ana@example.com  ')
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
                     'ana@example.com.', 'ana@example.c')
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

    def test_service_never_opens_a_write_connection_for_an_invalid_email(self):
        service = HospitalService(Settings())
        for table in ('pacientes', 'personal', 'proveedores'):
            with self.subTest(table=table), patch.object(service, 'columns', return_value=[self.column()]), \
                    patch.object(service, '_connection') as connection:
                with self.assertRaisesRegex(ServiceError, 'correo válido con @'):
                    service.create(table, {'email': 'sin-arroba.example.com'})
                with self.assertRaisesRegex(ServiceError, 'correo válido con @'):
                    service.update(table, {}, {'email': 'sin-arroba.example.com'})
                connection.assert_not_called()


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
