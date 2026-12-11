"""Navegación por tareas y permisos con servicio simulado, sin acceder a MySQL."""
from unittest import TestCase, main
from unittest.mock import Mock

from app_hospital.authentication import Session, can
from app_hospital.task_navigation import TASK_AREAS, TaskNavigationView
from app_hospital.tests.test_admin_views import FakeApp


class TaskNavigationTests(TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.addCleanup(self.app.destroy)
        self.app._allowed = Mock(return_value=True)
        for handler in ("goto_table", "new_patient", "new_doctor", "open_administration", "open_users",
                        "create_account", "open_patients", "open_billing", "open_clinical_activity", "open_agenda", "goto_workflow", "goto_report",
                        "register_record", "open_hospitalization", "open_pharmacy", "choose_new_record"):
            setattr(self.app, handler, Mock())
        self.app.tabs = Mock()
        self.app.pages = {"Registros": "consulta-avanzada"}
        self.view = TaskNavigationView(self.app, self.app)
        self.view.pack(fill="both", expand=True)
        self.view.set_connected(True)

    def area(self, label):
        self.view.area_var.set(label)
        self.view.select_area()

    def login_as(self, *roles):
        self.view.set_connected(False)
        self.app.service.require_login = True
        self.app.service.session = Session(1, "prueba.inicio", 1, frozenset(roles), "fixture")
        self.app._allowed.side_effect = lambda action, target=None: can(self.app.service, action, target)
        self.view.reset()
        self.view.set_connected(True)

    def test_only_relevant_tasks_are_shown_for_one_area(self):
        buttons_reference = self.view.action_buttons
        for area, tasks in TASK_AREAS.items():
            self.area(area)
            self.assertGreaterEqual(len(tasks), 1)
            self.assertLessEqual(len(tasks), 6)
            self.assertEqual(len(self.view.task_frame.winfo_children()), len(tasks))
            self.assertEqual(set(self.view.buttons_by_id), {task.key for task in tasks} | {"other_records", "advanced_records"})
            self.assertIs(self.view.action_buttons, buttons_reference)
        self.app.service.create.assert_not_called()

    def test_patient_buttons_route_to_reading_and_one_explicit_form(self):
        self.view.buttons_by_id["patients"].invoke()
        self.app.open_patients.assert_called_once_with()
        self.view.buttons_by_id["new_patient"].invoke()
        self.app.new_patient.assert_called_once_with()
        self.view.buttons_by_id["patient_contact"].invoke()
        self.app.register_record.assert_called_once_with("contactos_emergencia")
        self.app.service.create.assert_not_called()

    def test_hospitalization_has_direct_routes_without_choosing_tables(self):
        self.area("Hospitalización")
        for key, kind in (("inpatients", "internados"), ("discharges", "salidas"), ("beds", "camas")):
            self.view.buttons_by_id[key].invoke()
            self.app.open_hospitalization.assert_called_with(kind)
        self.view.buttons_by_id["discharge"].invoke()
        self.app.goto_workflow.assert_called_once_with("alta_hospitalaria")

    def test_appointments_open_the_complete_agenda(self):
        self.area("Atención")
        self.view.buttons_by_id["appointments"].invoke()
        self.app.open_agenda.assert_called_once_with(clear=True)
        self.view.buttons_by_id["consultations"].invoke()
        self.app.open_clinical_activity.assert_called_once_with()

    def test_permissions_hide_unavailable_actions_and_block_direct_invocation(self):
        self.app._allowed.side_effect = lambda action, target=None: action == "read"
        self.view.load()
        self.assertEqual(str(self.view.buttons_by_id["patients"].cget("state")), "normal")
        self.assertNotIn("new_patient", self.view.buttons_by_id)
        self.assertNotIn("other_records", self.view.buttons_by_id)
        self.view.invoke("new_patient")
        self.app.new_patient.assert_not_called()

    def test_users_task_requires_the_users_permission_even_if_invoked_directly(self):
        self.area("Administración")
        self.app._allowed.side_effect = lambda action, target=None: action != "users"
        self.view.load()
        self.assertNotIn("create_account", self.view.buttons_by_id)
        self.view.invoke("users")
        self.view.invoke("create_account")
        self.app.open_users.assert_not_called()
        self.app.create_account.assert_not_called()
        self.assertIn("superusuario", self.view.status_var.get())

    def test_readonly_connection_keeps_reading_but_blocks_writes(self):
        self.app.read_only = True
        self.view.load()
        self.assertTrue(self.view.tasks)
        self.assertTrue(all(not task.writes for task in self.view.tasks))
        self.assertNotIn("other_records", self.view.buttons_by_id)
        self.assertIn("solo consulta", self.view.status_var.get())
        self.view.invoke("new_patient")
        self.app.new_patient.assert_not_called()

    def test_busy_and_disconnected_invocations_do_not_navigate(self):
        self.view.set_busy(True)
        self.view.invoke("patients")
        self.app.open_patients.assert_not_called()
        self.view.area_var.set("Farmacia")
        self.view.select_area()
        self.assertEqual(self.view.area_var.get(), "Pacientes")
        self.view.set_busy(False)
        self.view.set_connected(False)
        self.view.invoke("patients")
        self.app.open_patients.assert_not_called()
        self.assertFalse(self.view.buttons_by_id)
        self.assertEqual(self.view.area_var.get(), "")

    def test_default_area_and_tasks_follow_the_signed_in_role(self):
        for role, area, task in (
            ("ADMINISTRACION", "Administración", "create_account"),
            ("RECEPCION", "Pacientes", "new_patient"),
            ("MEDICO", "Atención", "new_consultation"),
            ("FARMACIA", "Farmacia", "dispense"),
            ("LABORATORIO", "Estudios y laboratorio", "study_catalog"),
            ("ENFERMERIA", "Enfermería", "nursing_note"),
        ):
            with self.subTest(role=role):
                self.login_as(role)
                self.assertEqual(self.view.area_var.get(), area)
                self.assertIn(task, self.view.buttons_by_id)
                self.assertEqual("Administración" in self.view.area_picker.cget("values"), role == "ADMINISTRACION")

    def test_combined_roles_show_the_union_without_sharing_other_profiles_tasks(self):
        self.login_as("FARMACIA", "LABORATORIO")
        self.assertCountEqual(self.view.area_picker.cget("values"), ("Farmacia", "Estudios y laboratorio"))
        self.area("Farmacia")
        self.assertIn("dispense", self.view.buttons_by_id)
        self.area("Administración")
        self.assertEqual(self.view.area_var.get(), "Farmacia")
        self.area("Estudios y laboratorio")
        self.view.buttons_by_id["study_catalog"].invoke()
        self.app.goto_table.assert_called_once_with("procedimientos")
        self.view.buttons_by_id["new_study"].invoke()
        self.app.register_record.assert_called_once_with("procedimientos")

    def test_reception_can_assign_beds_from_hospitalization(self):
        self.login_as("RECEPCION")
        self.assertNotIn("Enfermería", self.view.area_picker.cget("values"))
        self.area("Hospitalización")
        self.view.buttons_by_id["bed_assignment"].invoke()
        self.app.goto_workflow.assert_called_once_with("asignar_camilla")

    def test_pharmacy_has_direct_recipe_access_in_read_only_mode(self):
        self.login_as("FARMACIA")
        self.app.read_only = True
        self.view.load()
        self.view.buttons_by_id["pharmacy_recipes"].invoke()
        self.app.open_pharmacy.assert_called_once_with()
        self.assertNotIn("dispense", self.view.buttons_by_id)

    def test_other_records_and_advanced_consultation_remain_accessible(self):
        self.view.other_button.invoke()
        self.app.choose_new_record.assert_called_once_with()
        self.view.advanced_button.invoke()
        self.app.tabs.select.assert_called_once_with("consulta-avanzada")

    def test_loading_and_resetting_navigation_never_reads_the_database(self):
        self.area("Cobros")
        self.view.load()
        self.view.reset()
        self.assertEqual(self.view.area_var.get(), "Pacientes")
        self.app.service.counts.assert_not_called()
        self.app.service.browse.assert_not_called()
        self.app.service.create.assert_not_called()

    def test_contextual_actions_and_advanced_link_fit_a_compact_viewport(self):
        self.app.attributes("-alpha", 0)
        self.app.geometry("1020x350+0+0")
        self.app.read_only = True
        self.view.load()
        self.app.deiconify()
        for area in TASK_AREAS:
            self.area(area)
            self.app.update()
            for button, _writes in self.view.action_buttons:
                self.assertTrue(button.winfo_ismapped(), area)
                self.assertGreater(button.winfo_height(), 1)
                self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                     self.app.winfo_rooty() + self.app.winfo_height(), area)


if __name__ == "__main__":
    main()
