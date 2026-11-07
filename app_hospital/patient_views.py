"""Agenda completa y expediente de lectura, con filtros de fecha opcionales.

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
from .activity_views import ClinicalActivityView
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


class AgendaView(ClinicalActivityView):
    """Agenda completa con consulta opcional por día y accesos de paciente."""
    def __init__(self, parent, app, grid_factory):
        super().__init__(parent, app, grid_factory, kind='citas')
        self.day_previous_button = ttk.Button(self.day_controls, text='Día anterior', command=lambda: self.move_day(-1))
        self.day_previous_button.pack(side='left')
        self.today_button = ttk.Button(self.day_controls, text='Hoy', command=self.today)
        self.today_button.pack(side='left', padx=3)
        self.day_next_button = ttk.Button(self.day_controls, text='Día siguiente', command=lambda: self.move_day(1))
        self.day_next_button.pack(side='left')
        self.new_button = ttk.Button(self.actions, text='Agendar cita', style='Accent.TButton', command=self.new_appointment)
        self.new_button.pack(side='left', padx=6)
        self._update_controls()

    def _update_controls(self):
        super()._update_controls()
        enabled = self._connected and not self._busy
        for name in ('day_previous_button', 'today_button', 'day_next_button'):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.configure(state='normal' if enabled else 'disabled')
        if hasattr(self, 'new_button'):
            self.new_button.configure(state='normal' if enabled and not getattr(self.app, 'read_only', False) else 'disabled')

    def choose_date(self):
        if self._blocked() or not self._connected:
            return
        self.calendar_window = pick_date(self.winfo_toplevel(), self.date_var.get(), self._picked_date)

    def _picked_date(self, value):
        if self._blocked():
            return
        chosen = _parse_day(value).isoformat()
        self.date_var.set(chosen)
        self.end_date_var.set(chosen)
        self.period_var.set('Hoy' if chosen == date.today().isoformat() else 'Rango de fechas')
        self.search()

    def today(self):
        self._picked_date(date.today())

    def move_day(self, delta):
        if self._blocked():
            return
        try:
            chosen = (_parse_day(self.date_var.get()) if self.date_var.get().strip() else date.today()) + timedelta(days=delta)
        except OverflowError:
            return self.app._error('La fecha elegida está fuera del calendario disponible.')
        except ValueError as error:
            return self.app._error(str(error))
        self._picked_date(chosen)

    def new_appointment(self):
        if self._blocked():
            return
        if getattr(self.app, 'read_only', False):
            return self.app._error('Tu cuenta permite consultar la agenda. Necesitas permisos de escritura para agendar.')
        try:
            service = self.app._require_service()
            if not self._service_is_current(service):
                raise ValueError('La conexión cambió. Actualiza la agenda antes de agendar.')
            selected = self.grid.selected()
            if selected is not None and self._display_service is not service:
                raise ValueError('La conexión cambió. Actualiza la agenda antes de usar esta selección.')
            chosen = _parse_day(self.date_var.get()) if self.date_var.get().strip() else date.today()
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))
        initial = {'inicio': chosen.isoformat() + ' 09:00:00', 'fin': chosen.isoformat() + ' 09:30:00'}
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
