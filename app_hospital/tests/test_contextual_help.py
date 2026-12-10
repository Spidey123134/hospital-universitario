"""Acceso, contexto y navegación de la ayuda con Tk y sin conexión a MySQL."""
from unittest import TestCase
from unittest.mock import patch

from app_hospital import main as ui
from app_hospital.authentication import Session
from app_hospital.db import HospitalService
from app_hospital.help_content import FAQ, SCREEN_GUIDES
from app_hospital.help_targets import help_widget


class ContextualHelpTests(TestCase):
    def setUp(self):
        with patch.object(ui.HospitalApp, '_read_config', return_value={}):
            self.app = ui.HospitalApp()
        self.app.withdraw()
        self.addCleanup(self.app.close)
        run = patch.object(self.app, '_run')
        run.start()
        self.addCleanup(run.stop)

    def sign_in_as(self, role):
        service = HospitalService(self.app._settings(), require_login=True)
        service.session = Session(1, 'prueba', 1, frozenset((role,)), 'prueba')
        self.app.service = service
        self.app._set_ui_busy(False)

    def open_help(self):
        self.app.help_button.invoke()
        self.app.update()
        return self.app.help_window

    def map_window(self):
        self.app.attributes('-alpha', 0)
        self.app.deiconify()
        self.app.update()

    def search_faq(self, window, term):
        window.tabs.select(window.faq_page)
        window.faq_query.set(term)
        self.app.update()
        return tuple(window.faq_list.get(0, 'end'))

    def test_question_button_is_available_before_login_and_reuses_the_window(self):
        self.assertEqual(self.app.help_button.cget('text'), '?')
        window = self.open_help()
        self.assertTrue(window.winfo_exists())
        self.assertEqual(self.app._help_screen(), 'Conexión')
        self.assertTrue(window.step_title.get())
        self.assertIs(self.open_help(), window)
        self.assertIsNone(window.grab_current())
        self.app._run.assert_not_called()

    def test_f1_opens_spotlight_and_escape_returns_to_the_current_tab(self):
        self.map_window()
        start_tab = self.app.tabs.select()
        self.app.focus_force()
        self.app.event_generate('<F1>', when='now')
        self.app.update()
        tour = self.app.spotlight_tour
        self.assertTrue(tour.active)
        self.assertIsNone(self.app.help_window)
        for _ in range(3):
            tour.forward.invoke()
            self.app.update()
        self.assertEqual(self.app.tabs.select(), str(self.app.pages['Pacientes']))
        tour.forward.focus_force()
        tour.forward.event_generate('<Escape>', when='now')
        self.app.update()
        self.assertFalse(tour.active)
        self.assertEqual(self.app.tabs.select(), start_tab)
        self.assertIsNone(self.app.grab_current())
        self.app._run.assert_not_called()
        window = self.open_help()
        self.assertIs(self.open_help(), window)

    def test_walkthrough_follows_the_active_screen_and_can_change_step(self):
        self.sign_in_as('ADMINISTRACION')
        window = self.open_help()
        initial = window.step_title.get()
        self.app.tabs.select(self.app.pages['Pacientes'])
        self.app.update()
        self.assertEqual(self.app._help_screen(), 'Pacientes')
        patient_step = window.step_title.get()
        self.assertTrue(patient_step)
        self.assertNotEqual(patient_step, initial)
        window.next_button.invoke()
        self.assertNotEqual(window.step_title.get(), patient_step)
        window.previous_button.invoke()
        self.assertEqual(window.step_title.get(), patient_step)

    def test_ticket_search_opens_cobros_without_running_a_payment_workflow(self):
        self.sign_in_as('RECEPCION')
        window = self.open_help()
        results = self.search_faq(window, 'ticket')
        index = next(i for i, text in enumerate(results) if 'ticket de pago' in text.lower())
        window.faq_list.selection_clear(0, 'end')
        window.faq_list.selection_set(index)
        window.faq_list.event_generate('<<ListboxSelect>>')
        self.app.update()
        self.assertIn('pago', window.faq_answer.get('1.0', 'end').lower())
        self.assertEqual(str(window.faq_answer.cget('state')), 'disabled')
        with patch.object(self.app, 'goto_workflow') as workflow:
            window.faq_open_button.invoke()
            self.app.update()
            workflow.assert_not_called()
        self.assertEqual(self.app.tabs.select(), str(self.app.pages['Cobros']))

    def test_faq_hides_ticket_and_direct_navigation_checks_current_permissions(self):
        self.sign_in_as('LABORATORIO')
        window = self.open_help()
        self.assertFalse(any('ticket de pago' in text.lower() for text in self.search_faq(window, 'ticket')))
        self.assertFalse(self.app._help_open_destination('Cobros', None))
        self.assertNotEqual(self.app.tabs.select(), str(self.app.pages['Cobros']))

    def test_faq_search_handles_accents_and_case(self):
        self.sign_in_as('ADMINISTRACION')
        window = self.open_help()
        results = self.search_faq(window, 'cardiopatia')
        self.assertIn('¿Cómo busco combinando diagnóstico, edad, pago y cita?', results)
        self.assertEqual(self.search_faq(window, 'CARDIOPATÍA'), results)

    def test_point_marks_one_control_at_a_time_without_running_its_action(self):
        self.map_window()
        window = self.open_help()
        connection_style = self.app.connection_button.cget('style')
        open_style = self.app.open_button.cget('style')
        window.point_button.invoke()
        self.assertNotEqual(self.app.connection_button.cget('style'), connection_style)
        window.next_button.invoke()
        window.point_button.invoke()
        self.assertEqual(self.app.connection_button.cget('style'), connection_style)
        self.assertNotEqual(self.app.open_button.cget('style'), open_style)
        self.app._run.assert_not_called()

    def test_point_targets_resolve_to_controls_on_the_main_window(self):
        targets = {step.target for steps in SCREEN_GUIDES.values() for step in steps}
        targets.update(question.target for question in FAQ)
        for target in sorted(target for target in targets if target):
            with self.subTest(target=target):
                widget = help_widget(self.app, target)
                self.assertIsNotNone(widget)
                self.assertTrue(widget.winfo_exists())

    def test_read_only_session_allows_help_for_payments_and_hides_write_instructions(self):
        self.sign_in_as('RECEPCION')
        self.app.read_only = True
        self.app._set_ui_busy(False)
        window = self.open_help()
        self.assertTrue(self.search_faq(window, 'ticket'))
        self.assertFalse(self.app._help_allows(('workflow', 'cancelar_cita'), True))
