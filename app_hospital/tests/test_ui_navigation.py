"""Recorridos de navegación con ventanas reales y un servicio simulado.

No abre MySQL ni lee contraseñas. Comprueba selección, permisos y contexto de
paciente sin enviar escrituras. La instalación y el recorrido con servidor se
comprueban por separado en gui_smoke.py sobre bases UUID propias.
"""
from __future__ import annotations

from datetime import date
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital import main as ui
from app_hospital.catalog import WORKFLOWS
from app_hospital.patient_views import SECTION_LABELS, show_patient_record
from app_hospital.read_models import APPOINTMENT_COLUMNS, APPOINTMENT_STATES


class NavigationTests(TestCase):
    def setUp(self):
        self.dialogs=[]
        self.patches=[
            patch.object(ui.HospitalApp,'_read_config',return_value={}),
            patch.object(ui.HospitalApp,'_save_config'),
            patch.object(ui.messagebox,'showerror',side_effect=lambda title,text,**kw:self.dialogs.append(('error',text))),
            patch.object(ui.messagebox,'showinfo',side_effect=lambda title,text,**kw:self.dialogs.append(('info',text))),
            patch.object(ui.messagebox,'showwarning',side_effect=lambda title,text,**kw:self.dialogs.append(('warning',text))),
        ]
        for item in self.patches:
            item.start();self.addCleanup(item.stop)
        self.app=ui.HospitalApp();self.app.withdraw();self.addCleanup(self.app.destroy)
        self.service=Mock();self.service.settings=self.app._settings()
        self.rows=[
            {'paciente_id':12,'expediente_clinico':'EXP-0012','nombre':'Lucía','apellido_paterno':'Campos',
             'apellido_materno':'Ríos','fecha_nacimiento':date(2001,5,12),'telefono':'5512345678',
             'email':'lucia.campos@example.com','domicilio':'Calle Fresno 12','activo':1},
            {'paciente_id':3,'expediente_clinico':'EXP-0003','nombre':'Andrés','apellido_paterno':'Soto',
             'apellido_materno':'León','fecha_nacimiento':date(1998,8,3),'telefono':'5587654321',
             'email':'andres.soto@example.com','domicilio':'Calle Cedros 3','activo':1},
        ]
        self.columns=list(self.rows[0])
        self.service.browse.return_value={'columns':self.columns,'rows':self.rows,'total':2,'limit':200,'offset':0}
        self.service.columns.return_value=[{'name':'nombre','label':'Nombre','data_type':'varchar',
             'column_type':'varchar(100)','nullable':False,'default':None,'enum_values':[],
             'editable_create':True,'editable_update':True,'primary':False}]
        self.service.appointments_for_day.return_value={
            'date':date(2026,10,10),'columns':list(APPOINTMENT_COLUMNS),'rows':[],
            'counts':dict.fromkeys(APPOINTMENT_STATES,0),'total':0,'limit':200,'offset':0}
        self.app.catalog=[{'name':'pacientes','label':'Pacientes','module':'Pacientes','can_create':True,'can_update':True}]
        self.app.current_table='pacientes'
        self.app.service=self.service
        self.run_patch=patch.object(self.app,'_run',side_effect=lambda label,task,callback:callback(task()))
        self.run_patch.start();self.addCleanup(self.run_patch.stop)
        self.app.load_records();self.app._set_ui_busy(False)

    def select(self,index=0):
        self.app.record_grid.tree.selection_set(str(index))
        self.app._update_patient_actions()

    def payload(self):
        sections={name:{'columns':[],'rows':[],'total':0,'limit':50,'truncated':False}
                  for name in SECTION_LABELS}
        sections['alergias']={'columns':['sustancia','reaccion'],
            'rows':[{'sustancia':'Penicilina','reaccion':'Erupción cutánea'}],
            'total':1,'limit':50,'truncated':False}
        return {'patient':dict(self.rows[0]),'sections':sections,'summary':{}}

    def test_six_pages_include_agenda_without_requiring_sql_input(self):
        self.assertEqual(len(self.app.tabs.tabs()),6)
        self.assertEqual(set(self.app.pages),{'Inicio','Registros','Agenda','Operaciones','Consultas','Guía'})

    def test_connection_panel_can_fold_without_changing_settings(self):
        settings=self.app._settings()
        self.app.set_connection_visible(False)
        self.assertFalse(self.app._connection_visible)
        self.app.toggle_connection()
        self.assertTrue(self.app._connection_visible)
        self.assertEqual(self.app._settings(),settings)

    def test_compact_patients_keep_full_rows_and_human_names(self):
        grid=self.app.record_grid
        self.assertEqual(tuple(grid.tree.cget('displaycolumns')),
                         ('expediente_clinico','nombre','fecha_nacimiento','telefono','activo'))
        self.assertEqual(grid.rows[0]['nombre'],'Lucía')
        self.assertEqual(grid.rows[0]['domicilio'],'Calle Fresno 12')
        values=grid.tree.item('0','values')
        self.assertEqual(values[grid.columns.index('nombre')],'Lucía Campos Ríos')
        self.assertEqual(values[grid.columns.index('activo')],'Activo')

    def test_showing_all_columns_preserves_hidden_values(self):
        before=[dict(row) for row in self.app.record_grid.rows]
        self.app.all_columns_button.invoke()
        self.assertEqual(tuple(self.app.record_grid.tree.cget('displaycolumns')),tuple(self.columns))
        self.app.all_columns_button.invoke()
        self.assertEqual(self.app.record_grid.rows,before)

    def test_sorting_preserves_the_same_record_for_following_actions(self):
        self.select(0)
        selected=self.app.record_grid.selected()
        self.app.record_grid.sort_by('paciente_id')
        self.assertEqual([r['paciente_id'] for r in self.app.record_grid.rows],[3,12])
        self.assertIs(self.app.record_grid.selected(),selected)
        self.app.record_grid.sort_by('paciente_id')
        self.assertEqual([r['paciente_id'] for r in self.app.record_grid.rows],[12,3])
        self.assertIs(self.app.record_grid.selected(),selected)

    def test_home_new_patient_opens_a_form_without_saving(self):
        self.app.new_patient()
        self.assertTrue(self.app.active_form_window.winfo_exists())
        self.assertIn('nombre',self.app.active_form.controls)
        self.service.create.assert_not_called()
        self.service.update.assert_not_called()
        self.app.active_form.close()

    def test_patient_appointment_shortcut_passes_the_selected_identifier(self):
        self.select(1)
        with patch.object(self.app,'goto_workflow') as go:
            self.app.schedule_selected_patient()
        go.assert_called_once_with('agendar_cita',initial={'paciente_id':3})

    def test_inactive_patient_allows_reading_but_blocks_new_appointment(self):
        self.app.record_grid.rows[0]['activo']=0
        self.select(0)
        self.assertEqual(str(self.app.patient_record_button.cget('state')),'normal')
        self.assertEqual(str(self.app.patient_appointment_button.cget('state')),'disabled')
        with patch.object(self.app,'goto_workflow') as go:
            self.app.schedule_selected_patient()
        go.assert_not_called()
        self.assertTrue(any('inactivo' in text for _kind,text in self.dialogs))

    def test_readonly_mode_keeps_reading_actions_and_disables_writes(self):
        self.select(0)
        self.app.read_only=True;self.app._set_ui_busy(False)
        self.assertEqual(str(self.app.patient_record_button.cget('state')),'normal')
        self.assertEqual(str(self.app.patient_appointment_button.cget('state')),'disabled')
        self.assertEqual(str(self.app.agenda_view.load_button.cget('state')),'normal')
        self.assertEqual(str(self.app.agenda_view.new_button.cget('state')),'disabled')
        self.assertTrue(all(str(button.cget('state'))=='disabled' for button,writes in self.app.home_actions if writes))
        self.service.create.assert_not_called();self.service.run_workflow.assert_not_called()

    def test_agenda_rejects_invalid_date_before_contacting_service(self):
        view=self.app.agenda_view
        view.date_var.set('2026-02-30');view.search()
        self.service.appointments_for_day.assert_not_called()
        self.assertTrue(any('fecha' in text.lower() for _kind,text in self.dialogs))

    def test_agenda_forwards_filters_and_explains_an_empty_result(self):
        view=self.app.agenda_view
        view.date_var.set('2026-10-10');view.state_var.set('Confirmada');view.search_var.set('Soto')
        view.search()
        self.service.appointments_for_day.assert_called_once_with(date(2026,10,10),estado='CONFIRMADA',search='Soto',limit=200,offset=0)
        self.assertIn('No hay citas',view.note_var.get())
        self.assertEqual(view.grid.rows,[])

    def test_patient_record_is_readonly_and_blocks_stale_connection_actions(self):
        window=show_patient_record(self.app,self.payload(),ui.GridTable)
        self.addCleanup(lambda: window.destroy() if window.winfo_exists() else None)
        self.assertEqual(window.section_list.size(),9)
        window.select_section('alergias')
        self.assertEqual(window.section_grid.rows[0]['sustancia'],'Penicilina')
        window.section_grid.tree.selection_set('0')
        # La selección habilita Ver detalle mediante <<TreeviewSelect>>; dejar
        # que Tk entregue el evento antes de pulsar el botón real.
        self.app.update()
        self.assertEqual(str(window.detail_button.cget('state')),'normal')
        window.detail_button.invoke()
        self.assertEqual(str(window.detail_window.detail_text.cget('state')),'disabled')
        window.detail_window.destroy()
        self.app.connection_vars['database'].set('otra_base')
        with patch.object(self.app,'goto_workflow') as go:
            window.new_appointment_button.invoke()
        go.assert_not_called()
        self.assertTrue(any('conexión' in text.lower() for _kind,text in self.dialogs))
        self.service.create.assert_not_called();self.service.update.assert_not_called()

    def test_failed_workflow_options_clear_old_form_and_prevent_writes(self):
        self.app.workflows_data=[dict(WORKFLOWS['agendar_cita'],name='agendar_cita')]
        self.app.workflow_picker.configure(values=['Agendar cita'])
        self.app.workflow_picker.current(0)
        self.service.workflow_options.return_value=[(1,'Daniela Serrano')]
        self.app.select_workflow()
        previous=self.app.workflow_form
        self.assertTrue(previous.winfo_exists())
        self.service.workflow_options.side_effect=ui.ServiceError('No se pudo cargar la lista de referencias.')
        self.app.select_workflow()
        self.assertFalse(previous.winfo_exists())
        self.assertIsNone(self.app.workflow_form)
        self.assertEqual(str(self.app.workflow_save_button.cget('state')),'disabled')
        self.assertTrue(any('lista de referencias' in text for _kind,text in self.dialogs))
        self.app.save_workflow()
        self.service.run_workflow.assert_not_called()
        self.service.create.assert_not_called()


if __name__=='__main__':
    main()
