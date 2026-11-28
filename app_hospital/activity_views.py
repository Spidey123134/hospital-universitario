"""Listas clínicas de lectura con filtros opcionales y paginación del servidor."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import re
import tkinter as tk
from tkinter import ttk

from .db import ServiceError
from .read_models import clinical_calendar_counts
from .ui_widgets import pick_date


PERIODS = ('Todas las fechas', 'Hoy', 'Últimos 7 días', 'Últimos 30 días', 'Rango de fechas')
APPOINTMENT_FILTERS = {
    'Todos': None, 'Programada': 'PROGRAMADA', 'Confirmada': 'CONFIRMADA',
    'Atendida': 'ATENDIDA', 'Cancelada': 'CANCELADA', 'No asistió': 'NO_ASISTIO',
}
CONSULTATION_FILTERS = {
    'Todos': None, 'Programada': 'PROGRAMADA', 'Urgencia': 'URGENCIA',
    'Seguimiento': 'SEGUIMIENTO',
}


def optional_date(value):
    text = str(value).strip()
    if not text:
        return None
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        raise ValueError('Escribe la fecha como AAAA-MM-DD o elígela en Calendario.')
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError('La fecha no existe. Revísala o elígela en Calendario.') from None


class ClinicalActivityView(ttk.Frame):
    """Muestra todo al entrar; ningún nombre, fecha ni médico es obligatorio."""
    def __init__(self, parent, app, grid_factory, kind='consultas'):
        if kind not in ('citas', 'consultas'):
            raise ValueError('Elige citas o consultas médicas.')
        super().__init__(parent)
        self.app, self.kind = app, kind
        self.limit, self.offset = 200, 0
        self._connected = self._busy = self.loaded = False
        self._result = None
        self._display_service = self._choice_service = None
        self.patient_map, self.doctor_map = {}, {}
        self._context_patient = None
        self.period_var = tk.StringVar(value=PERIODS[0])
        self.date_var = tk.StringVar()
        self.end_date_var = tk.StringVar()
        self.patient_var = tk.StringVar(value='Todos los pacientes')
        self.doctor_var = tk.StringVar(value='Todos los médicos')
        self.state_var = tk.StringVar(value='Todos')
        self.type_var = tk.StringVar(value='Todos')
        self.search_var = tk.StringVar()
        self.summary_var = tk.StringVar()
        self.note_var = tk.StringVar(value='Abre el hospital para consultar los registros.')

        title = 'Agenda de citas' if kind == 'citas' else 'Consultas médicas'
        ttk.Label(self, text=title, font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        ttk.Label(self, text='Se muestran todos los registros. Elige de las listas o usa filtros solo si los necesitas.',
                  style='Subtitle.TLabel').pack(anchor='w', pady=(3, 8))

        dates = ttk.Frame(self)
        dates.pack(fill='x')
        self.period_picker = ttk.Combobox(dates, state='readonly', width=19,
                                         textvariable=self.period_var, values=PERIODS)
        self.period_picker.pack(side='left', padx=(0, 10))
        self.period_picker.bind('<<ComboboxSelected>>', self.select_period)
        ttk.Label(dates, text='Desde').pack(side='left', padx=(0, 5))
        self.date_entry = ttk.Entry(dates, textvariable=self.date_var, width=12)
        self.date_entry.pack(side='left')
        self.calendar_button = ttk.Button(dates, text='Calendario', command=self.choose_date)
        self.calendar_button.pack(side='left', padx=(4, 10))
        ttk.Label(dates, text='Hasta').pack(side='left', padx=(0, 5))
        self.end_date_entry = ttk.Entry(dates, textvariable=self.end_date_var, width=12)
        self.end_date_entry.pack(side='left')
        self.end_calendar_button = ttk.Button(dates, text='Calendario', command=self.choose_end_date)
        self.end_calendar_button.pack(side='left', padx=(4, 10))
        self.day_controls = ttk.Frame(dates)
        self.day_controls.pack(side='right')
        for entry in (self.date_entry, self.end_date_entry):
            entry.bind('<Return>', lambda _event: self.search())
            entry.bind('<KeyRelease>', self._date_edited)

        filters = ttk.Frame(self)
        filters.pack(fill='x', pady=(7, 5))
        filters.columnconfigure(0, weight=1)
        filters.columnconfigure(1, weight=1)
        self.patient_picker = self._filter_control(
            filters, 0, 'Paciente (opcional)', self.patient_var, ['Todos los pacientes'])
        self.doctor_picker = self._filter_control(
            filters, 1, 'Médico (opcional)', self.doctor_var, ['Todos los médicos'])
        self.filter_labels = APPOINTMENT_FILTERS if kind == 'citas' else CONSULTATION_FILTERS
        self.state_picker = self._filter_control(
            filters, 2, 'Estado' if kind == 'citas' else 'Tipo de consulta',
            self.state_var if kind == 'citas' else self.type_var, list(self.filter_labels), width=17)
        self.type_picker = self.state_picker

        search = ttk.Frame(self)
        search.pack(fill='x', pady=(0, 5))
        ttk.Label(search, text='Nombre, expediente o motivo (opcional)').pack(side='left', padx=(0, 7))
        self.search_entry = ttk.Entry(search, textvariable=self.search_var, width=24)
        self.search_entry.pack(side='left', fill='x', expand=True)
        self.search_entry.bind('<Return>', lambda _event: self.search())
        self.load_button = ttk.Button(search, text='Consultar agenda' if kind == 'citas' else 'Buscar',
                                      style='Accent.TButton', command=self.search)
        self.load_button.pack(side='left', padx=(7, 5))
        self.clear_button = ttk.Button(search, text='Ver todo', command=self.clear_filters)
        self.clear_button.pack(side='left')
        ttk.Label(self, textvariable=self.summary_var, style='Subtitle.TLabel',
                  wraplength=970).pack(anchor='w', pady=(0, 5))

        self.grid = grid_factory(self)
        self.grid.tree.bind('<Double-1>', lambda _event: self.open_selected())
        self.grid.tree.bind('<<TreeviewSelect>>', lambda _event: self._update_controls())
        footer = ttk.Frame(self)
        footer.pack(side='bottom', fill='x', pady=(7, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.note_var, wraplength=540).grid(row=0, column=0, sticky='w')
        self.previous_button = ttk.Button(footer, text='Anterior', command=lambda: self.page(-self.limit))
        self.previous_button.grid(row=0, column=1, padx=(7, 5))
        self.next_button = ttk.Button(footer, text='Siguiente', command=lambda: self.page(self.limit))
        self.next_button.grid(row=0, column=2)
        self.actions = ttk.Frame(self)
        self.actions.pack(side='bottom', fill='x', pady=(7, 0), before=footer)
        self.open_button = ttk.Button(self.actions, text='Abrir expediente', command=self.open_selected)
        self.open_button.pack(side='left')
        self.detail_button = ttk.Button(self.actions, text='Ver detalle', command=self.show_selected_detail)
        self.detail_button.pack(side='left', padx=6)
        self.export_button = ttk.Button(self.actions, text='Exportar filas mostradas',
                                        command=lambda: app.export_grid(self.grid))
        self.export_button.pack(side='right')
        self.grid.pack(fill='both', expand=True)
        self._update_controls()

    def _filter_control(self, parent, column, label, variable, values, width=26):
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky='ew', padx=(0, 10) if column < 2 else 0)
        ttk.Label(frame, text=label).pack(side='left', padx=(0, 5))
        picker = ttk.Combobox(frame, state='readonly', textvariable=variable, values=values, width=width)
        picker.pack(side='left', fill='x', expand=True)
        picker.bind('<<ComboboxSelected>>', lambda _event: self.search())
        return picker

    def reset(self):
        self.offset = 0
        self._result = None
        self._display_service = self._choice_service = None
        self.loaded = False
        self.period_var.set(PERIODS[0])
        self.date_var.set('')
        self.end_date_var.set('')
        self.state_var.set('Todos')
        self.type_var.set('Todos')
        self.patient_var.set('Todos los pacientes')
        self.doctor_var.set('Todos los médicos')
        self.patient_map.clear()
        self.doctor_map.clear()
        self._context_patient = None
        self.patient_picker.configure(values=['Todos los pacientes'])
        self.doctor_picker.configure(values=['Todos los médicos'])
        self.search_var.set('')
        self.summary_var.set('Todas las fechas · Todos los pacientes · Todos los médicos')
        self.note_var.set('Pulsa Buscar para ver todos los registros.' if self._connected
                          else 'Abre el hospital para consultar los registros.')
        self.grid.fill([], [])
        self._update_controls()

    def select_patient(self, patient_id, patient_name):
        """Prepara el filtro exacto sin depender de los primeros 500 nombres."""
        self.reset()
        label = f'{patient_name} (seleccionado)'
        self._context_patient = label, patient_id
        self.patient_map[label] = patient_id
        self.patient_picker.configure(values=['Todos los pacientes', label])
        self.patient_var.set(label)

    def clear_filters(self):
        if self._blocked():
            return
        self.reset()
        self.load()

    def invalidate_choices(self):
        """Recarga las listas en la próxima consulta sin borrar los filtros."""
        self._choice_service = None

    def set_connected(self, connected):
        self._connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self._busy = bool(busy)
        self._update_controls()

    def _blocked(self):
        return self._busy or bool(getattr(self.app, 'busy', False))

    def _update_controls(self):
        enabled = self._connected and not self._busy
        state = 'normal' if enabled else 'disabled'
        for widget in (self.date_entry, self.end_date_entry, self.calendar_button,
                       self.end_calendar_button, self.search_entry, self.load_button, self.clear_button):
            widget.configure(state=state)
        for widget in (self.period_picker, self.patient_picker, self.doctor_picker, self.state_picker):
            widget.configure(state='readonly' if enabled else 'disabled')
        selected = self.grid.selected()
        self.open_button.configure(state='normal' if enabled and selected is not None else 'disabled')
        self.detail_button.configure(state='normal' if enabled and selected is not None else 'disabled')
        self.export_button.configure(state='normal' if enabled and self.grid.rows else 'disabled')
        result = self._result or {}
        self.previous_button.configure(state='normal' if enabled and self.offset > 0 else 'disabled')
        self.next_button.configure(state='normal' if enabled and self.offset + len(result.get('rows', []))
                                   < result.get('total', 0) else 'disabled')

    def select_period(self, _event=None):
        if self._blocked():
            return
        period = self.period_var.get()
        today = date.today()
        if period == 'Todas las fechas':
            self.date_var.set('')
            self.end_date_var.set('')
        elif period in ('Hoy', 'Últimos 7 días', 'Últimos 30 días'):
            days = {'Hoy': 1, 'Últimos 7 días': 7, 'Últimos 30 días': 30}[period]
            self.date_var.set((today - timedelta(days=days - 1)).isoformat())
            self.end_date_var.set(today.isoformat())
        elif period != 'Rango de fechas':
            return self.app._error('Elige un período de la lista.')
        self.search()

    def _date_edited(self, _event=None):
        if not self._blocked():
            self.period_var.set('Rango de fechas' if self.date_var.get().strip()
                                or self.end_date_var.get().strip() else 'Todas las fechas')

    def choose_date(self):
        self._choose_activity_date(self.date_var.get(), self._picked_date)

    def _picked_date(self, value):
        if self._blocked():
            return
        self.date_var.set(value.isoformat() if isinstance(value, date) else str(value))
        self.period_var.set('Rango de fechas')
        self.search()

    def choose_end_date(self):
        self._choose_activity_date(self.end_date_var.get(), self._picked_end_date)

    def _choose_activity_date(self, initial, on_select):
        if self._blocked() or not self._connected:
            return
        try:
            service = self.app._require_service()
            filters = self._activity_filters()
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))
        kind = self.kind

        def task():
            return clinical_calendar_counts(service, kind, **filters)

        def ready(count_on):
            if self._connected and self._service_is_current(service):
                noun = 'citas' if kind == 'citas' else 'consultas'
                self.calendar_window = pick_date(
                    self.winfo_toplevel(), initial, on_select, mark_day=count_on,
                    mark_label=f'Día con {noun} según los filtros aplicados.')

        self.app._run('Buscando días con registros…', task, ready)

    def _picked_end_date(self, value):
        if self._blocked():
            return
        self.end_date_var.set(value.isoformat() if isinstance(value, date) else str(value))
        self.period_var.set('Rango de fechas')
        self.search()

    def search(self):
        if self._blocked():
            return
        self.offset = 0
        self.load()

    def page(self, delta):
        if self._blocked():
            return
        self.offset = max(0, self.offset + delta)
        self.load()

    def _criteria(self):
        start, end = optional_date(self.date_var.get()), optional_date(self.end_date_var.get())
        if start is not None and end is not None and start > end:
            raise ValueError('La fecha Desde debe ser anterior o igual a Hasta.')
        return {'desde': start, 'hasta': end, **self._activity_filters(),
                'limit': self.limit, 'offset': self.offset}

    def _activity_filters(self):
        term = self.search_var.get().strip()
        if len(term) > 200:
            raise ValueError('Usa una búsqueda de hasta 200 caracteres.')
        patient, doctor = self.patient_var.get(), self.doctor_var.get()
        if patient != 'Todos los pacientes' and patient not in self.patient_map:
            raise ValueError('Elige un paciente de la lista o Todos los pacientes.')
        if doctor != 'Todos los médicos' and doctor not in self.doctor_map:
            raise ValueError('Elige un médico de la lista o Todos los médicos.')
        category = self.state_var.get() if self.kind == 'citas' else self.type_var.get()
        if category not in self.filter_labels:
            raise ValueError('Elige un estado de la lista.' if self.kind == 'citas' else 'Elige un tipo de consulta.')
        return {
            'estado': self.filter_labels[category] if self.kind == 'citas' else None,
            'tipo': self.filter_labels[category] if self.kind == 'consultas' else None,
            'paciente_id': self.patient_map.get(patient), 'medico_id': self.doctor_map.get(doctor),
            'search': term,
        }

    def _service_is_current(self, service):
        if getattr(self.app, 'service', service) is not service:
            return False
        settings = getattr(self.app, '_settings', None)
        if callable(settings):
            try:
                return settings() == service.settings
            except (ValueError, ServiceError):
                return False
        return True

    @staticmethod
    def _choices(pairs):
        if not isinstance(pairs, (list, tuple)):
            raise TypeError('La lista de opciones no está disponible.')
        mapping = {}
        for key, text in pairs:
            label = str(text).replace(' | ', ' · ')
            if label in mapping and mapping[label] != key:
                label += f' · #{key}'
            mapping[label] = key
        return mapping

    def load(self):
        if self._blocked():
            return
        try:
            service = self.app._require_service()
            criteria = self._criteria()
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))
        need_choices = self._choice_service is not service

        def task():
            result = service.clinical_activity(self.kind, **criteria)
            choices = None
            options = getattr(service, 'reference_options', None)
            if need_choices and callable(options):
                try:
                    choices = (
                        self._choices(options('pacientes', 'paciente_id', limit=500)),
                        self._choices(options('medicos', 'medico_id', limit=500)),
                    )
                except (ServiceError, ValueError, TypeError):
                    # A read-only list remains usable when an optional selector
                    # cannot be loaded. No patient or doctor is ever required.
                    choices = None
            return result, choices

        def success(payload):
            if not self._service_is_current(service):
                return
            result, choices = payload
            self._display_service = service
            self.loaded, self._result, self.offset = True, result, result['offset']
            if choices is not None:
                self.patient_map, self.doctor_map = choices
                if self._context_patient is not None:
                    label, patient_id = self._context_patient
                    self.patient_map = {label: patient_id, **{
                        key: value for key, value in self.patient_map.items() if value != patient_id and key != label
                    }}
                self.patient_picker.configure(values=['Todos los pacientes'] + list(self.patient_map))
                self.doctor_picker.configure(values=['Todos los médicos'] + list(self.doctor_map))
                self._choice_service = service
            self.grid.fill(result['columns'], result['rows'])
            preferred = (('inicio', 'paciente', 'expediente_clinico', 'medico', 'motivo', 'estado')
                         if self.kind == 'citas' else
                         ('fecha', 'paciente', 'expediente_clinico', 'medico', 'tipo', 'motivo'))
            visible = [column for column in preferred if column in self.grid.columns]
            if visible:
                self.grid.tree.configure(displaycolumns=visible)
                for column in visible:
                    width = 190 if column in ('paciente', 'medico') else 210 if column == 'motivo' else 145
                    self.grid.tree.column(column, width=width, minwidth=110, stretch=True)
            start, end = criteria['desde'], criteria['hasta']
            period = ('Todas las fechas' if start is None and end is None else
                      f'{start.isoformat() if start else "Sin inicio"} a {end.isoformat() if end else "Sin fin"}')
            counts = result.get('counts', {})
            pieces = [f'{label}: {counts.get(code, 0)}' for label, code in self.filter_labels.items() if code]
            self.summary_var.set(period + ' · ' + ' · '.join(pieces))
            total, count = result['total'], len(result['rows'])
            noun = 'citas' if self.kind == 'citas' else 'consultas médicas'
            if total:
                self.note_var.set(f'{self.offset + 1 if count else 0}-{self.offset + count} de {total} {noun}')
            else:
                self.note_var.set(f'No hay {noun} con estos filtros. Pulsa Ver todo para quitar los filtros.')
            self._update_controls()

        self.app._run('Consultando citas...' if self.kind == 'citas' else 'Consultando atenciones médicas...', task, success)

    def _selected(self):
        if self._blocked():
            return None
        try:
            service = self.app._require_service()
            if self._display_service is not service or not self._service_is_current(service):
                raise ValueError('La conexión cambió. Actualiza la lista antes de abrir este registro.')
            row = self.grid.selected()
            if row is None:
                raise ValueError('Selecciona un registro de la lista.')
            return row
        except (ValueError, ServiceError) as error:
            self.app._error(str(error))
            return None

    def open_selected(self):
        row = self._selected()
        if row is not None:
            self.app.open_patient_record(row['paciente_id'])

    def show_selected_detail(self):
        row = self._selected()
        if row is None:
            return
        window = tk.Toplevel(self)
        window.title('Detalle de cita' if self.kind == 'citas' else 'Detalle de consulta médica')
        window.geometry('760x600')
        window.minsize(520, 380)
        body = ttk.Frame(window, padding=15)
        body.pack(fill='both', expand=True)
        text = tk.Text(body, wrap='word', font=('Segoe UI', 11), padx=10, pady=10)
        bar = ttk.Scrollbar(body, orient='vertical', command=text.yview)
        text.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        text.pack(fill='both', expand=True)
        for key, value in row.items():
            label = 'Expediente' if key == 'expediente_clinico' else key.replace('_', ' ').capitalize()
            text.insert('end', label + '\n', 'label')
            shown = value.strftime('%Y-%m-%d %H:%M') if isinstance(value, datetime) else str(value) if value is not None else 'Sin registrar'
            text.insert('end', shown + '\n\n')
        text.tag_configure('label', font=('Segoe UI', 10, 'bold'))
        text.configure(state='disabled')
        ttk.Button(window, text='Cerrar', command=window.destroy).pack(anchor='e', padx=15, pady=(0, 12))
        window.detail_text = text
        self.detail_window = window
