"""Prueba de las ventanas reales sobre una base MySQL temporal propia.

Ejemplo: python -m app_hospital.tests.gui_smoke --user root --port 33087
Requiere escritorio Windows y Pillow 11.2.1 o posterior para capturar solo la
ventana propia por identificador HWND, sin recortar el escritorio.
No modifica hospital_universitario. Elimina solamente su base UUID de prueba.
"""
import argparse
import calendar as month_calendar
from datetime import date,datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

import pymysql
from PIL import ImageGrab
from app_hospital import main as ui
from app_hospital.catalog import TABLES
from app_hospital.ui_widgets import DatePickerDialog
from app_hospital.reference_picker import ReferencePicker
from app_hospital.tests.audit_data import scan_service

ROOT=Path(__file__).resolve().parents[1]
# Cuentas ficticias creadas exclusivamente en las bases UUID de esta prueba.
QA_SUPERUSER='qa.superuser'
QA_RECEPTION='qa.recepcion'
QA_APP_PASSWORD='SoloPrueba_UI_2026'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1'); parser.add_argument('--port',type=int,default=33087)
    parser.add_argument('--user',required=True)
    args=parser.parse_args()
    if args.host!='127.0.0.1' or args.port!=33087:
        parser.error('Este recorrido utiliza exclusivamente la instancia aislada 127.0.0.1:33087.')
    database='hospital_prueba_'+uuid.uuid4().hex
    checks=[]; dialogs=[]; owned=False; copy_database=None; copy_owned=False
    capture_dir=ROOT/'capturas'; capture_dir.mkdir(exist_ok=True)
    qa=ROOT.parent/'tmp'/'app_gui'; qa.mkdir(parents=True,exist_ok=True)
    app=None
    def check(label,ok,detail=''):
        checks.append({'nombre':label,'correcta':bool(ok),'detalle':detail})
        if not ok: raise AssertionError(label+': '+detail)
    def wait(app,timeout=100):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            app.update()
            if not app.busy:
                app.update(); time.sleep(.1); app.update()
                if not app.busy: return
            time.sleep(.015)
        raise AssertionError('La ventana no termino su operacion.')
    def capture(app,name):
        app.update(); time.sleep(.25)
        # Capture this Tk window by handle, including when another program is
        # in front. A desktop crop could accidentally record unrelated apps.
        handle=int(app.wm_frame(),0)
        if not handle: raise AssertionError('No se pudo identificar la ventana propia para la captura.')
        ImageGrab.grab(window=handle).save(capture_dir/name)
    def login_as(username,bootstrap=False,app_password=QA_APP_PASSWORD):
        window=app.login_window
        if not window.winfo_exists(): raise AssertionError('No se abrió la ventana de acceso de prueba.')
        window.username_var.set(username)
        window.password_var.set(app_password)
        if bootstrap:
            window.confirmation_var.set(QA_APP_PASSWORD)
            options=ui.HospitalService(app._settings()).bootstrap_options()
            person_id=next(identifier for identifier,label in options if label==window.person_var.get())
            with connection.cursor() as cur:
                cur.execute('SELECT email FROM `'+database+'`.personal WHERE personal_id=%s',(person_id,))
                window.email_var.set(cur.fetchone()[0])
        window.submit(); wait(app)
        if app.service is None: raise AssertionError('La cuenta de prueba no pudo abrir el hospital.')
    def wait_picker(picker,timeout=15):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            app.update()
            if not picker._pending: return
            time.sleep(.015)
        raise AssertionError('La lista de prueba no terminó su búsqueda.')
    def fully_visible(widget,window):
        window.update_idletasks()
        if not widget.winfo_ismapped() or widget.winfo_width()<=1 or widget.winfo_height()<=1:
            return False
        left,top=widget.winfo_rootx(),widget.winfo_rooty()
        right,bottom=left+widget.winfo_width(),top+widget.winfo_height()
        ancestor=widget.master
        while ancestor is not None:
            if (left<ancestor.winfo_rootx() or top<ancestor.winfo_rooty()
                    or right>ancestor.winfo_rootx()+ancestor.winfo_width()
                    or bottom>ancestor.winfo_rooty()+ancestor.winfo_height()):
                return False
            if ancestor is window:
                return True
            ancestor=ancestor.master
        return False
    def reveal_home(widget):
        app.update_idletasks()
        canvas=app.home_scroll.canvas
        bounds=canvas.bbox('all')
        top=widget.winfo_rooty()-canvas.winfo_rooty()+canvas.canvasy(0)
        canvas.yview_moveto(max(0,(top+widget.winfo_height()-canvas.winfo_height()+5)/max(1,bounds[3])))
        app.update()
        return fully_visible(widget,app) and widget.winfo_rooty()>=canvas.winfo_rooty() and widget.winfo_rooty()+widget.winfo_height()<=canvas.winfo_rooty()+canvas.winfo_height()
    password=os.environ.get('MYSQL_PWD','')
    connection=pymysql.connect(host=args.host,port=args.port,user=args.user,password=password,autocommit=True)
    with connection.cursor() as cur:
        cur.execute('SELECT @@port,@@datadir')
        qa_port,qa_data=cur.fetchone()
    if qa_port!=33087 or Path(qa_data).resolve()!=(ROOT.parent/'.qa'/'mysqlData').resolve():
        connection.close()
        raise AssertionError('La instancia no corresponde a la carpeta aislada de pruebas.')
    def snapshot_original():
        """Compara la base del usuario sin copiar ni publicar sus filas."""
        with connection.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name=%s',('hospital_universitario',))
            if not cur.fetchone()[0]: return None
            state={}
            for table in TABLES:
                cur.execute('SELECT * FROM `hospital_universitario`.`'+table+'`')
                rows=sorted(json.dumps(row,ensure_ascii=False,default=str) for row in cur.fetchall())
                state[table]=hashlib.sha256('\n'.join(rows).encode('utf-8')).hexdigest()
            return state
    original_before=snapshot_original()
    try:
        with connection.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name=%s',(database,))
            check('La base UUID esta libre',cur.fetchone()[0]==0)
        with patch.object(ui,'CONFIG',qa/'conexion_prueba.json'),patch.object(ui.messagebox,'showerror',side_effect=lambda title,text,**k:dialogs.append(('error',title,text))),patch.object(ui.messagebox,'showinfo',side_effect=lambda title,text,**k:dialogs.append(('info',title,text))),patch.object(ui.messagebox,'showwarning',side_effect=lambda title,text,**k:dialogs.append(('warning',title,text))),patch.object(ui.messagebox,'askyesno',return_value=True):
            app=ui.HospitalApp(); app.geometry('1280x850+30+20'); app.update()
            capture(app,'01_conexion.png')
            for key,value in dict(host=args.host,port=str(args.port),user=args.user,password=password,database=database).items(): app.connection_vars[key].set(value)
            app.test_connection(); wait(app)
            check('Probar conexion desde boton funciona',not [x for x in dialogs if x[0]=='error'],str(dialogs[-1:]))
            app.install_demo(); owned=True; wait(app,300)
            check('Crear base desde interfaz funciona',not [x for x in dialogs if x[0]=='error'],str(dialogs[-1:]))
            with connection.cursor() as cur:
                installation_counts={}
                for table in TABLES:
                    cur.execute('SELECT COUNT(*) FROM `'+database+'`.`'+table+'`')
                    installation_counts[table]=cur.fetchone()[0]
            check('La instalación contiene 789 registros antes de configurar cuentas',sum(installation_counts.values())==789)
            app.open_hospital(); wait(app)
            check('Antes del acceso no hay sesión ni datos clínicos visibles',app.service is None and not app.record_grid.rows and not app.agenda_view.grid.rows and not app.clinical_view.grid.rows and not app.admin_view.grid.rows and not app.user_view.grid.rows)
            check('La primera apertura solicita configurar el superusuario',app.login_window.title()=='Crear superusuario' and bool(app.login_window.person_var.get()))
            capture(app.login_window,'14_acceso_hospital.png')
            login_as(QA_SUPERUSER,bootstrap=True)
            check('El acceso crea una sesión real de superusuario',app.service.require_login and app.service.session.username==QA_SUPERUSER and 'ADMINISTRACION' in app.service.session.roles and 'Superusuario' in app.access_mode.get())
            check('La interfaz abre 36 tablas',len(app.catalog)==36)
            initial_patient_ids={row['paciente_id'] for row in app.record_grid.rows}
            check('La primera lista conserva los treinta pacientes iniciales',len(initial_patient_ids)==30 and 1 in initial_patient_ids and app.service.counts()['pacientes']==30)
            check('Las secciones incluyen Pacientes, Agenda, Cobros y Administración',all(name in app.pages for name in ('Pacientes','Agenda','Cobros','Hospitalización','Administración')))
            check('Al abrir se pliega la conexion y queda el estado conectado',not app.connection.winfo_ismapped() and not app._connection_visible and 'Conectado' in app.connection_badge.get())
            app.connection_button.invoke(); app.update()
            check('Configurar conexion permite revisar los campos sin cambiar la base',app.connection.winfo_ismapped() and app.connection_vars['database'].get()==database)
            app.connection_button.invoke(); app.update()
            check('Ocultar conexion devuelve espacio al contenido',not app.connection.winfo_ismapped())
            clean_data=scan_service(app.service.settings)
            check('La instalacion de Python no deja relleno en los textos de las 36 tablas',clean_data['table_count']==36 and clean_data['matching_cells']==0,json.dumps({'tablas':clean_data['table_count'],'celdas':clean_data['cells_scanned'],'coincidencias':clean_data['matching_cells'],'ejemplos':clean_data['examples']},ensure_ascii=False,default=str))
            dialogs_before=len(dialogs)
            with patch.object(ui.filedialog,'asksaveasfilename') as cleanup_backup:
                app.complete_project_data(); wait(app)
                check('Completar datos en una base limpia informa sin modificar ni pedir respaldo',not cleanup_backup.called and any(item[0]=='info' and 'No quedan valores iniciales pendientes' in item[2] for item in dialogs[dialogs_before:]),str({'respaldo_solicitado':cleanup_backup.called,'dialogos':dialogs[dialogs_before:]}))
            check('Completar datos conserva las 36 tablas sin relleno',scan_service(app.service.settings)['matching_cells']==0)
            # El marcador no existe en ninguna huella del plan: una edición del
            # equipo debe advertirse, conservarse y poder corregirse a mano.
            # Esta comprobación escribe SOLO en la base UUID creada arriba.
            check('El escenario de marcador desconocido usa solo la base UUID propia',owned and app.service.settings.database==database and database.startswith('hospital_prueba_'))
            patient_before=next(row for row in app.service.browse('pacientes',limit=200)['rows'] if row['paciente_id']==1)
            custom_marker='Domicilio fictio editado por equipo'
            try:
                app.service.update('pacientes',{'paciente_id':1},{'domicilio':custom_marker})
                marker_audit=scan_service(app.service.settings)
                check('La auditoria reconoce fictio sin confundir el resto de la base',marker_audit['matching_cells']==1 and any(row['table']=='pacientes' and row['column']=='domicilio' for row in marker_audit['examples']))
                dialogs_before=len(dialogs)
                with patch.object(ui.filedialog,'asksaveasfilename') as cleanup_backup:
                    app.complete_project_data(); wait(app)
                    marker_dialogs=dialogs[dialogs_before:]
                    check('Plan sin cambios advierte marcador desconocido y campo personalizado sin pedir respaldo',not cleanup_backup.called and any(item[0]=='warning' and item[1]=='Revisión con pendientes' and 'marcadores de relleno' in item[2] and 'campo que difiere del plan' in item[2] and 'pacientes (paciente_id=1): domicilio' in item[2] for item in marker_dialogs),str(marker_dialogs))
                    check('La advertencia no promete que los expedientes esten completos',not any(item[0]=='info' for item in marker_dialogs) and any('no comprueba que cada expediente' in item[2] for item in marker_dialogs))
                patient_after=next(row for row in app.service.browse('pacientes',limit=200)['rows'] if row['paciente_id']==1)
                check('Completar datos conserva el domicilio personalizado y todos los demas campos',patient_after=={**patient_before,'domicilio':custom_marker})
            finally:
                if app.service.settings.database!=database:
                    raise AssertionError('El escenario de datos propios cambio inesperadamente de base.')
                app.service.update('pacientes',{'paciente_id':1},{'domicilio':patient_before['domicilio']})
            check('La correccion manual restaura el paciente de la copia y deja cero marcadores',next(row for row in app.service.browse('pacientes',limit=200)['rows'] if row['paciente_id']==1)==patient_before and scan_service(app.service.settings)['matching_cells']==0)
            first_doctor=next(row for row in app.service.browse('personal',limit=200)['rows'] if row['personal_id']==1)
            check('La instalacion muestra Elena y su correo coherente',first_doctor['nombre']=='Elena' and first_doctor['apellido_paterno']=='Márquez' and first_doctor['email']=='elena.marquez.1@example.com')
            current_counts=app.service.counts()
            check('Inicio incluye la cuenta y el rol del superusuario recién creado',app.card_vars['_total'].get()=='791' and current_counts['usuarios']==installation_counts['usuarios']+1 and current_counts['usuario_roles']==installation_counts['usuario_roles']+1)
            check('Todas las tablas se muestran con registros','0 tablas vacías' in app.count_summary.get())
            check('Los botones de respaldo son visibles en Inicio',app.backup_button.winfo_ismapped() and app.restore_button.winfo_ismapped() and app.backup_button.winfo_y()+app.backup_button.winfo_height()<=app.backup_button.master.winfo_height())
            check('Inicio mantiene el detalle tecnico plegado',not app.detail_frame.winfo_ismapped() and not app._detail_visible)
            app.toggle_database_detail(); app.update()
            check('El detalle de Inicio muestra sus 36 tablas al solicitarlo',app.detail_frame.winfo_ismapped() and len(app.count_grid.rows)==36)
            app.toggle_database_detail(); app.update()
            app.status.set('Hospital abierto. Elige una tarea para empezar.')
            capture(app,'02_inicio.png')
            app.geometry('1020x700+30+20'); app.update()
            check('En 1020x700 Completar datos es accesible en Inicio',reveal_home(app.cleanup_button))
            check('En 1020x700 las tres acciones de mantenimiento son accesibles',all(reveal_home(w) for w in (app.backup_button,app.restore_button,app.cleanup_button)))
            navigation=app.task_navigation
            for area in navigation.area_picker.cget('values'):
                navigation.area_var.set(area); navigation.select_area(); app.update()
                check('Inicio1020x700 permite alcanzar las tareas del área '+area,len(app.home_actions)<=8 and all(reveal_home(button) for button,_writes in app.home_actions))
            navigation.area_var.set('Pacientes'); navigation.select_area(); app.update()
            reveal_home(navigation.buttons_by_id['new_patient'])
            navigation.buttons_by_id['new_patient'].invoke(); wait(app)
            check('Nuevo paciente desde Inicio abre su formulario sin guardar',app.current_table=='pacientes' and app.active_form_window.winfo_exists() and app.service.counts()['pacientes']==30)
            app.active_form_window.geometry('720x500'); app.update()
            form_buttons=[w for frame in app.active_form_window.winfo_children() for w in frame.winfo_children() if isinstance(w,ui.ttk.Button) and w.cget('text') in ('Guardar','Cancelar')]
            check('En formulario 720x500 Guardar y Cancelar siguen visibles',len(form_buttons)==2 and all(fully_visible(button,app.active_form_window) for button in form_buttons))
            app.active_form.close(); app.update()
            app.goto_table('pacientes'); wait(app)
            check('En 1020x700 la paginacion queda visible',fully_visible(app.prev_button,app) and fully_visible(app.next_button,app))
            app.tabs.select(app.pages['Operaciones']); app.update()
            operation_button=next(button for frame in app.pages['Operaciones'].winfo_children() for button in frame.winfo_children() if isinstance(button,ui.ttk.Button) and button.cget('text')=='Guardar operación')
            check('En 1020x700 Guardar operacion queda visible',fully_visible(operation_button,app))
            app.geometry('1280x850+30+20'); app.tabs.select(app.pages['Registros']); app.update()
            module=next(t['module'] for t in app.catalog if t['name']=='medicos')
            app.module_picker.set(module); app.select_module(); wait(app)
            filtered=[t for t in app.catalog if t['module']==module]
            check('El filtro de area mantiene una tabla valida',app.current_table in {t['name'] for t in filtered} and len(app.table_picker.cget('values'))==len(filtered))
            app.goto_table('pacientes'); wait(app)
            check('Ir a Pacientes restaura Todas las areas',app.module_picker.get()=='Todas las áreas' and app.current_table=='pacientes' and len(app.table_picker.cget('values'))==36)
            check('La tabla Pacientes muestra 30 filas',len(app.record_grid.rows)==30)
            visible=tuple(app.record_grid.tree.cget('displaycolumns'))
            check('Pacientes resume cinco columnas y conserva todos los datos originales',visible==('expediente_clinico','nombre','fecha_nacimiento','telefono','activo') and len(app.record_grid.rows[0])==len(app.record_grid.columns) and all(key in app.record_grid.rows[0] for key in ('paciente_id','apellido_paterno','email','domicilio')))
            first_patient=app.record_grid.rows[0]
            values=app.record_grid.tree.item('0','values')
            check('Pacientes muestra nombres completos y conserva pacientes iniciales',values[app.record_grid.columns.index('nombre')]==' '.join(first_patient[k] for k in ('nombre','apellido_paterno','apellido_materno')) and values[app.record_grid.columns.index('activo')]=='Activo' and {row['paciente_id'] for row in app.record_grid.rows}==initial_patient_ids)
            app.all_columns_button.invoke(); app.update()
            check('Todas las columnas permite consultar la tabla completa',tuple(app.record_grid.tree.cget('displaycolumns'))==tuple(app.record_grid.columns))
            app.all_columns_button.invoke(); app.update()
            chosen=app.record_grid.rows[4]
            app.record_grid.tree.selection_set('4'); app.update()
            app.record_grid.sort_by('nombre'); app.update()
            check('Ordenar conserva la identidad y los campos del paciente seleccionado',app.record_grid.selected() is chosen and app.record_grid.selected()['paciente_id']==chosen['paciente_id'])
            app.record_grid.sort_by('nombre'); app.update()
            check('Invertir el orden mantiene la seleccion del mismo paciente',app.record_grid.selected() is chosen)
            app.goto_table('pacientes'); wait(app)
            capture(app,'03_pacientes.png')
            # Agenda: usa las quince citas conocidas del aporte del equipo.
            agenda=app.agenda_view
            app.open_agenda(clear=True); wait(app)
            check('Agenda inicial muestra todas las citas sin memorizar nombres o fechas',agenda._result['total']==54 and agenda.date_var.get()=='' and agenda.patient_var.get()=='Todos los pacientes')
            agenda.date_var.set('2026-10-10'); agenda.end_date_var.set('2026-10-10'); app.open_agenda(); wait(app)
            check('Agenda muestra las quince citas del 10 de octubre',len(agenda.grid.rows)==15 and agenda._result['total']==15 and all(row['inicio'].date()==date(2026,10,10) for row in agenda.grid.rows))
            app.geometry('1020x700+30+20'); app.update()
            check('Agenda mantiene consulta y acciones visibles en 1020x700',all(fully_visible(widget,app) for widget in (agenda.load_button,agenda.open_button,agenda.new_button,agenda.export_button,agenda.previous_button,agenda.next_button)))
            agenda.state_var.set('Atendida'); agenda.search(); wait(app)
            check('El filtro de estado de Agenda corresponde a las filas',agenda._result['total']==15 and all(row['estado']=='ATENDIDA' for row in agenda.grid.rows))
            agenda.state_var.set('Cancelada'); agenda.search(); wait(app)
            check('Agenda informa una busqueda sin resultados y conserva el dia',not agenda.grid.rows and 'No hay citas' in agenda.note_var.get() and agenda.date_var.get()=='2026-10-10')
            agenda.state_var.set('Todos'); agenda.search_var.set('Andrea'); agenda.search(); wait(app)
            check('Agenda permite buscar al paciente por nombre',agenda._result['total']==1 and 'Andrea' in agenda.grid.rows[0]['paciente'])
            agenda.search_var.set(''); agenda.limit=5; agenda.search(); wait(app)
            first_page={row['cita_id'] for row in agenda.grid.rows}
            check('Agenda limita la pagina y habilita Siguiente cuando quedan citas',len(first_page)==5 and str(agenda.next_button.cget('state'))=='normal')
            agenda.next_button.invoke(); wait(app)
            check('Siguiente de Agenda cambia a otras cinco citas',agenda.offset==5 and len(agenda.grid.rows)==5 and first_page.isdisjoint(row['cita_id'] for row in agenda.grid.rows))
            agenda.next_button.invoke(); wait(app)
            check('Ultima pagina de Agenda deshabilita Siguiente',agenda.offset==10 and len(agenda.grid.rows)==5 and str(agenda.next_button.cget('state'))=='disabled')
            agenda.previous_button.invoke(); wait(app)
            check('Anterior de Agenda vuelve a la pagina previa',agenda.offset==5)
            agenda.limit=200; agenda.search(); wait(app)
            app.geometry('1280x850+30+20'); app.update()
            capture(app,'07_agenda.png')
            agenda.grid.tree.selection_set('0'); app.update()
            selected_patient=agenda.grid.selected()['paciente_id']
            agenda.open_button.invoke(); wait(app)
            check('Una cita de Agenda abre el expediente de su paciente',app.patient_window.payload['patient']['paciente_id']==selected_patient)
            app.patient_window.destroy()
            app.goto_table('pacientes'); wait(app)
            patient_index=next(index for index,row in enumerate(app.record_grid.rows) if row['paciente_id']==1)
            app.record_grid.tree.selection_set(str(patient_index)); app.update()
            app.patient_record_button.invoke(); wait(app)
            record=app.patient_window
            check('Expediente reune nueve secciones del paciente correcto',record.section_list.size()==9 and len(record.payload['sections'])==9 and record.payload['patient']['paciente_id']==1)
            check('Expediente conserva la alergia registrada y datos de lectura','Penicilina' in str(record.payload['sections']['alergias']['rows']) and not any(key in json.dumps(record.payload,default=str).lower() for key in ('password_hash','contraseña','mysql_pwd')))
            record.select_section('consultas'); app.update()
            capture(record,'08_expediente.png')
            record.geometry('720x500'); app.update()
            check('Expediente mantiene secciones y accion de cita visibles en 720x500',fully_visible(record.section_list,record) and fully_visible(record.new_appointment_button,record))
            record.select_section('alergias'); app.update()
            allergy_export=qa/'expediente_alergias.csv'
            with patch.object(ui.filedialog,'asksaveasfilename',return_value=str(allergy_export)):
                app.export_grid(record.section_grid)
            check('El expediente exporta solo la seccion mostrada sin secretos',allergy_export.exists() and 'Penicilina' in allergy_export.read_text(encoding='utf-8-sig') and (not password or password not in allergy_export.read_text(encoding='utf-8-sig')) and 'password_hash' not in allergy_export.read_text(encoding='utf-8-sig'))
            record.section_grid.tree.selection_set('0'); app.update()
            record.detail_button.invoke(); app.update()
            check('El detalle del expediente es de lectura y contiene la reaccion',str(record.detail_window.detail_text.cget('state'))=='disabled' and 'Erupción' in record.detail_window.detail_text.get('1.0','end'))
            record.detail_window.destroy(); record.destroy()
            app.patient_appointment_button.invoke(); app.update()
            check('Cita para paciente precarga su identificador sin escribir SQL',app.workflow_current['name']=='agendar_cita' and app.workflow_form.maps['paciente_id'][app.workflow_form.controls['paciente_id'].get()]==1)
            app.read_only=True; app._set_ui_busy(False)
            check('Modo consulta conserva la Agenda y bloquea accesos de escritura',all(str(button.cget('state'))=='disabled' for button,writes in app.home_actions if writes) and str(app.workflow_save_button.cget('state'))=='disabled' and str(agenda.new_button.cget('state'))=='disabled')
            app.open_patient_record(1); wait(app)
            check('Modo consulta permite leer expediente sin habilitar nuevas citas',app.patient_window.payload['patient']['paciente_id']==1 and str(app.patient_window.new_appointment_button.cget('state'))=='disabled')
            app.patient_window.destroy(); app.read_only=False; app._set_ui_busy(False)
            app.goto_table('pacientes'); wait(app)
            app.new_record(); app.update()
            form=app.active_form
            check('El formulario muestra Activo mediante Si o No',isinstance(form.controls['activo'],ui.ttk.Combobox) and form.controls['activo'].get()=='Sí')
            sample={'expediente_clinico':'UNI-PRUEBA-001','nombre':'Daniela','apellido_paterno':'Serrano','apellido_materno':'Molina','fecha_nacimiento':'2002-03-15','sexo':'F','telefono':'5550000000','email':'daniela.serrano@example.com','domicilio':'Calle Magnolia 28, Colonia Jardines, Ciudad de México'}
            for name,value in sample.items():
                widget=form.controls[name]
                if isinstance(widget,ui.ttk.Combobox): widget.set(value)
                else: widget.delete(0,'end'); widget.insert(0,value)
            form.controls['fecha_nacimiento'].delete(0,'end'); form.controls['fecha_nacimiento'].insert(0,'2002-02-30')
            previous_dialogs=len(dialogs)
            with patch.object(app.service,'create',wraps=app.service.create) as create:
                form.save(); app.update()
                check('Una fecha imposible se rechaza antes de enviar a MySQL',not create.called and app.active_form_window.winfo_exists() and app.service.counts()['pacientes']==30 and any(d[0]=='error' and 'Fecha de nacimiento' in d[2] for d in dialogs[previous_dialogs:]))
            del dialogs[previous_dialogs:]
            form.controls['fecha_nacimiento'].delete(0,'end'); form.controls['fecha_nacimiento'].insert(0,sample['fecha_nacimiento'])
            form.controls['email'].delete(0,'end'); form.controls['email'].insert(0,'daniela.sin.arroba.example.com')
            previous_dialogs=len(dialogs)
            with patch.object(app.service,'create',wraps=app.service.create) as create:
                form.save(); app.update()
                check('El correo sin arroba se rechaza antes de enviar a MySQL',not create.called and app.active_form_window.winfo_exists() and app.service.counts()['pacientes']==30 and any(item[0]=='error' and ('correo' in item[2].casefold() or '@' in item[2]) for item in dialogs[previous_dialogs:]))
            del dialogs[previous_dialogs:]
            form.controls['email'].delete(0,'end'); form.controls['email'].insert(0,sample['email'])
            capture(app.active_form_window,'04_nuevo_paciente.png')
            form.save(); wait(app)
            check('Formulario guarda paciente en MySQL',app.service.counts()['pacientes']==31)
            check('El paciente nuevo aparece primero y seleccionado sin ocultar los anteriores',app.record_grid.rows[0]['expediente_clinico']=='UNI-PRUEBA-001' and app.record_grid.selected()['expediente_clinico']=='UNI-PRUEBA-001' and initial_patient_ids.issubset({row['paciente_id'] for row in app.record_grid.rows}) and len(app.record_grid.rows)==31 and app.search.get()=='')
            app.search.set('UNI-PRUEBA-001'); app.search_records(); wait(app)
            check('Buscador encuentra el paciente',len(app.record_grid.rows)==1 and app.record_grid.rows[0]['nombre']=='Daniela')
            app.record_grid.tree.selection_set('0'); app.edit_record(); app.update()
            form=app.active_form; form.controls['telefono'].delete(0,'end'); form.controls['telefono'].insert(0,'5551111111'); form.save(); wait(app)
            check('Edicion desde formulario persiste',app.record_grid.rows[0]['telefono']=='5551111111')
            app.new_record(); app.update(); temporary_form=app.active_form
            app.busy=True; temporary_form.close(); app.update()
            check('No se cierra un formulario mientras guarda',app.active_form_window.winfo_exists())
            app.busy=False; temporary_form.close(); app.update()
            app.goto_table('pagos'); wait(app)
            app.record_grid.tree.selection_set('0'); app.view_record(); app.update()
            details=app.details_text.get('1.0','end-1c')
            check('Ver registro muestra el historial de pagos sin editarlo',str(app.edit_button.cget('state'))=='disabled' and str(app.details_text.cget('state'))=='disabled' and 'Monto' in details and str(app.record_grid.rows[0]['monto']) in details)
            app.details_window.destroy()
            app.tabs.select(app.pages['Operaciones'])
            index=next(i for i,w in enumerate(app.workflows_data) if w['name']=='agendar_cita')
            app.workflow_picker.current(index); app.select_workflow(); app.update()
            app.busy=True; app.workflow_picker.current(0 if index!=0 else 1); app.select_workflow()
            check('Selector conserva operacion durante una tarea',app.workflow_picker.current()==index)
            app.busy=False
            form=app.workflow_form
            form.reference_buttons['paciente_id'].invoke(); app.update()
            picker=next(window for window in app.winfo_children() if isinstance(window,ReferencePicker))
            picker.search_var.set('daniela serrano'); wait_picker(picker)
            picker_matches={pair[0] for pair in picker._rows.values()}
            check('El selector encuentra el nombre completo y distingue pacientes homónimos por expediente',{1,31}.issubset(picker_matches) and all('Serrano' in pair[1] for pair in picker._rows.values()))
            capture(picker,'16_selector_pacientes.png')
            picker.tree.selection_set(next(iid for iid,pair in picker._rows.items() if pair[0]==31)); picker.select_current(); app.update()
            check('El selector devuelve el identificador real al formulario',form.maps['paciente_id'][form.controls['paciente_id'].get()]==31)
            for name in ('medico_id',):
                options=form.maps[name]; selected=next(label for label,key in options.items() if int(key)==(31 if name=='paciente_id' else 1))
                form.controls[name].set(selected)
            for name,value in {'inicio':'2030-01-15 09:00:00','fin':'2030-01-15 09:30:00','motivo':'Revisión de control'}.items():
                widget=form.controls[name]
                if isinstance(widget,ui.tk.Text): widget.delete('1.0','end'); widget.insert('1.0',value)
                else: widget.delete(0,'end'); widget.insert(0,value)
            form.controls['inicio'].date_picker_button.invoke(); app.update()
            calendar=next(w for w in app.winfo_children() if isinstance(w,DatePickerDialog))
            calendar.set_month(2030,1); app.update(); capture(calendar,'09_calendario.png')
            calendar.day_buttons[date(2030,1,16)].invoke(); app.update()
            check('Calendario cambia el dia y conserva la hora de inicio',form.controls['inicio'].get()=='2030-01-16 09:00:00')
            form.controls['fin'].delete(0,'end'); form.controls['fin'].insert(0,'2030-01-16 09:30:00')
            capture(app,'05_agendar_cita.png')
            app.save_workflow(); wait(app)
            check('Operacion de cita guarda desde ventana',app.service.counts()['citas']==55)
            app.goto_report('recetas'); wait(app)
            check('Consulta de recetas combina nombres y detalles',len(app.report_grid.rows)==64 and 'paciente' in app.report_grid.columns)
            capture(app,'06_consulta_recetas.png')
            export=qa/'consulta.csv'
            with patch.object(ui.filedialog,'asksaveasfilename',return_value=str(export)): app.export_grid(app.report_grid)
            check('Boton exporta CSV con cabecera y64renglones',export.exists() and len(export.read_text(encoding='utf-8-sig').splitlines())==65)
            app.open_clinical_activity(); wait(app)
            check('Consultas médicas muestra las45consultas sin nombres ni fechas',app.clinical_view._result['total']==45 and app.clinical_view.date_var.get()=='')
            capture(app,'12_consultas_medicas.png')
            app.open_administration(); wait(app)
            check('Administración muestra médicos por nombre y especialidad',len(app.admin_view.grid.rows)==18 and all('nombre_completo' in row for row in app.admin_view.grid.rows))
            app.geometry('1020x700+30+20'); app.update()
            check('En Administración1020x700 los botones inferiores siguen visibles',all(fully_visible(widget,app) for widget in (app.admin_view.export_button,app.admin_view.prev_button,app.admin_view.next_button)))
            app.geometry('1280x850+30+20'); app.update(); capture(app,'10_administracion.png')
            app.new_doctor(); wait(app)
            doctor_form=app.active_form
            for field,value in dict(numero_empleado='QA-MED-001',nombre='Andrea',apellido_paterno='Control',apellido_materno='Interfaz',cedula_profesional='900000001').items():
                doctor_form.controls[field].delete(0,'end'); doctor_form.controls[field].insert(0,value)
            for field in ('departamento_id','especialidad_id'):
                doctor_form.controls[field].set(next(iter(doctor_form.maps[field])))
            app.update(); capture(app.active_form_window,'11_nuevo_medico.png')
            doctor_form.save(); wait(app)
            check('Un solo formulario guarda personal médico y especialidad',app.service.counts()['medicos']==19 and len(app.admin_view.grid.rows)==1 and app.admin_view.grid.rows[0]['cedula_profesional']=='900000001')
            created_doctor=app.admin_view.grid.rows[0]['medico_id']
            app.open_agenda(clear=True); wait(app)
            check('El médico recién creado aparece en los filtros sin reiniciar',created_doctor in app.agenda_view.doctor_map.values())
            capture(app,'13_agenda_completa.png')
            app.goto_workflow('agendar_cita'); wait(app)
            check('El médico recién creado se puede elegir al agendar',created_doctor in app.workflow_form.maps['medico_id'].values())
            # Hospitalización: ingreso guiado, cama, previsión y alta real son
            # acciones distintas sobre esta misma base UUID, nunca sobre la real.
            initial_hospitalizations=app.service.counts()['hospitalizaciones']
            app.open_hospitalization('internados'); wait(app)
            hospital=app.hospitalization_view
            check('Hospitalización muestra los internados sin buscar uno por uno',hospital.patient_grid.rows and all(row['fecha_alta'] is None for row in hospital.patient_grid.rows))
            hospital.admit_button.invoke(); wait(app)
            admission=app.active_form
            check('El ingreso ofrece consultas con paciente y médico identificados por nombre',bool(admission.options) and bool(admission.labels) and set(admission.controls)=={'consulta_ingreso_id','fecha_ingreso','motivo'})
            admission.consultation_picker.current(0); admission._selected()
            admitted_option=admission.options[admission.labels[admission.consultation_var.get()]]
            entered_at=datetime.now().replace(microsecond=0)-timedelta(hours=3)
            admission.controls['fecha_ingreso'].delete(0,'end'); admission.controls['fecha_ingreso'].insert(0,entered_at.isoformat(sep=' '))
            admission.controls['motivo'].delete('1.0','end'); admission.controls['motivo'].insert('1.0','Observación para recorrido de hospitalización')
            capture(app.active_form_window,'17_ingreso_paciente.png')
            admission.save(); wait(app)
            new_stay=hospital.patient_grid.selected()
            check('Un solo formulario guarda el ingreso y selecciona al paciente',app.service.counts()['hospitalizaciones']==initial_hospitalizations+1 and new_stay is not None and new_stay['paciente_id']==admitted_option['paciente_id'] and new_stay['medico_id']==admitted_option['medico_id'])
            new_stay_id=new_stay['hospitalizacion_id']; stay_expedient=new_stay['expediente_clinico']
            free_bed=app.service.bed_overview(status='disponibles')['rows'][0]
            app.open_hospitalization('camas'); wait(app)
            hospital.beds_page.search_var.set(free_bed['camilla']); hospital.search('camas'); wait(app)
            bed_index=next(i for i,row in enumerate(hospital.bed_grid.rows) if row['camilla_id']==free_bed['camilla_id'])
            hospital.bed_grid.tree.selection_set(str(bed_index)); app.update()
            hospital.assign_bed('camas'); wait(app)
            bed_form=app.workflow_form
            check('Elegir una cama conserva al paciente y la cama seleccionados',bed_form.maps['hospitalizacion_id'][bed_form.controls['hospitalizacion_id'].get()]==new_stay_id and bed_form.maps['camilla_id'][bed_form.controls['camilla_id'].get()]==free_bed['camilla_id'])
            bed_form.controls['inicio'].delete(0,'end'); bed_form.controls['inicio'].insert(0,(entered_at+timedelta(minutes=1)).isoformat(sep=' '))
            app.save_workflow(); wait(app)
            occupied=lambda: next(row for row in app.service.bed_overview()['rows'] if row['camilla_id']==free_bed['camilla_id'])
            check('Asignar cama vuelve a Hospitalización y muestra su ocupante',app.tabs.select()==str(app.pages['Hospitalización']) and occupied()['hospitalizacion_id']==new_stay_id and occupied()['disponibilidad']=='OCUPADA')
            app.open_hospitalization('internados'); wait(app)
            hospital.patients_page.search_var.set(stay_expedient); hospital.search('internados'); wait(app)
            hospital.patient_grid.tree.selection_set(next(str(i) for i,row in enumerate(hospital.patient_grid.rows) if row['hospitalizacion_id']==new_stay_id)); app.update()
            hospital.plan_departure('internados'); app.update()
            planned_at=datetime.now().replace(microsecond=0)+timedelta(days=1,hours=2)
            hospital.planning_window.date_var.set(planned_at.isoformat(sep=' ')); hospital.planning_window.save(); wait(app)
            fresh_stay=lambda: next(row for row in app.service.hospitalization_overview(search=stay_expedient,status='todas')['rows'] if row['hospitalizacion_id']==new_stay_id)
            check('Programar salida guarda la previsión y mantiene internado y cama ocupada',fresh_stay()['fecha_prevista_alta']==planned_at and fresh_stay()['fecha_alta'] is None and occupied()['disponibilidad']=='OCUPADA')
            app.open_hospitalization('salidas'); wait(app)
            hospital.calendar.set_month(planned_at.year,planned_at.month)
            hospital.calendar.day_buttons[planned_at.date()].invoke(); wait(app)
            check('El calendario muestra el día programado y lista a su paciente',hospital.calendar.counts.get(planned_at.date())==1 and any(row['hospitalizacion_id']==new_stay_id for row in hospital.discharge_grid.rows) and 'Sin fecha:' in hospital.calendar.legend_var.get())
            hospital.discharge_grid.tree.selection_set(next(str(i) for i,row in enumerate(hospital.discharge_grid.rows) if row['hospitalizacion_id']==new_stay_id)); app.update()
            hospital.plan_departure('salidas'); app.update()
            changed_plan=planned_at+timedelta(days=2)
            hospital.planning_window.date_var.set(changed_plan.isoformat(sep=' ')); hospital.planning_window.save(); wait(app)
            check('Cambiar la previsión lleva el calendario al nuevo día sin perder al paciente',fresh_stay()['fecha_prevista_alta']==changed_plan and hospital._selected_day==changed_plan.date() and any(row['hospitalizacion_id']==new_stay_id for row in hospital.discharge_grid.rows))
            hospital.discharge_grid.tree.selection_set(next(str(i) for i,row in enumerate(hospital.discharge_grid.rows) if row['hospitalizacion_id']==new_stay_id)); app.update()
            hospital.plan_departure('salidas'); app.update(); hospital.planning_window.remove_button.invoke(); wait(app)
            check('Quitar la previsión vuelve a Sin fecha y conserva la cama ocupada',fresh_stay()['fecha_prevista_alta'] is None and fresh_stay()['fecha_alta'] is None and occupied()['disponibilidad']=='OCUPADA' and hospital.upcoming_page.filter_var.get()=='Sin fecha' and any(row['hospitalizacion_id']==new_stay_id for row in hospital.discharge_grid.rows))
            hospital.discharge_grid.tree.selection_set(next(str(i) for i,row in enumerate(hospital.discharge_grid.rows) if row['hospitalizacion_id']==new_stay_id)); app.update()
            hospital.plan_departure('salidas'); app.update(); hospital.planning_window.date_var.set(planned_at.isoformat(sep=' ')); hospital.planning_window.save(); wait(app)
            app.geometry('1020x700+30+20'); app.update()
            last_calendar_day=date(planned_at.year,planned_at.month,month_calendar.monthrange(planned_at.year,planned_at.month)[1])
            check('Hospitalización1020x700 conserva calendario completo, leyenda, acciones y paginación visibles',all(fully_visible(widget,app) for widget in (hospital.admit_button,hospital.upcoming_page.plan_button,hospital.upcoming_page.discharge_button,hospital.upcoming_page.next_button,hospital.calendar.day_buttons[planned_at.date()],hospital.calendar.day_buttons[last_calendar_day],*hospital.upcoming_page.legend_labels)))
            capture(app,'18_salidas_calendario.png')
            app.geometry('1280x850+30+20'); app.update()
            hospital.discharge_grid.tree.selection_set(next(str(i) for i,row in enumerate(hospital.discharge_grid.rows) if row['hospitalizacion_id']==new_stay_id)); app.update()
            hospital.confirm_discharge('salidas'); wait(app)
            check('Confirmar alta abre revisión con el paciente elegido y explica liberar la cama',app.workflow_current['name']=='alta_hospitalaria' and app.workflow_form.maps['hospitalizacion_id'][app.workflow_form.controls['hospitalizacion_id'].get()]==new_stay_id and 'liberar cama' in app.workflow_save_button.cget('text'))
            discharge_form=app.workflow_form
            discharge_form.controls['fecha'].delete(0,'end'); discharge_form.controls['fecha'].insert(0,(datetime.now()+timedelta(days=1)).replace(microsecond=0).isoformat(sep=' '))
            discharge_form.controls['resumen'].delete('1.0','end'); discharge_form.controls['resumen'].insert('1.0','Salida confirmada durante prueba aislada')
            before_future_error=len(dialogs); app.save_workflow(); wait(app)
            check('Una fecha futura no confirma el alta real ni libera la cama',fresh_stay()['fecha_alta'] is None and occupied()['disponibilidad']=='OCUPADA' and any(item[0]=='error' and 'Programar salida' in item[2] for item in dialogs[before_future_error:]))
            del dialogs[before_future_error:]
            discharge_form.controls['fecha'].delete(0,'end'); discharge_form.controls['fecha'].insert(0,datetime.now().replace(microsecond=0).isoformat(sep=' '))
            app.save_workflow(); wait(app)
            check('Solo confirmar el alta real cierra la estancia y libera la cama',fresh_stay()['fecha_alta'] is not None and occupied()['disponibilidad']=='DISPONIBLE' and occupied()['hospitalizacion_id'] is None and app.tabs.select()==str(app.pages['Hospitalización']))
            app.open_hospitalization('internados'); wait(app)
            hospital.patients_page.filter_var.set('Altas confirmadas'); hospital.change_filter('internados'); wait(app)
            check('El historial conserva al paciente que ya salió con su fecha real',any(row['hospitalizacion_id']==new_stay_id and row['fecha_alta'] is not None for row in hospital.patient_grid.rows))
            app.open_hospitalization('camas'); wait(app); hospital.clear_filters('camas'); wait(app)
            capture(app,'19_camas_y_camillas.png')
            app.open_users(); wait(app)
            check('El superusuario abre el catálogo real de cuentas',app.user_view.grid.rows and app.service.can('users') and str(app.administration_tabs.tab(app.users_page,'state'))=='normal')
            app.user_view.new_button.invoke(); wait(app)
            user_form=app.active_form
            check('El formulario de usuario muestra personas y roles para elegir',bool(user_form.staff_map) and bool(user_form.role_vars))
            person=next((label for label in user_form.staff_map if 'RECEPCION' in label),next(iter(user_form.staff_map)))
            user_form.personal_var.set(person); user_form.username_var.set(QA_RECEPTION)
            user_form.password_var.set(QA_APP_PASSWORD); user_form.confirmation_var.set(QA_APP_PASSWORD)
            reception_role=next(role_id for role_id,name,_description in app.service.user_account_options()['roles'] if name=='RECEPCION')
            user_form.role_vars[reception_role].set(True)
            before_accounts=app.service.counts()['usuarios']
            invalid_emails=[]
            with patch.object(ui.messagebox,'showerror',side_effect=lambda _title,text,**_kw:invalid_emails.append(text)):
                for invalid_email in ('', 'sinarroba', 'nombre@dominio'):
                    user_form.email_var.set(invalid_email); user_form.save(); wait(app)
            check('Nuevo usuario rechaza correos vacíos o sin formato antes de guardar',len(invalid_emails)==3 and app.service.counts()['usuarios']==before_accounts)
            user_form.email_var.set('qa.recepcion@example.com')
            capture(app.active_form_window,'15_nuevo_usuario.png')
            user_form.save(); wait(app)
            check('Usuarios guarda cuenta, correo y rol de recepción sin mostrar contraseñas',len(app.user_view.grid.rows)==1 and app.user_view.grid.rows[0]['nombre_usuario']==QA_RECEPTION and app.user_view.grid.rows[0]['email']=='qa.recepcion@example.com' and app.user_view.grid.rows[0]['roles']=='RECEPCION' and 'password_hash' not in app.user_view.grid.columns)
            backup=qa/('respaldo_'+uuid.uuid4().hex+'.hospital.json')
            with patch.object(ui.filedialog,'asksaveasfilename',return_value=str(backup)): app.backup()
            wait(app)
            check('Boton crea respaldo completo',backup.exists() and len(json.loads(backup.read_text(encoding='utf-8'))['tables'])==36)
            check('No hubo errores en el recorrido de ventanas',not [x for x in dialogs if x[0]=='error'],str([x for x in dialogs if x[0]=='error']))
            check('La configuracion de prueba no guarda contrasena',not (qa/'conexion_prueba.json').exists() or 'password' not in json.loads((qa/'conexion_prueba.json').read_text()))
            copy_database='hospital_prueba_'+uuid.uuid4().hex
            with connection.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name=%s',(copy_database,))
                check('El destino de restauracion UUID esta libre',cur.fetchone()[0]==0)
            original_database=app.connection_vars['database'].get()
            with patch.object(ui.filedialog,'askopenfilename',return_value=str(backup)),patch.object(ui.simpledialog,'askstring',return_value=None),patch.object(ui.HospitalService,'restore_backup') as restore_backup:
                app.restore(); app.update()
                check('Cancelar el nombre de restauracion conserva conexion y datos',not restore_backup.called and not app.busy and app.connection_vars['database'].get()==original_database and app.service.counts()['pacientes']==31)
            with patch.object(ui.filedialog,'askopenfilename',return_value=str(backup)),patch.object(ui.simpledialog,'askstring',return_value=copy_database): app.restore()
            copy_owned=True
            wait(app,300)
            check('Restaurar cambia al destino solo despues de crear la copia',app.connection_vars['database'].get()==copy_database and app.service.settings.database==original_database)
            check('La restauracion conserva la base original',app.service.counts()['pacientes']==31 and app.service.counts()['citas']==55)
            app.open_hospital(); wait(app)
            check('La copia restaurada requiere iniciar sesión y mantiene ocultas las tablas',app.service is None and not app.record_grid.rows and app.login_window.title()=='Entrar al hospital')
            login_as(QA_SUPERUSER)
            check('La restauracion desde el boton conserva los datos',app.service.counts()['pacientes']==31 and app.service.counts()['citas']==55)
            check('La restauración conserva las fechas previstas y reales de hospitalización',fresh_stay()['fecha_prevista_alta']==planned_at and fresh_stay()['fecha_alta'] is not None)
            check('Al abrir una base se limpian los formularios anteriores',app.workflow_current is None and app.workflow_form is None and not app.report_grid.rows)
            app.toggle_session(); app.update()
            check('Cerrar sesión limpia todas las listas y deja los datos guardados',app.service is None and not app.catalog and not app.record_grid.rows and not app.agenda_view.grid.rows and not app.clinical_view.grid.rows and not app.admin_view.grid.rows and not app.user_view.grid.rows and not app.report_grid.rows and not hospital.patient_grid.rows and not hospital.discharge_grid.rows and not hospital.bed_grid.rows)
            app.toggle_session(); wait(app)
            check('Volver a abrir muestra acceso normal sin repetir la configuración inicial',app.service is None and app.login_window.title()=='Entrar al hospital')
            login_as(QA_RECEPTION)
            check('Recepción inicia una sesión real con su rol',app.service.session.username==QA_RECEPTION and app.service.session.roles==frozenset({'RECEPCION'}))
            app.task_navigation.area_var.set('Equipo médico'); app.task_navigation.select_area(); app.update()
            check('Recepción puede ver el directorio médico y solo ve las tareas de su perfil en Inicio',
                  'doctors' in app.task_navigation.buttons_by_id and 'new_doctor' not in app.task_navigation.buttons_by_id
                  and 'Administración' not in app.task_navigation.area_picker.cget('values')
                  and str(app.administration_tabs.tab(app.users_page,'state'))=='disabled' and not app.service.can('users'))
            app.new_patient(); wait(app)
            check('Recepción puede abrir el alta de pacientes sin guardar cambios',app.active_form_window.winfo_exists() and app.service.counts()['pacientes']==31 and str(app.new_button.cget('state'))=='normal')
            app.active_form.close(); app.update()
            app.geometry('1020x700+30+20'); app.update()
            check('Mi contraseña queda visible en tamaño mínimo para recepción',str(app.password_button.cget('state'))=='normal' and fully_visible(app.password_button,app))
            app.password_button.invoke(); app.update()
            password_window=app.change_password_window
            password_form=app.active_form
            password_window.geometry('560x450'); app.update()
            check('El cambio de contraseña oculta sus campos y conserva los botones visibles',all(str(entry.cget('show'))=='*' for entry in password_form.controls.values()) and fully_visible(password_form.save_button,password_window) and fully_visible(password_form.cancel_button,password_window))
            capture(password_window,'20_mi_contrasena.png')
            new_app_password='SoloPrueba_Nueva_UI_2026'
            password_form.current_var.set('Actual incorrecta QA')
            password_form.new_var.set(new_app_password); password_form.confirmation_var.set(new_app_password)
            password_form.save(); wait(app)
            check('Una contraseña actual incorrecta conserva la cuenta y explica la corrección',app.service is not None and app.service.session.username==QA_RECEPTION and 'actual' in password_form.message_var.get() and 'correcta' in password_form.message_var.get())
            password_form.current_var.set(QA_APP_PASSWORD)
            password_form.new_var.set(new_app_password); password_form.confirmation_var.set(new_app_password)
            password_form.save(); wait(app)
            check('Guardar mi contraseña limpia los datos y pide volver a entrar',app.service is None and not app.record_grid.rows and app.login_window.winfo_exists() and not password_window.winfo_exists())
            login_as(QA_RECEPTION,app_password=new_app_password)
            check('La recepción vuelve a entrar con su nueva contraseña y conserva los pacientes',app.service.session.username==QA_RECEPTION and app.service.counts()['pacientes']==31)
            app.toggle_session(); app.update(); app.toggle_session(); wait(app); login_as(QA_SUPERUSER)
            check('El superusuario puede volver a entrar tras la sesión de recepción',app.service.session.username==QA_SUPERUSER and app.service.can('users') and app.service.counts()['pacientes']==31)
            app.connection_vars['password'].set(''); app.destroy(); app=None
    except Exception as error:
        checks.append({'nombre':'Recorrido completo de interfaz','correcta':False,'detalle':type(error).__name__+': '+str(error)})
        import traceback; traceback.print_exc()
    finally:
        if app:
            try: app.destroy()
            except Exception: pass
        if owned:
            with connection.cursor() as cur: cur.execute('DROP DATABASE IF EXISTS `'+database+'`')
        if copy_owned:
            with connection.cursor() as cur: cur.execute('DROP DATABASE IF EXISTS `'+copy_database+'`')
        with connection.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name=%s',(database,))
            checks.append({'nombre':'Solo se elimina la base UUID propia','correcta':cur.fetchone()[0]==0,'detalle':database})
        checks.append({'nombre':'La base hospital_universitario no cambia en la instancia aislada','correcta':snapshot_original()==original_before,'detalle':'Servidor exclusivo 127.0.0.1:33087; no se conectó al servicio MySQL del usuario.'})
        connection.close()
    passed=sum(x['correcta'] for x in checks)
    sources=('app_hospital/main.py','app_hospital/account_views.py','app_hospital/data_cleanup.py','app_hospital/ui_widgets.py','app_hospital/catalog.py','app_hospital/patient_views.py','app_hospital/activity_views.py','app_hospital/admin_views.py','app_hospital/doctor_registration.py','app_hospital/read_models.py','app_hospital/db.py','app_hospital/authentication.py','app_hospital/login_views.py','app_hospital/user_accounts.py','app_hospital/reference_picker.py','app_hospital/validators.py','app_hospital/discharge_planning.py','app_hospital/hospitalization_views.py','app_hospital/hospitalization_forms.py','app_hospital/task_navigation.py','08_planificacion_altas.sql','app_hospital/tests/audit_data.py','app_hospital/tests/gui_smoke.py','datos/valores_completos.json','03_datos_demo.sql','05_datos_demo_ampliados.sql','hospital_demostracion.sql')
    report={'fecha_utc':datetime.now(timezone.utc).isoformat(),'estado':'APROBADO' if passed==len(checks) else 'FALLIDO','resumen':{'total':len(checks),'correctas':passed,'fallidas':len(checks)-passed},'pruebas':checks,'huellas_sha256':{name:hashlib.sha256((ROOT.parent/name).read_bytes()).hexdigest() for name in sources}}
    (ROOT.parent/'VALIDACION_INTERFAZ.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'estado':report['estado'],'resumen':report['resumen'],'reporte':str(ROOT.parent/'VALIDACION_INTERFAZ.json')},ensure_ascii=True))
    return 0 if passed==len(checks) else 1

if __name__=='__main__': raise SystemExit(main())
