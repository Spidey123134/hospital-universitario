"""Consultas médicas y selectores de lectura con Tk y un servicio simulado."""
from datetime import date
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock
import tkinter as tk

from app_hospital.activity_views import ClinicalActivityView
from app_hospital.db import ServiceError
from app_hospital.tests.test_patient_views import TestGrid


def result(rows=None, total=None, offset=0):
    rows = [] if rows is None else rows
    return {
        'kind': 'consultas', 'date_from': None, 'date_to': None,
        'columns': ['consulta_id', 'paciente_id', 'expediente_clinico', 'paciente',
                    'medico_id', 'medico', 'fecha', 'tipo', 'motivo', 'notas'],
        'rows': rows, 'total': len(rows) if total is None else total,
        'limit': 200, 'offset': offset,
        'counts': {'PROGRAMADA': len(rows), 'URGENCIA': 0, 'SEGUIMIENTO': 0},
    }


def consultation():
    return {'consulta_id': 8, 'paciente_id': 7, 'expediente_clinico': 'EXP-0007',
            'paciente': 'Andrea Pérez', 'medico_id': 3, 'medico': 'Elena Márquez',
            'fecha': '2026-10-30 09:00:00', 'tipo': 'SEGUIMIENTO',
            'motivo': 'Control general', 'notas': 'Nota completa que debe poder leerse.'}


