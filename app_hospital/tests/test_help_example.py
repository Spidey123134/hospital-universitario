"""Recorrido de ejemplo con ventanas reales y lecturas simuladas."""
from contextlib import ExitStack
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from app_hospital import main as ui
from app_hospital.authentication import Session
from app_hospital.db import HospitalService
from app_hospital.patient_search import BASE_COLUMNS


class GuidedExampleTests(TestCase):
    def setUp(self):
        with patch.object(ui.HospitalApp, '_read_config', return_value={}):
            self.app = ui.HospitalApp()
        self.app.withdraw()
        self.addCleanup(self.app.destroy)
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        self.search = self.patches.enter_context(patch('app_hospital.patient_search.search_patients', side_effect=self._search))
        self.patches.enter_context(patch.object(self.app, '_run', side_effect=lambda _label, read, done: done(read())))
        self.patches.enter_context(patch.object(HospitalService, '_connection', side_effect=AssertionError('Se esperaba una lectura simulada')))
        self.errors = self.patches.enter_context(patch.object(self.app, '_error'))
        self.writes = [self.patches.enter_context(patch.object(HospitalService, method))
                       for method in ('create', 'update', 'delete', 'run_workflow')]
        self.practice_rows = [self._patient(703), self._patient(908)]
        self.portable_rows = []

    @staticmethod
    def _patient(identifier):
        return {'paciente_id': identifier, 'expediente_clinico': f'QA-{identifier}',
                'nombre_completo': f'Persona de prueba {identifier}', 'edad': 54, 'activo': 1,
                'diagnostico': 'DEMO-04 · Diagnóstico de prueba', 'facturas': 1,
                'cita': datetime(2026, 12, 4, 9)}

    def _search(self, _service, *, diagnosis='', offset=0, **criteria):
        fixtures = {'DEMO-04': self.practice_rows, 'DX-004': self.portable_rows}
        rows = fixtures.get(diagnosis, [self._patient(315)])
        columns = (*BASE_COLUMNS, 'diagnostico', 'facturas', 'cita') if diagnosis else BASE_COLUMNS
        return {'columns': columns, 'rows': rows, 'offset': offset, 'limit': 100, 'total': len(rows)}

    def sign_in(self, role, read_only=False):
        service = HospitalService(self.app._settings(), require_login=True)
        service.session = Session(1, 'prueba', 1, frozenset((role,)), 'prueba')
        self.app.service = service
        self.app.read_only = read_only
        self.app._set_ui_busy(False)

    def open_example(self):
        self.app.help_button.invoke()
        window = self.app.help_window
        window.tabs.select(window.example_page)
        self.app.update()
        return window

    def click_action(self, window):
        window.example_action_button.invoke()
        self.app.update()

    def reach_results(self, window):
        self.click_action(window)
        self.assertEqual(str(self.app.pages['Pacientes']), self.app.tabs.select())
        window.example_next_button.invoke()
        self.click_action(window)

    def assert_no_database_writes(self):
        for operation in self.writes:
            operation.assert_not_called()

    def test_read_only_walkthrough_uses_filters_and_opens_selected_patient(self):
        self.sign_in('ADMINISTRACION', read_only=True)
        window = self.open_example()
        self.search.assert_not_called()
        self.reach_results(window)
        fields = self.app.patient_search_view
        self.assertEqual('DEMO-04', fields.diagnosis_entry.get())
        self.assertEqual(('50', '59'), (fields.min_entry.get(), fields.max_entry.get()))
        self.assertEqual('Con factura pagada', fields.payment_picker.get())
        self.assertEqual('Con cita pendiente', fields.appointment_picker.get())
        criteria = self.search.call_args.kwargs
        self.assertEqual(('DEMO-04', 'pagada', 'pendiente'),
                         (criteria['diagnosis'], criteria['payment'], criteria['appointment']))
        self.assertEqual((50, 59), (int(criteria['min_age']), int(criteria['max_age'])))
        self.assertEqual(sum(call.kwargs.get('diagnosis') == 'DEMO-04' for call in self.search.call_args_list), 1)
        self.assertIsNone(fields.grid.selected())
        fields.grid.tree.selection_set('1')
        self.patches.enter_context(patch.object(self.app.agenda_view, 'load'))
        self.patches.enter_context(patch.object(self.app.billing_view, 'load'))
        with patch.object(self.app, 'open_patient_record') as record, \
             patch.object(self.app, 'open_patient_agenda', wraps=self.app.open_patient_agenda) as agenda, \
             patch.object(self.app, 'open_billing', wraps=self.app.open_billing) as billing:
            for opened, destination in ((record, 'Pacientes'), (agenda, 'Agenda'), (billing, 'Cobros')):
                window.example_next_button.invoke()
                self.click_action(window)
                opened.assert_called_once()
                self.assertEqual(opened.call_args.args[0], 908)
                self.assertEqual(str(self.app.pages[destination]), self.app.tabs.select())
                self.assertEqual(str(window.example_page), window.tabs.select())
        self.assert_no_database_writes()
        self.errors.assert_not_called()

    def test_empty_example_clears_previous_rows_and_never_opens_their_record(self):
        self.practice_rows = []
        self.sign_in('ADMINISTRACION')
        window = self.open_example()
        self.reach_results(window)
        self.assertEqual(self.app.patient_search_view.grid.rows, [])
        window.example_next_button.invoke()
        with patch.object(self.app, 'open_patient_record') as record:
            self.click_action(window)
            record.assert_not_called()
        self.assert_no_database_writes()
        self.errors.assert_not_called()

    def test_loading_filters_directly_leads_to_one_patient_query(self):
        self.sign_in('ADMINISTRACION')
        window = self.open_example()
        window.example_next_button.invoke()
        self.click_action(window)
        self.assertEqual(str(self.app.pages['Pacientes']), self.app.tabs.select())
        self.search.assert_called_once()
        self.assertEqual('DEMO-04', self.search.call_args.kwargs['diagnosis'])
        self.assert_no_database_writes()

    def test_portable_example_opens_the_matching_demo_patient(self):
        self.practice_rows = []
        self.portable_rows = [dict(self._patient(809), diagnostico='DX-004 · Diagnóstico de prueba')]
        self.sign_in('ADMINISTRACION')
        window = self.open_example()
        self.reach_results(window)
        view = self.app.patient_search_view
        self.assertEqual(view.diagnosis_entry.get(), 'DX-004')
        self.assertEqual([row['paciente_id'] for row in view.grid.rows], [809])
        view.grid.tree.selection_set('0')
        window.example_next_button.invoke()
        with patch.object(self.app, 'open_patient_record') as record:
            self.click_action(window)
        record.assert_called_once_with(809)
        self.assertIn('DX-004', window.example_status.get())
        self.assert_no_database_writes()

    def test_profiles_without_all_filters_cannot_start_practice(self):
        self.sign_in('RECEPCION')
        window = self.open_example()
        self.assertEqual(str(window.example_action_button.cget('state')), 'disabled')
        self.click_action(window)
        self.app._help_run_example('load_filters')
        self.assertNotEqual(str(self.app.pages['Pacientes']), self.app.tabs.select())
        self.search.assert_not_called()
        self.assert_no_database_writes()
