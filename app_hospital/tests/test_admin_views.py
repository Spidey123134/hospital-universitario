"""Administración con Tk y servicio simulado: altas claras y permisos intactos."""
from copy import deepcopy
import tkinter as tk
from tkinter import ttk
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital import main as ui
from app_hospital import admin_views
from app_hospital.admin_views import AdministrationView, show_doctor_form, show_record_chooser
from app_hospital.db import HospitalService, Settings
from app_hospital.doctor_registration import DOCTOR_COLUMNS
from app_hospital.tests.test_doctor_registration import doctor_metadata


class FakeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()
        self.busy = False
        self.read_only = False
        self.errors = []
        self.status = tk.StringVar()
        self.service = Mock()
        self.catalog = HospitalService(Settings()).tables()
        self.goto_table = Mock()
        self.new_record = Mock()
        self.export_grid = Mock()
        self._counts_dirty = False
        self.service.doctor_directory.return_value = {
            "columns": list(DOCTOR_COLUMNS), "rows": [{"medico_id": 8, "nombre_completo": "Ana Soto", "activo": 1}],
            "total": 1, "limit": 200, "offset": 0,
        }
        metadata = doctor_metadata()
        self.service.columns.side_effect = lambda table: deepcopy(metadata[table])
        self.service.reference_options.side_effect = lambda table, column, search="": [(2, "Medicina interna")] if table == "departamentos" else [(3, "Cardiología")]
        self.service.create_doctor.return_value = {"medico_id": 42}

    def _require_service(self):
        if self.service is None:
            raise ValueError("Primero abre el hospital.")
        return self.service

    def _error(self, message):
        self.errors.append(message)

    def _run(self, label, task, callback):
        return callback(task())


