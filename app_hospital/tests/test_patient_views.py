"""Pruebas de agenda y expediente con Tkinter y datos en memoria, sin MySQL."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
import tkinter as tk
from tkinter import ttk

from app_hospital.patient_views import AgendaView, SECTION_LABELS, _parse_day, show_patient_record


class TestGrid(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.tree = ttk.Treeview(self, show='headings', selectmode='browse')
        self.tree.pack(fill='both', expand=True)
        self.rows = []
        self.columns = []

    def fill(self, columns, rows):
        self.rows, self.columns = list(rows), list(columns)
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(displaycolumns='#all')
        self.tree.configure(columns=self.columns)
        for column in self.columns:
            self.tree.heading(column, text=column)
        for index, row in enumerate(self.rows):
            self.tree.insert('', 'end', iid=str(index), values=[str(row.get(c, '')) for c in self.columns])

    def selected(self):
        selected = self.tree.selection()
        return self.rows[int(selected[0])] if selected else None


def agenda_result(rows=None, total=None, offset=0):
    rows = [] if rows is None else rows
    return {'date': date(2026, 11, 2),
            'columns': ['cita_id', 'paciente_id', 'expediente_clinico', 'paciente', 'medico_id', 'medico', 'inicio', 'fin', 'motivo', 'estado'],
            'rows': rows, 'total': len(rows) if total is None else total, 'offset': offset, 'limit': 200,
            'counts': {'PROGRAMADA': len(rows), 'CONFIRMADA': 0, 'ATENDIDA': 0, 'CANCELADA': 0, 'NO_ASISTIO': 0}}


def appointment():
    return {'cita_id': 4, 'paciente_id': 7, 'expediente_clinico': 'EXP-2026-0007',
            'paciente': 'Andrea Pérez', 'medico_id': 3, 'medico': 'Elena Márquez',
            'inicio': '2026-11-02 10:00:00', 'fin': '2026-11-02 10:30:00',
            'motivo': 'Seguimiento', 'estado': 'PROGRAMADA'}


def patient_payload():
    sections = {key: {'columns': [], 'rows': [], 'total': 0, 'limit': 50, 'truncated': False}
                for key in SECTION_LABELS}
    sections['consultas'] = {'columns': ['consulta_id', 'fecha', 'medico', 'motivo', 'notas'],
        'rows': [{'consulta_id': 5, 'fecha': '2026-10-30 09:00:00', 'medico': 'Elena Márquez',
                  'motivo': 'Seguimiento', 'notas': 'Texto completo de una consulta'}],
        'total': 70, 'limit': 50, 'truncated': True}
    sections['alergias'] = {'columns': ['alergia_id', 'sustancia', 'reaccion'],
        'rows': [{'alergia_id': 1, 'sustancia': 'Látex', 'reaccion': 'Irritación'}],
        'total': 1, 'limit': 50, 'truncated': False}
    return {'patient': {'paciente_id': 7, 'nombre_completo': 'Andrea Pérez Cortés',
            'expediente_clinico': 'EXP-2026-0007', 'activo': 1, 'fecha_nacimiento': date(1980, 1, 1),
            'telefono': '5512345678', 'email': 'andrea.perez@example.com'},
            'summary': {'consultas_count': 70, 'recetas_count': 2, 'estudios_count': 3,
                        'hospitalizaciones_abiertas': 0, 'saldo_pendiente': Decimal('123.45')},
            'sections': sections}


class ViewTests(TestCase):
    def setUp(self):
        self.app = tk.Tk()
        self.app.withdraw()
        self.addCleanup(self.destroy_app)
        self.app.update()
        self.service = Mock()
        self.service.settings = SimpleNamespace(database='hospital_prueba_interfaz')
        self.service.clinical_activity.return_value = agenda_result()
        self.service.reference_options.return_value = []
        self.app.service = self.service
        self.app.busy = False
        self.app.read_only = False
        self.app._require_service = Mock(return_value=self.service)
        self.app._allowed = Mock(return_value=True)
        self.app._error = Mock()
        self.app.export_grid = Mock()
        self.app.open_patient_record = Mock()
        self.app.goto_workflow = Mock()
        self.app._run = lambda _label, task, callback: callback(task())

    def destroy_app(self):
        self.app.update()
        self.app.destroy()

    def agenda(self):
        view = AgendaView(self.app, self.app, TestGrid)
        view.pack(fill='both', expand=True)
        view.set_connected(True)
        self.app.update_idletasks()
        return view

    def test_date_validation_accepts_leap_day_and_rejects_impossible_or_ambiguous_dates(self):
        self.assertEqual(_parse_day('2024-02-29'), date(2024, 2, 29))
        for value in ('2026-02-29', '02/11/2026', '20261102', ''):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _parse_day(value)

    def test_invalid_date_does_not_query_server(self):
        view = self.agenda()
        view.date_var.set('2026-02-30')
        view.load()
        self.service.clinical_activity.assert_not_called()
        self.app._error.assert_called_once()

    def test_agenda_starts_with_all_dates_and_no_required_patient_or_doctor(self):
        view = self.agenda()
        view.load()
        self.service.clinical_activity.assert_called_once_with(
            'citas', desde=None, hasta=None, estado=None, tipo=None,
            paciente_id=None, medico_id=None, search='', limit=200, offset=0)
        self.assertEqual(view.period_var.get(), 'Todas las fechas')
        self.assertEqual(view.date_var.get(), '')
        self.assertEqual(view.end_date_var.get(), '')

    def test_view_all_clears_every_filter_and_returns_to_first_page(self):
        view = self.agenda()
        view.date_var.set('2026-11-02')
        view.end_date_var.set('2026-11-03')
        view.search_var.set('Seguimiento')
        view.state_var.set('Confirmada')
        view.offset = 200
        view.clear_button.invoke()
        self.service.clinical_activity.assert_called_once_with(
            'citas', desde=None, hasta=None, estado=None, tipo=None,
            paciente_id=None, medico_id=None, search='', limit=200, offset=0)
        self.assertEqual(view.state_var.get(), 'Todos')

    def test_date_presets_include_today_and_allow_an_optional_open_range(self):
        from datetime import timedelta
        view = self.agenda()
        view.period_var.set('Últimos 7 días')
        view.select_period()
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['desde'], date.today() - timedelta(days=6))
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['hasta'], date.today())
        view.date_var.set('')
        view.search()
        self.assertIsNone(self.service.clinical_activity.call_args.kwargs['desde'])
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['hasta'], date.today())

    def test_reversed_range_is_rejected_before_querying(self):
        view = self.agenda()
        view.date_var.set('2026-11-03')
        view.end_date_var.set('2026-11-02')
        view.load()
        self.service.clinical_activity.assert_not_called()
        self.assertIn('Desde', self.app._error.call_args.args[0])

    def test_agenda_sends_date_state_and_literal_search_and_reports_empty_results(self):
        view = self.agenda()
        view.date_var.set('2026-11-02')
        view.state_var.set('Confirmada')
        view.search_var.set('  Pérez%  ')
        view.load()
        self.service.clinical_activity.assert_called_once_with('citas',
            desde=date(2026, 11, 2), hasta=None, estado='CONFIRMADA', tipo=None,
            paciente_id=None, medico_id=None, search='Pérez%', limit=200, offset=0)
        self.assertIn('No hay citas', view.note_var.get())
        self.assertTrue(view.loaded)

    def test_agenda_keeps_patient_ids_when_hiding_internal_columns(self):
        view = self.agenda()
        self.service.clinical_activity.return_value = agenda_result([appointment()])
        view.load()
        self.assertNotIn('paciente_id', view.grid.tree.cget('displaycolumns'))
        view.grid.tree.selection_set('0')
        view.open_selected()
        self.app.open_patient_record.assert_called_once_with(7)
        self.assertEqual(view.grid.rows[0]['cita_id'], 4)

    def test_pagination_uses_total_and_resets_when_search_changes(self):
        view = self.agenda()
        self.service.clinical_activity.return_value = agenda_result([appointment()], total=201)
        view.load()
        self.assertEqual(str(view.next_button.cget('state')), 'normal')
        self.service.clinical_activity.return_value = agenda_result([appointment()], total=201, offset=200)
        view.page(200)
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['offset'], 200)
        self.assertEqual(str(view.previous_button.cget('state')), 'normal')
        self.service.clinical_activity.return_value = agenda_result()
        view.search()
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['offset'], 0)

    def test_busy_and_readonly_states_protect_navigation_without_disabling_reading(self):
        view = self.agenda()
        self.app.read_only = True
        view.set_connected(True)
        self.assertEqual(str(view.new_button.cget('state')), 'disabled')
        self.assertEqual(str(view.load_button.cget('state')), 'normal')
        view.set_busy(True)
        self.assertEqual(str(view.load_button.cget('state')), 'disabled')
        self.assertEqual(str(view.state_picker.cget('state')), 'disabled')
        view.load()
        self.service.clinical_activity.assert_not_called()

    def test_result_from_a_replaced_connection_is_not_displayed(self):
        view = self.agenda()
        callbacks = []
        self.app._run = lambda _label, task, callback: callbacks.append((task, callback))
        view.load()
        self.app.service = Mock()
        task, callback = callbacks[0]
        callback(task())
        self.assertFalse(view.loaded)
        self.assertFalse(view.grid.rows)

    def test_day_navigation_crosses_year_boundary(self):
        view = self.agenda()
        view.date_var.set('2026-12-31')
        view.move_day(1)
        self.assertEqual(view.date_var.get(), '2027-01-01')
        view.move_day(-1)
        self.assertEqual(view.date_var.get(), '2026-12-31')

    def test_calendar_selection_uses_the_shared_picker_and_resets_pagination(self):
        view = self.agenda()
        view.offset = 200
        view.date_var.set('2026-10-01')
        view.state_var.set('Confirmada')
        view.search_var.set('Control')
        marked = lambda day: int(day == date(2026, 10, 10))
        with patch('app_hospital.activity_views.clinical_calendar_counts', return_value=marked) as counts:
            view.choose_date()
        counts.assert_called_once_with(self.service, 'citas', estado='CONFIRMADA', tipo=None,
                                       paciente_id=None, medico_id=None, search='Control')
        calendar = view.calendar_window
        self.assertEqual(calendar.day_buttons[date(2026, 10, 10)].cget('text'), '10 •')
        self.assertEqual(calendar.day_buttons[date(2026, 10, 11)].cget('text'), '11')
        calendar.change_month(1)
        self.assertEqual(calendar.day_buttons[date(2026, 11, 10)].cget('text'), '10')
        calendar.change_month(-1)
        calendar.day_buttons[date(2026, 10, 10)].invoke()
        self.assertEqual(view.date_var.get(), '2026-10-10')
        self.assertEqual(view.end_date_var.get(), '2026-10-10')
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['offset'], 0)

    def test_new_appointment_keeps_the_selected_day_and_patient(self):
        view = self.agenda()
        self.service.clinical_activity.return_value = agenda_result([appointment()])
        view.date_var.set('2026-11-02')
        view.load()
        view.grid.tree.selection_set('0')
        view.new_appointment()
        self.app.goto_workflow.assert_called_once_with('agendar_cita', initial={
            'inicio': '2026-11-02 09:00:00', 'fin': '2026-11-02 09:30:00',
            'paciente_id': 7, 'medico_id': 3})

    def test_reschedule_validates_time_and_moves_agenda_to_the_new_day(self):
        view = self.agenda()
        self.service.clinical_activity.return_value = agenda_result([appointment()])
        view.load()
        view.grid.tree.selection_set('0')
        self.app.update()
        self.assertEqual(str(view.reschedule_button.cget('state')), 'normal')
        view.reschedule_button.invoke()
        form = self.app.active_form
        self.assertEqual(form.date_entry.get(), '2026-11-02')
        self.assertEqual(form.time_entry.get(), '10:00')
        form.date_entry.delete(0, 'end')
        form.date_entry.insert(0, '2026-11-05')
        form.time_entry.delete(0, 'end')
        form.time_entry.insert(0, '25:00')
        with patch('app_hospital.patient_views.messagebox.showerror') as error:
            form.save()
        error.assert_called_once()
        self.service.run_workflow.assert_not_called()
        form.time_entry.delete(0, 'end')
        form.time_entry.insert(0, '23:45')
        with patch('app_hospital.patient_views.messagebox.showinfo') as notice:
            form.save()
        self.service.run_workflow.assert_called_once_with('reprogramar_cita', {
            'cita_id': 4, 'inicio': '2026-11-05 23:45:00', 'fin': '2026-11-06 00:15:00'})
        notice.assert_called_once()
        self.assertIsNone(self.app.active_form_window)
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['desde'], date(2026, 11, 5))
        self.assertEqual(self.service.clinical_activity.call_args.kwargs['hasta'], date(2026, 11, 5))

    def test_reschedule_requires_pending_selection_and_writable_permission(self):
        view = self.agenda()
        self.service.clinical_activity.return_value = agenda_result(
            [appointment(), dict(appointment(), cita_id=5, estado='CANCELADA')])
        view.load()
        self.assertEqual(str(view.reschedule_button.cget('state')), 'disabled')
        view.grid.tree.selection_set('1')
        self.app.update()
        self.assertEqual(str(view.reschedule_button.cget('state')), 'disabled')
        view.grid.tree.selection_set('0')
        self.app.read_only = True
        self.app.update()
        self.assertEqual(str(view.reschedule_button.cget('state')), 'disabled')
        self.app.read_only = False
        self.app._allowed.return_value = False
        view.reschedule_appointment()
        self.app._error.assert_called_once()
        self.service.run_workflow.assert_not_called()

    def assert_inside(self, widget, owner):
        self.assertTrue(widget.winfo_ismapped())
        left = widget.winfo_rootx() - owner.winfo_rootx()
        top = widget.winfo_rooty() - owner.winfo_rooty()
        self.assertGreaterEqual(left, 0)
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(left + widget.winfo_width(), owner.winfo_width())
        self.assertLessEqual(top + widget.winfo_height(), owner.winfo_height())

    def test_agenda_actions_and_first_row_remain_visible_in_short_viewport(self):
        from app_hospital.main import GridTable, HospitalApp
        HospitalApp._setup_styles(self.app)
        self.app.geometry('1020x440')
        self.app.deiconify()
        view = AgendaView(self.app, self.app, GridTable)
        view.pack(fill='both', expand=True, padx=16, pady=16)
        view.set_connected(True)
        self.service.clinical_activity.return_value = agenda_result([appointment()])
        view.load()
        self.app.update()
        for widget in (view.previous_button, view.next_button, view.open_button,
                       view.new_button, view.reschedule_button, view.export_button, view.period_picker,
                       view.patient_picker, view.doctor_picker, view.state_picker,
                       view.date_entry, view.end_date_entry, view.end_calendar_button,
                       view.day_next_button, view.clear_button):
            self.assert_inside(widget, self.app)
        _, y, _, height = view.grid.tree.bbox('0')
        self.assertLessEqual(y + height, view.grid.tree.winfo_height())
        self.assertTrue(view.grid.tree.column('paciente', 'stretch'))
        self.assertGreaterEqual(view.grid.tree.column('paciente', 'width'), 190)

    def test_patient_actions_and_first_row_remain_visible_at_minimum_size(self):
        from app_hospital.main import GridTable, HospitalApp
        HospitalApp._setup_styles(self.app)
        self.app.deiconify()
        window = show_patient_record(self.app, patient_payload(), GridTable)
        window.geometry('720x500')
        self.app.update()
        self.assert_inside(window.detail_button, window)
        self.assert_inside(window.new_appointment_button, window)
        _, y, _, height = window.section_grid.tree.bbox('0')
        self.assertLessEqual(y + height, window.section_grid.tree.winfo_height())

    def test_patient_sections_have_truthful_limits_and_keep_complete_detail(self):
        window = show_patient_record(self.app, patient_payload(), TestGrid)
        self.assertIn('limitada', window.section_note.get())
        self.assertIn('70', window.section_note.get())
        self.assertEqual(window.section_grid.rows[0]['notas'], 'Texto completo de una consulta')
        window.section_grid.tree.selection_set('0')
        window.update()
        window.detail_button.invoke()
        self.assertIn('Texto completo de una consulta', window.detail_window.detail_text.get('1.0', 'end'))
        window.select_section('alergias')
        self.assertEqual(window.section_grid.rows[0]['sustancia'], 'Látex')
        window.select_section('facturas')
        self.assertIn('No hay registros', window.section_note.get())

    def test_patient_new_appointment_passes_patient_context(self):
        window = show_patient_record(self.app, patient_payload(), TestGrid)
        window.new_appointment_button.invoke()
        self.app.goto_workflow.assert_called_once_with('agendar_cita', initial={'paciente_id': 7})

    def test_patient_new_appointment_rejects_a_changed_database(self):
        window = show_patient_record(self.app, patient_payload(), TestGrid)
        self.app._require_service.return_value = Mock()
        window.new_appointment_button.invoke()
        self.app.goto_workflow.assert_not_called()
        self.app._error.assert_called_once()

    def test_readonly_patient_record_preserves_reading_and_disables_new_appointment(self):
        self.app.read_only = True
        window = show_patient_record(self.app, patient_payload(), TestGrid)
        self.assertEqual(str(window.new_appointment_button.cget('state')), 'disabled')
        window.select_section('consultas')
        self.assertEqual(window.section_grid.rows[0]['consulta_id'], 5)

    def test_inactive_patient_can_be_read_but_not_scheduled_from_snapshot(self):
        payload = patient_payload()
        payload['patient']['activo'] = 0
        window = show_patient_record(self.app, payload, TestGrid)
        self.assertEqual(str(window.new_appointment_button.cget('state')), 'disabled')
        window.select_section('consultas')
        self.assertEqual(window.section_grid.rows[0]['consulta_id'], 5)


if __name__ == '__main__':
    main()
