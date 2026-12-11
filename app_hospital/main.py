"""Ventanas para utilizar el hospital sin escribir sentencias SQL.

Ejecutar desde la carpeta del proyecto: python -m app_hospital.main
"""
from __future__ import annotations

import csv
import gc
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import queue
import sys
import threading
import unicodedata
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import webbrowser

from .db import HospitalService, ServiceError, Settings
from .ui_widgets import attach_date_picker, reference_label, sorted_rows
from .validators import validate_email

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / 'conexion_hospital.json'
BG = '#eff4f8'
BLUE = '#087e8b'
INK = '#19364a'
MUTED = '#607487'
WORKFLOW_CATEGORIES = {
    'Citas': ('agendar_cita', 'reprogramar_cita', 'confirmar_cita', 'cancelar_cita'),
    'Hospitalización': ('asignar_camilla', 'alta_hospitalaria'),
    'Farmacia': ('registrar_movimiento', 'dispensar'),
    'Cobros': ('emitir_factura', 'anular_factura', 'registrar_pago'),
}
PATIENT_STATUS_FILTERS = {'Todos': None, 'Activos': True, 'Inactivos': False}


def search_text(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value).casefold())
                   if not unicodedata.combining(c))


FIELD_LABELS = {
    'expediente_clinico':'Expediente clínico', 'fecha_nacimiento':'Fecha de nacimiento',
    'fecha_registro':'Fecha de registro', 'apellido_paterno':'Apellido paterno',
    'apellido_materno':'Apellido materno', 'telefono':'Teléfono', 'email':'Correo electrónico',
    'cedula_profesional':'Cédula profesional', 'peso_kg':'Peso (kg)', 'talla_cm':'Estatura (cm)',
    'temperatura_c':'Temperatura (°C)', 'via_administracion':'Vía de administración',
    'duracion_dias':'Duración (días)', 'numero_poliza':'Número de póliza',
}


def display(value):
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M:%S')
    return str(value)


class ScrollFrame(ttk.Frame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0, background='white')
        bar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.body = ttk.Frame(self.canvas, style='White.TFrame')
        self.window = self.canvas.create_window((0, 0), window=self.body, anchor='nw')
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        bar.pack(side='right', fill='y')
        self.body.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.canvas.bind('<Enter>', lambda e: self.canvas.focus_set())
        self.canvas.bind('<MouseWheel>', lambda e: self.canvas.yview_scroll(-int(e.delta / 120), 'units'))


