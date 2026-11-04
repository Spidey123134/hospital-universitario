"""Agenda y expediente de lectura para trabajar por día y por paciente.

Las ventanas reciben un servicio y una cuadrícula de la aplicación. No abren
conexiones por su cuenta ni modifican información clínica.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
import re
import tkinter as tk
from tkinter import ttk

from .db import ServiceError
from .ui_widgets import pick_date


STATE_LABELS = {
    'Todos': None,
    'Programada': 'PROGRAMADA',
    'Confirmada': 'CONFIRMADA',
    'Atendida': 'ATENDIDA',
    'Cancelada': 'CANCELADA',
    'No asistió': 'NO_ASISTIO',
}
SECTION_LABELS = {
    'contactos': 'Contactos de emergencia',
    'alergias': 'Alergias registradas',
    'polizas': 'Pólizas y cobertura',
    'citas': 'Citas',
    'consultas': 'Consultas médicas',
    'recetas': 'Medicamentos recetados',
    'estudios': 'Estudios y resultados',
    'hospitalizaciones': 'Hospitalizaciones',
    'facturas': 'Facturas y pagos',
}
VISIBLE_COLUMNS = {
    'contactos': ('nombre', 'parentesco', 'telefono', 'prioridad'),
    'alergias': ('sustancia', 'reaccion', 'fecha_registro'),
    'polizas': ('numero_poliza', 'aseguradora', 'fecha_inicio', 'fecha_fin'),
    'citas': ('inicio', 'medico', 'motivo', 'estado'),
    'consultas': ('fecha', 'medico', 'tipo', 'motivo'),
    'recetas': ('fecha_prescripcion', 'medicamento', 'dosis', 'frecuencia', 'via_administracion', 'cantidad_prescrita'),
    'estudios': ('fecha_solicitud', 'procedimiento', 'estado', 'fecha_programada', 'fecha_resultado'),
    'hospitalizaciones': ('fecha_ingreso', 'fecha_alta', 'medico_responsable', 'motivo', 'camilla_actual'),
    'facturas': ('folio', 'fecha', 'estado', 'total', 'pagado', 'saldo'),
}


def _display(value):
    if value is None:
        return 'Sin registrar'
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M')
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _parse_day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    value = str(value).strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('Escribe la fecha como AAAA-MM-DD o elígela en Calendario.')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError('La fecha no existe. Revísala o elígela en Calendario.') from None


def _visible_grid_columns(grid, preferred):
    """Oculta identificadores en pantalla y conserva las filas completas."""
    visible = [column for column in preferred if column in grid.columns]
    if not visible:
        visible = [column for column in grid.columns if not column.endswith('_id')]
    if visible:
        grid.tree.configure(displaycolumns=visible)
        widths = {
            'paciente': 190, 'nombre': 190, 'medico': 190, 'medico_responsable': 190,
            'expediente_clinico': 145, 'telefono': 145, 'motivo': 210,
            'medicamento': 210, 'procedimiento': 210, 'sustancia': 180, 'reaccion': 210,
            'dosis': 160, 'frecuencia': 160, 'estado': 125,
        }
        for column in visible:
            width = 145 if column.startswith('fecha') or column in ('inicio', 'fin') else widths.get(column, 135)
            grid.tree.column(column, width=width, minwidth=min(width, 110), stretch=True)


class AgendaView(ttk.Frame):
    def __init__(self, parent, app, grid_factory):
        super().__init__(parent)
        self.app = app
        self.offset = 0
        self.limit = 200
        self._connected = False
        self._busy = False
        self._result = None
        self.loaded = False
        self.date_var = tk.StringVar(value=date.today().isoformat())
        self.state_var = tk.StringVar(value='Todos')
        self.search_var = tk.StringVar()
        self.note_var = tk.StringVar(value='Abre el hospital para consultar su agenda.')
        self.summary_var = tk.StringVar()

        ttk.Label(self, text='Agenda del día', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        ttk.Label(self, text='Busca una fecha, revisa las citas y abre el expediente del paciente.',
                  style='Subtitle.TLabel').pack(anchor='w', pady=(4, 12))
        filters = ttk.Frame(self)
        filters.pack(fill='x')
        ttk.Label(filters, text='Fecha').grid(row=0, column=0, sticky='w', padx=(0, 7))
        self.date_entry = ttk.Entry(filters, textvariable=self.date_var, width=13)
        self.date_entry.grid(row=0, column=1, sticky='w')
        self.calendar_button = ttk.Button(filters, text='Calendario', command=self.choose_date)
        self.calendar_button.grid(row=0, column=2, padx=(6, 10))
        self.day_previous_button = ttk.Button(filters, text='Día anterior', command=lambda: self.move_day(-1))
        self.day_previous_button.grid(row=0, column=3, padx=(0, 5))
        self.today_button = ttk.Button(filters, text='Hoy', command=self.today)
        self.today_button.grid(row=0, column=4, padx=(0, 5))
        self.day_next_button = ttk.Button(filters, text='Día siguiente', command=lambda: self.move_day(1))
        self.day_next_button.grid(row=0, column=5)

        second = ttk.Frame(self)
        second.pack(fill='x', pady=(9, 9))
        ttk.Label(second, text='Estado').pack(side='left', padx=(0, 7))
        self.state_picker = ttk.Combobox(second, state='readonly', textvariable=self.state_var,
                                        values=list(STATE_LABELS), width=14)
        self.state_picker.pack(side='left', padx=(0, 14))
        ttk.Label(second, text='Paciente o médico').pack(side='left', padx=(0, 7))
        self.search_entry = ttk.Entry(second, textvariable=self.search_var, width=27)
        self.search_entry.pack(side='left', fill='x', expand=True)
        self.load_button = ttk.Button(second, text='Consultar agenda', style='Accent.TButton', command=self.search)
        self.load_button.pack(side='left', padx=(8, 0))
        self.date_entry.bind('<Return>', lambda _event: self.search())
        self.search_entry.bind('<Return>', lambda _event: self.search())
        self.state_picker.bind('<<ComboboxSelected>>', lambda _event: self.search())

        ttk.Label(self, textvariable=self.summary_var, style='Subtitle.TLabel',
                  wraplength=1050).pack(anchor='w', pady=(0, 7))
        self.grid = grid_factory(self)
        self.grid.tree.bind('<Double-1>', lambda _event: self.open_selected())
        self.grid.tree.bind('<<TreeviewSelect>>', lambda _event: self._update_controls())
        footer = ttk.Frame(self)
        footer.pack(side='bottom', fill='x', pady=(10, 0))
        ttk.Label(footer, textvariable=self.note_var, wraplength=520).grid(row=0, column=0, sticky='w')
        footer.columnconfigure(0, weight=1)
        self.previous_button = ttk.Button(footer, text='Anterior', command=lambda: self.page(-self.limit))
        self.previous_button.grid(row=0, column=1, padx=(8, 5))
        self.next_button = ttk.Button(footer, text='Siguiente', command=lambda: self.page(self.limit))
        self.next_button.grid(row=0, column=2)
        actions = ttk.Frame(self)
        actions.pack(side='bottom', fill='x', pady=(8, 0), before=footer)
        self.open_button = ttk.Button(actions, text='Abrir expediente', command=self.open_selected)
        self.open_button.pack(side='left')
        self.new_button = ttk.Button(actions, text='Agendar cita', style='Accent.TButton', command=self.new_appointment)
        self.new_button.pack(side='left', padx=7)
        self.export_button = ttk.Button(actions, text='Exportar citas mostradas', command=lambda: app.export_grid(self.grid))
        self.export_button.pack(side='right')
        # Reserve the controls before the table takes the remaining height.
        self.grid.pack(fill='both', expand=True)
        self._update_controls()

    def reset(self):
        self.offset = 0
        self._result = None
        self.loaded = False
        self.date_var.set(date.today().isoformat())
        self.state_var.set('Todos')
        self.search_var.set('')
        self.summary_var.set('')
        self.note_var.set('Elige una fecha y pulsa Consultar agenda.' if self._connected
                          else 'Abre el hospital para consultar su agenda.')
        self.grid.fill([], [])
        self._update_controls()

    def set_connected(self, connected):
        self._connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self._busy = bool(busy)
        self._update_controls()

    def _update_controls(self):
        enabled = self._connected and not self._busy
        state = 'normal' if enabled else 'disabled'
        for widget in (self.date_entry, self.search_entry, self.calendar_button,
                       self.day_previous_button, self.today_button, self.day_next_button, self.load_button):
            widget.configure(state=state)
        self.state_picker.configure(state='readonly' if enabled else 'disabled')
        self.new_button.configure(state='normal' if enabled and not getattr(self.app, 'read_only', False) else 'disabled')
        self.open_button.configure(state='normal' if enabled and self.grid.selected() is not None else 'disabled')
        self.export_button.configure(state='normal' if enabled and self.grid.rows else 'disabled')
        result = self._result or {}
        self.previous_button.configure(state='normal' if enabled and self.offset > 0 else 'disabled')
        self.next_button.configure(state='normal' if enabled and self.offset + len(result.get('rows', [])) < result.get('total', 0) else 'disabled')

    def choose_date(self):
        if self._busy or not self._connected:
            return
        self.calendar_window = pick_date(self.winfo_toplevel(), self.date_var.get(), self._picked_date)

    def _picked_date(self, value):
        if self._busy or getattr(self.app, 'busy', False):
            return
        self.date_var.set(_parse_day(value).isoformat())
        self.search()

    def today(self):
        if self._busy or getattr(self.app, 'busy', False):
            return
        self.date_var.set(date.today().isoformat())
        self.search()

    def move_day(self, delta):
        if self._busy or getattr(self.app, 'busy', False):
            return
        try:
            chosen = _parse_day(self.date_var.get()) + timedelta(days=delta)
        except OverflowError:
            return self.app._error('La fecha elegida está fuera del calendario disponible.')
        except ValueError as error:
            return self.app._error(str(error))
        self.date_var.set(chosen.isoformat())
        self.search()

    def search(self):
        if self._busy or getattr(self.app, 'busy', False):
            return
        self.offset = 0
        self.load()

    def page(self, delta):
        if self._busy or getattr(self.app, 'busy', False):
            return
        self.offset = max(0, self.offset + delta)
        self.load()

    def load(self):
        if self._busy or getattr(self.app, 'busy', False):
            return
        try:
            service = self.app._require_service()
            chosen = _parse_day(self.date_var.get())
            label = self.state_var.get()
            if label not in STATE_LABELS:
                raise ValueError('Elige un estado de la lista.')
            state = STATE_LABELS[label]
            term = self.search_var.get().strip()
            if len(term) > 200:
                raise ValueError('Usa una búsqueda de hasta 200 caracteres.')
            offset = self.offset
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))

        def success(result):
            if getattr(self.app, 'service', service) is not service:
                return
            self.loaded = True
            self._result = result
            self.offset = result['offset']
            self.grid.fill(result['columns'], result['rows'])
            _visible_grid_columns(self.grid, ('inicio', 'paciente', 'expediente_clinico', 'medico', 'motivo', 'estado'))
            counts = result['counts']
            pieces = [f"{friendly}: {counts.get(code, 0)}" for friendly, code in STATE_LABELS.items() if code]
            self.summary_var.set('Según los filtros: ' + ' · '.join(pieces))
            total, count = result['total'], len(result['rows'])
            if total:
                self.note_var.set(f'{self.offset + 1 if count else 0}-{self.offset + count} de {total} citas · {chosen.isoformat()}')
            else:
                self.note_var.set(f'No hay citas el {chosen.isoformat()} con estos filtros. Puedes cambiar la fecha o agendar una cita.')
            self._update_controls()

        self.app._run('Consultando la agenda del día...',
                      lambda: service.appointments_for_day(chosen, estado=state, search=term,
                                                           limit=self.limit, offset=offset), success)

    def open_selected(self):
        if self._busy or getattr(self.app, 'busy', False):
            return
        row = self.grid.selected()
        if row is None:
            return self.app._error('Selecciona una cita para abrir el expediente del paciente.')
        self.app.open_patient_record(row['paciente_id'])

    def new_appointment(self):
        if self._busy or getattr(self.app, 'busy', False):
            return
        if getattr(self.app, 'read_only', False):
            return self.app._error('Tu cuenta permite consultar la agenda. Necesitas permisos de escritura para agendar.')
        try:
            chosen = _parse_day(self.date_var.get()).isoformat()
        except ValueError as error:
            return self.app._error(str(error))
        initial = {'inicio': chosen + ' 09:00:00', 'fin': chosen + ' 09:30:00'}
        selected = self.grid.selected()
        if selected:
            initial['paciente_id'] = selected['paciente_id']
            initial['medico_id'] = selected['medico_id']
        self.app.goto_workflow('agendar_cita', initial=initial)


def _show_row_detail(parent, title, row):
    window = tk.Toplevel(parent)
    window.title(title)
    window.geometry('780x580')
    window.minsize(580, 400)
    window.transient(parent)
    ttk.Label(window, text=title, font=('Segoe UI', 16, 'bold'), padding=(18, 14)).pack(anchor='w')
    frame = ttk.Frame(window, padding=(18, 0, 18, 14))
    text = tk.Text(frame, wrap='word', font=('Segoe UI', 10), background='white', relief='flat', padx=14, pady=12)
    bar = ttk.Scrollbar(frame, orient='vertical', command=text.yview)
    text.configure(yscrollcommand=bar.set)
    bar.pack(side='right', fill='y')
    text.pack(fill='both', expand=True)
    for name, value in row.items():
        text.insert('end', name.replace('_', ' ').capitalize() + '\n', 'label')
        text.insert('end', _display(value) + '\n\n')
    text.tag_configure('label', font=('Segoe UI', 10, 'bold'), foreground='#1757a6')
    text.configure(state='disabled')
    ttk.Button(window, text='Cerrar', command=window.destroy).pack(side='bottom', anchor='e', padx=18, pady=(0, 14))
    frame.pack(fill='both', expand=True)
    window.detail_text = text
    return window


def show_patient_record(app, payload, grid_factory):
    """Abre una instantánea de lectura; las acciones comprueban su base origen."""
    patient = payload['patient']
    sections = payload['sections']
    summary = payload['summary']
    source_service = app.service
    window = tk.Toplevel(app)
    window.title('Expediente · ' + patient['expediente_clinico'])
    width = max(720, min(950, app.winfo_screenwidth() - 64))
    height = max(500, min(680, app.winfo_screenheight() - 100))
    window.geometry(f'{width}x{height}')
    window.minsize(720, 500)
    window.transient(app)
    window.payload = payload

    header = ttk.Frame(window, style='White.TFrame', padding=(20, 14))
    header.pack(fill='x')
    name = patient.get('nombre_completo') or ' '.join(str(patient.get(k) or '') for k in ('nombre', 'apellido_paterno', 'apellido_materno')).strip()
    ttk.Label(header, text=patient['expediente_clinico'] + ' · ' + ('Activo' if patient.get('activo') else 'Inactivo'),
              style='Hint.TLabel').pack(anchor='w')
    name_label = ttk.Label(header, text=name, font=('Segoe UI', 21, 'bold'), style='White.TLabel', wraplength=900)
    name_label.pack(anchor='w', pady=(3, 6))
    details = f"Nacimiento: {_display(patient.get('fecha_nacimiento'))}    Teléfono: {_display(patient.get('telefono'))}    Correo: {_display(patient.get('email'))}"
    contact_label = ttk.Label(header, text=details, style='White.TLabel', wraplength=900)
    contact_label.pack(anchor='w')
    allergy_rows = sections.get('alergias', {}).get('rows', [])
    allergy_values = [str(row.get('sustancia') or 'Sustancia sin registrar') +
                      (f" ({row['reaccion']})" if row.get('reaccion') else '') for row in allergy_rows]
    allergies = '; '.join(value[:120] + ('…' if len(value) > 120 else '') for value in allergy_values[:3])
    allergy_text = 'Alergias registradas: ' + allergies if allergies else 'No hay alergias registradas en esta base.'
    if sections.get('alergias', {}).get('truncated') or len(allergy_values) > 3:
        allergy_text += ' Revisa la sección Alergias para consultar la lista y sus detalles.'
    allergy_label = ttk.Label(window, text=allergy_text, padding=(20, 8), wraplength=900,
                              foreground='#854d0e', background='#fff6e5')
    allergy_label.pack(fill='x')
    def resized(event):
        if event.widget is window:
            name_label.configure(wraplength=max(600, event.width - 40))
            contact_label.configure(wraplength=max(600, event.width - 40))
            allergy_label.configure(wraplength=max(600, event.width - 40))
    window.bind('<Configure>', resized, add='+')

    cards = ttk.Frame(window, padding=(18, 6))
    cards.pack(fill='x')
    metrics = [('consultas_count', 'Consultas'), ('recetas_count', 'Recetas'),
               ('estudios_count', 'Estudios'), ('saldo_pendiente', 'Saldo de facturas emitidas')]
    for i, (key, label) in enumerate(metrics):
        card = ttk.Frame(cards, style='White.TFrame', padding=(12, 8))
        card.grid(row=0, column=i, sticky='nsew', padx=(0, 8 if i < 3 else 0))
        cards.columnconfigure(i, weight=1)
        value = summary.get(key, 0)
        text = f'${Decimal(str(value or 0)):,.2f}' if key == 'saldo_pendiente' else str(value)
        ttk.Label(card, text=text, font=('Segoe UI', 18, 'bold'), style='White.TLabel').pack(anchor='w')
        ttk.Label(card, text=label, style='Hint.TLabel', wraplength=190).pack(anchor='w')

    content = ttk.Panedwindow(window, orient='horizontal')
    navigation = ttk.Frame(content, padding=(0, 0, 10, 0))
    section_panel = ttk.Frame(content)
    content.add(navigation, weight=0)
    content.add(section_panel, weight=1)
    section_list = tk.Listbox(navigation, width=27, height=10, font=('Segoe UI', 10),
                             activestyle='none', exportselection=False, relief='flat', highlightthickness=0,
                             background='white', selectbackground='#1757a6', selectforeground='white')
    section_list.pack(fill='both', expand=True)
    section_keys = list(SECTION_LABELS)
    for key in section_keys:
        count = sections.get(key, {}).get('total', 0)
        section_list.insert('end', f'{SECTION_LABELS[key]} ({count})')
    section_title = tk.StringVar()
    section_note = tk.StringVar()
    ttk.Label(section_panel, textvariable=section_title, font=('Segoe UI', 14, 'bold')).pack(anchor='w')
    note_label = ttk.Label(section_panel, textvariable=section_note, wraplength=650, style='Subtitle.TLabel')
    note_label.pack(anchor='w', pady=(4, 8))
    section_panel.bind('<Configure>', lambda event: note_label.configure(wraplength=max(280, event.width)), add='+')
    grid = grid_factory(section_panel)
    controls = ttk.Frame(section_panel)
    controls.pack(side='bottom', fill='x', pady=(8, 0))
    current = {'key': None}
    def detail():
        row = grid.selected()
        if row is None:
            return app._error('Selecciona una fila para ver todos sus datos.')
        window.detail_window = _show_row_detail(window, SECTION_LABELS[current['key']], row)
    detail_button = ttk.Button(controls, text='Ver detalle', command=detail)
    detail_button.pack(side='left')
    export_button = ttk.Button(controls, text='Exportar sección mostrada', command=lambda: app.export_grid(grid))
    export_button.pack(side='right')
    grid.pack(fill='both', expand=True)
    def update_selection(_event=None):
        detail_button.configure(state='normal' if grid.selected() is not None else 'disabled')
    grid.tree.bind('<<TreeviewSelect>>', update_selection)
    grid.tree.bind('<Double-1>', lambda _event: detail())
    def select_section(key=None):
        if key is None:
            selected = section_list.curselection()
            if not selected:
                return
            key = section_keys[selected[0]]
        else:
            if key not in SECTION_LABELS:
                raise ValueError('Sección de expediente desconocida.')
            index = section_keys.index(key)
            section_list.selection_clear(0, 'end')
            section_list.selection_set(index)
            section_list.activate(index)
        current['key'] = key
        section = sections.get(key, {'columns': [], 'rows': [], 'total': 0, 'limit': 50, 'truncated': False})
        grid.fill(section['columns'], section['rows'])
        _visible_grid_columns(grid, VISIBLE_COLUMNS[key])
        section_title.set(SECTION_LABELS[key])
        shown, total = len(section['rows']), section['total']
        note = f'{shown} de {total} registros.' if total else 'No hay registros en esta sección.'
        if section.get('truncated'):
            note += f" Vista limitada a {section.get('limit', shown)} filas; hay más registros en la base."
        if section.get('description'):
            note += ' ' + section['description']
        section_note.set(note)
        export_button.configure(state='normal' if shown else 'disabled')
        update_selection()
    section_list.bind('<<ListboxSelect>>', lambda _event: select_section())
    footer = ttk.Frame(window, padding=(18, 0, 18, 14))
    footer.pack(side='bottom', fill='x')
    base = getattr(getattr(source_service, 'settings', None), 'database', '')
    footer_text = 'Vista de lectura' + (' · ' + base if base else '')
    if summary.get('hospitalizaciones_abiertas'):
        footer_text += f" · {summary['hospitalizaciones_abiertas']} estancia(s) abierta(s)"
    ttk.Label(footer, text=footer_text, style='Subtitle.TLabel', wraplength=390).pack(side='left')
    def new_appointment():
        try:
            if app._require_service() is not source_service:
                raise ValueError('Este expediente pertenece a otra conexión. Vuelve a abrirlo antes de agendar.')
            if getattr(app, 'read_only', False):
                raise ValueError('Tu cuenta permite consultar. Necesitas permisos de escritura para agendar.')
            if not patient.get('activo'):
                raise ValueError('El paciente está inactivo. Reactiva su registro antes de agendar una cita nueva.')
        except (ValueError, ServiceError) as error:
            return app._error(str(error))
        app.goto_workflow('agendar_cita', initial={'paciente_id': patient['paciente_id']})
        window.destroy()
        app.lift()
    appointment_button = ttk.Button(footer, text='Agendar cita para este paciente', style='Accent.TButton', command=new_appointment)
    appointment_button.pack(side='right', padx=(8, 0))
    appointment_button.configure(state='disabled' if getattr(app, 'read_only', False) or not patient.get('activo') else 'normal')
    ttk.Button(footer, text='Cerrar', command=window.destroy).pack(side='right')
    content.pack(fill='both', expand=True, padx=18, pady=(0, 10))
    window.section_list = section_list
    window.section_grid = grid
    window.section_note = section_note
    window.section_title = section_title
    window.select_section = select_section
    window.detail_button = detail_button
    window.new_appointment_button = appointment_button
    select_section('consultas')
    return window
