"""Visibilidad, límites y flujos de contraseñas con Tk y servicios simulados."""
import tkinter as tk
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital.password_widgets import PasswordField, ACCOUNT_PASSWORD_MAX
from app_hospital import account_views, admin_views, login_views
from app_hospital.db import ServiceError
from app_hospital.tests.test_account_views import AccountApp


class PasswordWidgetTests(TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args)

    def field(self, **kwargs):
        field = PasswordField(self.root, **kwargs)
        field.pack()
        return field

    def test_masked_by_default_and_toggle_preserves_exact_text(self):
        field = self.field()
        secret = '  Clave con acento ñ y espacios  '
        field.variable.set(secret)
        self.assertEqual(field.entry.cget('show'), '*')
        self.assertEqual(field.toggle_button.cget('text'), 'Mostrar')
        field.toggle_button.invoke()
        self.assertEqual(field.entry.cget('show'), '')
        self.assertEqual(field.toggle_button.cget('text'), 'Ocultar')
        self.assertEqual(field.variable.get(), secret)
        field.toggle_button.invoke()
        self.assertEqual(field.entry.cget('show'), '*')
        self.assertEqual(field.variable.get(), secret)

    def test_visibility_is_local_to_each_field(self):
        first, second = self.field(), self.field()
        first.toggle_button.invoke()
        self.assertTrue(first.visible.get())
        self.assertFalse(second.visible.get())
        self.assertEqual(second.entry.cget('show'), '*')

    def test_account_accepts_128_and_rejects_additional_keystroke_without_truncating(self):
        field = self.field()
        field.entry.insert(0, 'x' * ACCOUNT_PASSWORD_MAX)
        field.entry.insert('end', 'y')
        self.assertEqual(field.entry.get(), 'x' * 128)
        field.entry.delete(0, 'end')
        field.entry.insert(0, 'Reemplazo')
        self.assertEqual(field.entry.get(), 'Reemplazo')

    def test_overlong_paste_is_rejected_whole_and_programmatic_value_is_not_trimmed(self):
        field = self.field()
        field.entry.insert(0, 'original')
        field.entry.insert('end', 'x' * 129)
        self.assertEqual(field.entry.get(), 'original')
        field.variable.set('x' * 129)
        self.assertEqual(field.variable.get(), 'x' * 129)
        self.assertEqual(field.entry.get(), 'x' * 129)

    def test_mysql_technical_password_has_no_application_128_limit(self):
        field = self.field(max_length=None)
        secret = 'SQL ' + 'x' * 256 + ' '
        field.entry.insert(0, secret)
        field.toggle_button.invoke()
        self.assertEqual(field.entry.get(), secret)

    def test_disabled_field_masks_and_disables_its_eye(self):
        field = self.field()
        field.toggle_button.invoke()
        field.configure(state='disabled')
        self.assertEqual(field.entry.cget('show'), '*')
        self.assertTrue(field.toggle_button.instate(('disabled',)))
        field.toggle_visibility()
        self.assertFalse(field.visible.get())
        field.configure(state='normal')
        field.toggle_button.invoke()
        self.assertTrue(field.visible.get())

    def test_destroying_field_and_resetting_visibility_has_no_tk_callback_error(self):
        field = self.field()
        field.toggle_button.invoke()
        field.destroy()
        field.hide()
        self.assertEqual(self.errors, [])