class GridTable(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.tree = ttk.Treeview(self, show='headings', selectmode='browse')
        self.ybar = ttk.Scrollbar(self, orient='vertical', command=self.tree.yview)
        self.xbar = ttk.Scrollbar(self, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=self.ybar.set, xscrollcommand=self.xbar.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        self.ybar.grid(row=0, column=1, sticky='ns')
        self.xbar.grid(row=1, column=0, sticky='ew')
        self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1)
        self.columns = []; self.rows = []; self.sort_column=None; self.sort_descending=False
        self.presentation=None

    def fill(self, columns, rows, presentation=None):
        self.columns = list(columns); self.rows = list(rows)
        self.presentation=presentation; self.sort_column=None; self.sort_descending=False
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(displaycolumns='#all')
        self.tree.configure(columns=self.columns)
        self.tree.configure(displaycolumns=self.columns)
        for name in self.columns:
            label = name.replace('_', ' ').capitalize()
            self.tree.heading(name, text=label,command=lambda col=name:self.sort_by(col))
            self.tree.column(name, width=min(310, max(130, len(label) * 9)), minwidth=85, stretch=False)
        for i, row in enumerate(self.rows):
            values = [self.cell_value(c,row)[:1500] for c in self.columns]
            self.tree.insert('', 'end', iid=str(i), values=values, tags=('even' if i % 2 == 0 else 'odd',))
        self.tree.tag_configure('even', background='#ffffff')
        self.tree.tag_configure('odd', background='#f0f7f9')

    def cell_value(self,column,row):
        if column=='activo' and self.presentation in ('pacientes','medicos'):
            return 'Activo' if row.get(column) else 'Inactivo'
        if self.presentation=='pacientes':
            if column=='nombre': return ' '.join(str(row.get(k) or '').strip() for k in ('nombre','apellido_paterno','apellido_materno')).strip()
        return display(row.get(column))

    def sort_by(self,column):
        if column not in self.columns: return
        self.sort_descending=not self.sort_descending if self.sort_column==column else False
        self.sort_column=column
        selected=self.selected()
        self.rows=sorted_rows(self.rows,column,descending=self.sort_descending)
        self.tree.delete(*self.tree.get_children())
        for index,row in enumerate(self.rows):
            self.tree.insert('', 'end',iid=str(index),values=[self.cell_value(c,row)[:1500] for c in self.columns],tags=('even' if index%2==0 else 'odd',))
            if row is selected: self.tree.selection_set(str(index))
        for name in self.columns:
            label=self.tree.heading(name,'text').removesuffix(' ↓').removesuffix(' ↑')
            self.tree.heading(name,text=label+(' ↓' if self.sort_descending else ' ↑') if name==column else label)

    def selected(self):
        selection = self.tree.selection()
        return self.rows[int(selection[0])] if selection else None


class DataForm(ttk.Frame):
    """Construye entradas etiquetadas; las referencias se eligen por nombre."""
    def __init__(self, parent, fields, options, initial=None):
        super().__init__(parent, style='White.TFrame', padding=16)
        self.fields = [dict(f) for f in fields]; self.controls = {}; self.maps = {}; self.options = options
        self.reference_pairs={}; self.reference_buttons={}
        self.boolean_fields = set()
        self._hint_labels=[]
        self.initial = initial or {}
        self.columnconfigure(1, weight=1)
        patient_form=any(f['name']=='fecha_nacimiento' for f in self.fields)
        row=0; previous_group=None
        for field in self.fields:
            name = field['name']
            if field.get('label') in (None,name.replace('_',' ').capitalize()):
                field['label']=FIELD_LABELS.get(name,name.replace('_',' ').capitalize())
            if patient_form:
                group=('Contacto' if name in ('telefono','email','domicilio') else
                       'Datos personales' if name in ('fecha_nacimiento','sexo') else
                       'Registro' if name in ('fecha_registro','activo') else 'Identificación')
                if group!=previous_group:
                    ttk.Label(self,text=group,style='White.TLabel',font=('Segoe UI',11,'bold')).grid(row=row,column=0,columnspan=2,sticky='w',pady=(12,4))
                    previous_group=group; row+=1
            required = field.get('required', not field.get('nullable', False))
            label = field.get('label', name.replace('_', ' ').capitalize()) + (' *' if required else '')
            ttk.Label(self, text=label, style='White.TLabel',wraplength=155).grid(row=row, column=0, sticky='nw', padx=(0,18), pady=(9,3))
            box = ttk.Frame(self, style='White.TFrame'); box.grid(row=row, column=1, sticky='ew', pady=(6,3))
            box.columnconfigure(0, weight=1)
            ref = field.get('reference')
            dtype = field.get('data_type', field.get('type', 'varchar'))
            boolean = dtype in ('boolean', 'bool', 'bit') or (dtype == 'tinyint' and field.get('column_type', '').lower().replace(' ', '').startswith('tinyint(1)'))
            enum = field.get('enum_values', field.get('choices', []))
            value = self.initial.get(name, field.get('default'))
            if isinstance(value, str) and ('CURRENT_TIMESTAMP' in value.upper() or value.upper() == 'NOW()'):
                value = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            if value is None and dtype in ('datetime','timestamp') and required:
                value = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            if ref:
                widget = ttk.Combobox(box, state='readonly', width=55)
                widget.grid(row=0, column=0, sticky='ew')
                self.maps[name] = {}
                reference_count=tk.StringVar()
                def load_reference(field=field, widget=widget, filter_value='', selected=value, required=required, count=reference_count):
                    pairs = list(options(field, filter_value))
                    self.reference_pairs[field['name']]=pairs
                    choices = [''] if not required else []
                    mapping = {}
                    for key, text in pairs:
                        shown = reference_label(key,text)
                        mapping[shown] = key; choices.append(shown)
                    # A selected value must remain identifiable even outside first page.
                    if selected is not None and selected not in mapping.values():
                        shown = f'{selected} · Registro actual'
                        mapping[shown] = selected; choices.insert(0,shown)
                    self.maps[field['name']] = mapping
                    widget.configure(values=choices)
                    count.set(f'{len(mapping)} opciones disponibles. Despliega la lista para elegir.' if mapping
                              else 'No hay opciones con ese filtro. Pulsa Ver opciones para quitar la búsqueda.')
                    if selected is not None:
                        match = next((label for label, key in mapping.items() if str(key)==str(selected)), '')
                        widget.set(match)
                load_reference()
                search = ttk.Entry(box, width=25)
                search.grid(row=1, column=0, sticky='ew', pady=(5,0))
                search.insert(0,'')
                def filter_reference(field=field, widget=widget, search=search, loader=load_reference):
                    try:
                        loader(filter_value=search.get().strip(), selected=None)
                        widget.set('')
                    except ServiceError as exc:
                        messagebox.showerror('No se pudo buscar', str(exc), parent=self.winfo_toplevel())
                def clear_reference(search=search, widget=widget, loader=load_reference):
                    search.delete(0,'end')
                    try:
                        loader(filter_value='',selected=None)
                        widget.set('')
                    except ServiceError as exc:
                        messagebox.showerror('No se pudo cargar la lista',str(exc),parent=self.winfo_toplevel())
                ttk.Button(box, text='Filtrar', command=filter_reference).grid(row=1,column=1,padx=(6,0),pady=(5,0))
                ttk.Button(box, text='Ver opciones', command=clear_reference).grid(row=1,column=2,padx=(6,0),pady=(5,0))
                ttk.Label(box,textvariable=reference_count,style='Hint.TLabel',wraplength=480).grid(row=2,column=0,columnspan=3,sticky='w',pady=(4,0))
                def choose_reference(field=field, widget=widget):
                    from .reference_picker import show_reference_picker
                    app=self._root()
                    if getattr(app,'busy',False) is True: return
                    source=getattr(app,'service',None)
                    def query(term):
                        if source is not None and getattr(app,'service',source) is not source:
                            raise ValueError('La conexión cambió; vuelve a abrir el formulario.')
                        return options(field,term)
                    def chosen(key,text):
                        if not widget.winfo_exists(): return
                        if source is not None and getattr(app,'service',source) is not source: return
                        shown=reference_label(key,text)
                        self.maps[field['name']][shown]=key
                        current=list(widget.cget('values'))
                        if shown not in current: current.append(shown); widget.configure(values=current)
                        widget.set(shown)
                    return show_reference_picker(self.winfo_toplevel(),'Elegir '+field.get('label',field['name']),
                        self.reference_pairs.get(field['name'],[]),chosen,loader=query)
                picker_button=ttk.Button(box,text='Elegir de lista',command=choose_reference)
                picker_button.grid(row=0,column=1,columnspan=2,padx=(6,0),sticky='ew')
                self.reference_buttons[name]=picker_button
            elif boolean:
                choices = ['No', 'Sí']
                if not required: choices.insert(0, '')
                widget = ttk.Combobox(box, values=choices, state='readonly', width=55)
                widget.grid(row=0,column=0,sticky='ew')
                if isinstance(value, bytes): value = int.from_bytes(value, 'big')
                widget.set('' if value is None else ('Sí' if str(value) in ('1','True') else 'No'))
                self.boolean_fields.add(name)
            elif enum:
                choices = [str(x) for x in enum]
                if not required: choices = [''] + choices
                widget = ttk.Combobox(box, values=choices, state='readonly', width=55)
                widget.grid(row=0,column=0,sticky='ew'); widget.set(display(value))
            elif dtype in ('text','mediumtext','longtext'):
                widget = tk.Text(box, height=4, wrap='word', font=('Segoe UI',10), relief='solid', borderwidth=1)
                widget.grid(row=0,column=0,sticky='ew'); widget.insert('1.0',display(value))
            else:
                widget = ttk.Entry(box, width=55)
                widget.grid(row=0,column=0,sticky='ew'); widget.insert(0,display(value))
                if dtype in ('date','datetime','timestamp'):
                    attach_date_picker(box,widget,kind=dtype)
            self.controls[name] = widget
            hint = field.get('hint', '')
            if dtype=='date': hint = 'Elige la fecha en Calendario o escribe AAAA-MM-DD.'
            elif dtype in ('datetime','timestamp'): hint='Elige el día en Calendario y revisa la hora. Formato: AAAA-MM-DD HH:MM:SS.'
            elif dtype=='time': hint='Hora de 24 horas: HH:MM:SS.'
            elif ref: hint='Elige un registro por su nombre. Puedes filtrar la lista con el buscador de abajo.'
            elif dtype in ('decimal','float','double'): hint='Escribe números con punto decimal. Ejemplo: 350.00.'
            if hint:
                hint_label=ttk.Label(self,text=hint,style='Hint.TLabel',wraplength=570)
                hint_label.grid(row=row+1,column=1,sticky='w',pady=(0,5)); self._hint_labels.append(hint_label)
            row+=2
        self.bind('<Configure>',self._resize_hints)

    def _resize_hints(self,event):
        for label in self._hint_labels: label.configure(wraplength=max(200,event.width-210))

    def values(self):
        result = {}
        for field in self.fields:
            name=field['name']; widget=self.controls[name]
            value=widget.get('1.0','end-1c').strip() if isinstance(widget,tk.Text) else widget.get().strip()
            required=field.get('required',not field.get('nullable',False))
            if not value:
                # On creation omit blank defaults, on editing nullable blanks clear them.
                if required and field.get('default') is None:
                    widget.focus_set()
                    raise ValueError('Completa el campo '+field.get('label',name)+'.')
                if name in self.initial and field.get('nullable',False): result[name]=None
                elif required and field.get('default') is None: result[name]=value
                continue
            if field.get('reference'):
                if value not in self.maps[name]:
                    widget.focus_set()
                    raise ValueError('Selecciona un registro de la lista de '+field.get('label',name)+'.')
                result[name]=self.maps[name][value]
            else:
                try:
                    result[name] = self._validate_value(field, value)
                except ValueError:
                    widget.focus_set()
                    raise
        return result

    def _validate_value(self, field, value):
        name = field['name']; label = field.get('label', name.replace('_', ' ').capitalize())
        dtype = field.get('data_type', field.get('type', 'varchar'))
        if name in self.boolean_fields:
            if value not in ('No', 'Sí'):
                raise ValueError(label+': elige Sí o No.')
            return int(value == 'Sí')
        maximum = field.get('max_length')
        if maximum is not None and len(value) > int(maximum):
            raise ValueError(f'{label}: permite hasta {maximum} caracteres.')
        if name=='email':
            return validate_email(value)
        choices = field.get('enum_values', field.get('choices', []))
        if choices and value not in [str(choice) for choice in choices]:
            raise ValueError(label+': elige una opción de la lista.')
        try:
            if dtype == 'date': datetime.strptime(value, '%Y-%m-%d')
            elif dtype in ('datetime', 'timestamp'): datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
            elif dtype == 'time': datetime.strptime(value, '%H:%M:%S')
            elif dtype in ('tinyint','smallint','mediumint','int','bigint','integer'):
                int(value)
            elif dtype in ('decimal','float','double','numeric'):
                if not Decimal(value).is_finite(): raise ValueError()
        except (ValueError, InvalidOperation):
            expected = {'date':'una fecha válida AAAA-MM-DD', 'datetime':'fecha y hora válidas AAAA-MM-DD HH:MM:SS',
                        'timestamp':'fecha y hora válidas AAAA-MM-DD HH:MM:SS', 'time':'una hora válida HH:MM:SS'}
            raise ValueError(label+': escribe '+expected.get(dtype, 'un número entero' if dtype in ('tinyint','smallint','mediumint','int','bigint','integer') else 'un número válido con punto decimal')+'.') from None
        return value


class HospitalApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Hospital universitario · Gestión del hospital')
        self.geometry('1280x850'); self.minsize(1020,700)
        self.configure(bg=BG)
        self.service=None; self.busy=False; self.read_only=False; self.current_table=None; self.offset=0
        self._auth_service=None
        self.catalog=[]; self.metadata={}; self.workflows_data=[]
        self._jobs=queue.Queue(); self._busy_widget_states=[]; self._counts_dirty=False; self._closing=False
        self._pending_page_load=False
        self._setup_styles()
        from .help_targets import HelpHighlight
        self.help_window=None
        self._help_context=None
        self._help_highlight=HelpHighlight(self)
        self._help_example_pending=False
        self._help_example_patient=None
        header=ttk.Frame(self,style='White.TFrame',padding=(24,14)); header.pack(fill='x')
        mark=tk.Canvas(header,width=38,height=38,bg='white',highlightthickness=0)
        mark.create_oval(1,1,37,37,fill=BLUE,outline=BLUE)
        mark.create_rectangle(16,9,22,29,fill='white',outline='white')
        mark.create_rectangle(9,16,29,22,fill='white',outline='white')
        mark.pack(side='left',padx=(0,13))
        brand=ttk.Frame(header,style='White.TFrame'); brand.pack(side='left')
        ttk.Label(brand,text='Hospital universitario',style='Brand.TLabel').pack(anchor='w')
        ttk.Label(brand,text='Pacientes, atención y administración · Proyecto académico',style='WhiteHint.TLabel').pack(anchor='w',pady=(2,0))
        self.connection_badge=tk.StringVar(value='Sin conexión')
        self.access_mode=tk.StringVar(value='')
        self.help_button=ttk.Button(header,text='?',width=3,command=self.show_help)
        self.help_button.pack(side='right',padx=(8,0))
        self.connection_button=ttk.Button(header,text='Configurar conexión',command=self.toggle_connection)
        self.connection_button.pack(side='right')
        from .tour import SpotlightTour
        self.spotlight_tour=SpotlightTour(self,header)
        ttk.Label(header,textvariable=self.connection_badge,style='Badge.TLabel',padding=(10,6)).pack(side='right',padx=14)
        self.connection=ttk.Frame(self,style='White.TFrame',padding=(16,12)); self.connection.pack(fill='x',padx=20,pady=(10,0))
        self._connection_visible=True
        self.connection_vars={}; self.connection_entries=[]
        labels=[('host','Servidor','127.0.0.1',18),('port','Puerto','3306',7),('user','Usuario de MySQL','root',15),('password','Contraseña de MySQL','',18),('database','Base de datos','hospital_universitario',29)]
        saved=self._read_config()
        for i,(name,label,default,width) in enumerate(labels):
            ttk.Label(self.connection,text=label,style='White.TLabel').grid(row=0,column=i,sticky='w',padx=(0,12))
            var=tk.StringVar(value=saved.get(name,default) if name!='password' else '')
            entry=ttk.Entry(self.connection,textvariable=var,width=width,show='*' if name=='password' else '')
            entry.grid(row=1,column=i,sticky='ew',padx=(0,12),pady=(4,10))
            self.connection.columnconfigure(i,weight=1 if name in ('host','database') else 0)
            self.connection_vars[name]=var; self.connection_entries.append(entry)
        self.remember=tk.BooleanVar(value=bool(saved))
        ttk.Checkbutton(self.connection,text='Recordar conexión sin guardar contraseña',variable=self.remember,style='White.TCheckbutton').grid(row=2,column=0,columnspan=3,sticky='w')
        actions=ttk.Frame(self.connection,style='White.TFrame'); actions.grid(row=2,column=3,columnspan=2,sticky='e')
        self.test_button=ttk.Button(actions,text='Probar conexión',command=self.test_connection); self.test_button.pack(side='left',padx=3)
        self.install_button=ttk.Button(actions,text='Crear base con ejemplos',command=self.install_demo); self.install_button.pack(side='left',padx=3)
        self.open_button=ttk.Button(actions,text='Abrir hospital',style='Accent.TButton',command=self.open_hospital); self.open_button.pack(side='left',padx=3)
        self.status=tk.StringVar(value='Escribe la conexión de tu MySQL y pulsa Abrir hospital. Si todavía no tienes la base, créala una sola vez.')
        self.statusline=ttk.Frame(self,padding=(22,9)); self.statusline.pack(fill='x')
        self.status_label=ttk.Label(self.statusline,textvariable=self.status,wraplength=850,style='Status.TLabel'); self.status_label.pack(side='left',fill='x',expand=True)
        self.progress=ttk.Progressbar(self.statusline,mode='indeterminate',length=90); self.progress.pack(side='right',padx=(10,0))
        self.session_button=ttk.Button(self.statusline,text='Iniciar sesión',command=self.toggle_session)
        self.session_button.pack(side='right',padx=(8,0))
        self.password_button=ttk.Button(self.statusline,text='Mi contraseña',command=self.change_password)
        self.password_button.pack(side='right',padx=(8,0))
        self.permissions_button=ttk.Button(self.statusline,text='Mis permisos',command=self.show_permissions)
        self.permissions_button.pack(side='right',padx=(8,0))
        self.status_label.pack_forget(); self.status_label.pack(side='left',fill='x',expand=True)
        self.status_label.bind('<Configure>',lambda event:self.status_label.configure(wraplength=max(200,event.width)))
        self.tabs=ttk.Notebook(self); self.tabs.pack(fill='both',expand=True,padx=20,pady=(0,16))
        self.pages={}
        for label in ('Inicio','Pacientes','Agenda','Cobros','Hospitalización','Consultas','Administración','Registros','Operaciones','Guía'):
            frame=ttk.Frame(self.tabs,padding=16)
            self.tabs.add(frame,text='Otros registros' if label=='Registros' else label); self.pages[label]=frame
        self._build_home(); self._build_records(); self._build_agenda(); self._build_hospitalization(); self._build_operations(); self._build_reports(); self._build_administration(); self._build_help()
        from .patient_search import PatientSearchView
        from .billing_views import BillingView
        self.patient_search_view=PatientSearchView(self.pages['Pacientes'],self,GridTable)
        self.patient_search_view.pack(fill='both',expand=True)
        self.billing_view=BillingView(self.pages['Cobros'],self,GridTable)
        self.billing_view.pack(fill='both',expand=True)
        self.tabs.bind('<<NotebookTabChanged>>',self._on_tab_changed)
        self.bind('<Control-f>',self.focus_search)
        self.bind('<F1>',self.spotlight_tour.start)
        self._poll_after=self.after(80,self._poll)
        self.protocol('WM_DELETE_WINDOW',self.close)
        self._set_ui_busy(False)

    def _setup_styles(self):
        self.style=ttk.Style(self); self.style.theme_use('clam')
        self.style.configure('.',font=('Segoe UI',10))
        self.style.configure('TFrame',background=BG)
        self.style.configure('TLabel',background=BG,foreground=INK)
        self.style.configure('White.TFrame',background='white')
        self.style.configure('White.TLabel',background='white',foreground=INK)
        self.style.configure('Hint.TLabel',background='white',foreground=MUTED,font=('Segoe UI',9))
        self.style.configure('WhiteHint.TLabel',background='white',foreground=MUTED,font=('Segoe UI',9))
        self.style.configure('Brand.TLabel',background='white',font=('Segoe UI',20,'bold'),foreground=INK)
        self.style.configure('Badge.TLabel',background='#e7f3f4',foreground='#08616a',font=('Segoe UI',9,'bold'))
        self.style.configure('Status.TLabel',foreground=MUTED,font=('Segoe UI',9))
        self.style.configure('Title.TLabel',font=('Segoe UI',21,'bold'),foreground=INK)
        self.style.configure('Subtitle.TLabel',font=('Segoe UI',10),foreground=MUTED)
        self.style.configure('TButton',padding=(12,8),background='white',foreground=INK,bordercolor='#ccdae3',lightcolor='white',darkcolor='white',focuscolor=BLUE)
        self.style.map('TButton',background=[('active','#e5f1f4'),('disabled','#edf1f4')],foreground=[('disabled','#8a9aa7')])
        self.style.configure('Accent.TButton',background=BLUE,foreground='white',padding=(14,8),bordercolor=BLUE,lightcolor=BLUE,darkcolor=BLUE)
        self.style.map('Accent.TButton',background=[('active','#05636e'),('disabled','#b6d5d9')],foreground=[('disabled','#527b80')])
        self.style.configure('Card.TButton',padding=(0,4),background='white',foreground=BLUE,borderwidth=0,font=('Segoe UI',10,'bold'))
        self.style.map('Card.TButton',background=[('active','#f0f7f8')])
        self.style.configure('TCheckbutton',background=BG,foreground=INK)
        self.style.map('TCheckbutton',background=[('active',BG)])
        self.style.configure('White.TCheckbutton',background='white',foreground=INK)
        self.style.map('White.TCheckbutton',background=[('active','white')])
        self.style.configure('Treeview',rowheight=32,font=('Segoe UI',10),background='white',fieldbackground='white',bordercolor='#d7e2e9',foreground=INK)
        self.style.map('Treeview',background=[('selected','#d8eef1')],foreground=[('selected','#124957')])
        self.style.configure('Treeview.Heading',font=('Segoe UI',9,'bold'),background='#e4edf3',foreground=INK,padding=(5,8),relief='flat')
        self.style.map('Treeview.Heading',background=[('active','#d5e6ed')])
        self.style.configure('TNotebook',background=BG,borderwidth=0)
        self.style.configure('TNotebook.Tab',padding=(11,10),background='#e6eef3',foreground=MUTED,font=('Segoe UI',10,'bold'))
        self.style.map('TNotebook.Tab',background=[('selected','white'),('active','#d8e9ee')],foreground=[('selected',BLUE)])
        self.style.configure('TEntry',padding=(7,6),fieldbackground='white',bordercolor='#ccdae3')
        self.style.configure('TCombobox',padding=(6,5),fieldbackground='white',background='#eaf1f5',bordercolor='#ccdae3')
        self.style.map('TCombobox',fieldbackground=[('readonly','white')],foreground=[('readonly',INK)])
        self.style.configure('Horizontal.TProgressbar',background=BLUE,troughcolor='#e3ebf1',borderwidth=0)

    def toggle_connection(self):
        if self.busy: return
        self.set_connection_visible(not self._connection_visible)

    def set_connection_visible(self,visible):
        self._connection_visible=bool(visible)
        if visible:
            self.connection.pack(fill='x',padx=20,pady=(10,0),before=self.statusline)
            self.connection_button.configure(text='Ocultar conexión')
        else:
            self.connection.pack_forget()
            self.connection_button.configure(text='Configurar conexión')

    def _set_ui_busy(self,busy):
        if busy: self.progress.pack(side='right',padx=(10,0))
        else: self.progress.pack_forget()
        connected=self._session_active()
        self.session_button.configure(text='Cerrar sesión' if connected else 'Iniciar sesión',state='disabled' if busy else 'normal')
        self.password_button.configure(state='normal' if connected and not busy and not self.read_only and getattr(self.service,'session',None) is not None else 'disabled')
        self.permissions_button.configure(state='normal' if connected and not busy else 'disabled')
        self._show_home_for_connection(connected)
        for button in (self.test_button,self.install_button,self.open_button,self.connection_button):
            button.configure(state='disabled' if busy else 'normal')
        for entry in self.connection_entries: entry.configure(state='disabled' if busy else 'normal')
        for picker in (self.module_picker,self.table_picker,self.workflow_picker,self.workflow_category_picker,self.report_picker):
            picker.configure(state='disabled' if busy else 'readonly')
        for entry in (self.workflow_search_entry,self.report_search_entry):
            entry.configure(state='disabled' if busy else 'normal')
        for button in self.workflow_filter_buttons + self.report_filter_buttons:
            button.configure(state='disabled' if busy or not connected else 'normal')
        can_add=any(table.get('can_create') for table in self.catalog)
        self.choose_record_button.configure(state='disabled' if busy or not connected or self.read_only or not can_add else 'normal')
        self.report_prev_button.configure(state='normal' if connected and not busy and self.report_offset>0 else 'disabled')
        self.report_next_button.configure(state='normal' if connected and not busy and self.report_offset+len(self.report_grid.rows)<self.report_total else 'disabled')
        self.task_navigation.set_connected(connected)
        self.task_navigation.set_busy(busy)
        self.workflow_save_button.configure(state='disabled' if busy or not connected or self.read_only or self.workflow_form is None else 'normal')
        self.cleanup_button.configure(state='disabled' if busy or not connected or self.read_only or not self._allowed('admin') else 'normal')
        self.agenda_view.set_connected(connected and self._allowed('read','citas'))
        self.agenda_view.set_busy(busy)
        billing_allowed=self._can_open_billing()
        self.billing_view.set_connected(connected and billing_allowed)
        self.billing_view.set_busy(busy)
        pharmacy = getattr(self, 'pharmacy_window', None)
        if pharmacy is not None and pharmacy.winfo_exists():
            pharmacy.update_controls()
        for view,target in ((self.clinical_view,'consultas'),(self.admin_view,'medicos'),(self.patient_search_view,'pacientes'),
                            (self.user_view,None),(self.hospitalization_view,'hospitalizaciones')):
            view.set_connected(connected and (self._allowed('users') if view is self.user_view else self._allowed('read',target)))
            view.set_busy(busy)
        for page,allowed in (('Pacientes',self._allowed('read','pacientes')),
                             ('Agenda',self._allowed('read','citas')),('Cobros',billing_allowed),
                             ('Hospitalización',self._allowed('read','hospitalizaciones')),
                             ('Operaciones',bool(self.workflows_data)),
                             ('Administración',self._allowed('read','medicos') or self._allowed('users')),
                             ('Consultas',self._allowed('read','consultas') or bool(self.reports_data))):
            self.tabs.tab(self.pages[page],state='normal' if not connected or allowed else 'disabled')
        self.consultation_tabs.tab(self.clinical_page,state='normal' if not connected or self._allowed('read','consultas') else 'disabled')
        self.consultation_tabs.tab(self.report_page,state='normal' if not connected or self.reports_data else 'disabled')
        can_users=connected and self._allowed('users')
        if not can_users and self.administration_tabs.select()==str(self.users_page):
            self.administration_tabs.select(self.admin_main_page)
        self.administration_tabs.tab(self.users_page,state='normal' if can_users else 'disabled')
        self.access_mode.set(self._session_summary() if connected else '')
        self.backup_button.configure(state='disabled' if busy or not connected or not self._allowed('admin') else 'normal')
        self.restore_button.configure(state='disabled' if busy or not connected or self.read_only or not self._allowed('admin') else 'normal')
        self._update_patient_actions()
        info=next((table for table in self.catalog if table['name']==self.current_table),{})
        self.new_button.configure(state='normal' if connected and not busy and not self.read_only and info.get('can_create') else 'disabled')
        self._update_record_actions()
        if busy:
            self._busy_widget_states=[]
            seen=set()
            def disable_controls(parent):
                for control in parent.winfo_children():
                    if str(control) in seen: continue
                    seen.add(str(control))
                    if isinstance(control,(ttk.Entry,ttk.Combobox,ttk.Button,ttk.Checkbutton,ttk.Spinbox,tk.Text)):
                        self._busy_widget_states.append((control,control.cget('state')))
                        control.configure(state='disabled')
                    disable_controls(control)
            for form in (getattr(self,'active_form',None),getattr(self,'workflow_form',None)):
                if form is not None and form.winfo_exists(): disable_controls(form)
        else:
            for control,state in self._busy_widget_states:
                if control.winfo_exists(): control.configure(state=state)
            self._busy_widget_states=[]
        self._refresh_help()

    def _on_tab_changed(self,event=None):
        self._refresh_help()
        if not self._session_active(): return
        if self.busy:
            self._pending_page_load=True
            return
        self._pending_page_load=False
        selected=self.tabs.select()
        example_pending=self._help_example_pending
        self._help_example_pending=False
        if selected==str(self.pages['Pacientes']):
            if example_pending:
                self._load_help_example()
            else:
                self.patient_search_view.load()
        elif selected==str(self.pages['Agenda']): self.agenda_view.load()
        elif selected==str(self.pages['Cobros']) and not self.billing_view.loaded: self.billing_view.load()
        elif selected==str(self.pages['Hospitalización']): self.hospitalization_view.load()
        elif selected==str(self.pages['Administración']): self._load_administration_page()
        elif selected==str(self.pages['Consultas']): self._load_consultation_page()
        elif selected==str(self.pages['Inicio']) and self._counts_dirty: self.refresh_counts()

    def _help_screen(self):
        if not self._session_active():
            return 'Conexión'
        selected=self.tabs.select()
        if (selected==str(self.pages['Administración'])
                and self.administration_tabs.select()==str(self.users_page)
                and self._allowed('users')):
            return 'Usuarios y roles'
        return next((name for name,page in self.pages.items() if str(page)==selected),'Inicio')

    def _help_allows(self,permission,writes):
        if writes and (not self._session_active() or self.read_only):
            return False
        return permission is None or (self._session_active() and self._allowed(*permission))

    def _refresh_help(self):
        window=self.help_window
        if window is None or not window.winfo_exists():
            return
        screen=self._help_screen()
        context=(screen,self.service,getattr(self.service,'session',None),self.read_only)
        if context!=self._help_context:
            self._help_highlight.clear()
            self._help_context=context
            window.show_screen(screen)

    def show_help(self,event=None):
        if self.help_window is None or not self.help_window.winfo_exists():
            from .help_view import HelpWindow
            self._help_context=None
            self._help_example_patient=None
            self.help_window=HelpWindow(self,screen=self._help_screen(),allows=self._help_allows,
                                        open_destination=self._help_open_destination,point=self._help_point,
                                        run_example=self._help_run_example,has_example=self._help_has_example)
            self._refresh_help()
        self.help_window.focus_help()
        return 'break' if event is not None else self.help_window

    def _help_has_example(self):
        return (self._session_active() and self._can_open_billing()
                and all(self._allowed('read',table) for table in
                        ('patient_record','citas','consultas','consulta_diagnosticos','diagnosticos')))

    def _help_run_example(self,action):
        if not self._help_has_example():
            return 'Para probar el caso, entra con acceso a diagnóstico, agenda y cobros.'
        if self.busy:
            return 'Espera a que termine la consulta en curso y vuelve a pulsar este botón.'
        try:
            self._require_service()
        except (ValueError,ServiceError) as error:
            return str(error)
        if action=='open_patients':
            self._help_example_patient=None
            if self._help_open_destination('Pacientes','patient_search'):
                return 'Pacientes está abierto. En el siguiente paso puedes probar los filtros.'
            return 'Abre la pestaña Pacientes para seguir.'
        if action=='load_filters':
            if self.tabs.select()==str(self.pages['Pacientes']):
                self._load_help_example()
            else:
                self._help_example_pending=True
                if not self._help_open_destination('Pacientes'):
                    self._help_example_pending=False
                    return 'Abre la pestaña Pacientes para cargar los filtros.'
            return 'Al terminar la búsqueda, revisa la lista de Pacientes.'
        if action not in ('show_record','show_appointments','show_billing'):
            return ''

        from .help_example import DEMO_EXAMPLE_FILTERS, EXAMPLE_FILTERS
        if self.tabs.select()==str(self.pages['Pacientes']):
            self._help_example_patient=None
            for filters in (EXAMPLE_FILTERS,DEMO_EXAMPLE_FILTERS):
                row=self.patient_search_view.selected_matching_search(filters)
                if row:
                    self._help_example_patient=(row['paciente_id'],row['nombre_completo'],filters['diagnosis'])
                    break
        if self._help_example_patient is None:
            self._help_open_destination('Pacientes')
            return 'Selecciona una fila de los resultados del ejemplo. Si hace falta, vuelve a cargar los filtros.'
        patient_id,patient_name,diagnosis=self._help_example_patient
        if action=='show_record':
            self.open_patient_record(patient_id)
            return f'En el expediente, abre Diagnósticos y consulta el código {diagnosis}.'
        if action=='show_appointments':
            self.open_patient_agenda(patient_id,patient_name)
            return 'Agenda muestra las citas del paciente elegido. Revisa la columna Estado.'
        self.open_billing(patient_id,patient_name)
        return 'Selecciona una factura emitida con pago y saldo cero. Abre Historial de pagos.'

    def _load_help_example(self):
        from .help_example import DEMO_EXAMPLE_FILTERS, EXAMPLE_FILTERS, EXAMPLE_NO_MATCH
        self._help_example_patient=None
        if not self._help_has_example():
            return
        window=self.help_window

        def ready(filters,result):
            total=result['total']
            if (not total and filters is EXAMPLE_FILTERS
                    and self.tabs.select()==str(self.pages['Pacientes'])
                    and window is not None and window.winfo_exists() and self._help_has_example()):
                self.patient_search_view.load_example(DEMO_EXAMPLE_FILTERS,
                    on_loaded=lambda result:ready(DEMO_EXAMPLE_FILTERS,result))
                return
            message=(f'Coincidencias con los filtros del ejemplo: {total}. Selecciona una fila en Pacientes.'
                     if total else EXAMPLE_NO_MATCH)

            def show_result():
                if window is not None and self.help_window is window and window.winfo_exists():
                    window.set_example_feedback(message)

            self.after_idle(show_result)

        self.patient_search_view.load_example(EXAMPLE_FILTERS,on_loaded=lambda result:ready(EXAMPLE_FILTERS,result))

    def _help_open_destination(self,section,target=None):
        if self.busy:
            return False
        if section=='Conexión':
            self.set_connection_visible(True)
        else:
            if not self._session_active():
                return False
            page_name='Administración' if section=='Usuarios y roles' else section
            page=self.pages.get(page_name)
            if page is None or self.tabs.tab(page,'state')!='normal':
                return False
            if section=='Usuarios y roles':
                if not self._allowed('users'):
                    return False
                self.open_users()
            else:
                if section=='Administración':
                    self.administration_tabs.select(self.admin_main_page)
                elif section=='Consultas' and target=='consultations' and self._allowed('read','consultas'):
                    self.consultation_tabs.select(self.clinical_page)
                self.tabs.select(page)
            self._refresh_help()
        if target:
            self.after_idle(self._help_point,target)
        return True

    def _help_point(self,target):
        from .help_targets import help_widget
        if target=='open_hospital' and not self._connection_visible and not self.busy:
            self.set_connection_visible(True)
        if target=='billing_ticket' and self.tabs.select()==str(self.pages['Cobros']):
            self.billing_view.detail_tabs.select(self.billing_view.payment_page)
        self.update_idletasks()
        widget=help_widget(self,target)
        if not self._help_highlight.show(widget):
            return False
        window=self.help_window
        if window is not None and window.winfo_viewable():
            self._move_help_away(window,widget)
        return True

    def _move_help_away(self,window,widget):
        x,y=widget.winfo_rootx(),widget.winfo_rooty()
        right,bottom=x+widget.winfo_width(),y+widget.winfo_height()
        wx,wy=window.winfo_rootx(),window.winfo_rooty()
        width,height=window.winfo_width(),window.winfo_height()
        if wx>=right or wy>=bottom or wx+width<=x or wy+height<=y:
            return
        left,top=self.winfo_rootx(),self.winfo_rooty()
        max_x,max_y=left+self.winfo_width()-width,top+self.winfo_height()-height
        for next_x,next_y in ((right+16,wy),(x-width-16,wy),(wx,bottom+16),(wx,y-height-32)):
            if max(0,left)<=next_x<=max_x and max(0,top)<=next_y<=max_y:
                window.geometry(f'{next_x:+d}{next_y:+d}')
                break

    def focus_search(self,event=None):
        if self.busy: return 'break'
        if self._session_active() and self._allowed('read','pacientes'):
            self.open_patients()
            self.patient_search_view.focus_search()
            return 'break'
        self.tabs.select(self.pages['Registros'])
        self.search_entry.focus_set()
        return 'break'

    def _read_config(self):
        # El perfil local es opcional y vive fuera del repositorio. Nunca se
        # copia su contraseña al formulario ni al archivo de preferencias.
        for path in (CONFIG, ROOT.parent/'mysql_local'/'privado'/'configuracion.json'):
            try:
                data=json.loads(path.read_text(encoding='utf-8'))
                result={key:value for key,value in data.items() if key in ('host','port','user','database') and isinstance(value,(str,int))}
                if result: return result
            except (OSError,ValueError,AttributeError): pass
        return {}

    def _settings(self):
        values={key:var.get().strip() if key!='password' else var.get() for key,var in self.connection_vars.items()}
        try: values['port']=int(values['port'])
        except ValueError: raise ValueError('El puerto debe ser un número, por ejemplo 3306.')
        return Settings(**values)

    def _save_config(self):
        try:
            if self.remember.get():
                data={key:var.get().strip() for key,var in self.connection_vars.items() if key!='password'}
                CONFIG.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            elif CONFIG.exists(): CONFIG.unlink()
        except OSError:
            messagebox.showinfo('Conexión sin recordar','La operación de MySQL terminó. No se pudieron guardar las preferencias en esta carpeta; tendrás que escribir la conexión la próxima vez.',parent=self)

    def _poll(self):
        if self._closing: return
        owners=getattr(self,'_pending_ui_jobs',{})
        try:
            while True:
                token,ok,value=self._jobs.get_nowait()
                owner=owners.get(token)
                if owner is None: continue
                if owner[2].is_alive():
                    # The worker must release its task/traceback before Tk can
                    # release the UI-owned callback and its captured widgets.
                    self._jobs.put((token,ok,value))
                    break
                task,callback,_thread=owners.pop(token)
                owner=None; task=None
                self.busy=False; self.progress.stop(); self._set_ui_busy(False)
                try:
                    if ok:
                        try:
                            previous_status=self.status.get()
                            callback(value)
                            if not self.busy and self.status.get()==previous_status:
                                self.status.set('Listo.')
                        except (ServiceError,ValueError,OSError) as exc: self._error(str(exc))
                        except tk.TclError:
                            self.status.set('La operación terminó. Pulsa Actualizar para volver a cargar los datos de la ventana.')
                    else: self._error(value)
                finally:
                    # Closed forms contain callback/Variable cycles. Finalize
                    # them here, on their Tcl interpreter's owning thread.
                    callback=None; value=None; _thread=None
                    gc.collect()
                if self._pending_page_load and not self.busy:
                    self._pending_page_load=False
                    self._on_tab_changed()
        except queue.Empty: pass
        if not self._closing: self._poll_after=self.after(80,self._poll)

    def _run(self,label,task,callback):
        if self._closing: return
        if self.busy:
            self.status.set('Espera a que termine la operación actual.'); return
        self.busy=True; self.status.set(label); self.progress.start(12)
        self._set_ui_busy(True)
        # Collect previously closed forms before a provider's allocations can
        # trigger cyclic collection on a background thread. Automatic GC stays on.
        gc.collect()
        owners=getattr(self,'_pending_ui_jobs',None)
        if owners is None:
            owners={}; self._pending_ui_jobs=owners
        token=object()
        def worker(jobs,operation,job_token):
            # No self or UI callback is captured or placed in the result queue.
            try: jobs.put((job_token,True,operation()))
            except (ServiceError,ValueError,OSError) as exc: jobs.put((job_token,False,str(exc)))
            except Exception:
                jobs.put((job_token,False,'Ocurrió un error inesperado. Revisa la conexión y vuelve a abrir el programa. No se guardó información de contraseña en registros.'))
        thread=threading.Thread(target=worker,args=(self._jobs,task,token),daemon=True)
        owners[token]=(task,callback,thread)
        try: thread.start()
        except Exception:
            owners.pop(token,None)
            self.busy=False; self.progress.stop(); self._set_ui_busy(False)
            raise

    def _error(self,text):
        self.status.set('No se completó la operación. '+text)
        messagebox.showerror('Revisa estos datos',text,parent=self)
        if self.service is not None and getattr(self.service,'require_login',False) and getattr(self.service,'session',None) is None:
            self._clear_session_data()
            self.status.set('Tu sesión terminó o sus permisos cambiaron. Pulsa Iniciar sesión para entrar de nuevo.')

    def _require_service(self):
        if self.service is None: raise ValueError('Primero pulsa Abrir hospital.')
        if not self._session_active(): raise ValueError('Inicia sesión con tu usuario del hospital.')
        # A form must not silently switch databases when the connection boxes change.
        if self._settings()!=self.service.settings: raise ValueError('Cambiaste la conexión. Pulsa Abrir hospital para trabajar con esos datos.')
        return self.service

    def _session_active(self):
        return self.service is not None and not (getattr(self.service,'require_login',False)
                                                 and getattr(self.service,'session',None) is None)

    def _allowed(self,action,target=None):
        if self.service is None: return False
        permission=getattr(self.service,'can',None)
        try: return bool(permission(action,target)) if callable(permission) else True
        except (ServiceError,ValueError): return False

    def _session_summary(self):
        session=getattr(self.service,'session',None)
        username=getattr(session,'username','')
        roles=getattr(session,'roles',())
        if not isinstance(username,str) or not isinstance(roles,(tuple,list,set,frozenset)):
            return 'Solo consulta' if self.read_only else 'Administración del proyecto'
        labels={'ADMINISTRACION':'Superusuario','MEDICO':'Médico','RECEPCION':'Recepción',
                'FARMACIA':'Farmacia','LABORATORIO':'Laboratorio','ENFERMERIA':'Enfermería'}
        names=', '.join(labels.get(role,role.title()) for role in sorted(roles))
        return f'Sesión: {username} · {names}'+(' · conexión de solo consulta' if self.read_only else '')

    def _clear_session_data(self):
        self._help_highlight.clear()
        self._help_example_patient=None
        self._help_example_pending=False
        previous=self.service
        if previous is not None and callable(getattr(previous,'logout',None)): previous.logout()
        self.service=None; self.catalog=[]; self.metadata={}; self.current_table=None; self.workflows_data=[]
        self._loaded_records_table=None
        self._auth_service=None
        self._pending_page_load=False
        for window in list(self.winfo_children()):
            if isinstance(window,tk.Toplevel) and window.winfo_exists(): window.destroy()
        for name in ('patient_window','details_window','active_form_window','record_chooser_window','user_form_window','login_window'):
            window=getattr(self,name,None)
            if window is not None and window.winfo_exists(): window.destroy()
            setattr(self,name,None)
        self.active_form=None
        self.search.set(''); self.offset=0; self.all_columns.set(False)
        self.patient_status.set('Todos')
        self.report_search.set(''); self.workflow_search.set(''); self.workflow_category.set('Todas las acciones')
        self.module_picker.configure(values=['Todas las áreas']); self.module_picker.set('Todas las áreas')
        self.table_note.set('Inicia sesión para ver los registros del hospital.')
        self.workflow_description.set('Inicia sesión para elegir una acción.'); self.workflow_filter_note.set('')
        self.home_note.set('Inicia sesión con tu cuenta del hospital para empezar.')
        self.count_summary.set('Todavía no hay una sesión abierta.'); self._counts_dirty=False; self._report_loaded=False
        self._detail_visible=False; self.detail_frame.pack_forget(); self.detail_button.configure(text='Ver resumen por tipo de registro')
        self._workflow_return=None
        for view in (self.agenda_view,self.clinical_view,self.admin_view,self.user_view,self.hospitalization_view,
                     self.patient_search_view,self.billing_view,self.task_navigation): view.reset()
        self.record_grid.fill([],[]); self.report_grid.fill([],[]); self.count_grid.fill([],[])
        for value in self.card_vars.values(): value.set('—')
        self.pagination.set(''); self.report_note.set(''); self.report_offset=self.report_total=0
        self.reports_data=[]; self.report_picker.configure(values=()); self.report_picker.set('')
        self.table_picker.configure(values=()); self.table_picker.set('')
        self.workflow_picker.configure(values=()); self.workflow_picker.set('')
        for child in self.workflow_scroll.body.winfo_children(): child.destroy()
        self.workflow_form=None; self.workflow_current=None; self.workflow_result.set('')
        self.read_only=False; self.connection_badge.set('Sesión cerrada')
        self._set_ui_busy(False)

    def toggle_session(self):
        if self.busy: return
        if self.service is None: return self.open_hospital()
        self._clear_session_data()
        self.status.set('Sesión cerrada. Tus datos guardados siguen en la base. Pulsa Iniciar sesión para entrar otra vez.')

    def reauthenticate_user(self):
        if self.busy: return
        self._clear_session_data()
        self.open_hospital()

    def change_password(self):
        from .account_views import show_change_password
        return show_change_password(self)

    def open_audit_history(self):
        from .audit_views import show_audit_history
        return show_audit_history(self)

    def test_connection(self):
        try: service=HospitalService(self._settings())
        except (ValueError,ServiceError) as exc: return self._error(str(exc))
        def success(result):
            self._save_config()
            if not result.get('database_exists'):
                text='El servidor respondió. La base indicada no existe todavía. Pulsa Crear base con ejemplos para crearla, o revisa el nombre si ya tenías una base.'
            elif result.get('compatible'):
                text='La base ya existe y se encontraron las tablas del hospital. Pulsa Abrir hospital para trabajar con tus datos; no necesitas crearla de nuevo.'
            else:
                text='El servidor respondió, pero la base está incompleta o no contiene las tablas del hospital. Revisa el nombre de la base o utiliza otro nombre para crear una nueva. No se reemplazó ningún dato.'
            self.status.set(text)
            messagebox.showinfo('Conexión correcta',text,parent=self)
        self._run('Probando conexión con el servidor...',service.test_connection,success)

    def install_demo(self):
        if self.service is not None and not self._allowed('admin'):
            return self._error('Solo el superusuario puede crear otra base desde una sesión abierta.')
        owner=self.service
        try: service=HospitalService(self._settings())
        except (ValueError,ServiceError) as exc: return self._error(str(exc))
        if not messagebox.askyesno('Crear base con ejemplos','Se creará una base NUEVA llamada '+service.settings.database+' con 36 tablas, 789 registros y los nombres y contactos completados del proyecto. Si ya existe, la aplicación se detendrá sin reemplazarla.\n\n¿Crear esta base nueva?',parent=self): return
        def success(result):
            self._save_config(); self.status.set('Base creada con ejemplos. Pulsa Abrir hospital para ver y agregar registros.')
            messagebox.showinfo('Base lista','Se creó la demostración. Pulsa Abrir hospital. En Inicio verás cuántos registros tiene cada tabla.',parent=self)
        def install():
            if owner is not None: owner._require_permission('admin')
            return service.install_demo()
        self._run('Creando las 36 tablas y cargando los ejemplos. Espera...',install,success)

    def open_hospital(self):
        if self.busy: return
        previous=getattr(self,'login_window',None)
        if previous is not None and previous.winfo_exists():
            previous.lift(); previous.focus_set(); return
        try: service=HospitalService(self._settings(),require_login=True)
        except (ValueError,ServiceError) as exc: return self._error(str(exc))
        self._clear_session_data()
        self._auth_service=service
        def ready(result):
            validation,bootstrap=result
            self._authenticate_service(service,validation,bootstrap)
        self._run('Comprobando la conexión y el acceso al hospital...',
            lambda:(service.validate_schema(),service.bootstrap_required()),ready)

    def _authenticate_service(self,service,validation,bootstrap):
        from .login_views import show_login
        def authenticated(_session):
            if self._settings()!=service.settings:
                service.logout()
                return self._error('La conexión cambió. Vuelve a abrir el hospital.')
            self._finish_open_hospital(service,validation)
        def cancelled():
            service.logout(); self._auth_service=None
            self.status.set('No se inició sesión. Pulsa Iniciar sesión cuando quieras entrar.')
        self.login_window=show_login(self,service,authenticated,bootstrap=bootstrap,on_cancel=cancelled)

    def _finish_open_hospital(self,service,validation):
        def task():
            return service.tables(),service.counts(),service.workflows(),service.list_reports(),validation
        def success(data):
            self.service=service; self.catalog,counts,self.workflows_data,reports,validation=data
            self.read_only=bool(validation.get('read_only'))
            self.agenda_view.reset()
            self.clinical_view.reset()
            self.admin_view.reset()
            self.user_view.reset()
            self.hospitalization_view.reset()
            self.patient_search_view.reset()
            self.billing_view.reset()
            self.task_navigation.reset()
            for name in ('patient_window','details_window'):
                window=getattr(self,name,None)
                if window is not None and window.winfo_exists(): window.destroy()
            if self.read_only:
                self.catalog=[dict(t,can_create=False,can_update=False,can_delete=False,note='Conexión de solo consulta. Puedes ver y exportar los registros de tu perfil.') for t in self.catalog]
            self.workflow_save_button.configure(state='disabled' if self.read_only else 'normal')
            self.cleanup_button.configure(state='disabled' if self.read_only else 'normal')
            self.metadata={}; self._save_config()
            for child in self.workflow_scroll.body.winfo_children(): child.destroy()
            self.workflow_form=None; self.workflow_current=None; self.workflow_picker.set('')
            self.workflow_category.set('Todas las acciones'); self.workflow_search.set('')
            self.workflow_description.set('Elige una operación para esta base.'); self.workflow_result.set('')
            self.report_grid.fill([],[]); self.report_note.set(''); self.record_grid.fill([],[])
            self.module_picker.configure(values=['Todas las áreas']+list(dict.fromkeys(t['module'] for t in self.catalog)))
            self.module_picker.set('Todas las áreas')
            self.table_picker.configure(values=[self._table_label(t) for t in self.catalog])
            first=next((i for i,t in enumerate(self.catalog) if t['name']=='pacientes'),0)
            self.table_picker.current(first); self.current_table=self.catalog[first]['name']
            self.filter_workflows()
            self.report_picker.configure(values=[r['label'] for r in reports]); self.reports_data=reports
            self.report_search.set(''); self.report_offset=0; self.report_total=0; self._report_loaded=False
            if reports: self.report_picker.current(0)
            self._show_counts(counts)
            self._counts_dirty=False
            self.home_note.set('Abre Pacientes, Agenda o Cobros desde las pestañas disponibles. Para otras tareas, elige un área.')
            self.connection_badge.set(('Solo consulta' if self.read_only else 'Conectado')+' · '+service.settings.database)
            self.set_connection_visible(False)
            self._set_ui_busy(False)
            self.status.set('Hospital abierto. Elige una tarea de tu área para empezar.')
            self.tabs.select(self.pages['Inicio'])
            self.offset=0; self.load_records()
        self._run('Abriendo el hospital y contando los registros...',task,success)

    def _build_home(self):
        self.home_scroll=ScrollFrame(self.pages['Inicio']); self.home_scroll.pack(fill='both',expand=True)
        page=self.home_scroll.body
        ttk.Label(page,text='Trabajar en el hospital',font=('Segoe UI',17,'bold')).pack(anchor='w')
        self.home_note=tk.StringVar(value='Abre tu base con los datos de conexión de arriba para comenzar.')
        ttk.Label(page,textvariable=self.home_note,style='Subtitle.TLabel',wraplength=920).pack(anchor='w',pady=(4,12))
        ttk.Label(page,textvariable=self.access_mode,style='Subtitle.TLabel',wraplength=920).pack(anchor='w',pady=(0,8))
        self.cards=ttk.Frame(page); self.cards.pack(fill='x')
        self.card_vars={}; self.home_actions=[]
        for i,(key,label) in enumerate([('pacientes','Pacientes'),('medicos','Médicos'),('medicamentos','Medicamentos'),('recetas','Recetas'),('_total','Registros visibles')]):
            self.cards.columnconfigure(i,weight=1,uniform='cards')
            frame=ttk.Frame(self.cards,style='White.TFrame',padding=(12,6)); frame.grid(row=0,column=i,sticky='nsew',padx=(0,8 if i<4 else 0))
            var=tk.StringVar(value='—'); self.card_vars[key]=var
            ttk.Label(frame,textvariable=var,font=('Segoe UI',19,'bold'),style='White.TLabel').pack(anchor='w')
            ttk.Label(frame,text=label,style='WhiteHint.TLabel').pack(anchor='w',pady=(3,0))
        from .task_navigation import TaskNavigationView
        quick=ttk.Frame(page); quick.pack(fill='both',expand=True,pady=(10,6)); self.quick_actions_frame=quick
        self.task_navigation=TaskNavigationView(quick,self)
        self.task_navigation.pack(fill='both',expand=True)
        self.home_actions=self.task_navigation.action_buttons
        tools=ttk.Frame(page,style='White.TFrame',padding=(14,9)); tools.pack(side='bottom',fill='x',pady=(10,0)); self.home_tools=tools
        ttk.Label(tools,text='Copias y mantenimiento',style='WhiteHint.TLabel').pack(anchor='w',pady=(0,6))
        toolbuttons=ttk.Frame(tools,style='White.TFrame'); toolbuttons.pack(fill='x')
        self.backup_button=ttk.Button(toolbuttons,text='Crear respaldo completo',command=self.backup); self.backup_button.pack(side='left')
        self.restore_button=ttk.Button(toolbuttons,text='Restaurar respaldo en base nueva',command=self.restore); self.restore_button.pack(side='left',padx=8)
        self.cleanup_button=ttk.Button(toolbuttons,text='Completar datos del proyecto',command=self.complete_project_data); self.cleanup_button.pack(side='left')
        detailbar=ttk.Frame(page); detailbar.pack(fill='x',pady=(0,5)); self.database_detail_bar=detailbar
        self.detail_button=ttk.Button(detailbar,text='Ver resumen por tipo de registro',command=self.toggle_database_detail); self.detail_button.pack(side='left')
        ttk.Button(detailbar,text='Actualizar resumen',command=self.refresh_counts).pack(side='right')
        self.detail_frame=ttk.Frame(page)
        self.count_summary=tk.StringVar(value='Todavía no hay una base abierta.')
        ttk.Label(self.detail_frame,textvariable=self.count_summary,wraplength=920,style='Subtitle.TLabel').pack(anchor='w',pady=(3,7))
        self.count_grid=GridTable(self.detail_frame); self.count_grid.tree.configure(height=4); self.count_grid.pack(fill='both',expand=True)
        self._detail_visible=False
        self.welcome_instructions=ttk.Frame(page,style='White.TFrame',padding=(18,14))
        ttk.Label(self.welcome_instructions,text='Conecta tu base para empezar',font=('Segoe UI',13,'bold'),style='White.TLabel').pack(anchor='w')
        ttk.Label(self.welcome_instructions,text='1. Inicia MySQL en tu computadora.\n2. Completa los datos de conexión y pulsa Abrir hospital.\n3. Si todavía no tienes la base del proyecto, usa Crear base con ejemplos una sola vez.',style='White.TLabel',wraplength=850,justify='left').pack(anchor='w',pady=(8,0))
        self._home_connected=None

    def _show_home_for_connection(self,connected):
        if self._home_connected==connected: return
        self._home_connected=connected
        if connected:
            self.welcome_instructions.pack_forget()
            for frame in (self.cards,self.quick_actions_frame,self.database_detail_bar,self.home_tools): frame.pack_forget()
            self.quick_actions_frame.pack(fill='x',pady=(6,10))
            self.cards.pack(fill='x',pady=(8,6))
            self.database_detail_bar.pack(fill='x',pady=(0,5))
            self.home_tools.pack(fill='x',pady=(10,0))
        else:
            for frame in (self.cards,self.quick_actions_frame,self.database_detail_bar,self.detail_frame): frame.pack_forget()
            self.welcome_instructions.pack(fill='x',pady=(4,12),before=self.home_tools)

    def toggle_database_detail(self):
        self._detail_visible=not self._detail_visible
        if self._detail_visible:
            self.detail_frame.pack(fill='both',expand=True,before=self.home_tools)
            self.detail_button.configure(text='Ocultar detalle de las tablas')
        else:
            self.detail_frame.pack_forget()
            self.detail_button.configure(text='Ver resumen por tipo de registro')

    def new_patient(self):
        if self.read_only: return self._error('Tu cuenta permite consultar. Para registrar pacientes necesitas permisos de escritura.')
        if not self._allowed('create','pacientes'): return self._error('Tu rol no permite registrar pacientes.')
        self.goto_table('pacientes',after_load=self.new_record)

    def open_patients(self):
        if self.busy: return
        if not self._allowed('read','pacientes'): return self._error('Tu perfil no permite abrir Pacientes.')
        if self.tabs.select()==str(self.pages['Pacientes']):
            self.patient_search_view.load()
        else:
            self.tabs.select(self.pages['Pacientes'])

    def _can_open_billing(self):
        return all(self._allowed('read',table) for table in ('pacientes','facturas','factura_detalle','pagos'))

    def open_billing(self,patient_id=None,patient_name='',*,medicine=None,quantity=1):
        if self.busy: return
        if not self._can_open_billing(): return self._error('Tu perfil no permite abrir Cobros.')
        self.tabs.select(self.pages['Cobros'])
        if medicine is None:
            self.billing_view.show_patient(patient_id,patient_name)
        else:
            self.billing_view.show_patient(patient_id,patient_name,medicine=medicine,quantity=quantity)

    def open_pharmacy(self):
        if self.busy: return
        try:
            service=self._require_service()
            if not self._allowed('read','report:pendientes'):
                raise ValueError('Tu perfil no permite consultar las recetas de Farmacia.')
        except ValueError as error:
            return self._error(str(error))
        window=getattr(self,'pharmacy_window',None)
        if window is not None and window.winfo_exists():
            window.lift()
            window.focus_set()
            return
        from .pharmacy_view import PharmacyView
        self.pharmacy_window=PharmacyView(self,service,GridTable)

    def show_permissions(self):
        if self.busy or not self._session_active(): return
        window=tk.Toplevel(self)
        window.title('Mis permisos')
        window.transient(self)
        window.geometry('680x540')
        window.minsize(520,390)
        frame=ttk.Frame(window,padding=16)
        frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Mis permisos',font=('Segoe UI',16,'bold')).pack(anchor='w')
        ttk.Label(frame,text=self._session_summary(),wraplength=625).pack(anchor='w',pady=(5,8))
        session=getattr(self.service,'session',None)
        roles=getattr(session,'roles',())
        if 'MEDICO' in roles and 'ADMINISTRACION' not in roles:
            ttk.Label(frame,text='El acceso clínico se limita a tus pacientes y tus propias citas.',
                      wraplength=625).pack(anchor='w',pady=(0,8))
        ttk.Button(frame,text='Cerrar',command=window.destroy).pack(side='bottom',anchor='e',pady=(8,0))
        content=ttk.Frame(frame)
        content.pack(fill='both',expand=True)
        text=tk.Text(content,wrap='word',font=('Segoe UI',10),relief='flat',padx=12,pady=8)
        bar=ttk.Scrollbar(content,orient='vertical',command=text.yview)
        text.configure(yscrollcommand=bar.set)
        text.tag_configure('area',font=('Segoe UI',11,'bold'))
        bar.pack(side='right',fill='y')
        text.pack(fill='both',expand=True)
        descriptions={area:[task.title for task in tasks]
                      for area,tasks in self.task_navigation.permitted_tasks.items()}
        if not self.read_only:
            extra_actions=(('Atención','workflow','reprogramar_cita','Reprogramar cita'),
                           ('Atención','workflow','cancelar_cita','Cancelar cita'),
                           ('Pacientes','delete','pacientes','Dar de baja a un paciente'),
                           ('Pacientes','update','pacientes','Reactivar paciente'),
                           ('Cobros','create','facturas','Crear factura'),
                           ('Cobros','workflow','registrar_pago','Registrar pago y obtener el ticket'))
            for area,action,target,label in extra_actions:
                if self._allowed(action,target):
                    descriptions.setdefault(area,[]).append(label)
        for area,labels in descriptions.items():
            text.insert('end',area+'\n','area')
            text.insert('end','\n'.join('• '+label for label in labels)+'\n\n')
        text.configure(state='disabled')
        window.bind('<Escape>',lambda _event:window.destroy())

    def _invalidate_activity_choices(self):
        self.agenda_view.invalidate_choices()
        self.clinical_view.invalidate_choices()

    def new_doctor(self):
        from .admin_views import show_doctor_form
        show_doctor_form(self)

    def choose_new_record(self):
        from .admin_views import show_record_chooser
        show_record_chooser(self)

    def register_record(self,table):
        if table=='hospitalizaciones': return self.new_hospitalization()
        self.goto_table(table,after_load=self.new_record)

    def new_hospitalization(self):
        from .hospitalization_forms import show_admission_form
        return show_admission_form(self)

    def _build_hospitalization(self):
        from .hospitalization_views import HospitalizationView
        self.hospitalization_view=HospitalizationView(self.pages['Hospitalización'],self,GridTable)
        self.hospitalization_view.pack(fill='both',expand=True)

    def open_hospitalization(self,kind='internados'):
        if self.busy: return
        if self.service is None: return self._error('Inicia sesión para consultar las hospitalizaciones.')
        if not self._allowed('read','hospitalizaciones'): return self._error('Tu perfil no permite consultar las hospitalizaciones.')
        self.hospitalization_view.select_section(kind)
        if self.tabs.select()==str(self.pages['Hospitalización']): self.hospitalization_view.load()
        else: self.tabs.select(self.pages['Hospitalización'])

    def _build_administration(self):
        from .admin_views import AdministrationView, UserAccountsView
        self.administration_tabs=ttk.Notebook(self.pages['Administración']); self.administration_tabs.pack(fill='both',expand=True)
        self.admin_main_page=ttk.Frame(self.administration_tabs,padding=8)
        self.users_page=ttk.Frame(self.administration_tabs,padding=8)
        self.administration_tabs.add(self.admin_main_page,text='Directorio y catálogos')
        self.administration_tabs.add(self.users_page,text='Usuarios y roles')
        self.admin_view=AdministrationView(self.admin_main_page,self,GridTable)
        self.admin_view.pack(fill='both',expand=True)
        self.user_view=UserAccountsView(self.users_page,self,GridTable)
        self.user_view.pack(fill='both',expand=True)
        self.administration_tabs.bind('<<NotebookTabChanged>>',self._load_administration_page)

    def _load_administration_page(self,event=None):
        self._refresh_help()
        if not self._session_active() or self.tabs.select()!=str(self.pages['Administración']): return
        if self.busy:
            self._pending_page_load=True; return
        if self.administration_tabs.select()==str(self.users_page):
            if self._allowed('users'): self.user_view.load()
        else: self.admin_view.load()

    def open_users(self):
        if self.busy: return
        if not self._allowed('users'): return self._error('Solo el superusuario puede administrar usuarios y roles.')
        self.administration_tabs.tab(self.users_page,state='normal')
        self.administration_tabs.select(self.users_page)
        if self.tabs.select()==str(self.pages['Administración']): self.user_view.load()
        else: self.tabs.select(self.pages['Administración'])

    def create_account(self):
        from .admin_views import show_user_form
        return show_user_form(self)

    def open_administration(self):
        if self.busy: return
        if self.service is None: return self._error('Primero pulsa Abrir hospital.')
        if not self._allowed('read','medicos'): return self._error('Tu perfil no permite consultar el directorio médico.')
        self.administration_tabs.select(self.admin_main_page)
        self.admin_view.reset()
        if self.tabs.select()==str(self.pages['Administración']): self.admin_view.load()
        else: self.tabs.select(self.pages['Administración'])

    def open_clinical_activity(self):
        if self.busy: return
        if self.service is None: return self._error('Primero pulsa Abrir hospital.')
        if not self._allowed('read','consultas'): return self._error('Tu perfil no permite consultar las atenciones médicas.')
        self.consultation_tabs.select(self.clinical_page)
        if self.tabs.select()==str(self.pages['Consultas']): self.clinical_view.load()
        else: self.tabs.select(self.pages['Consultas'])

    def open_agenda(self,clear=False):
        if self.busy: return
        if self.service is None: return self._error('Primero pulsa Abrir hospital.')
        if not self._allowed('read','citas'): return self._error('Tu perfil no permite consultar la agenda.')
        if clear: self.agenda_view.reset()
        if self.tabs.select()==str(self.pages['Agenda']): self.agenda_view.load()
        else: self.tabs.select(self.pages['Agenda'])

    def open_patient_agenda(self,patient_id,patient_name=''):
        if self.busy: return
        if not self._allowed('read','citas'): return self._error('Tu perfil no permite consultar la agenda.')
        self.agenda_view.select_patient(patient_id,patient_name)
        self.open_agenda()

    def _build_agenda(self):
        from .patient_views import AgendaView
        self.agenda_view=AgendaView(self.pages['Agenda'],self,GridTable)
        self.agenda_view.pack(fill='both',expand=True)

    def open_patient_record(self,paciente_id=None):
        if self.busy: return
        try:
            service=self._require_service()
            if paciente_id is None:
                row=self.record_grid.selected()
                if self.current_table!='pacientes' or row is None: raise ValueError('Selecciona un paciente para abrir su expediente.')
                paciente_id=row['paciente_id']
        except ValueError as exc: return self._error(str(exc))
        def ready(payload):
            from .patient_views import show_patient_record
            self.patient_window=show_patient_record(self,payload,GridTable)
        self._run('Reuniendo el expediente del paciente...',lambda:service.patient_record(paciente_id),ready)

    def schedule_selected_patient(self):
        row=self.record_grid.selected()
        if self.current_table!='pacientes' or row is None: return self._error('Selecciona un paciente para agendar su cita.')
        if not row.get('activo'): return self._error('Este paciente está inactivo. Puedes consultar su expediente; para agendar, revisa su registro primero.')
        self.goto_workflow('agendar_cita',initial={'paciente_id':row['paciente_id']})

    def goto_workflow(self,name,initial=None):
        if self.busy: return
        try:
            self._require_service()
            if not self._allowed('workflow',name): raise ValueError('Tu rol no permite realizar esa operación.')
            if self.read_only: raise ValueError('Tu cuenta permite consultar. Para guardar operaciones necesitas permisos de escritura.')
            index=next(i for i,w in enumerate(self.workflows_data) if w['name']==name)
        except (ValueError,StopIteration) as exc: return self._error(str(exc) or 'No se encontró esa operación.')
        self._workflow_return=None
        if initial and name in ('alta_hospitalaria','asignar_camilla') and self.tabs.select()==str(self.pages['Hospitalización']):
            self._workflow_return='internados' if name=='alta_hospitalaria' else 'camas'
        self.workflow_category.set('Todas las acciones'); self.workflow_search.set(''); self.filter_workflows()
        self.tabs.select(self.pages['Operaciones']); self.workflow_picker.current(index)
        self.select_workflow(initial=initial)

    def goto_report(self,name):
        if self.busy: return
        try:
            self._require_service()
            index=next(i for i,r in enumerate(self.reports_data) if r['name']==name)
        except (ValueError,StopIteration) as exc: return self._error(str(exc) or 'No se encontró esa consulta.')
        self.consultation_tabs.select(self.report_page)
        self.report_search.set(''); self.report_offset=0
        self.report_picker.current(index)
        if self.tabs.select()==str(self.pages['Consultas']): self.show_report()
        else: self.tabs.select(self.pages['Consultas'])

    def complete_project_data(self):
        try:
            service=self._require_service()
            if not self._allowed('admin'): raise ValueError('Solo el superusuario puede ejecutar el mantenimiento del proyecto.')
            if self.read_only: raise ValueError('Esta actualización necesita una cuenta de MySQL con permisos de escritura y administración de reglas.')
        except ValueError as exc: return self._error(str(exc))
        from .data_cleanup import preview_cleanup, apply_cleanup
        from .tests.audit_data import scan_service, cleanup_review_message
        def show_review(plan_report,audit_report,*,applied=False,audit_error=None):
            review=cleanup_review_message(plan_report,audit_report,applied=applied,audit_error=audit_error)
            self.status.set(review['status'])
            show=messagebox.showwarning if review['warning'] else messagebox.showinfo
            show(review['title'],review['message'],parent=self)
        def preview_task():
            service._require_permission('admin')
            return preview_cleanup(service.settings),scan_service(service.settings)
        def preview_ready(review):
            result,audit=review
            if not result['cells']:
                show_review(result,audit)
                return
            path=filedialog.asksaveasfilename(parent=self,title='Guardar respaldo antes de completar los datos',defaultextension='.hospital.json',initialfile='antes_de_completar_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.hospital.json',filetypes=[('Respaldo completo del hospital','*.hospital.json')])
            if not path: return
            audit_note=f"La búsqueda encontró {audit['matching_cells']} campos con marcadores de relleno. Se volverá a revisar toda la base al terminar."
            if result.get('skipped_cells'):
                audit_note+=f" Se conservarán {result['skipped_cells']} campos que difieren del plan para que el equipo los revise."
            if not messagebox.askyesno('Completar datos del proyecto',f"Se actualizarán {result['cells']} campos reconocidos en {result['rows']} registros de {len(result['tables'])} tablas. Primero se guardará un respaldo completo. Se conservarán los identificadores, cantidades, fechas y campos que el equipo ya haya personalizado.\n\n{audit_note}\n\nCierra otras ventanas o programas conectados a esta base durante la actualización. ¿Continuar?",parent=self): return
            def apply_and_review():
                service._require_permission('admin')
                report=apply_cleanup(service.settings,path)
                try: return report,scan_service(service.settings),None
                except (ServiceError,ValueError,OSError) as exc: return report,None,str(exc)
            def success(review):
                report,after,error=review
                show_review(report,after,applied=True,audit_error=error)
                self.load_records()
            self._run('Guardando respaldo y actualizando los datos reconocidos...',apply_and_review,success)
        self._run('Revisando el plan y buscando marcadores en toda la base...',preview_task,preview_ready)

    def _show_counts(self,counts):
        total=sum(counts.values()); empty=sum(n==0 for n in counts.values())
        for key,var in self.card_vars.items(): var.set(str(total if key=='_total' else counts[key]) if key=='_total' or key in counts else 'Sin acceso')
        labels={t['name']:t['label'] for t in self.catalog}
        self.count_grid.fill(['tabla','registros','estado'],[{'tabla':labels.get(t,t)+' ('+t+')','registros':n,'estado':'Con datos' if n else 'Sin registros'} for t,n in counts.items()])
        self.count_grid.tree.column('tabla',width=660,stretch=True)
        self.count_grid.tree.column('registros',width=130)
        self.count_grid.tree.column('estado',width=190)
        self.count_summary.set(f'{len(counts)} tablas autorizadas · {total} registros visibles · {empty} tablas vacías. No incluye áreas fuera de tu perfil.')
        self._counts_dirty=False

    def refresh_counts(self):
        try: service=self._require_service()
        except ValueError as exc: return self._error(str(exc))
        self._run('Actualizando conteos...',service.counts,lambda data:(self._show_counts(data),self.status.set('Conteos actualizados.')))

    @staticmethod
    def _table_label(table): return f"{table['label']} · {table['module']}"

    def _build_records(self):
        page=self.pages['Registros']
        heading=ttk.Frame(page); heading.pack(fill='x',pady=(0,10))
        ttk.Label(heading,text='Otros registros y catálogos',font=('Segoe UI',16,'bold')).pack(side='left')
        self.choose_record_button=ttk.Button(heading,text='Agregar otro registro',command=self.choose_new_record)
        self.choose_record_button.pack(side='right')
        line=ttk.Frame(page); line.pack(fill='x')
        ttk.Label(line,text='Área').pack(side='left',padx=(0,7))
        self.module_picker=ttk.Combobox(line,state='readonly',width=22,values=['Todas las áreas'])
        self.module_picker.set('Todas las áreas'); self.module_picker.pack(side='left',padx=(0,14))
        self.module_picker.bind('<<ComboboxSelected>>',self.select_module)
        ttk.Label(line,text='Tipo de registro').pack(side='left',padx=(0,7))
        self.table_picker=ttk.Combobox(line,state='readonly',width=55)
        self.table_picker.pack(side='left',fill='x',expand=True); self.table_picker.bind('<<ComboboxSelected>>',self.select_table)
        ttk.Button(line,text='Actualizar',command=self.load_records).pack(side='right',padx=(8,0))
        searchline=ttk.Frame(page); searchline.pack(fill='x',pady=(11,9))
        ttk.Label(searchline,text='Buscar').pack(side='left',padx=(0,8))
        self.search=tk.StringVar(); self.search_entry=ttk.Entry(searchline,textvariable=self.search,width=29)
        self.search_entry.pack(side='left',fill='x',expand=True); self.search_entry.bind('<Return>',lambda e:self.search_records())
        ttk.Button(searchline,text='Buscar',command=self.search_records).pack(side='left',padx=6)
        ttk.Button(searchline,text='Limpiar',command=self.clear_search).pack(side='left')
        self.patient_filter_frame=ttk.Frame(searchline)
        ttk.Label(self.patient_filter_frame,text='Estado').pack(side='left',padx=(0,6))
        self.patient_status=tk.StringVar(value='Todos')
        self.patient_status_picker=ttk.Combobox(
            self.patient_filter_frame,textvariable=self.patient_status,
            values=tuple(PATIENT_STATUS_FILTERS),state='readonly',width=10)
        self.patient_status_picker.pack(side='left')
        self.patient_status_picker.bind('<<ComboboxSelected>>',self._change_patient_filter)
        self.all_columns=tk.BooleanVar(value=False)
        self.all_columns_button=ttk.Checkbutton(searchline,text='Todas las columnas',variable=self.all_columns,command=self._apply_record_view)
        self.all_columns_button.pack(side='right',padx=(18,0))
        actions=ttk.Frame(page); actions.pack(fill='x',pady=(0,9))
        self.new_button=ttk.Button(actions,text='Nuevo registro',style='Accent.TButton',command=self.new_record); self.new_button.pack(side='left')
        self.view_button=ttk.Button(actions,text='Ver detalle',command=self.view_record); self.view_button.pack(side='left',padx=7)
        self.edit_button=ttk.Button(actions,text='Editar seleccionado',command=self.edit_record); self.edit_button.pack(side='left')
        self.delete_button=ttk.Button(actions,text='Eliminar',command=self.delete_record,state='disabled')
        self.reactivate_patient_button=ttk.Button(
            actions,text='Reactivar paciente',command=self.reactivate_patient,state='disabled')
        self.patient_appointment_button=ttk.Button(actions,text='Cita para paciente',command=self.schedule_selected_patient); self.patient_appointment_button.pack(side='right')
        self.patient_record_button=ttk.Button(actions,text='Ver expediente',command=self.open_patient_record); self.patient_record_button.pack(side='right',padx=7)
        self.table_note=tk.StringVar(value='Abre el hospital para consultar sus registros. Puedes ordenar las columnas pulsando sus títulos.')
        ttk.Label(page,textvariable=self.table_note,wraplength=920,foreground=MUTED,font=('Segoe UI',9)).pack(anchor='w',pady=(0,8))
        self.record_grid=GridTable(page)
        self._loaded_records_table=None
        self.record_grid.tree.bind('<Double-1>',lambda e:self.open_patient_record() if self.current_table=='pacientes' else self.view_record())
        self.record_grid.tree.bind('<<TreeviewSelect>>',lambda e:self._record_selection_changed())
        foot=ttk.Frame(page); foot.pack(side='bottom',fill='x',pady=(10,0))
        self.pagination=tk.StringVar(value='')
        ttk.Label(foot,textvariable=self.pagination,font=('Segoe UI',9)).pack(side='left')
        ttk.Button(foot,text='Exportar página a CSV',command=lambda:self.export_grid(self.record_grid)).pack(side='right')
        self.next_button=ttk.Button(foot,text='Siguiente',command=lambda:self.page_records(200)); self.next_button.pack(side='right',padx=6)
        self.prev_button=ttk.Button(foot,text='Anterior',command=lambda:self.page_records(-200)); self.prev_button.pack(side='right')
        self.record_grid.pack(fill='both',expand=True)

    def _update_patient_actions(self):
        is_patient_table=self.current_table=='pacientes'
        if is_patient_table and not self.patient_filter_frame.winfo_manager():
            self.patient_filter_frame.pack(side='left',padx=(12,0))
        elif not is_patient_table:
            self.patient_filter_frame.pack_forget()
        available=self._session_active() and not self.busy and is_patient_table
        self.patient_status_picker.configure(state='readonly' if available else 'disabled')
        row=self.record_grid.selected() if available and self._loaded_records_table=='pacientes' else None
        self.patient_record_button.configure(state='normal' if row is not None else 'disabled')
        self.patient_appointment_button.configure(state='normal' if row is not None and row.get('activo') and not self.read_only and self._allowed('workflow','agendar_cita') else 'disabled')

    def _record_selection_changed(self):
        self._update_patient_actions()
        self._update_record_actions()

    def _update_record_actions(self):
        table=self.current_table
        info=next((item for item in self.catalog if item['name']==table),{})
        selected=(self.record_grid.selected() if self._session_active()
                  and table is not None and self._loaded_records_table==table else None)
        can_view=selected is not None and not self.busy
        writable=can_view and not self.read_only
        self.view_button.configure(state='normal' if can_view else 'disabled')
        self.edit_button.configure(state='normal' if writable and info.get('can_update') else 'disabled')
        deactivate=info.get('delete_mode')=='deactivate'
        can_reactivate=(table=='pacientes' and selected is not None and not self.read_only and info.get('can_update')
                        and selected.get('activo')==0)
        self.delete_button.configure(text='Dar de baja' if deactivate else 'Eliminar')
        if info.get('can_delete') and not self.read_only and not can_reactivate:
            if not self.delete_button.winfo_manager():
                self.delete_button.pack(side='left',padx=(7,0))
            self.delete_button.configure(state='normal' if writable and (not deactivate or selected.get('activo')) else 'disabled')
        else:
            self.delete_button.configure(state='disabled')
            self.delete_button.pack_forget()
        if can_reactivate:
            if not self.reactivate_patient_button.winfo_manager():
                self.reactivate_patient_button.pack(side='left',padx=(7,0))
            self.reactivate_patient_button.configure(state='normal' if writable else 'disabled')
        else:
            self.reactivate_patient_button.configure(state='disabled')
            self.reactivate_patient_button.pack_forget()

    def _apply_record_view(self):
        grid=self.record_grid
        is_patient=self.current_table=='pacientes'
        is_doctor=self.current_table=='medicos'
        compact=is_patient and not self.all_columns.get()
        compact_doctor=is_doctor and not self.all_columns.get()
        study_columns={
            'ordenes_procedimiento':(('estudio','Estudio',200),('paciente','Paciente',205),
                ('expediente_clinico','Expediente',130),('estado','Estado',115),('fecha_programada','Fecha programada',152)),
            'resultados_procedimiento':(('estudio','Estudio',200),('paciente','Paciente',205),
                ('expediente_clinico','Expediente',130),('fecha_resultado','Fecha del resultado',185)),
        }.get(self.current_table)
        grid.presentation='pacientes' if compact else 'medicos' if compact_doctor else None
        if compact:
            visible=[c for c in ('expediente_clinico','nombre','fecha_nacimiento','telefono','activo') if c in grid.columns]
            grid.tree.configure(displaycolumns=visible)
            for column,width in [('expediente_clinico',155),('nombre',290),('fecha_nacimiento',140),('telefono',145),('activo',105)]:
                if column in grid.columns: grid.tree.column(column,width=width,stretch=column=='nombre')
            for column,label in [('expediente_clinico','Expediente'),('nombre','Paciente'),('fecha_nacimiento','Nacimiento'),('telefono','Teléfono'),('activo','Estado')]:
                if column in grid.columns: grid.tree.heading(column,text=label)
        elif compact_doctor:
            visible=[c for c in ('nombre_completo','cedula_profesional','especialidades','departamento','activo') if c in grid.columns]
            grid.tree.configure(displaycolumns=visible)
            for column,width in [('nombre_completo',260),('cedula_profesional',150),('especialidades',240),('departamento',180),('activo',100)]:
                if column in grid.columns: grid.tree.column(column,width=width,stretch=column=='nombre_completo')
            for column,label in [('nombre_completo','Médico'),('cedula_profesional','Cédula profesional'),('especialidades','Especialidades'),('departamento','Departamento'),('activo','Estado')]:
                if column in grid.columns: grid.tree.heading(column,text=label)
        elif study_columns and not self.all_columns.get():
            grid.tree.configure(displaycolumns=[name for name,_,_ in study_columns if name in grid.columns])
            for name,label,width in study_columns:
                if name in grid.columns:
                    grid.tree.heading(name,text=label)
                    grid.tree.column(name,width=width,stretch=name=='paciente')
        else:
            grid.tree.configure(displaycolumns=grid.columns)
            for column in grid.columns:
                label=column.replace('_',' ').capitalize()
                grid.tree.heading(column,text=label)
                grid.tree.column(column,width=min(310,max(130,len(label)*9)),stretch=False)
        for index,row in enumerate(grid.rows):
            grid.tree.item(str(index),values=[grid.cell_value(c,row)[:1500] for c in grid.columns])
        self.all_columns_button.configure(state='normal' if is_patient or is_doctor or study_columns else 'disabled')

    def goto_table(self,name,after_load=None):
        if self.busy: return
        if not self.service: return self._error('Primero pulsa Abrir hospital.')
        if not any(table['name']==name for table in self.catalog):
            return self._error('Tu perfil no tiene permiso para consultar esos registros.')
        self.module_picker.set('Todas las áreas')
        self.table_picker.configure(values=[self._table_label(t) for t in self.catalog])
        for i,table in enumerate(self.catalog):
            if table['name']==name:
                self.table_picker.current(i); self.current_table=name; self.search.set(''); self.offset=0
                self.tabs.select(self.pages['Registros']); self.load_records(after_load=after_load); return

    def _filtered_tables(self):
        module=self.module_picker.get()
        return [t for t in self.catalog if module=='Todas las áreas' or t['module']==module]

    def select_module(self,event=None):
        if self.busy: return
        tables=self._filtered_tables()
        self.table_picker.configure(values=[self._table_label(t) for t in tables])
        if not tables: self.table_picker.set(''); return
        index=next((i for i,t in enumerate(tables) if t['name']==self.current_table),0)
        self.table_picker.current(index); self.select_table()

    def select_table(self,event=None):
        if self.busy:
            for i,table in enumerate(self._filtered_tables()):
                if table['name']==self.current_table: self.table_picker.current(i)
            return
        tables=self._filtered_tables()
        i=self.table_picker.current()
        if not 0<=i<len(tables): return
        self.current_table=tables[i]['name']; self.search.set(''); self.offset=0
        self.load_records()

    def search_records(self):
        if self.busy: return
        self.offset=0; self.load_records()

    def _change_patient_filter(self,_event=None):
        if self.busy or self.current_table!='pacientes': return
        self._loaded_records_table=None
        self.search_records()

    def clear_search(self):
        if self.busy: return
        self.search.set('')
        if self.current_table=='pacientes' and self.patient_status.get()!='Todos':
            self.patient_status.set('Todos')
            return self._change_patient_filter()
        self.search_records()
    def page_records(self,delta):
        if self.busy: return
        self.offset=max(0,self.offset+delta); self.load_records()

    def load_records(self,after_load=None):
        try:
            service=self._require_service()
            if not self.current_table: return
            name=self.current_table; term=self.search.get(); offset=self.offset
            info=next(t for t in self.catalog if t['name']==name)
        except (ValueError,StopIteration) as exc: return self._error(str(exc))
        if self._loaded_records_table!=name:
            self.record_grid.fill([],[])
            self._loaded_records_table=None
        active=PATIENT_STATUS_FILTERS[self.patient_status.get()] if name=='pacientes' else None
        def task():
            filters={'patient_active':active} if active is not None else {}
            return service.browse(name,search=term,limit=200,offset=offset,**filters),service.columns(name)
        def success(data):
            result,cols=data; self.metadata[name]=cols
            last_offset=max(0,((result['total']-1)//200)*200)
            if offset>last_offset and not result['rows']:
                self.offset=last_offset
                return self.load_records(after_load=after_load)
            self.record_grid.fill(result['columns'],result['rows'])
            self._loaded_records_table=name
            self._apply_record_view()
            note=info.get('note','') or 'Selecciona una fila para ver sus detalles o editarla. Usa Agregar otro registro para elegir qué quieres crear.'
            if name=='pacientes':
                note='Usa Estado para ver pacientes activos, inactivos o todos. Selecciona una fila para abrir el expediente.'
                if info.get('can_delete') and info.get('can_update'):
                    note+=' Puedes dar de baja a un paciente activo o reactivar a uno inactivo.'
            elif info.get('can_delete'):
                note+=' Selecciona una fila para darla de baja.' if info.get('delete_mode')=='deactivate' else ' Selecciona una fila para eliminarla.'
            self.table_note.set(note)
            label={'pacientes':'Agregar paciente','medicos':'Agregar médico','personal':'Agregar personal',
                   'departamentos':'Agregar departamento','especialidades':'Agregar especialidad',
                   'medico_especialidad':'Asignar especialidad','hospitalizaciones':'Ingresar paciente',
                   'procedimientos':'Agregar estudio','ordenes_procedimiento':'Agregar orden de estudio',
                   'resultados_procedimiento':'Registrar resultado'}.get(name,'Agregar registro')
            self.new_button.configure(text=label)
            self.new_button.configure(state='normal' if info.get('can_create') else 'disabled')
            self.edit_button.configure(state='normal' if info.get('can_update') else 'disabled')
            total=result['total']; n=len(result['rows'])
            self.pagination.set(f'{offset+1 if n else 0}–{offset+n} de {total} registros · Hasta 200 por página')
            self.prev_button.configure(state='normal' if offset>0 else 'disabled')
            self.next_button.configure(state='normal' if offset+n<total else 'disabled')
            self.status.set(info['label']+': registros cargados.')
            self._set_ui_busy(False)
            if not n: self.table_note.set(note+' No hay registros con estos filtros; pulsa Limpiar para ver todos.')
            if after_load is not None: after_load()
        self._run('Cargando registros...',task,success)

    def _record_form(self,row=None):
        try: service=self._require_service()
        except ValueError as exc: return self._error(str(exc))
        if self.busy: return
        previous=getattr(self,'active_form_window',None)
        if previous is not None and previous.winfo_exists():
            previous.lift(); previous.focus_set(); return
        name=self.current_table; info=next(t for t in self.catalog if t['name']==name)
        editing=row is not None
        if not info.get('can_update' if editing else 'can_create'):
            return self._error(info.get('note','Usa la pestaña Operaciones para registrar este movimiento.'))
        meta=self.metadata.get(name,[])
        fields=[dict(c) for c in meta if c.get('editable_update' if editing else 'editable_create',False)]
        if name=='pacientes' and not editing:
            fields=[c for c in fields if c['name']!='fecha_registro' or c.get('default') is None]
        if not fields: return self._error('Este registro se consulta desde aquí. Usa Operaciones para cambiarlo.')
        for c in fields: c['required']=not c.get('nullable',False) and c.get('default') is None
        initial=row
        if name=='procedimientos' and not editing and not service.can('admin'):
            initial={'tipo':'LABORATORIO'}
        window=tk.Toplevel(self); window.title(('Editar registro' if editing else 'Nuevo registro')+' · '+info['label'])
        window.geometry('900x720'); window.minsize(720,500); window.transient(self); window.grab_set()
        def close_form():
            if self.busy:
                messagebox.showinfo('Guardado en curso','Espera a que termine el guardado antes de cerrar este formulario.',parent=window)
                return
            if window.winfo_exists(): window.destroy()
        window.protocol('WM_DELETE_WINDOW',close_form)
        ttk.Label(window,text=info['label'],font=('Segoe UI',17,'bold'),padding=(18,12)).pack(anchor='w')
        ttk.Label(window,text='Los campos con * son obligatorios. Guarda al terminar; Cancelar cierra sin guardar.',padding=(18,0),wraplength=830).pack(anchor='w')
        scroll=ScrollFrame(window); scroll.pack(fill='both',expand=True,padx=16,pady=12)
        try:
            form=DataForm(scroll.body,fields,lambda c,s:service.fk_options(name,c['name'],search=s),initial)
            form.pack(fill='both',expand=True)
        except (ServiceError,ValueError) as exc:
            window.destroy(); return self._error(str(exc))
        self.active_form=form; self.active_form_window=window
        buttons=ttk.Frame(window,padding=16); buttons.pack(side='bottom',before=scroll,fill='x')
        form_status=tk.StringVar(value='')
        ttk.Label(buttons,textvariable=form_status,wraplength=600).pack(side='left')
        def save():
            if self.busy: return
            try:
                if self._require_service() is not service:
                    raise ValueError('Cambió la conexión. Cierra y vuelve a abrir el formulario antes de guardar.')
                values=form.values()
                keys={c['name']:row[c['name']] for c in meta if c.get('primary')} if editing else None
            except ValueError as exc: return messagebox.showerror('Revisa el formulario',str(exc),parent=window)
            def task(): return service.update(name,keys,values) if editing else service.create(name,values)
            def success(result):
                if window.winfo_exists(): window.destroy()
                self._counts_dirty=True
                self._invalidate_activity_choices()
                after_load=None
                if not editing:
                    self.search.set(''); self.offset=0
                    if name=='pacientes':
                        self.patient_status.set('Todos')
                    if name=='pacientes' and isinstance(result,dict) and result.get('lastrowid'):
                        identifier=result['lastrowid']
                        def select_saved_patient():
                            for index,patient in enumerate(self.record_grid.rows):
                                if patient.get('paciente_id')==identifier:
                                    self.record_grid.tree.selection_set(str(index)); self.record_grid.tree.see(str(index))
                                    self._update_patient_actions()
                                    self.status.set('Paciente guardado y seleccionado en la lista. Los pacientes anteriores siguen disponibles.')
                                    break
                        after_load=select_saved_patient
                self.status.set('Registro guardado en MySQL.'); self.load_records(after_load=after_load)
                messagebox.showinfo('Registro guardado','Los datos se guardaron. Usa Buscar si no aparecen en la página actual.',parent=self)
            self._run('Guardando registro...',task,success)
        ttk.Button(buttons,text='Cancelar',command=close_form).pack(side='right',padx=(6,0))
        ttk.Button(buttons,text='Guardar',style='Accent.TButton',command=save).pack(side='right')
        form.save=save; form.close=close_form

    def new_record(self):
        if self.read_only: return self._error('Tu cuenta permite consultar. Para agregar registros necesitas permisos de escritura.')
        if self.current_table=='medicos': self.new_doctor()
        elif self.current_table=='hospitalizaciones': self.new_hospitalization()
        elif self.current_table: self._record_form()
        else: self._error('Primero abre el hospital.')
    def edit_record(self):
        if self.read_only: return self._error('Tu cuenta permite consultar. Para editar registros necesitas permisos de escritura.')
        row=self.record_grid.selected()
        if row is None: return self._error('Haz clic en una fila de la tabla y después pulsa Editar seleccionado.')
        self._record_form(row)

    def delete_record(self):
        if self.busy:
            return
        try:
            service=self._require_service()
            table=self.current_table
            info=next((item for item in self.catalog if item['name']==table),{})
            if self.read_only or not info.get('can_delete') or not self._allowed('delete',table):
                raise ValueError('Tu perfil no puede eliminar registros de esta tabla.')
            row=self.record_grid.selected()
            if row is None or self._loaded_records_table!=table:
                raise ValueError('Selecciona una fila de la tabla para continuar.')
            columns=[c for c in self.metadata.get(table,()) if c.get('primary')]
            if not columns or any(c['name'] not in row for c in columns):
                raise ValueError('Actualiza la tabla para identificar el registro seleccionado.')
            keys={c['name']:row[c['name']] for c in columns}
            deactivate=info.get('delete_mode')=='deactivate'
            if deactivate and not row.get('activo'):
                raise ValueError('Ese registro ya está dado de baja.')
        except (ServiceError,ValueError) as exc:
            return self._error(str(exc))
        label=next((str(row[key])[:90] for key in ('expediente_clinico','nombre','codigo','descripcion')
                    if row.get(key)), ', '.join(str(value) for value in keys.values()))
        action='Dar de baja' if deactivate else 'Eliminar'
        effect=('El registro quedará inactivo y conservará su historial.' if deactivate
                else 'El registro se eliminará de forma permanente.')
        if not messagebox.askyesno(action,f'¿{action} «{label}» de {info["label"]}?\n\n{effect}',
                                   icon='warning',default='no',parent=self):
            return
        try:
            if self._require_service() is not service:
                raise ValueError('La conexión cambió. Actualiza la tabla para continuar.')
        except (ServiceError,ValueError) as exc:
            return self._error(str(exc))
        def success(_result):
            self._counts_dirty=True
            self._invalidate_activity_choices()
            self._report_loaded=False
            self.load_records(after_load=lambda:self.status.set('Registro dado de baja.' if deactivate else 'Registro eliminado.'))
        self._run('Guardando el cambio...',lambda:service.delete(table,keys),success)

    def reactivate_patient(self):
        if self.busy or self.current_table!='pacientes' or self._loaded_records_table!='pacientes':
            return
        try:
            service=self._require_service()
            if self.read_only or not self._allowed('update','pacientes'):
                raise ValueError('Tu perfil no puede reactivar pacientes.')
            row=self.record_grid.selected()
            if row is None or row.get('activo')!=0 or not row.get('paciente_id'):
                raise ValueError('Selecciona un paciente inactivo.')
        except (ServiceError,ValueError) as exc:
            return self._error(str(exc))

        def success(_result):
            self._counts_dirty=True
            self._invalidate_activity_choices()
            self._report_loaded=False
            message='Paciente reactivado.'
            if self.patient_status.get()=='Inactivos':
                message+=' Puedes encontrarlo en Activos o Todos.'
            self.load_records(after_load=lambda:self.status.set(message))

        self._run('Reactivando al paciente...',
                  lambda:service.update('pacientes',{'paciente_id':row['paciente_id']},{'activo':1}),success)

    def view_record(self):
        if self.busy: return
        row=self.record_grid.selected()
        if row is None: return self._error('Selecciona una fila para ver todos sus datos.')
        info=next(t for t in self.catalog if t['name']==self.current_table)
        window=tk.Toplevel(self); window.title('Ver registro · '+info['label'])
        window.geometry('820x620'); window.minsize(600,400); window.transient(self)
        ttk.Label(window,text=info['label'],font=('Segoe UI',17,'bold'),padding=16).pack(anchor='w')
        ttk.Label(window,text='Vista de lectura. Puedes seleccionar y copiar el texto; aquí no se modifica la base.',padding=(16,0),wraplength=760).pack(anchor='w')
        frame=ttk.Frame(window,padding=16); frame.pack(fill='both',expand=True)
        text=tk.Text(frame,wrap='word',font=('Segoe UI',11),background='white',relief='flat',padx=14,pady=10)
        bar=ttk.Scrollbar(frame,orient='vertical',command=text.yview); text.configure(yscrollcommand=bar.set)
        bar.pack(side='right',fill='y'); text.pack(fill='both',expand=True)
        labels={c['name']:c['label'] for c in self.metadata.get(self.current_table,[])}
        for field,value in row.items():
            text.insert('end',labels.get(field,field.replace('_',' ').capitalize())+'\n','label')
            text.insert('end',(display(value) if value is not None else '(Sin dato)')+'\n\n')
        text.tag_configure('label',font=('Segoe UI',10,'bold'),foreground=BLUE)
        text.configure(state='disabled')
        ttk.Button(window,text='Cerrar',command=window.destroy).pack(anchor='e',padx=16,pady=(0,14))
        self.details_window=window; self.details_text=text

    def _build_operations(self):
        page=self.pages['Operaciones']
        ttk.Label(page,text='¿Qué acción quieres realizar?',font=('Segoe UI',16,'bold')).pack(anchor='w')
        ttk.Label(page,text='Ver todas no requiere nombres. Filtra por área o por una palabra; después elige los registros de las listas.',wraplength=1000).pack(anchor='w',pady=(5,10))
        filters=ttk.Frame(page); filters.pack(fill='x',pady=(0,8))
        self.workflow_category=tk.StringVar(value='Todas las acciones')
        self.workflow_category_picker=ttk.Combobox(filters,state='readonly',width=23,textvariable=self.workflow_category,
            values=['Todas las acciones',*WORKFLOW_CATEGORIES])
        self.workflow_category_picker.pack(side='left',padx=(0,8))
        self.workflow_category_picker.bind('<<ComboboxSelected>>',self.filter_workflows)
        ttk.Label(filters,text='Buscar acción (opcional)').pack(side='left',padx=(0,7))
        self.workflow_search=tk.StringVar()
        self.workflow_search_entry=ttk.Entry(filters,textvariable=self.workflow_search,width=25)
        self.workflow_search_entry.pack(side='left',fill='x',expand=True)
        self.workflow_search_entry.bind('<Return>',self.filter_workflows)
        self.workflow_filter_buttons=[]
        for label,command in [('Buscar',self.filter_workflows),('Ver todas',self.clear_workflow_filters)]:
            button=ttk.Button(filters,text=label,command=command); button.pack(side='left',padx=(7,0)); self.workflow_filter_buttons.append(button)
        self.workflow_filter_note=tk.StringVar(value='Abre el hospital para ver las acciones disponibles.')
        ttk.Label(page,textvariable=self.workflow_filter_note,style='Subtitle.TLabel',wraplength=1000).pack(anchor='w',pady=(0,6))
        self.workflow_picker=ttk.Combobox(page,state='readonly',width=75)
        self.workflow_picker.pack(fill='x'); self.workflow_picker.bind('<<ComboboxSelected>>',self.select_workflow)
        self.workflow_description=tk.StringVar(value='Abre el hospital y elige una operación de la lista.')
        ttk.Label(page,textvariable=self.workflow_description,wraplength=1080).pack(anchor='w',pady=12)
        self.workflow_scroll=ScrollFrame(page); self.workflow_scroll.pack(fill='both',expand=True)
        foot=ttk.Frame(page); foot.pack(side='bottom',before=self.workflow_scroll,fill='x',pady=(10,0))
        self.workflow_result=tk.StringVar(value='')
        ttk.Label(foot,textvariable=self.workflow_result,wraplength=850).pack(side='left')
        self.workflow_save_button=ttk.Button(foot,text='Guardar operación',style='Accent.TButton',command=self.save_workflow)
        self.workflow_save_button.pack(side='right')
        self.workflow_form=None; self.workflow_current=None

    def _filtered_workflows(self):
        group=WORKFLOW_CATEGORIES.get(self.workflow_category.get())
        term=search_text(self.workflow_search.get().strip())
        return [w for w in self.workflows_data
                if (group is None or w['name'] in group)
                and (not term or term in search_text(w['label']+' '+w.get('description','')))]

    def filter_workflows(self,event=None):
        if self.busy: return
        items=self._filtered_workflows()
        self.workflow_picker.configure(values=[w['label'] for w in items])
        current=getattr(self,'workflow_current',None)
        match=next((i for i,w in enumerate(items) if current and w['name']==current['name']),None)
        if match is not None:
            self.workflow_picker.current(match)
        else:
            self.workflow_picker.set('')
            if current:
                self.workflow_description.set('Acción abierta: '+current['label']+'. '+current.get('description',''))
        self.workflow_filter_note.set(f'{len(items)} acciones disponibles. Elige una de la lista; los filtros no guardan ni ejecutan operaciones.' if items
                                     else 'No hay acciones con esos filtros. Pulsa Ver todas para recuperar la lista completa.')

    def clear_workflow_filters(self):
        if self.busy: return
        self.workflow_category.set('Todas las acciones'); self.workflow_search.set(''); self.filter_workflows()

    def select_workflow(self,event=None,initial=None):
        if self.busy:
            if self.workflow_current:
                for i,w in enumerate(self._filtered_workflows()):
                    if w['name']==self.workflow_current['name']: self.workflow_picker.current(i)
            else: self.workflow_picker.set('')
            return
        try: service=self._require_service()
        except ValueError as exc: return self._error(str(exc))
        i=self.workflow_picker.current()
        items=self._filtered_workflows()
        if not 0<=i<len(items): return
        workflow=items[i]; self.workflow_current=workflow
        self.workflow_save_button.configure(text='Confirmar alta y liberar cama' if workflow['name']=='alta_hospitalaria' else 'Guardar operación')
        self.workflow_description.set(workflow.get('description',''))
        self.workflow_result.set('')
        self.workflow_form=None
        for child in self.workflow_scroll.body.winfo_children(): child.destroy()
        try:
            fields=[]
            for field in workflow['fields']:
                field=dict(field)
                field['data_type']=field.get('data_type',field.get('type','varchar'))
                if field.get('type')=='enum': field['enum_values']=field.get('enum_values',field.get('choices',[]))
                if field.get('type')=='reference' and not field.get('reference'): field['reference']=True
                fields.append(field)
            self.workflow_form=DataForm(self.workflow_scroll.body,fields,lambda f,s:service.workflow_options(workflow['name'],f['name'],search=s),initial)
            self.workflow_form.pack(fill='both',expand=True)
            self._set_ui_busy(False)
        except (ValueError,ServiceError) as exc:
            self.workflow_form=None; self._set_ui_busy(False); self._error(str(exc))

    def save_workflow(self):
        try:
            service=self._require_service()
            if self.read_only: raise ValueError('Tu cuenta de MySQL es de consulta. Necesitas permisos de escritura para guardar una operación.')
            if not self.workflow_form or not self.workflow_current: raise ValueError('Elige una operación de la lista.')
            workflow=self.workflow_current; values=self.workflow_form.values()
        except ValueError as exc: return self._error(str(exc))
        if self.busy: return
        if workflow['name']=='alta_hospitalaria':
            prompt='Confirma que el paciente ya salió del hospital. Se cerrará su estancia y se liberará su cama.\n\nPara indicar una salida futura utiliza Hospitalización → Próximas salidas → Programar salida.\n\n¿Confirmar el alta real?'
        else: prompt=workflow['label']+': se guardará en la base '+service.settings.database+'.\n\n¿Continuar?'
        if not messagebox.askyesno('Confirmar alta' if workflow['name']=='alta_hospitalaria' else 'Guardar operación',prompt,parent=self): return
        return_to=getattr(self,'_workflow_return',None)
        def success(result):
            self._counts_dirty=True
            self.hospitalization_view.invalidate()
            self.workflow_result.set('Operación guardada. '+display(result.get('message',result.get('id',''))))
            self.status.set('Operación guardada en MySQL. Actualiza los registros o consultas para ver el resultado.')
            messagebox.showinfo('Operación guardada',self.workflow_result.get(),parent=self)
            if return_to:
                self._workflow_return=None
                self.open_hospitalization(return_to)
        self._run('Registrando la operación...',lambda:service.run_workflow(workflow['name'],values),success)

    def _build_reports(self):
        from .activity_views import ClinicalActivityView
        self.consultation_tabs=ttk.Notebook(self.pages['Consultas']); self.consultation_tabs.pack(fill='both',expand=True)
        self.clinical_page=ttk.Frame(self.consultation_tabs,padding=10)
        self.report_page=ttk.Frame(self.consultation_tabs,padding=10)
        self.consultation_tabs.add(self.clinical_page,text='Consultas médicas')
        self.consultation_tabs.add(self.report_page,text='Informes del hospital')
        self.clinical_view=ClinicalActivityView(self.clinical_page,self,GridTable,kind='consultas')
        self.clinical_view.pack(fill='both',expand=True)
        self.consultation_tabs.bind('<<NotebookTabChanged>>',self._load_consultation_page)
        page=self.report_page
        ttk.Label(page,text='Informes del hospital',font=('Segoe UI',16,'bold')).pack(anchor='w')
        ttk.Label(page,text='Elige un informe. Sin búsqueda se muestran todos sus resultados, por páginas.',wraplength=950).pack(anchor='w',pady=(5,10))
        bar=ttk.Frame(page); bar.pack(fill='x')
        self.report_picker=ttk.Combobox(bar,state='readonly',width=75); self.report_picker.pack(side='left',fill='x',expand=True)
        self.report_picker.bind('<<ComboboxSelected>>',self.search_reports)
        searchline=ttk.Frame(page); searchline.pack(fill='x',pady=(9,0))
        ttk.Label(searchline,text='Buscar en resultados (opcional)').pack(side='left',padx=(0,8))
        self.report_search=tk.StringVar()
        self.report_search_entry=ttk.Entry(searchline,textvariable=self.report_search,width=28)
        self.report_search_entry.pack(side='left',fill='x',expand=True)
        self.report_search_entry.bind('<Return>',self.search_reports)
        self.report_filter_buttons=[]
        for label,command in [('Buscar',self.search_reports),('Ver todo',self.clear_report_filters)]:
            button=ttk.Button(searchline,text=label,command=command); button.pack(side='left',padx=(8,0)); self.report_filter_buttons.append(button)
        self.report_note=tk.StringVar(value='')
        ttk.Label(page,textvariable=self.report_note,wraplength=940).pack(anchor='w',pady=10)
        footer=ttk.Frame(page); footer.pack(side='bottom',fill='x',pady=(8,0))
        export=ttk.Button(footer,text='Exportar página a CSV',command=lambda:self.export_grid(self.report_grid)); export.pack(side='right')
        self.report_filter_buttons.append(export)
        self.report_next_button=ttk.Button(footer,text='Siguiente',command=lambda:self.page_reports(200)); self.report_next_button.pack(side='right',padx=6)
        self.report_prev_button=ttk.Button(footer,text='Anterior',command=lambda:self.page_reports(-200)); self.report_prev_button.pack(side='right')
        self.report_grid=GridTable(page); self.report_grid.pack(fill='both',expand=True)
        self.reports_data=[]; self.report_offset=0; self.report_total=0; self._report_loaded=False

    def _load_consultation_page(self,event=None):
        if not self._session_active() or self.tabs.select()!=str(self.pages['Consultas']): return
        if self.busy:
            self._pending_page_load=True
            return
        if self.consultation_tabs.select()==str(self.clinical_page): self.clinical_view.load()
        elif self.reports_data: self.show_report()

    def search_reports(self,event=None):
        if self.busy: return
        self.report_offset=0; self.show_report()

    def clear_report_filters(self):
        if self.busy: return
        self.report_search.set(''); self.search_reports()

    def page_reports(self,delta):
        if self.busy: return
        self.report_offset=max(0,self.report_offset+delta); self.show_report()

    def show_report(self):
        if self.busy: return
        try:
            service=self._require_service(); i=self.report_picker.current()
            if i<0: raise ValueError('Elige una consulta de la lista.')
            info=self.reports_data[i]
        except ValueError as exc: return self._error(str(exc))
        term=self.report_search.get().strip(); offset=self.report_offset
        def success(result):
            if self.service is not service: return
            self.report_grid.fill(result['columns'],result['rows'])
            self._report_loaded=True
            self.report_total=result.get('total',len(result['rows'])); self.report_offset=result.get('offset',offset)
            count=len(result['rows']); total=self.report_total
            note=f'{self.report_offset+1 if count else 0}–{self.report_offset+count} de {total} resultados.'
            if not total: note='No hay resultados con esos filtros. Pulsa Ver todo para quitar la búsqueda.'
            self.report_note.set(info.get('description','')+' '+note)
            self._set_ui_busy(False)
            self.status.set('Consulta cargada. Puedes exportar las filas mostradas a CSV.')
        self._run('Consultando información...',lambda:service.report(info['name'],limit=200,search=term,offset=offset),success)

    def export_grid(self,grid):
        if not grid.columns: return self._error('Primero carga los registros o una consulta.')
        path=filedialog.asksaveasfilename(parent=self,title='Exportar las filas mostradas',defaultextension='.csv',filetypes=[('CSV para hojas de cálculo','*.csv')],initialfile='hospital_'+datetime.now().strftime('%Y%m%d_%H%M')+'.csv')
        if not path: return
        try:
            with open(path,'w',encoding='utf-8-sig',newline='') as file:
                writer=csv.writer(file); writer.writerow(grid.columns)
                for row in grid.rows:
                    values=[]
                    for column in grid.columns:
                        val=display(row.get(column))
                        # Prevent spreadsheet formulas when users later open the CSV.
                        if val.startswith(('=','+','-','@','\t','\r')): val="'"+val
                        values.append(val)
                    writer.writerow(values)
            self.status.set(f'Se exportaron {len(grid.rows)} filas mostradas. El CSV no es un respaldo completo.')
            messagebox.showinfo('CSV guardado',f'Se exportaron {len(grid.rows)} filas. Para conservar toda la base usa Crear respaldo completo en Inicio.',parent=self)
        except OSError: self._error('No se pudo guardar el CSV. Elige una carpeta con permiso de escritura.')

    def backup(self):
        if not self._allowed('admin'): return self._error('Solo el superusuario puede crear un respaldo completo.')
        try: service=self._require_service()
        except ValueError as exc: return self._error(str(exc))
        path=filedialog.asksaveasfilename(parent=self,title='Guardar respaldo completo',defaultextension='.hospital.json',initialfile=service.settings.database+'_'+datetime.now().strftime('%Y%m%d_%H%M')+'.hospital.json',filetypes=[('Respaldo del hospital','*.hospital.json')])
        if not path: return
        self._run('Creando una copia completa de los datos...',lambda:service.export_backup(path),lambda result:(self.status.set('Respaldo completo guardado.'),messagebox.showinfo('Respaldo guardado','La copia contiene las 36 tablas y sus registros. Guárdala en un lugar que puedas encontrar. No contiene la contraseña de conexión.',parent=self)))

    def restore(self):
        if not self._allowed('admin') or self.read_only:
            return self._error('Necesitas una sesión de superusuario con escritura para restaurar un respaldo.')
        try:
            owner=self._require_service()
            service=HospitalService(self._settings())
        except (ValueError,ServiceError) as exc: return self._error(str(exc))
        path=filedialog.askopenfilename(parent=self,title='Elegir respaldo del hospital',filetypes=[('Respaldo del hospital','*.hospital.json'),('JSON','*.json')])
        if not path: return
        destination=simpledialog.askstring('Nombre de la copia nueva','Escribe un nombre para la base nueva. Tu base actual se conservará.\nUsa letras sin acentos, números y guion bajo.',initialvalue=service.settings.database[:58]+'_copia',parent=self)
        if destination is None: return
        try: service=HospitalService(replace(service.settings,database=destination.strip()))
        except (ValueError,ServiceError) as exc: return self._error(str(exc))
        if not messagebox.askyesno('Restaurar en una base nueva','Se creará '+service.settings.database+' con los datos del respaldo. Si ya existe, la operación se rechazará.\n\n¿Crear esta copia nueva?',parent=self): return
        def success(result):
            self.connection_vars['database'].set(service.settings.database)
            self.status.set('Respaldo restaurado en '+service.settings.database+'. Pulsa Abrir hospital para usar esta copia.')
            messagebox.showinfo('Restauración terminada','Se creó la copia nueva. Tu base anterior se conserva. Pulsa Abrir hospital para abrir la copia restaurada.',parent=self)
        def restore_copy():
            owner._require_permission('admin')
            return service.restore_backup(path)
        self._run('Restaurando los datos en la base nueva...',restore_copy,success)

    def _build_help(self):
        page=self.pages['Guía']
        ttk.Label(page,text='Ayuda del hospital',font=('Segoe UI',17,'bold')).pack(anchor='w')
        ttk.Label(page,text='Usa ? para ver la ayuda de la pestaña y F1 para iniciar el recorrido. En Preguntas frecuentes puedes buscar la tarea que necesitas.',
                  wraplength=800,style='Subtitle.TLabel').pack(anchor='w',pady=(6,16))
        self.guide_help_button=ttk.Button(page,text='Abrir ayuda y preguntas frecuentes',style='Accent.TButton',command=self.show_help)
        self.guide_help_button.pack(anchor='w')
        resources=ttk.Frame(page)
        resources.pack(anchor='w',pady=(18,0))
        ttk.Button(resources,text='Guía escrita',command=lambda:self.open_file(ROOT/'GUIA_INTERFAZ_ACTUAL.md')).pack(side='left')
        ttk.Button(resources,text='Tutorial en PDF',command=lambda:self.open_file(ROOT/'tutorial_interfaz'/'tutorial_interfaz_hospital.pdf')).pack(side='left',padx=8)
        ttk.Button(resources,text='Tablas y relaciones',command=lambda:self.open_file(ROOT/'output'/'pdf'/'relaciones_y_tablas_hospital.pdf')).pack(side='left')
        ttk.Button(resources,text='Carpeta del proyecto',command=lambda:self.open_file(ROOT)).pack(side='left',padx=8)

    def open_file(self,path):
        if not path.exists(): return self._error('No se encontró este archivo. Extrae o descarga la carpeta completa del proyecto.')
        try:
            if os.name=='nt': os.startfile(str(path))
            else: webbrowser.open(path.as_uri())
        except OSError: self._error('No se pudo abrir el archivo. Ábrelo desde la carpeta del proyecto.')

    def close(self):
        if self.busy:
            messagebox.showinfo('Operación en curso','Espera a que termine la operación antes de cerrar el programa.',parent=self)
            return
        self.connection_vars['password'].set(''); self.destroy()

    def destroy(self):
        if getattr(self,'_destroyed',False): return
        self._closing=True
        self.spotlight_tour.close()
        self._help_highlight.clear()
        try:
            self.after_cancel(self._poll_after)
            self.progress.stop()
        except (AttributeError,tk.TclError): pass
        owners=getattr(self,'_pending_ui_jobs',{})
        if any(owner[2].is_alive() for owner in owners.values()):
            # Normal Close already prevents closing while busy. A programmatic
            # shutdown also retains task/UI ownership until providers finish.
            self.withdraw()
            self._poll_after=self.after(80,self.destroy)
            return
        owners.clear()
        try:
            while True: self._jobs.get_nowait()
        except queue.Empty: pass
        gc.collect()
        for service in (getattr(self,'service',None),getattr(self,'_auth_service',None)):
            if service is not None and callable(getattr(service,'logout',None)): service.logout()
        self.service=None; self._auth_service=None
        try: self.update_idletasks()
        except tk.TclError: pass
        self._destroyed=True
        super().destroy()
        gc.collect()


def main():
    app=HospitalApp(); app.mainloop()


if __name__=='__main__': main()
