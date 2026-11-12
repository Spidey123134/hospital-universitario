"""Hospitalización por tareas, con Tk real y servicios simulados sin SQL."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock
import tkinter as tk

from app_hospital.discharge_planning import HOSPITAL_COLUMNS, BED_COLUMNS
from app_hospital.hospitalization_views import HospitalizationView, departure_urgency, planned_datetime
from app_hospital.tests.test_patient_views import TestGrid


def stay(identifier=11, planned=None):
    return dict(hospitalizacion_id=identifier, paciente_id=7, expediente_clinico='EXP-0007',
                paciente='Andrea Pérez', medico_id=3, medico='Elena Márquez',
                fecha_ingreso=datetime(2026, 11, 1, 10), fecha_prevista_alta=planned,
                fecha_alta=None, estado='INTERNADO', urgencia='SIN_FECHA' if planned is None else 'PROXIMA',
                camilla_id=2, camilla='C-02', habitacion_id=1, habitacion='H-01')


def overview(rows=None, total=None, offset=0, available=True, date_counts=None):
    rows = [] if rows is None else rows
    return dict(available=available, columns=list(HOSPITAL_COLUMNS), rows=rows,
                total=len(rows) if total is None else total, offset=offset, limit=200,
                counts={'sin_fecha': sum(row.get('fecha_prevista_alta') is None for row in rows)},
                date_counts=date_counts or {})


def beds(rows=None):
    rows = [] if rows is None else rows
    return dict(available=True, columns=list(BED_COLUMNS), rows=rows, total=len(rows),
                offset=0, limit=200, counts={})


class DepartureDateTests(TestCase):
    def test_urgency_distinguishes_missing_overdue_today_soon_and_later(self):
        today = date(2026, 11, 11)
        values = (None, today-timedelta(days=1), today, today+timedelta(days=7), today+timedelta(days=8))
        self.assertEqual([departure_urgency(value, today) for value in values],
                         ['SIN_FECHA', 'VENCIDA', 'HOY', 'PROXIMA', 'POSTERIOR'])

    def test_planning_requires_a_local_date_and_time_with_a_clear_error(self):
        self.assertIsNone(planned_datetime(' '))
        self.assertEqual(planned_datetime('2026-11-11 15:30'), datetime(2026, 11, 11, 15, 30))
        for value in ('2026-11-11', 'mañana', '2026-02-31 10:00', '2026-11-11T10:00+01:00'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'fecha y hora válidas'):
                planned_datetime(value)


class HospitalizationViewTests(TestCase):
    def setUp(self):
        self.app = tk.Tk()
        self.app.withdraw()
        self.addCleanup(self.app.destroy)
        self.service = Mock()
        self.service.settings = SimpleNamespace(database='hospital_prueba_interfaz')
        self.service.can.return_value = True
        self.service.hospitalization_overview.return_value = overview([stay()])
        self.service.bed_overview.return_value = beds()
        self.app.service = self.service
        self.app.busy = self.app.read_only = False
        self.app._require_service = Mock(side_effect=lambda: self.app.service)
        self.app._settings = Mock(side_effect=lambda: self.app.service.settings)
        self.app._error = Mock()
        self.app.export_grid = Mock()
        self.app.open_patient_record = Mock()
        self.app.goto_workflow = Mock()
        self.app.new_hospitalization = Mock()
        self.app._run = lambda _label, task, callback: callback(task())
        self.view = HospitalizationView(self.app, self.app, TestGrid)
        self.view.pack(fill='both', expand=True)
        self.view.set_connected(True)

    def select(self, section='internados', index=0):
        self.view.panes[section].grid.tree.selection_set(str(index))
        self.view._selection_changed(section)

    def test_all_inpatients_load_without_remembering_names_or_numbers(self):
        self.view.load('internados')
        self.service.hospitalization_overview.assert_called_once_with(
            search='', status='internados', date_from=None, date_to=None, limit=200, offset=0)
        self.assertEqual(self.view.patient_grid.rows[0]['paciente'], 'Andrea Pérez')
        self.service.plan_discharge.assert_not_called()
        self.service.run_workflow.assert_not_called()

    def test_selecting_a_day_keeps_the_other_days_and_unscheduled_count_on_calendar(self):
        first, second = date(2026, 11, 12), date(2026, 11, 15)
        self.view.available = True
        self.service.hospitalization_overview.side_effect = [
            overview([stay(planned=datetime(2026, 11, 12, 15))], date_counts={first.isoformat(): 1}),
            dict(overview([], total=350, date_counts={first.isoformat(): 1, second.isoformat(): 31}),
                 counts={'sin_fecha': 22})]
        self.view.select_day(first)
        self.assertEqual(self.service.hospitalization_overview.call_args_list[0].kwargs['date_from'], first)
        self.assertEqual(self.service.hospitalization_overview.call_args_list[1].kwargs,
                         dict(search='', status='internados', date_from=None, date_to=None, limit=1, offset=0))
        self.assertEqual(self.view.calendar.counts[second], 31)
        self.assertIn('Sin fecha: 22', self.view.calendar.legend_var.get())

    def test_calendar_counts_do_not_depend_on_the_current_page_rows(self):
        day = date(2026, 12, 3)
        self.service.hospitalization_overview.return_value = overview([], total=450, date_counts={day.isoformat(): 250})
        self.view.load('salidas')
        self.assertEqual(self.view.calendar.counts[day], 250)
        self.assertEqual(self.view.discharge_grid.rows, [])

    def test_missing_dates_remain_visible_and_have_a_text_status(self):
        self.view.upcoming_page.filter_var.set('Sin fecha')
        self.view.load('salidas')
        self.assertEqual(self.service.hospitalization_overview.call_args_list[0].kwargs['status'], 'sin_fecha')
        self.assertEqual(self.view.discharge_grid.rows[0]['hospitalizacion_id'], 11)
        self.assertEqual(self.view.discharge_grid.tree.set('0', 'urgencia'), 'Sin fecha')

    def test_planning_saves_only_the_estimate_and_never_confirms_discharge(self):
        self.view.load('internados'); self.select()
        self.view.plan_departure('internados')
        window = self.view.planning_window
        self.assertTrue(window.winfo_exists())
        window.date_var.set('2026-11-13 15:30:00')
        window.save()
        self.service.plan_discharge.assert_called_once_with(11, datetime(2026, 11, 13, 15, 30))
        self.service.run_workflow.assert_not_called()
        self.app.goto_workflow.assert_not_called()
        self.assertIsNone(self.view.planning_window)

    def test_remove_estimate_keeps_the_stay_open(self):
        self.view.load('internados'); self.select()
        self.view.plan_departure('internados')
        self.view.planning_window.remove_button.invoke()
        self.service.plan_discharge.assert_called_once_with(11, None)
        self.service.run_workflow.assert_not_called()

    def test_rescheduling_from_one_day_follows_the_new_day_instead_of_hiding_the_patient(self):
        self.view.load('salidas'); self.select('salidas')
        self.view.plan_departure('salidas')
        chosen = datetime(2026, 12, 5, 15, 30)
        self.service.hospitalization_overview.return_value = overview([stay(planned=chosen)])
        self.view.planning_window.date_var.set(chosen.isoformat(sep=' '))
        self.view.planning_window.save()
        self.assertEqual(self.view._selected_day, chosen.date())
        self.assertEqual((self.view.calendar.year, self.view.calendar.month), (2026, 12))
        self.assertEqual(self.view.discharge_grid.selected()['hospitalizacion_id'], 11)

    def test_cancel_planning_preserves_saved_data(self):
        self.view.load('internados'); self.select()
        self.view.plan_departure('internados')
        self.view.planning_window.close()
        self.service.plan_discharge.assert_not_called()

    def test_invalid_planning_input_does_not_write_or_close_the_form(self):
        self.view.load('internados'); self.select()
        self.view.plan_departure('internados')
        window = self.view.planning_window
        window.date_var.set('2026-02-31 10:00')
        window.save()
        self.service.plan_discharge.assert_not_called()
        self.assertTrue(window.winfo_exists())

    def test_a_changed_connection_cannot_save_the_previous_form(self):
        self.view.load('internados'); self.select()
        self.view.plan_departure('internados')
        window = self.view.planning_window
        self.app.service = Mock(settings=SimpleNamespace(database='otra_base'))
        window.save()
        self.service.plan_discharge.assert_not_called()

    def test_stale_results_do_not_fill_the_grid(self):
        pending = []
        self.app._run = lambda _label, task, callback: pending.append((task(), callback))
        self.view.load('internados')
        self.app.service = Mock(settings=SimpleNamespace(database='otra_base'))
        pending[0][1](pending[0][0])
        self.assertEqual(self.view.patient_grid.rows, [])

    def test_readonly_session_can_read_but_cannot_schedule_or_confirm(self):
        self.app.read_only = True
        self.view.load('internados'); self.select()
        self.assertEqual(str(self.view.patients_page.open_button.cget('state')), 'normal')
        for button in (self.view.admit_button, self.view.patients_page.plan_button,
                       self.view.patients_page.discharge_button, self.view.patients_page.bed_button):
            self.assertEqual(str(button.cget('state')), 'disabled')
        self.view.plan_departure('internados')
        self.service.plan_discharge.assert_not_called()

    def test_legacy_database_is_readable_and_explains_that_planning_needs_update(self):
        self.service.hospitalization_overview.return_value = overview([stay()], available=False)
        self.view.load('internados'); self.select()
        self.assertIn('necesita actualizar', self.view.patients_page.summary_var.get())
        self.assertEqual(str(self.view.patients_page.plan_button.cget('state')), 'disabled')
        self.assertEqual(str(self.view.patients_page.open_button.cget('state')), 'normal')

    def test_confirming_discharge_carries_the_selected_stay_to_the_reviewed_operation(self):
        self.view.load('internados'); self.select()
        self.view.confirm_discharge('internados')
        self.app.goto_workflow.assert_called_once_with('alta_hospitalaria', initial={'hospitalizacion_id': 11})
        self.service.run_workflow.assert_not_called()

    def test_available_bed_can_be_chosen_with_the_previously_selected_patient(self):
        self.view.load('internados'); self.select()
        self.service.bed_overview.return_value = beds([dict(camilla_id=9, camilla='C-09',
            disponibilidad='DISPONIBLE', hospitalizacion_id=None, paciente_id=None)])
        self.view.load('camas'); self.select('camas')
        self.view.assign_bed('camas')
        self.app.goto_workflow.assert_called_once_with('asignar_camilla', initial={'hospitalizacion_id': 11, 'camilla_id': 9})

    def test_occupied_bed_prefills_its_patient_without_choosing_the_occupied_bed_as_destination(self):
        self.service.bed_overview.return_value = beds([dict(camilla_id=9, camilla='C-09',
            disponibilidad='OCUPADA', hospitalizacion_id=22, paciente_id=14)])
        self.view.load('camas'); self.select('camas')
        self.view.assign_bed('camas')
        self.app.goto_workflow.assert_called_once_with('asignar_camilla', initial={'hospitalizacion_id': 22})

    def test_pagination_and_search_are_sent_to_the_server(self):
        self.view.patients_page.search_var.set("  Andrea %_'  ")
        self.view.page('internados', 200)
        self.assertEqual(self.service.hospitalization_overview.call_args.kwargs['search'], "Andrea %_'")
        self.assertEqual(self.service.hospitalization_overview.call_args.kwargs['offset'], 200)
        self.view.clear_filters('internados')
        self.assertEqual(self.service.hospitalization_overview.call_args.kwargs['offset'], 0)
        self.assertEqual(self.service.hospitalization_overview.call_args.kwargs['search'], '')

    def test_newly_created_stay_can_be_selected_after_loading(self):
        self.view.focus_hospitalization(11)
        self.view.load('internados')
        self.assertEqual(self.view.patient_grid.selected()['hospitalizacion_id'], 11)

    def test_reset_clears_lists_filters_calendar_and_an_open_planning_window(self):
        self.view.load('internados'); self.select()
        self.view.plan_departure('internados')
        window = self.view.planning_window
        self.view.reset()
        self.assertFalse(window.winfo_exists())
        self.assertIsNone(self.view.planning_window)
        self.assertEqual(self.view.patient_grid.rows, [])
        self.assertEqual(self.view.calendar.counts, {})

    def test_six_week_calendar_and_actions_fit_a_compact_view(self):
        self.app.geometry('1020x440')
        self.app.deiconify()
        self.view.select_section('salidas')
        self.view.calendar.set_month(2026, 11)
        self.view.load('salidas')
        self.app.update()
        bottom = self.app.winfo_rooty() + self.app.winfo_height()
        for widget in (self.view.upcoming_page.plan_button, self.view.upcoming_page.next_button,
                       self.view.calendar.day_buttons[date(2026, 11, 30)], *self.view.upcoming_page.legend_labels):
            self.assertTrue(widget.winfo_ismapped())
            self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(), bottom)
        self.assertIn('Sin fecha', self.view.calendar.legend_var.get())


if __name__ == '__main__':
    main()