class PasswordFormTests(TestCase):
    def setUp(self):
        self.app = AccountApp()
        self.addCleanup(self.app.destroy)
        self.errors = []
        self.app.report_callback_exception = lambda *args: self.errors.append(args)
        for name in ('showinfo', 'showerror'):
            item = patch.object(account_views.messagebox, name)
            item.start()
            self.addCleanup(item.stop)

    def test_login_eye_does_not_authenticate_and_failed_submit_remasks(self):
        self.app.service.login.side_effect = ServiceError('Rechazo de prueba')
        window = login_views.show_login(self.app, self.app.service, Mock())
        field = window.password_fields['password']
        window.username_var.set('cuenta.qa')
        window.password_var.set(' Una frase exacta ')
        field.toggle_button.invoke()
        self.app.service.login.assert_not_called()
        window.submit()
        self.app.service.login.assert_called_once_with('cuenta.qa', ' Una frase exacta ')
        self.assertEqual(window.password_var.get(), '')
        self.assertEqual(field.entry.cget('show'), '*')
        self.assertEqual(self.errors, [])

    def test_bootstrap_has_two_independent_masked_fields(self):
        self.app.service.bootstrap_options.return_value = [(3, 'Persona QA')]
        window = login_views.show_login(self.app, self.app.service, Mock(), bootstrap=True)
        fields = window.password_fields
        self.assertEqual(set(fields), {'password', 'confirmation'})
        fields['password'].toggle_button.invoke()
        self.assertEqual(fields['confirmation'].entry.cget('show'), '*')
        window.cancel()
        self.assertEqual(self.errors, [])

    def test_registration_and_edit_share_eye_fields_and_blank_edit_keeps_password(self):
        row = {'usuario_id': 8, 'nombre_usuario': 'otra.cuenta', 'nombre_personal': 'Ana Soto',
               'email': 'ana@example.com', 'activo': 1, 'rol_ids': '2'}
        admin_views.show_user_form(self.app, row)
        form = self.app.active_form
        fields = form.password_fields
        self.assertEqual(set(fields), {'password', 'confirmation'})
        self.assertTrue(all(f.entry.cget('show') == '*' for f in fields.values()))
        fields['password'].toggle_button.invoke()
        self.assertEqual(fields['confirmation'].entry.cget('show'), '*')
        form.save()
        self.app.service.update_user_account.assert_called_once_with(8, [2], 1, password=None, email='ana@example.com')
        self.assertEqual(self.errors, [])

    def test_new_account_form_has_same_128_limit_and_local_eye(self):
        admin_views.show_user_form(self.app)
        fields = self.app.active_form.password_fields
        self.assertTrue(all(f.max_length == 128 for f in fields.values()))
        fields['password'].toggle_button.invoke()
        self.assertFalse(fields['confirmation'].visible.get())
        self.app.service.create_user_account.assert_not_called()

    def test_own_password_three_local_eyes_clear_without_callback_errors(self):
        account_views.show_change_password(self.app)
        form = self.app.active_form
        fields = form.password_fields
        self.assertEqual(set(fields), {'current_password', 'new_password', 'confirmation'})
        fields['new_password'].toggle_button.invoke()
        self.assertEqual(fields['current_password'].entry.cget('show'), '*')
        form.new_var.set('Nueva de prueba 20')
        form.close()
        self.assertEqual(form.new_var.get(), '')
        self.assertEqual(self.errors, [])

    def test_programmatic_129_character_password_is_rejected_by_login_not_silently_cut(self):
        window = login_views.show_login(self.app, self.app.service, Mock())
        window.username_var.set('cuenta.qa')
        window.password_var.set('x' * 129)
        window.submit()
        self.app.service.login.assert_not_called()
        self.assertIn('128', window.message_var.get())
        self.assertEqual(len(window.password_var.get()), 129)

    def test_mysql_connection_password_prefilled_by_launcher_stays_masked(self):
        from app_hospital.main import HospitalApp
        with patch.object(HospitalApp, '_read_config', return_value={}), patch.object(HospitalApp, '_save_config'):
            app = HospitalApp()
            app.withdraw()
            try:
                app.connection_vars['password'].set('t' * 256)
                field = next(entry for entry in app.connection_entries
                             if str(entry.cget('textvariable')) == str(app.connection_vars['password']))
                self.assertEqual(len(app._settings().password), 256)
                self.assertEqual(field.cget('show'), '*')
            finally:
                app.destroy()

    def test_three_eye_buttons_and_save_fit_minimum_password_window(self):
        self.app.attributes('-alpha', 0)
        self.app.deiconify()
        account_views.show_change_password(self.app)
        form = self.app.active_form
        window = self.app.active_form_window
        window.attributes('-alpha', 0)
        window.geometry('560x450+0+0')
        window.update()
        for control in (form.save_button, form.cancel_button,
                        *(f.toggle_button for f in form.password_fields.values())):
            self.assertTrue(control.winfo_ismapped())
            self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                 window.winfo_rootx() + window.winfo_width())
            self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                 window.winfo_rooty() + window.winfo_height())


if __name__ == '__main__':
    main()
