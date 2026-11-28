"""La app exige sesión antes de cargar datos y limpia la pantalla al salir."""
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital import main as ui


class AppLoginTests(TestCase):
    def setUp(self):
        self.errors=[]
        self.patches=[patch.object(ui.HospitalApp,'_read_config',return_value={}),
                      patch.object(ui.HospitalApp,'_save_config'),
                      patch.object(ui.messagebox,'showerror',side_effect=lambda _title,text,**_kw:self.errors.append(text))]
        for item in self.patches:
            item.start(); self.addCleanup(item.stop)
        self.app=ui.HospitalApp(); self.app.withdraw(); self.addCleanup(self.app.destroy)
        self.service=Mock()
        self.service.settings=self.app._settings()
        self.service.require_login=True; self.service.session=None
        self.service.validate_schema.return_value={'read_only':False}
        self.service.bootstrap_required.return_value=False
        self.service.tables.return_value=[{'name':'pacientes','module':'Pacientes','label':'Pacientes',
            'can_create':True,'can_update':True,'note':''}]
        self.service.counts.return_value={'pacientes':2}
        self.service.workflows.return_value=[]; self.service.list_reports.return_value=[]
        self.service.browse.return_value={'columns':['paciente_id','nombre'],'rows':[{'paciente_id':2,'nombre':'Ana'}],
            'total':1,'limit':200,'offset':0}
        self.service.columns.return_value=[]
        def allowed(action,target=None):
            session=self.service.session
            return session is not None and ('ADMINISTRACION' in session.roles or action=='read'
                or action=='create' and target=='pacientes')
        self.service.can.side_effect=allowed
        self.service.logout.side_effect=lambda:setattr(self.service,'session',None)
        self.constructor=patch.object(ui,'HospitalService',return_value=self.service)
        self.dialog=patch('app_hospital.login_views.show_login')
        self.construct=self.constructor.start(); self.addCleanup(self.constructor.stop)
        self.show=self.dialog.start(); self.addCleanup(self.dialog.stop)
        self.runner=patch.object(self.app,'_run',side_effect=lambda _label,task,callback:callback(task()))
        self.runner.start(); self.addCleanup(self.runner.stop)

    def finish_login(self,roles=('ADMINISTRACION',)):
        session=SimpleNamespace(user_id=1,username='cuenta.prueba',roles=frozenset(roles))
        self.service.session=session
        self.show.call_args.args[2](session)

    def test_connection_does_not_load_clinical_data_before_login(self):
        self.app.open_hospital()
        self.construct.assert_called_once_with(self.service.settings,require_login=True)
        self.assertIsNone(self.app.service)
        self.service.counts.assert_not_called(); self.service.browse.assert_not_called()
        self.assertEqual(self.app.record_grid.rows,[])

    def test_first_start_asks_to_create_a_superuser(self):
        self.service.bootstrap_required.return_value=True
        self.app.open_hospital()
        self.assertTrue(self.show.call_args.kwargs['bootstrap'])
        self.service.counts.assert_not_called()

    def test_successful_login_loads_the_hospital_and_identifies_the_superuser(self):
        self.app.open_hospital(); self.finish_login()
        self.assertIs(self.app.service,self.service)
        self.service.counts.assert_called_once()
        self.assertIn('cuenta.prueba',self.app.access_mode.get())
        self.assertIn('Superusuario',self.app.access_mode.get())

    def test_cancel_keeps_records_hidden(self):
        self.app.open_hospital()
        self.show.call_args.kwargs['on_cancel']()
        self.assertIsNone(self.app.service)
        self.service.counts.assert_not_called(); self.service.create.assert_not_called()

    def test_password_button_requires_login_and_is_available_to_reception(self):
        self.assertEqual(str(self.app.password_button.cget('state')), 'disabled')
        self.app.open_hospital(); self.finish_login(('RECEPCION',))
        self.assertEqual(str(self.app.password_button.cget('state')), 'normal')
        with patch('app_hospital.account_views.show_change_password') as show:
            self.app.password_button.invoke()
            show.assert_called_once_with(self.app)
        self.app.toggle_session()
        self.assertEqual(str(self.app.password_button.cget('state')), 'disabled')

    def test_password_button_blocks_readonly_connections_and_busy_operations(self):
        self.app.open_hospital(); self.finish_login()
        self.app._set_ui_busy(True)
        self.assertEqual(str(self.app.password_button.cget('state')), 'disabled')
        self.app._set_ui_busy(False)
        self.assertEqual(str(self.app.password_button.cget('state')), 'normal')
        self.app.read_only = True
        self.app._set_ui_busy(False)
        self.assertEqual(str(self.app.password_button.cget('state')), 'disabled')

    def test_logout_clears_data_without_deleting_database_records(self):
        self.app.open_hospital(); self.finish_login()
        self.assertTrue(self.app.record_grid.rows)
        self.app.toggle_session()
        self.assertIsNone(self.app.service)
        self.assertEqual(self.app.record_grid.rows,[])
        self.assertEqual(self.app.admin_view.grid.rows,[])
        self.assertEqual(self.app.user_view.grid.rows,[])
        self.assertEqual(self.app.catalog,[])
        self.service.create.assert_not_called(); self.service.update.assert_not_called()

    def test_reception_session_does_not_enable_doctor_or_account_management(self):
        self.app.open_hospital(); self.finish_login(('RECEPCION',))
        self.app.task_navigation.area_var.set('Equipo médico'); self.app.task_navigation.select_area()
        self.assertIn('doctors',self.app.task_navigation.buttons_by_id)
        self.assertNotIn('new_doctor',self.app.task_navigation.buttons_by_id)
        self.assertNotIn('Administración',self.app.task_navigation.area_picker.cget('values'))
        self.assertEqual(str(self.app.administration_tabs.tab(self.app.users_page,'state')),'disabled')
        self.app.open_users()
        self.service.user_directory.assert_not_called()

    def test_superuser_home_opens_the_existing_account_form(self):
        self.app.open_hospital(); self.finish_login()
        self.assertEqual(self.app.task_navigation.area_var.get(),'Administración')
        with patch('app_hospital.admin_views.show_user_form') as show:
            self.app.task_navigation.buttons_by_id['create_account'].invoke()
            show.assert_called_once_with(self.app)
        self.service.create_user_account.assert_not_called()

    def test_login_result_for_an_old_connection_never_loads_records(self):
        self.app.open_hospital()
        self.app.connection_vars['database'].set('otra_base')
        self.finish_login()
        self.assertIsNone(self.app.service)
        self.service.counts.assert_not_called()

    def test_logout_closes_every_detail_window_and_discards_previous_filters(self):
        self.app.open_hospital(); self.finish_login()
        first=ui.tk.Toplevel(self.app); first.withdraw()
        second=ui.tk.Toplevel(self.app); second.withdraw()
        self.app.details_window=second
        self.app.search.set('Paciente anterior'); self.app.report_search.set('Informe anterior')
        self.app.workflow_search.set('Acción anterior')
        self.app.toggle_session()
        self.assertFalse(first.winfo_exists()); self.assertFalse(second.winfo_exists())
        self.assertEqual(self.app.search.get(),''); self.assertEqual(self.app.report_search.get(),'')
        self.assertEqual(self.app.workflow_search.get(),''); self.assertEqual(self.app.offset,0)


if __name__=='__main__':
    main()
