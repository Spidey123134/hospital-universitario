"""Contratos puros de auditoria: cobertura cerrada y omision de secretos."""
import unittest
from app_hospital.audit_log import TABLES, trigger_statements, validate_backup, COLUMNS, restore
from app_hospital.db import ServiceError


class AuditLogTests(unittest.TestCase):
    def test_restore_checks_permission_before_format_or_database(self):
        class RestrictedService:
            def _authorize(self, action):
                self.action = action
                raise ServiceError('Permiso denegado')

            def _connection(self, **kwargs):
                raise AssertionError('No debe abrir una conexión')

        service = RestrictedService()
        with self.assertRaisesRegex(ServiceError, 'Permiso denegado'):
            restore(service, {})
        self.assertEqual(service.action, 'admin')

    def test_all_tables_have_three_triggers_without_secret_snapshots(self):
        metadata = {table: [{'name': 'id', 'col_key': 'PRI'},
                            {'name': 'nombre', 'col_key': ''},
                            {'name': 'password_hash', 'col_key': ''}]
                    for table in TABLES}
        triggers = trigger_statements(metadata)
        self.assertEqual(len(triggers), 108)
        for definition in triggers.values():
            self.assertNotIn('password_hash', definition['sql'])
            self.assertIn('UTC_TIMESTAMP(6)', definition['sql'])
            self.assertIn('@hospital_actor_id', definition['sql'])

    def test_backup_rejects_sensitive_json_before_any_restore(self):
        values = [1, '2026-11-16 12:00:00', None, None, 'MYSQL', 'qa',
                  'usuarios', 'UPDATE', '{"usuario_id":1}',
                  '{"password_hash":"never-import"}', None]
        section = {'version': 1, 'enabled': True, 'columns': list(COLUMNS), 'rows': [values]}
        with self.assertRaises(ServiceError):
            validate_backup(section)


if __name__ == '__main__':
    unittest.main()
