"""El botón actúa sobre la fila visible y pide confirmación antes de guardar."""
from unittest import TestCase
from unittest.mock import Mock, patch

from app_hospital import main as ui


class RecordDeleteViewTests(TestCase):
    def setUp(self):
        with patch.object(ui.HospitalApp, '_read_config', return_value={}):
            self.app = ui.HospitalApp()
        self.addCleanup(self.app.destroy)
        self.app.withdraw()
        self.app.service = Mock(require_login=False, settings=self.app._settings())
        self.app.service.can.return_value = True
        self.app._error = Mock()
        self.app._run = Mock(side_effect=lambda _label, task, callback: callback(task()))
        self.app.load_records = Mock()

    def load_table(self, table, key, row, mode='delete'):
        self.app.catalog = [{'name': table, 'label': table, 'can_delete': bool(mode),
                             'can_update': True, 'delete_mode': mode}]
        self.app.current_table = self.app._loaded_records_table = table
        self.app.metadata[table] = [{'name': key, 'primary': True}]
        self.app.record_grid.fill(list(row), [row])
        self.app.record_grid.tree.selection_set('0')
        self.app._update_record_actions()

    def test_physical_delete_uses_selected_key_and_reloads_current_page(self):
        self.load_table('especialidades', 'especialidad_id', {'especialidad_id': 7, 'nombre': 'Prueba'})
        self.assertEqual(self.app.delete_button.cget('text'), 'Eliminar')
        self.assertEqual(str(self.app.delete_button.cget('state')), 'normal')
        with patch.object(ui.messagebox, 'askyesno', return_value=False):
            self.app.delete_record()
        self.app.service.delete.assert_not_called()
        with patch.object(ui.messagebox, 'askyesno', return_value=True) as confirm:
            self.app.delete_record()
        self.assertIn('permanente', confirm.call_args.args[1])
        self.app.service.delete.assert_called_once_with('especialidades', {'especialidad_id': 7})
        self.app.load_records.assert_called_once()

    def test_deactivation_is_labeled_and_inactive_row_is_disabled(self):
        self.load_table('pacientes', 'paciente_id', {'paciente_id': 1, 'activo': 0}, 'deactivate')
        self.assertEqual(self.app.delete_button.cget('text'), 'Dar de baja')
        self.assertEqual(str(self.app.delete_button.cget('state')), 'disabled')
        with patch.object(ui.messagebox, 'askyesno') as confirm:
            self.app.delete_record()
        confirm.assert_not_called()
        self.app.service.delete.assert_not_called()

    def test_inactive_patient_can_be_reactivated_with_existing_update_permission(self):
        self.load_table('pacientes', 'paciente_id', {'paciente_id': 8, 'activo': 0}, 'deactivate')
        self.app.patient_status.set('Inactivos')
        self.assertTrue(self.app.reactivate_patient_button.winfo_manager())
        self.assertEqual(str(self.app.reactivate_patient_button.cget('state')), 'normal')
        self.assertFalse(self.app.delete_button.winfo_manager())
        self.app.reactivate_patient_button.invoke()
        self.app.service.update.assert_called_once_with('pacientes', {'paciente_id': 8}, {'activo': 1})
        self.app.load_records.assert_called_once()
        self.assertEqual(self.app.patient_status.get(), 'Inactivos')

    def test_reactivation_cannot_run_in_read_only_connection(self):
        self.load_table('pacientes', 'paciente_id', {'paciente_id': 8, 'activo': 0}, 'deactivate')
        self.app.read_only = True
        self.app._update_record_actions()
        self.assertFalse(self.app.reactivate_patient_button.winfo_manager())
        self.app.reactivate_patient()
        self.app.service.update.assert_not_called()

    def test_read_only_or_stale_selection_never_confirms_or_submits(self):
        self.load_table('especialidades', 'especialidad_id', {'especialidad_id': 7})
        with patch.object(ui.messagebox, 'askyesno') as confirm:
            self.app.read_only = True
            self.app._update_record_actions()
            self.assertFalse(self.app.delete_button.winfo_manager())
            self.app.delete_record()
            self.app.read_only = False
            self.app._loaded_records_table = 'departamentos'
            self.app._update_record_actions()
            self.assertEqual(str(self.app.delete_button.cget('state')), 'disabled')
            self.app.delete_record()
        confirm.assert_not_called()
        self.app.service.delete.assert_not_called()