class AdministrationViewTests(TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.addCleanup(self.app.destroy)
        self.dialogs = []
        for name in ("showinfo", "showerror"):
            item = patch.object(admin_views.messagebox, name,
                                side_effect=lambda title, text, **_kwargs: self.dialogs.append((title, text)))
            item.start()
            self.addCleanup(item.stop)
        self.view = AdministrationView(self.app, self.app, ui.GridTable)
        self.app.admin_view = self.view
        self.view.set_connected(True)

    def test_directory_lists_all_doctors_without_requiring_a_name(self):
        self.view.load()
        self.app.service.doctor_directory.assert_called_once_with(search="", active=None, limit=200, offset=0)
        self.assertEqual(self.view.grid.rows[0]["nombre_completo"], "Ana Soto")
        self.assertIn("1 médicos", self.view.pagination_var.get())
        self.app.service.create_doctor.assert_not_called()

    def test_directory_shows_readable_columns_and_preserves_complete_rows(self):
        original = deepcopy(self.app.service.doctor_directory.return_value)
        self.view.load()
        self.assertEqual(tuple(self.view.grid.tree.cget("displaycolumns")),
                         ("nombre_completo", "cedula_profesional", "especialidades", "departamento", "activo"))
        self.assertEqual(self.view.grid.tree.column("nombre_completo", "width"), 260)
        self.assertTrue(self.view.grid.tree.column("nombre_completo", "stretch"))
        self.assertEqual(self.view.grid.columns, list(DOCTOR_COLUMNS))
        self.assertEqual(self.view.grid.rows, original["rows"])
        state_index = self.view.grid.columns.index("activo")
        self.assertEqual(self.view.grid.tree.item("0", "values")[state_index], "Activo")

    def test_search_and_state_filter_reset_pagination(self):
        self.view.offset = 400
        self.view.search_var.set("Cardiología")
        self.view.state_var.set("Inactivos")
        self.view.search()
        self.app.service.doctor_directory.assert_called_once_with(search="Cardiología", active=0, limit=200, offset=0)
        self.view.clear_filters()
        self.assertEqual(self.view.search_var.get(), "")
        self.assertEqual(self.view.state_var.get(), "Todos")

    def test_readonly_mode_preserves_directory_but_blocks_every_new_record_route(self):
        self.app.read_only = True
        self.view.set_busy(False)
        for button, writes in self.view.actions:
            self.assertEqual(str(button.cget("state")), "disabled" if writes or button.cget("text") == "Usuarios" else "normal")
        self.view.load()
        self.view.assign_specialty()
        show_doctor_form(self.app)
        show_record_chooser(self.app)
        self.app.service.columns.assert_not_called()
        self.app.service.create_doctor.assert_not_called()
        self.app.goto_table.assert_not_called()
        self.assertIn("Solo consulta", self.view.mode_var.get())
        self.assertTrue(self.app.errors)

    def test_busy_or_disconnected_view_never_loads_or_navigates(self):
        self.view.set_busy(True)
        self.view.load()
        self.view._open_table("personal")
        self.app.service.doctor_directory.assert_not_called()
        self.app.goto_table.assert_not_called()
        self.view.set_busy(False)
        self.view.set_connected(False)
        self.view.load()
        self.app.service.doctor_directory.assert_not_called()

    def test_chooser_hides_protected_tables_and_finds_unaccented_doctor_name(self):
        window = show_record_chooser(self.app)
        self.assertFalse(any("Roles" in text for text in window.choices.get(0, "end")))
        window.search_var.set("medicos")
        self.assertEqual(window.choices.size(), 1)
        with patch.object(admin_views, "show_doctor_form") as open_doctor:
            window.open_form()
        open_doctor.assert_called_once_with(self.app)
        self.app.service.create_doctor.assert_not_called()

    def test_chooser_opens_the_selected_generic_form_without_writing(self):
        window = show_record_chooser(self.app)
        window.search_var.set("departamentos")
        window.open_form()
        self.app.goto_table.assert_called_once_with("departamentos", after_load=self.app.new_record)
        self.app.service.create.assert_not_called()

    def fill_doctor(self):
        form = self.app.active_form
        for name, value in {"numero_empleado": "MED-042", "nombre": "Ana", "apellido_paterno": "Soto",
                            "cedula_profesional": "CED-042"}.items():
            form.controls[name].insert(0, value)
        form.controls["departamento_id"].current(0)
        return form

    def test_doctor_form_joins_required_information_and_saves_only_on_request(self):
        self.app._invalidate_activity_choices = Mock()
        show_doctor_form(self.app)
        form = self.fill_doctor()
        self.assertNotIn("puesto", form.controls)
        self.assertNotIn("activo", form.controls)
        self.assertIn("especialidad_id", form.controls)
        self.app.service.create_doctor.assert_not_called()
        form.save()
        values = self.app.service.create_doctor.call_args.args[0]
        self.assertEqual(values["departamento_id"], 2)
        self.assertEqual(values["cedula_profesional"], "CED-042")
        self.assertNotIn("especialidad_id", values)
        self.assertTrue(self.app._counts_dirty)
        self.app._invalidate_activity_choices.assert_called_once_with()
        self.assertIsNone(self.app.active_form_window)
        self.assertEqual(self.view.search_var.get(), "MED-042")

    def test_cancelling_doctor_form_does_not_create_staff_or_doctor(self):
        show_doctor_form(self.app)
        form = self.fill_doctor()
        form.close()
        self.app.service.create_doctor.assert_not_called()
        self.app.service.create.assert_not_called()

    def test_permissions_are_checked_again_when_saving_an_open_form(self):
        show_doctor_form(self.app)
        form = self.fill_doctor()
        self.app.read_only = True
        form.save()
        self.app.service.create_doctor.assert_not_called()
        self.assertTrue(self.app.active_form_window.winfo_exists())

    def test_stale_connection_cannot_save_the_previous_doctor_form(self):
        original = self.app.service
        show_doctor_form(self.app)
        form = self.fill_doctor()
        self.app.service = Mock()
        form.save()
        original.create_doctor.assert_not_called()
        self.app.service.create_doctor.assert_not_called()
        self.assertTrue(any("conexión" in error for error in self.app.errors))

    def test_directory_ignores_results_after_the_service_changes(self):
        pending = []
        original = self.app.service
        with patch.object(self.app, "_run", side_effect=lambda label, task, callback: pending.append(callback)):
            self.view.load()
        self.app.service = Mock()
        pending[0](original.doctor_directory.return_value)
        self.assertEqual(self.view.grid.rows, [])
        self.assertFalse(self.view.loaded)

    def test_directory_ignores_results_after_the_service_settings_change(self):
        pending = []
        self.app.service.settings = Settings()
        with patch.object(self.app, "_run", side_effect=lambda label, task, callback: pending.append(callback)):
            self.view.load()
        self.app.service.settings = Settings(port=3307)
        pending[0](self.app.service.doctor_directory.return_value)
        self.assertEqual(self.view.grid.rows, [])
        self.assertFalse(self.view.loaded)

    def test_small_application_viewport_keeps_directory_footer_visible(self):
        with patch.object(ui.HospitalApp, "_read_config", return_value={}), patch.object(ui.HospitalApp, "_save_config"):
            real_app = ui.HospitalApp()
        real_app.attributes("-alpha", 0)
        real_app.withdraw()
        self.addCleanup(real_app.destroy)
        real_app.geometry("1020x700+0+0")
        real_app.service = Mock()
        real_app.service.settings = real_app._settings()
        real_app._run = Mock()
        real_app.set_connection_visible(False)
        real_app._set_ui_busy(False)
        real_app.tabs.select(real_app.pages["Administración"])
        real_app.deiconify()
        real_app.update()
        view = real_app.admin_view
        for button in (view.export_button, view.prev_button, view.next_button):
            self.assertTrue(button.winfo_ismapped())
            self.assertGreater(button.winfo_height(), 1)
            self.assertGreater(button.winfo_width(), 1)
            self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                 real_app.winfo_rooty() + real_app.winfo_height())


if __name__ == "__main__":
    main()
