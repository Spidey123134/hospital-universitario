"""El ingreso usa la consulta elegida y conserva su paciente y médico."""
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

from app_hospital import main as ui
from app_hospital.hospitalization_forms import admission_values, show_admission_form
from app_hospital.task_navigation import TASK_AREAS


OPTION = dict(consulta_id=41, paciente_id=7, medico_id=3,
    fecha_consulta=datetime(2026, 11, 10, 10), paciente='Ana Pérez',
    expediente_clinico='EXP-0007', medico='Elena Márquez', motivo='Observación',
    label='Ana Pérez · EXP-0007 · Consulta del 10/11/2026 · Elena Márquez')


class AdmissionValuesTests(TestCase):
    def test_patient_and_doctor_come_from_the_selected_consultation(self):
        result=admission_values(OPTION,'2026-11-10 12:30','  Observación  ')
        self.assertEqual(result,dict(consulta_ingreso_id=41,paciente_id=7,medico_responsable_id=3,
            fecha_ingreso=datetime(2026,11,10,12,30),motivo='Observación'))
        self.assertNotIn('fecha_alta',result); self.assertNotIn('fecha_prevista_alta',result)

    def test_missing_or_invalid_consultation_is_rejected(self):
        for option in (None,{},dict(OPTION,paciente_id=True),dict(OPTION,consulta_id='41')):
            with self.subTest(option=option), self.assertRaises(ValueError):
                admission_values(option,'2026-11-10 12:00','Observación')

    def test_ingress_before_consultation_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'posterior'):
            admission_values(OPTION,'2026-11-10 09:59','Observación')

    def test_invalid_or_offset_date_and_empty_or_long_reason_are_rejected(self):
        for entered,reason in [('mañana','Observación'),('2026-11-10T12:00+01:00','Observación'),
                              ('2026-11-10 12:00',''),('2026-11-10 12:00','x'*251)]:
            with self.subTest(entered=entered), self.assertRaises(ValueError):
                admission_values(OPTION,entered,reason)


class AdmissionFlowTests(TestCase):
    def setUp(self):
        self.dialogs=[]
        for item in (patch.object(ui.HospitalApp,'_read_config',return_value={}),
                     patch.object(ui.messagebox,'showerror',side_effect=lambda _title,text,**kw:self.dialogs.append(text)),
                     patch.object(ui.messagebox,'showinfo')):
            item.start(); self.addCleanup(item.stop)
        self.app=ui.HospitalApp();self.app.withdraw();self.addCleanup(self.app.destroy)
        self.service=Mock(require_login=False)
        self.service.settings=self.app._settings();self.service.can.return_value=True
        self.service.hospitalization_admission_options.return_value=[dict(OPTION)]
        self.service.create.return_value={'lastrowid':19,'affected':1}
        self.app.service=self.service
        self.app.open_hospitalization=Mock()
        runner=patch.object(self.app,'_run',side_effect=lambda _label,task,callback:callback(task()))
        runner.start();self.addCleanup(runner.stop)

    def select_consultation(self):
        show_admission_form(self.app)
        form=self.app.active_form
        form.consultation_var.set(OPTION['label']);form._selected()
        form.date_entry.delete(0,'end');form.date_entry.insert(0,'2026-11-10 12:30')
        return form

    def test_visible_form_only_asks_consultation_date_and_reason(self):
        form=self.select_consultation()
        self.assertEqual(set(form.controls),{'consulta_ingreso_id','fecha_ingreso','motivo'})
        self.assertIn('Ana Pérez',form.context_var.get())
        self.assertIn('Elena Márquez',form.context_var.get())
        form.save()
        self.service.create.assert_called_once_with('hospitalizaciones',admission_values(OPTION,'2026-11-10 12:30','Observación'))
        self.app.open_hospitalization.assert_called_once_with('internados')

    def test_no_consultation_never_saves_an_unrelated_patient(self):
        self.service.hospitalization_admission_options.return_value=[]
        show_admission_form(self.app);self.app.active_form.save()
        self.service.create.assert_not_called()
        self.assertTrue(self.dialogs)

    def test_form_for_an_old_connection_cannot_write(self):
        form=self.select_consultation();self.app.service=Mock()
        form.save();self.service.create.assert_not_called()
        self.assertTrue(any('conexión' in text.lower() for text in self.dialogs))

    def test_readonly_user_cannot_open_the_admission_form(self):
        self.app.read_only=True
        show_admission_form(self.app)
        self.service.hospitalization_admission_options.assert_not_called()
        self.service.create.assert_not_called()

    def test_home_tasks_remain_reachable_on_a_small_window(self):
        self.app.attributes('-alpha',0);self.app.deiconify();self.app.geometry('1020x700+0+0')
        self.app.catalog=[{'name':'pacientes','can_create':True,'can_update':True}]
        self.app.read_only=True;self.app.set_connection_visible(False);self.app._set_ui_busy(False)
        self.app.tabs.select(self.app.pages['Inicio'])
        for area in TASK_AREAS:
            self.app.task_navigation.area_var.set(area);self.app.task_navigation.select_area();self.app.update()
            canvas=self.app.home_scroll.canvas
            visible=set()
            for position in (0,1):
                canvas.yview_moveto(position);self.app.update_idletasks()
                top=canvas.winfo_rooty();bottom=top+canvas.winfo_height()
                for key,button in self.app.task_navigation.buttons_by_id.items():
                    if button.winfo_ismapped() and button.winfo_rooty()>=top and button.winfo_rooty()+button.winfo_height()<=bottom:
                        visible.add(key)
            with self.subTest(area=area):
                self.assertEqual(visible,set(self.app.task_navigation.buttons_by_id))
