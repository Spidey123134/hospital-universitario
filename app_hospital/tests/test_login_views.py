"""Formularios de sesión y cuentas con datos ficticios y servicios simulados."""
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital import admin_views
from app_hospital.admin_views import UserAccountsView, show_user_form
from app_hospital.login_views import show_login
from app_hospital.tests.test_admin_views import FakeApp
from app_hospital.main import GridTable
from app_hospital.db import ServiceError


class LoginAndAccountViewsTests(TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.addCleanup(self.app.destroy)
        self.app.service.can.return_value = True
        self.app.service.session = SimpleNamespace(user_id=99)
        self.app.service.user_account_options.return_value = {
            "personal": [(3, "Ana Soto | MEDICO")],
            "emails": {3: "ana@example.test"},
            "roles": [(1, "ADMINISTRACION", "Administración completa"), (2, "MEDICO", "Atención médica")],
        }
        self.app.service.user_directory.return_value = {
            "columns": ["usuario_id", "nombre_usuario", "nombre_personal", "puesto", "roles", "activo"],
            "rows": [], "total": 0, "limit": 200, "offset": 0,
        }
        for name in ("showinfo", "showerror"):
            item = patch.object(admin_views.messagebox, name)
            item.start()
            self.addCleanup(item.stop)

    def test_login_keeps_the_exact_password_and_clears_the_form(self):
        session = SimpleNamespace(username="cuenta.qa")
        self.app.service.login.return_value = session
        success = Mock()
        window = show_login(self.app, self.app.service, success)
        window.username_var.set("cuenta.qa")
        window.password_var.set(" Una frase de prueba ")
        window.submit()
        self.app.service.login.assert_called_once_with("cuenta.qa", " Una frase de prueba ")
        self.assertEqual(window.password_var.get(), "")
        self.assertFalse(window.winfo_exists())
        success.assert_called_once_with(session)

    def test_failed_login_stays_open_without_echoing_the_password(self):
        self.app.service.login.side_effect = ServiceError("fallo de prueba")
        success = Mock()
        window = show_login(self.app, self.app.service, success)
        window.username_var.set("cuenta.qa")
        window.password_var.set("Clave ficticia de prueba")
        window.submit()
        self.assertTrue(window.winfo_exists())
        self.assertEqual(window.password_var.get(), "")
        self.assertNotIn("Clave ficticia de prueba", window.message_var.get())
        success.assert_not_called()

    def test_bootstrap_lists_people_and_passes_only_selected_values(self):
        self.app.service.bootstrap_options.return_value = [(3, "Ana Soto | ADMINISTRACION")]
        window = show_login(self.app, self.app.service, Mock(), bootstrap=True)
        self.assertEqual(window.person_var.get(), "Ana Soto | ADMINISTRACION")
        window.password_var.set("Frase de prueba inicial")
        window.confirmation_var.set("Frase de prueba inicial")
        window.email_var.set(" responsable@example.test ")
        window.submit()
        values = self.app.service.bootstrap_superuser.call_args.args[0]
        self.assertEqual(values["personal_id"], 3)
        self.assertEqual(values["username"], "superadmin")
        self.assertEqual(values["email"], "responsable@example.test")
        self.assertEqual(window.password_var.get(), "")
        self.assertEqual(window.confirmation_var.get(), "")

    def test_bootstrap_rejects_missing_or_malformed_email_before_saving(self):
        self.app.service.bootstrap_options.return_value = [(3, "Ana Soto | ADMINISTRACION")]
        window = show_login(self.app, self.app.service, Mock(), bootstrap=True)
        window.password_var.set("Frase de prueba inicial")
        window.confirmation_var.set("Frase de prueba inicial")
        for invalid in ("", "correo.sin.arroba", "nombre@", "nombre@dominio"):
            with self.subTest(email=invalid):
                window.email_var.set(invalid)
                window.submit()
                self.app.service.bootstrap_superuser.assert_not_called()
                self.assertIn("correo", window.message_var.get().lower())

    def test_login_explains_the_wait_after_too_many_attempts(self):
        self.app.service.login.side_effect = ServiceError("Demasiados intentos. Espera un minuto antes de volver a iniciar sesión.")
        window = show_login(self.app, self.app.service, Mock())
        window.username_var.set("cuenta.qa")
        window.password_var.set("Frase ficticia de prueba")
        window.submit()
        self.assertIn("Espera un minuto", window.message_var.get())
        self.assertEqual(window.password_var.get(), "")

    def test_cancel_login_does_not_authenticate_and_notifies_root(self):
        cancel = Mock()
        window = show_login(self.app, self.app.service, Mock(), on_cancel=cancel)
        window.password_var.set("Frase temporal de prueba")
        window.cancel()
        cancel.assert_called_once_with()
        self.app.service.login.assert_not_called()
        self.assertEqual(window.password_var.get(), "")

    def test_non_superuser_cannot_read_or_open_account_forms(self):
        self.app.service.can.return_value = False
        view = UserAccountsView(self.app, self.app, GridTable)
        view.set_connected(True)
        view.load()
        show_user_form(self.app)
        self.app.service.user_directory.assert_not_called()
        self.app.service.user_account_options.assert_not_called()
        self.app.service.create_user_account.assert_not_called()

    def fill_user(self):
        form = self.app.active_form
        form.username_var.set("cuenta.qa")
        form.personal_var.set(next(iter(form.staff_map)))
        form.email_var.set("ana@example.test")
        form.password_var.set("Frase ficticia de prueba")
        form.confirmation_var.set("Frase ficticia de prueba")
        form.role_vars[2].set(True)
        return form

    def test_account_form_requires_explicit_save_and_clears_passwords(self):
        show_user_form(self.app)
        form = self.fill_user()
        self.app.service.create_user_account.assert_not_called()
        form.save()
        values = self.app.service.create_user_account.call_args.args[0]
        self.assertEqual((values["personal_id"], values["roles"]), (3, [2]))
        self.assertNotIn("password", values)
        self.assertEqual(form.password_var.get(), "")
        self.assertEqual(form.confirmation_var.get(), "")

    def test_editing_without_password_preserves_it_and_updates_roles(self):
        row = {"usuario_id": 7, "nombre_usuario": "cuenta.qa", "nombre_personal": "Ana Soto", "email": "ana@example.test", "rol_ids": "2", "activo": 1}
        show_user_form(self.app, row)
        self.app.active_form.save()
        self.app.service.update_user_account.assert_called_once_with(7, [2], 1, password=None, email="ana@example.test")

    def test_own_password_change_requests_reauthentication_before_reload(self):
        self.app.reauthenticate_user = Mock()
        row = {"usuario_id": 99, "nombre_usuario": "superadmin", "nombre_personal": "Ana Soto", "email": "ana@example.test", "rol_ids": "1", "activo": 1}
        show_user_form(self.app, row)
        form = self.app.active_form
        form.password_var.set("Una nueva frase de prueba")
        form.confirmation_var.set("Una nueva frase de prueba")
        form.save()
        self.app.reauthenticate_user.assert_called_once_with()
        self.app.service.user_directory.assert_not_called()

    def test_cancelling_account_form_clears_passwords_without_any_write(self):
        show_user_form(self.app)
        form = self.fill_user()
        form.close()
        self.assertEqual(form.password_var.get(), "")
        self.app.service.create_user_account.assert_not_called()
        self.app.service.update_user_account.assert_not_called()


if __name__ == "__main__":
    main()
