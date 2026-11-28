"""Formularios de cuentas con Tk, sin credenciales ni conexiones reales."""
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital import account_views, admin_views
from app_hospital.db import ServiceError, Settings


class AccountApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()
        self.busy = self.read_only = False
        self.errors = []
        self.service = Mock()
        self.service.settings = Settings()
        self.service.session = SimpleNamespace(user_id=1, username="cuenta.qa")
        self.service.can.return_value = True
        self.service.user_account_options.return_value = {
            "personal": [(3, "Ana Soto | MED-003"), (4, "Luis Pérez | MED-004")],
            "emails": {3: "ana@example.com", 4: None},
            "roles": [(1, "ADMINISTRACION", "Administra cuentas"), (2, "MEDICO", "Atención médica")],
        }
        self.reauthenticate_user = Mock()

    def _require_service(self):
        if self.service is None:
            raise ValueError("Primero abre el hospital.")
        return self.service

    def _error(self, message):
        self.errors.append(message)

    def _run(self, label, task, callback):
        return callback(task())


class AccountFormsTests(TestCase):
    def setUp(self):
        self.app = AccountApp()
        self.addCleanup(self.app.destroy)
        self.dialogs = []
        for name in ("showinfo", "showerror"):
            item = patch.object(account_views.messagebox, name,
                                side_effect=lambda title, text, **kwargs: self.dialogs.append((title, text)))
            item.start()
            self.addCleanup(item.stop)

    def open_user(self, row=None):
        admin_views.show_user_form(self.app, row)
        return self.app.active_form

    def fill_user(self):
        form = self.open_user()
        form.personal_var.set("Ana Soto | MED-003")
        form.personal_picker.event_generate("<<ComboboxSelected>>")
        form.username_var.set("cuenta.nueva")
        form.password_var.set("Prueba de cuenta 19")
        form.confirmation_var.set("Prueba de cuenta 19")
        form.role_vars[2].set(True)
        return form

    def fill_password(self):
        account_views.show_change_password(self.app)
        form = self.app.active_form
        form.current_var.set("Clave anterior 19")
        form.new_var.set("Clave renovada 20")
        form.confirmation_var.set("Clave renovada 20")
        return form

    def test_person_selection_prefills_contact_and_clears_previous_contact(self):
        form = self.fill_user()
        self.assertEqual(form.email_var.get(), "ana@example.com")
        form.personal_var.set("Luis Pérez | MED-004")
        form.personal_picker.event_generate("<<ComboboxSelected>>")
        self.assertEqual(form.email_var.get(), "")
        self.app.service.create_user_account.assert_not_called()

    def test_missing_or_malformed_email_blocks_new_user_without_writing(self):
        form = self.fill_user()
        for value in ("", "nombre", "nombre@", "@dominio.com", "nombre@dominio", "a b@dominio.com", "a@@dominio.com",
                      "ana@example.mx", "ana@example.org", "ana@example.com.mx"):
            with self.subTest(value=value):
                form.email_var.set(value)
                form.save()
                self.app.service.create_user_account.assert_not_called()
        self.assertTrue(self.dialogs)

    def test_new_user_saves_trimmed_valid_email_and_clears_password_fields(self):
        form = self.fill_user()
        form.email_var.set("  ana.soto+prueba@example.com  ")
        form.save()
        values = self.app.service.create_user_account.call_args.args[0]
        self.assertEqual(values["email"], "ana.soto+prueba@example.com")
        self.assertEqual(values["personal_id"], 3)
        self.assertEqual(values["roles"], [2])
        self.assertEqual(form.password_var.get(), "")
        self.assertEqual(form.confirmation_var.get(), "")
        self.assertIsNone(self.app.active_form_window)

    def test_managing_existing_user_prefills_email_and_keeps_password_when_blank(self):
        row = {"usuario_id": 8, "nombre_usuario": "otra.cuenta", "nombre_personal": "Ana Soto",
               "email": "ana@example.com", "activo": 1, "rol_ids": "2"}
        form = self.open_user(row)
        self.assertEqual(form.email_var.get(), "ana@example.com")
        form.email_var.set("ana.nueva@example.com")
        form.save()
        self.app.service.update_user_account.assert_called_once_with(
            8, [2], 1, password=None, email="ana.nueva@example.com")
        self.app.reauthenticate_user.assert_not_called()

    def test_readonly_or_nonadmin_cannot_open_new_user_form(self):
        for readonly, allowed in ((True, True), (False, False)):
            self.app.read_only = readonly
            self.app.service.can.return_value = allowed
            admin_views.show_user_form(self.app)
            self.app.service.user_account_options.assert_not_called()
        self.assertEqual(len(self.app.errors), 2)

    def test_password_form_is_available_without_user_admin_permission_and_masked(self):
        self.app.service.can.return_value = False
        form = self.fill_password()
        self.app.service.can.assert_not_called()
        self.assertTrue(all(entry.cget("show") == "*" for entry in form.controls.values()))
        self.app.service.change_own_password.assert_not_called()

    def test_password_form_keeps_another_unsaved_form(self):
        previous = tk.Toplevel(self.app)
        self.app.active_form_window = previous
        self.app.active_form = ttk.Frame(previous)
        result = account_views.show_change_password(self.app)
        self.assertIs(result, previous)
        self.assertIs(self.app.active_form_window, previous)
        self.assertTrue(previous.winfo_exists())
        self.app.service.change_own_password.assert_not_called()
        self.assertIn("Guarda o cierra", self.dialogs[-1][1])

    def test_password_validation_blocks_blank_mismatch_short_and_unchanged_values(self):
        form = self.fill_password()
        for current, new, repeat in (("", "Clave renovada 20", "Clave renovada 20"),
                                      ("Clave anterior 19", "corta", "corta"),
                                      ("Clave anterior 19", "Clave renovada 20", "Otra confirmación"),
                                      ("Clave anterior 19", "Clave anterior 19", "Clave anterior 19"),
                                      ("Clave anterior 19", "x" * 129, "x" * 129)):
            with self.subTest(case=len(new)):
                form.current_var.set(current); form.new_var.set(new); form.confirmation_var.set(repeat)
                form.save()
                self.app.service.change_own_password.assert_not_called()
                self.assertTrue(form.message_var.get())

    def test_password_save_calls_only_self_service_and_reauthenticates_after_success(self):
        service = self.app.service
        form = self.fill_password()
        service.change_own_password.side_effect = lambda *_: setattr(service, "session", None)
        form.save()
        service.change_own_password.assert_called_once_with("Clave anterior 19", "Clave renovada 20")
        self.app.reauthenticate_user.assert_called_once_with()
        self.assertIsNone(self.app.active_form_window)
        self.assertEqual((form.current_var.get(), form.new_var.get(), form.confirmation_var.get()), ("", "", ""))

    def test_wrong_current_password_keeps_form_and_clears_secrets(self):
        form = self.fill_password()
        self.app.service.change_own_password.side_effect = ServiceError("La contraseña actual no coincide.")
        form.save()
        self.assertEqual(form.message_var.get(), "La contraseña actual no coincide.")
        self.assertTrue(self.app.active_form_window.winfo_exists())
        self.assertEqual((form.current_var.get(), form.new_var.get(), form.confirmation_var.get()), ("", "", ""))
        self.app.reauthenticate_user.assert_not_called()

    def test_equivalent_refreshed_session_allows_retry_after_wrong_current_password(self):
        form = self.fill_password()
        service = self.app.service
        original_session = service.session
        def wrong_password(*_args):
            service.session = SimpleNamespace(**vars(original_session))
            raise ServiceError("La contraseña actual no coincide.")
        service.change_own_password.side_effect = wrong_password
        form.save()
        self.assertIsNot(service.session, original_session)
        self.assertEqual(service.session, original_session)
        form.current_var.set("Clave anterior corregida 21")
        form.new_var.set("Clave renovada 20")
        form.confirmation_var.set("Clave renovada 20")
        service.change_own_password.side_effect = lambda *_args: setattr(service, "session", None)
        form.save()
        self.assertEqual(service.change_own_password.call_count, 2)
        self.app.reauthenticate_user.assert_called_once_with()

    def test_cancel_password_form_clears_all_secrets_without_writing(self):
        form = self.fill_password()
        form.close()
        self.assertEqual((form.current_var.get(), form.new_var.get(), form.confirmation_var.get()), ("", "", ""))
        self.assertIsNone(self.app.active_form_window)
        self.app.service.change_own_password.assert_not_called()

    def test_password_form_cannot_save_after_session_or_connection_changes(self):
        form = self.fill_password()
        original = self.app.service
        original.session = SimpleNamespace(user_id=2, username="otra.cuenta")
        form.save()
        original.change_own_password.assert_not_called()
        self.assertIn("sesión cambió", form.message_var.get())
        self.app.service = Mock()
        form.save()
        original.change_own_password.assert_not_called()
        self.app.service.change_own_password.assert_not_called()
        self.assertIn("conexión cambió", form.message_var.get())

    def test_no_session_or_readonly_connection_cannot_open_password_form(self):
        self.app.service.session = None
        account_views.show_change_password(self.app)
        self.assertIn("Inicia sesión", self.app.errors[-1])
        self.app.service.session = SimpleNamespace(user_id=1, username="cuenta.qa")
        self.app.read_only = True
        account_views.show_change_password(self.app)
        self.assertIn("permite consultar", self.app.errors[-1])
        self.app.service.change_own_password.assert_not_called()

    def test_password_form_save_and_cancel_remain_visible_at_minimum_size(self):
        self.app.attributes("-alpha", 0)
        self.app.deiconify()
        form = self.fill_password()
        window = self.app.active_form_window
        window.attributes("-alpha", 0)
        window.geometry("560x450+0+0")
        window.update()
        for control in (form.save_button, form.cancel_button, *form.controls.values()):
            self.assertTrue(control.winfo_ismapped())
            self.assertGreater(control.winfo_width(), 5)
            self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                 window.winfo_rootx() + window.winfo_width())
            self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                 window.winfo_rooty() + window.winfo_height())

    def test_user_form_cannot_save_after_connection_settings_change(self):
        form = self.fill_user()
        self.app.service.settings = Settings(port=3307)
        form.save()
        self.app.service.create_user_account.assert_not_called()
        self.assertIn("conexión cambió", self.app.errors[-1])


if __name__ == "__main__":
    main()