class ActivityViewTests(TestCase):
    def setUp(self):
        self.app = tk.Tk()
        self.app.withdraw()
        self.addCleanup(self.app.destroy)
        self.service = Mock()
        self.service.settings = SimpleNamespace(database='hospital_prueba_interfaz')
        self.service.clinical_activity.return_value = result()
        self.service.reference_options.side_effect = lambda table, column, **_kw: (
            [(7, '7 | EXP-0007 | Andrea Pérez')] if table == 'pacientes'
            else [(3, '3 | Elena Márquez | CED-0003')])
        self.app.service = self.service
        self.app.busy = False
        self.app.read_only = False
        self.app._require_service = Mock(return_value=self.service)
        self.app._error = Mock()
        self.app.export_grid = Mock()
        self.app.open_patient_record = Mock()
        self.app._run = lambda _label, task, callback: callback(task())
        self.view = ClinicalActivityView(self.app, self.app, TestGrid, kind='consultas')
        self.view.pack(fill='both', expand=True)
        self.view.set_connected(True)

    def test_all_consultations_load_without_remembering_a_name_or_date(self):
        self.view.load()
        self.service.clinical_activity.assert_called_once_with(
            'consultas', desde=None, hasta=None, estado=None, tipo=None,
            paciente_id=None, medico_id=None, search='', limit=200, offset=0)
        self.assertIn('Andrea Pérez', self.view.patient_picker.cget('values')[1])
        self.assertIn('Elena Márquez', self.view.doctor_picker.cget('values')[1])
        self.assertEqual(self.view.patient_var.get(), 'Todos los pacientes')
        self.assertEqual(self.view.doctor_var.get(), 'Todos los médicos')
        self.service.create.assert_not_called()
        self.service.update.assert_not_called()
        self.service.run_workflow.assert_not_called()

    def test_patient_and_doctor_are_chosen_from_names_and_sent_as_identifiers(self):
        self.view.load()
        self.view.patient_picker.current(1)
        self.view.doctor_picker.current(1)
        self.view.type_var.set('Seguimiento')
        self.view.search_var.set("  Control %_'  ")
        self.view.search()
        values = self.service.clinical_activity.call_args.kwargs
        self.assertEqual((values['paciente_id'], values['medico_id']), (7, 3))
        self.assertEqual(values['tipo'], 'SEGUIMIENTO')
        self.assertEqual(values['search'], "Control %_'")
        self.assertIsNone(values['estado'])

    def test_unavailable_optional_lists_do_not_block_the_complete_readonly_list(self):
        self.service.reference_options.side_effect = ServiceError('Lista no disponible')
        self.service.clinical_activity.return_value = result([consultation()])
        self.view.load()
        self.assertEqual(self.view.grid.rows[0]['paciente'], 'Andrea Pérez')
        self.assertIsNone(self.service.clinical_activity.call_args.kwargs['paciente_id'])
        self.assertIsNone(self.service.clinical_activity.call_args.kwargs['medico_id'])
        self.app._error.assert_not_called()

    def test_invalidating_cached_options_reloads_them_on_the_next_load(self):
        self.view.load()
        self.assertEqual(self.service.reference_options.call_count, 2)
        self.view.patient_picker.current(1)
        selection = self.view.patient_var.get()
        choices = dict(self.view.patient_map)
        self.view.load()
        self.assertEqual(self.service.reference_options.call_count, 2)
        self.view.invalidate_choices()
        self.assertEqual(self.view.patient_var.get(), selection)
        self.assertEqual(self.view.patient_map, choices)
        self.assertEqual(self.service.reference_options.call_count, 2)
        self.view.load()
        self.assertEqual(self.service.reference_options.call_count, 4)
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['paciente_id'], 7)

    def test_view_all_resets_lists_type_text_dates_and_pagination(self):
        self.view.load()
        self.view.patient_picker.current(1)
        self.view.doctor_picker.current(1)
        self.view.date_var.set('2026-10-01')
        self.view.end_date_var.set('2026-10-31')
        self.view.type_var.set('Urgencia')
        self.view.search_var.set('Pérez')
        self.view.offset = 200
        self.view.clear_button.invoke()
        self.assertEqual(self.service.clinical_activity.call_args.kwargs,
                         dict(desde=None, hasta=None, estado=None, tipo=None, paciente_id=None,
                              medico_id=None, search='', limit=200, offset=0))

    def test_pagination_uses_server_total_and_search_returns_to_first_page(self):
        self.service.clinical_activity.return_value = result([consultation()], total=201)
        self.view.load()
        self.assertEqual(str(self.view.next_button.cget('state')), 'normal')
        self.service.clinical_activity.return_value = result([consultation()], total=201, offset=200)
        self.view.page(200)
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['offset'], 200)
        self.assertEqual(str(self.view.previous_button.cget('state')), 'normal')
        self.assertEqual(str(self.view.next_button.cget('state')), 'disabled')
        self.view.search()
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['offset'], 0)

    def test_optional_dates_support_one_sided_range_and_reject_invalid_input(self):
        self.view.end_date_var.set('2026-10-31')
        self.view.load()
        self.assertIsNone(self.service.clinical_activity.call_args.kwargs['desde'])
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['hasta'], date(2026, 10, 31))
        self.service.clinical_activity.reset_mock()
        self.view.date_var.set('2026-02-30')
        self.view.load()
        self.service.clinical_activity.assert_not_called()
        self.app._error.assert_called_once()

    def test_complete_notes_are_readable_without_editing_or_losing_identifiers(self):
        self.service.clinical_activity.return_value = result([consultation()])
        self.view.load()
        self.assertNotIn('paciente_id', self.view.grid.tree.cget('displaycolumns'))
        self.view.grid.tree.selection_set('0')
        self.view.show_selected_detail()
        detail = self.view.detail_window
        self.addCleanup(lambda: detail.destroy() if detail.winfo_exists() else None)
        self.assertEqual(str(detail.detail_text.cget('state')), 'disabled')
        self.assertIn(consultation()['notas'], detail.detail_text.get('1.0', 'end'))
        self.view.open_selected()
        self.app.open_patient_record.assert_called_once_with(7)
        self.assertEqual(self.view.grid.rows[0]['consulta_id'], 8)
        self.service.update.assert_not_called()

    def test_readonly_keeps_reading_and_busy_blocks_filters(self):
        self.app.read_only = True
        self.view.set_connected(True)
        self.assertEqual(str(self.view.load_button.cget('state')), 'normal')
        self.view.set_busy(True)
        self.assertEqual(str(self.view.patient_picker.cget('state')), 'disabled')
        self.assertEqual(str(self.view.clear_button.cget('state')), 'disabled')
        self.view.load()
        self.view.clear_filters()
        self.service.clinical_activity.assert_not_called()

    def test_replaced_connection_discards_results_and_blocks_selected_actions(self):
        self.service.clinical_activity.return_value = result([consultation()])
        self.view.load()
        self.view.grid.tree.selection_set('0')
        self.app.service = Mock()
        self.view.open_selected()
        self.app.open_patient_record.assert_not_called()
        self.assertIn('conexión', self.app._error.call_args.args[0])
        self.app.service = self.service
        callbacks = []
        self.app._run = lambda _label, task, callback: callbacks.append((task, callback))
        self.view.reset()
        self.view.load()
        self.app.service = Mock()
        task, callback = callbacks[0]
        callback(task())
        self.assertFalse(self.view.loaded)
        self.assertEqual(self.view.grid.rows, [])

    def test_changed_settings_discard_results_even_when_service_object_is_unchanged(self):
        callbacks = []
        self.app._run = lambda _label, task, callback: callbacks.append((task, callback))
        self.app._settings = lambda: SimpleNamespace(database='otra_base')
        self.view.load()
        task, callback = callbacks[0]
        callback(task())
        self.assertFalse(self.view.loaded)


if __name__ == '__main__':
    main(verbosity=2)
