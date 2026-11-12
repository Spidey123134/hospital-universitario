"""Hospitalización por nombres, salidas previstas y disponibilidad de camas.

La planificación guarda una fecha orientativa. El alta real y los traslados
siguen pasando por las operaciones del hospital y sus comprobaciones.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
import tkinter as tk
from tkinter import ttk

from .activity_views import optional_date
from .db import ServiceError
from .ui_widgets import MONTHS, WEEKDAYS, attach_date_picker


STAY_FILTERS = {'Internados': 'internados', 'Altas confirmadas': 'cerradas', 'Todos': 'todas'}
DEPARTURE_FILTERS = ('Todos', 'Hoy', 'Próximos 7 días', 'Este mes', 'Sin fecha')
BED_FILTERS = {
    'Todas': 'todas', 'Disponibles': 'disponibles', 'Ocupadas': 'ocupadas',
    'En mantenimiento': 'mantenimiento', 'Fuera de servicio': 'fuera_servicio',
}
URGENCY_LABELS = {
    'VENCIDA': 'Pendiente · fecha pasada', 'HOY': 'Hoy', 'PROXIMA': 'Próximos 7 días',
    'POSTERIOR': 'Después', 'SIN_FECHA': 'Sin fecha', 'CERRADA': 'Alta confirmada',
}
COLORS = {'VENCIDA': '#fde6e4', 'HOY': '#fff1cc', 'PROXIMA': '#dceff7',
          'POSTERIOR': '#e8f3e4', 'SIN_FECHA': '#f0f2f4', 'CERRADA': '#edf0f3'}
HEADINGS = {
    'paciente': 'Paciente', 'expediente_clinico': 'Expediente', 'camilla': 'Cama / camilla',
    'habitacion': 'Habitación', 'fecha_ingreso': 'Ingreso', 'fecha_prevista_alta': 'Salida prevista',
    'fecha_alta': 'Alta confirmada', 'urgencia': 'Situación de salida', 'medico': 'Médico responsable',
    'estado': 'Estancia', 'disponibilidad': 'Disponibilidad', 'departamento': 'Departamento',
    'edificio': 'Edificio', 'piso': 'Piso', 'tipo_habitacion': 'Tipo de habitación',
}


def _day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return optional_date(value)


def departure_urgency(day, today=None):
    today = today or date.today()
    if day is None:
        return 'SIN_FECHA'
    if day < today:
        return 'VENCIDA'
    if day == today:
        return 'HOY'
    if (day - today).days <= 7:
        return 'PROXIMA'
    return 'POSTERIOR'


def planned_datetime(value):
    text = str(value).strip()
    if not text:
        return None
    try:
        if len(text) < 16 or text[10] not in (' ', 'T'):
            raise ValueError()
        result = datetime.fromisoformat(text)
        if result.tzinfo is not None:
            raise ValueError()
        return result
    except (ValueError, IndexError):
        raise ValueError('Elige una fecha y hora válidas. Formato: AAAA-MM-DD HH:MM:SS.') from None


class DischargeCalendar(ttk.Frame):
    """El texto de la lista acompaña los colores y los conteos del calendario."""
    def __init__(self, parent, on_select):
        super().__init__(parent)
        self.on_select = on_select
        self.year, self.month = date.today().year, date.today().month
        self.counts, self.day_buttons = {}, {}
        self.selected_day = None
        self.enabled = False
        self.month_var = tk.StringVar()
        navigation = ttk.Frame(self)
        navigation.pack(fill='x')
        ttk.Style(self).configure('HospitalCalendar.TButton', padding=(1, 1), font=('Segoe UI', 8))
        self.previous_button = ttk.Button(navigation, text='‹', width=3, style='HospitalCalendar.TButton', command=lambda: self.move_month(-1))
        self.previous_button.pack(side='left')
        ttk.Label(navigation, textvariable=self.month_var, anchor='center',
                  font=('Segoe UI', 10, 'bold')).pack(side='left', fill='x', expand=True)
        self.next_button = ttk.Button(navigation, text='›', width=3, style='HospitalCalendar.TButton', command=lambda: self.move_month(1))
        self.next_button.pack(side='right')
        self.days = ttk.Frame(self)
        self.days.pack(fill='x')
        for column, label in enumerate(WEEKDAYS):
            self.days.columnconfigure(column, weight=1, uniform='hospital-day')
            ttk.Label(self.days, text=label, anchor='center', font=('Segoe UI', 8)).grid(
                row=0, column=column, sticky='ew')
        self.legend_var = tk.StringVar()
        self._render()

    def set_month(self, year, month):
        date(year, month, 1)
        self.year, self.month = year, month
        self._render()

    def move_month(self, delta):
        if not self.enabled:
            return
        absolute = (self.year - 1) * 12 + self.month - 1 + delta
        if 0 <= absolute < 9999 * 12:
            self.set_month(absolute // 12 + 1, absolute % 12 + 1)

    def set_counts(self, counts, selected_day=None, without_date=0):
        self.counts = {}
        for value, count in counts.items():
            try:
                day = _day(value)
                if day is not None and int(count) > 0:
                    self.counts[day] = int(count)
            except (ValueError, TypeError):
                continue
        self.selected_day = selected_day
        self.legend_var.set('Día · nº de salidas. La lista muestra también la situación por texto.\n'
                            f'Sin fecha: {without_date} · fuera del calendario.')
        self._render()

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        self._update_controls()

    def _update_controls(self):
        state = 'normal' if self.enabled else 'disabled'
        for button in self.day_buttons.values():
            button.configure(state=state)
        self.previous_button.configure(state=state if (self.year, self.month) != (1, 1) else 'disabled')
        self.next_button.configure(state=state if (self.year, self.month) != (9999, 12) else 'disabled')

    def _render(self):
        for child in self.days.winfo_children():
            if int(child.grid_info().get('row', 0)):
                child.destroy()
        self.day_buttons.clear()
        self.month_var.set(f'{MONTHS[self.month - 1]} {self.year}')
        weeks = calendar.Calendar(firstweekday=calendar.MONDAY).monthdayscalendar(self.year, self.month)
        for row in range(6):
            for column in range(7):
                number = weeks[row][column] if row < len(weeks) else 0
                if not number:
                    ttk.Label(self.days, text='', font=('Segoe UI', 8)).grid(row=row + 1, column=column, sticky='nsew')
                    continue
                day = date(self.year, self.month, number)
                count = self.counts.get(day, 0)
                text = f'{number} · {count}' if count else str(number)
                urgency = departure_urgency(day)
                button = tk.Button(self.days, text=text, font=('Segoe UI', 8),
                                   relief='solid', borderwidth=1, padx=1, pady=0,
                                   background=COLORS[urgency] if count else '#ffffff',
                                   foreground='#19364a', disabledforeground='#7c858b',
                                   highlightthickness=1,
                                   highlightbackground='#087e8b' if day == self.selected_day else '#ffffff',
                                   command=lambda day=day: self.on_select(day))
                button.grid(row=row + 1, column=column, sticky='nsew', padx=1)
                self.day_buttons[day] = button
        self._update_controls()


class _HospitalPane(ttk.Frame):
    def __init__(self, parent, owner, section, grid_factory):
        super().__init__(parent, padding=8)
        self.owner, self.section = owner, section
        self.offset = 0
        self.limit = 200
        self.result = None
        self.service = None
        self.search_var = tk.StringVar()
        self.filter_var = tk.StringVar(value='Todos' if section == 'salidas' else
                                        'Internados' if section == 'internados' else 'Todas')
        self.summary_var = tk.StringVar(value='Abre el hospital para consultar esta sección.')
        self.pagination_var = tk.StringVar()
        line = ttk.Frame(self)
        line.pack(fill='x', pady=(0, 5))
        ttk.Label(line, text='Nombre o expediente (opcional)' if section != 'camas'
                  else 'Cama, habitación o paciente (opcional)').pack(side='left', padx=(0, 6))
        self.search_entry = ttk.Entry(line, textvariable=self.search_var, width=22)
        self.search_entry.pack(side='left', fill='x', expand=True)
        choices = DEPARTURE_FILTERS if section == 'salidas' else STAY_FILTERS if section == 'internados' else BED_FILTERS
        self.filter_picker = ttk.Combobox(line, textvariable=self.filter_var, state='readonly',
                                          values=list(choices), width=19)
        self.filter_picker.pack(side='left', padx=7)
        self.search_button = ttk.Button(line, text='Buscar', command=lambda: owner.search(section))
        self.search_button.pack(side='left')
        self.clear_button = ttk.Button(line, text='Ver todos', command=lambda: owner.clear_filters(section))
        self.clear_button.pack(side='left', padx=(7, 0))
        self.search_entry.bind('<Return>', lambda _event: owner.search(section))
        self.filter_picker.bind('<<ComboboxSelected>>', lambda _event: owner.change_filter(section))
        summary_line = ttk.Frame(self)
        summary_line.pack(fill='x', pady=(0, 5))
        self.summary_label = ttk.Label(summary_line, textvariable=self.summary_var, wraplength=560 if section == 'salidas' else 920)
        self.summary_label.pack(side='left', fill='x', expand=True)
        self.legend_labels = []
        if section == 'salidas':
            legend = ttk.Frame(summary_line)
            legend.pack(side='right', padx=(7, 0))
            for index, (key, text) in enumerate((('VENCIDA', 'Fecha pasada · revisar'), ('HOY', 'Sale hoy'),
                                                 ('PROXIMA', 'Próximos 7 días'), ('POSTERIOR', 'Más adelante'))):
                label = tk.Label(legend, text=text, background=COLORS[key], foreground='#19364a',
                                 font=('Segoe UI', 8), anchor='w', padx=3)
                label.grid(row=index // 2, column=index % 2, sticky='ew', padx=1, pady=1)
                self.legend_labels.append(label)
        footer = ttk.Frame(self)
        footer.pack(side='bottom', fill='x', pady=(7, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.pagination_var, wraplength=520).grid(row=0, column=0, sticky='w')
        self.previous_button = ttk.Button(footer, text='Anterior', command=lambda: owner.page(section, -self.limit))
        self.previous_button.grid(row=0, column=1, padx=(7, 5))
        self.next_button = ttk.Button(footer, text='Siguiente', command=lambda: owner.page(section, self.limit))
        self.next_button.grid(row=0, column=2)
        actions = ttk.Frame(self)
        actions.pack(side='bottom', fill='x', pady=(7, 0), before=footer)
        self.open_button = ttk.Button(actions, text='Ver expediente', command=lambda: owner.open_record(section))
        self.open_button.pack(side='left')
        self.plan_button = ttk.Button(actions, text='Programar / cambiar salida', command=lambda: owner.plan_departure(section))
        self.plan_button.pack(side='left', padx=5)
        self.discharge_button = ttk.Button(actions, text='Confirmar alta', command=lambda: owner.confirm_discharge(section))
        self.discharge_button.pack(side='left')
        self.bed_button = ttk.Button(actions, text='Asignar / trasladar cama', command=lambda: owner.assign_bed(section))
        self.bed_button.pack(side='left', padx=5)
        self.export_button = ttk.Button(actions, text='Exportar página', command=lambda: owner.app.export_grid(self.grid))
        self.export_button.pack(side='right')
        body = ttk.Frame(self)
        body.pack(fill='both', expand=True)
        if section == 'salidas':
            calendar_box = ttk.Frame(body, width=292)
            calendar_box.pack(side='left', fill='y', padx=(0, 10))
            calendar_box.pack_propagate(False)
            self.calendar = DischargeCalendar(calendar_box, owner.select_day)
            self.calendar.pack(fill='x')
        else:
            self.calendar = None
        self.grid = grid_factory(body)
        self.grid.pack(side='left', fill='both', expand=True)
        self.grid.tree.bind('<<TreeviewSelect>>', lambda _event: owner._selection_changed(section))
        self.grid.tree.bind('<Double-1>', lambda _event: owner.open_record(section))
        self.grid.tree.bind('<Configure>', lambda _event: owner._fit_columns(self))


class HospitalizationView(ttk.Frame):
    def __init__(self, parent, app, grid_factory):
        super().__init__(parent)
        self.app = app
        self._connected = self._busy = self.loaded = False
        self.available = False
        self._selected_day = None
        self._context_stay = None
        self._pending_focus_id = None
        self._pending_section = None
        self.planning_window = None
        heading = ttk.Frame(self)
        heading.pack(fill='x', pady=(0, 4))
        ttk.Label(heading, text='Hospitalización', font=('Segoe UI', 17, 'bold')).pack(side='left')
        self.admit_button = ttk.Button(heading, text='Ingresar paciente', style='Accent.TButton', command=self.admit_patient)
        self.admit_button.pack(side='right')
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill='both', expand=True)
        self.panes = {section: _HospitalPane(self.tabs, self, section, grid_factory)
                      for section in ('salidas', 'internados', 'camas')}
        self.upcoming_page = self.panes['salidas']
        self.patients_page = self.panes['internados']
        self.beds_page = self.panes['camas']
        for section, label in (('salidas', 'Próximas salidas'), ('internados', 'Pacientes internados'),
                               ('camas', 'Camas y camillas')):
            self.tabs.add(self.panes[section], text=label)
        self.tabs.select(self.patients_page)
        self.tabs.bind('<<NotebookTabChanged>>', self._tab_changed)
        self.patient_grid, self.discharge_grid, self.bed_grid = (
            self.patients_page.grid, self.upcoming_page.grid, self.beds_page.grid)
        self.calendar = self.upcoming_page.calendar
        self._update_controls()

    def _blocked(self):
        return self._busy or bool(getattr(self.app, 'busy', False))

    def _section(self):
        return next((name for name, pane in self.panes.items() if str(pane) == self.tabs.select()), 'internados')

    def select_section(self, kind):
        if kind not in self.panes:
            raise ValueError('Elige salidas, internados o camas.')
        self.tabs.select(self.panes[kind])

    def _tab_changed(self, _event=None):
        if self._connected and self.winfo_ismapped():
            if self._blocked():
                self._pending_section = self._section()
            else:
                self.load()

    def set_connected(self, connected):
        self._connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self._busy = bool(busy)
        self._update_controls()

    def reset(self):
        self.loaded = self.available = False
        self._selected_day = self._context_stay = self._pending_focus_id = None
        self._pending_section = None
        if self.planning_window is not None and self.planning_window.winfo_exists():
            self.planning_window.destroy()
        self.planning_window = None
        for section, pane in self.panes.items():
            pane.offset = 0
            pane.result = pane.service = None
            pane.search_var.set('')
            pane.filter_var.set('Todos' if section == 'salidas' else 'Internados' if section == 'internados' else 'Todas')
            pane.summary_var.set('Abre el hospital para consultar esta sección.')
            pane.pagination_var.set('')
            pane.grid.fill([], [])
        today = date.today()
        self.calendar.set_counts({})
        self.calendar.set_month(today.year, today.month)
        self.tabs.select(self.patients_page)
        self._update_controls()

    def invalidate(self):
        self.loaded = False
        self._context_stay = None
        for pane in self.panes.values():
            pane.result = None

    def focus_hospitalization(self, identifier):
        self._pending_focus_id = identifier
        self.select_section('internados')
        self._apply_pending_focus()

    def _apply_pending_focus(self):
        if self._pending_focus_id is None:
            return
        pane = self.patients_page
        for index, row in enumerate(pane.grid.rows):
            if row.get('hospitalizacion_id') == self._pending_focus_id:
                pane.grid.tree.selection_set(str(index))
                pane.grid.tree.see(str(index))
                self._pending_focus_id = None
                self._selection_changed('internados')
                break

    def search(self, section):
        if self._blocked():
            return
        self.panes[section].offset = 0
        self.load(section)

    def change_filter(self, section):
        if section == 'salidas':
            self._selected_day = None
            if self.upcoming_page.filter_var.get() == 'Este mes':
                today = date.today()
                self.calendar.set_month(today.year, today.month)
        self.search(section)

    def clear_filters(self, section):
        if self._blocked():
            return
        pane = self.panes[section]
        pane.search_var.set('')
        pane.filter_var.set('Todos' if section == 'salidas' else 'Internados' if section == 'internados' else 'Todas')
        if section == 'salidas':
            self._selected_day = None
        self.search(section)

    def page(self, section, delta):
        if not self._blocked():
            pane = self.panes[section]
            pane.offset = max(0, pane.offset + delta)
            self.load(section)

    def select_day(self, day):
        if self._blocked() or not self._connected or not self.available:
            return
        self._selected_day = day
        self.upcoming_page.filter_var.set('Todos')
        self.search('salidas')

    def _criteria(self, section):
        pane = self.panes[section]
        term = pane.search_var.get().strip()
        if len(term) > 200:
            raise ValueError('Usa una búsqueda de hasta 200 caracteres.')
        result = dict(search=term, limit=pane.limit, offset=pane.offset)
        if section == 'camas':
            if pane.filter_var.get() not in BED_FILTERS:
                raise ValueError('Elige una disponibilidad de la lista.')
            return dict(result, status=BED_FILTERS[pane.filter_var.get()])
        status, start, end = 'internados', None, None
        if section == 'internados':
            if pane.filter_var.get() not in STAY_FILTERS:
                raise ValueError('Elige un estado de estancia de la lista.')
            status = STAY_FILTERS[pane.filter_var.get()]
        elif self._selected_day is not None:
            start = end = self._selected_day
        elif pane.filter_var.get() == 'Hoy':
            status = 'hoy'
        elif pane.filter_var.get() == 'Próximos 7 días':
            status = 'proximas'
        elif pane.filter_var.get() == 'Este mes':
            today = date.today()
            start = today.replace(day=1)
            end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
        elif pane.filter_var.get() == 'Sin fecha':
            status = 'sin_fecha'
        elif pane.filter_var.get() != 'Todos':
            raise ValueError('Elige un filtro de salidas de la lista.')
        return dict(result, status=status, date_from=start, date_to=end)

    def _current_service(self, service):
        if getattr(self.app, 'service', service) is not service:
            return False
        settings = getattr(self.app, '_settings', None)
        try:
            return not callable(settings) or settings() == service.settings
        except (ServiceError, ValueError):
            return False

    def load(self, section=None):
        if self._blocked() or not self._connected:
            return
        section = section or self._section()
        pane = self.panes[section]
        try:
            service = self.app._require_service()
            criteria = self._criteria(section)
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))
        provider = service.bed_overview if section == 'camas' else service.hospitalization_overview

        def ready(result):
            if not self._current_service(service):
                return
            self.loaded = True
            self.available = bool(result.get('available', False))
            pane.service, pane.result = service, result
            pane.offset = result['offset']
            selected = pane.grid.selected()
            identity = 'camilla_id' if section == 'camas' else 'hospitalizacion_id'
            selected_id = selected.get(identity) if selected else None
            pane.grid.fill(result['columns'], result['rows'])
            self._present_rows(pane)
            if selected_id is not None:
                for index, row in enumerate(pane.grid.rows):
                    if row.get(identity) == selected_id:
                        pane.grid.tree.selection_set(str(index))
                        pane.grid.tree.see(str(index))
                        break
            total, shown = result['total'], len(result['rows'])
            noun = 'camas y camillas' if section == 'camas' else 'estancias'
            pane.pagination_var.set(f'{pane.offset + 1 if shown else 0}–{pane.offset + shown} de {total} {noun}')
            if not self.available:
                pane.summary_var.set('La planificación de salidas necesita actualizar esta base. Puedes consultar las estancias y las camas.')
            elif not total:
                pane.summary_var.set('No hay coincidencias con estos filtros. Pulsa Ver todos para quitar la búsqueda.')
            elif section == 'salidas':
                counts = result.get('calendar_result', result).get('counts', {})
                prefix = f'Salidas del {self._selected_day.isoformat()} · ' if self._selected_day else ''
                pane.summary_var.set(prefix + f"{total} estancias · Sin fecha: {counts.get('sin_fecha', 0)}.\nLa previsión no confirma el alta.")
            else:
                pane.summary_var.set('Selecciona una fila para ver el expediente o continuar con la estancia.' if section != 'camas'
                                     else 'Las camas ocupadas muestran al paciente actual. Selecciona una cama para asignarla o trasladar a un paciente.')
            if section == 'salidas':
                calendar_result = result.get('calendar_result', result)
                self.calendar.set_counts(calendar_result.get('date_counts', {}), self._selected_day,
                                         calendar_result.get('counts', {}).get('sin_fecha', 0))
            if section == 'internados':
                self._apply_pending_focus()
            self._update_controls()
            if self._pending_section is not None and self.winfo_ismapped():
                self._pending_section = None
                self.after_idle(self.load)

        def task():
            result = provider(**criteria)
            if section == 'salidas' and (criteria['status'] != 'internados'
                                         or criteria['date_from'] is not None or criteria['date_to'] is not None):
                # The list may show one day/page; the calendar must retain the
                # complete matching schedule and every stay without a date.
                overview = service.hospitalization_overview(search=criteria['search'], status='internados',
                    date_from=None, date_to=None, limit=1, offset=0)
                result = dict(result, calendar_result=overview)
            return result

        self.app._run('Consultando camas y camillas...' if section == 'camas' else 'Consultando hospitalizaciones...',
                      task, ready)

    def _present_rows(self, pane):
        preferred = (('camilla', 'habitacion', 'disponibilidad', 'paciente', 'expediente_clinico') if pane.section == 'camas'
                     else ('paciente', 'expediente_clinico', 'fecha_prevista_alta', 'urgencia', 'camilla') if pane.section == 'salidas'
                     else ('paciente', 'expediente_clinico', 'fecha_ingreso', 'fecha_alta', 'urgencia') if pane.filter_var.get() == 'Altas confirmadas'
                     else ('paciente', 'expediente_clinico', 'camilla', 'fecha_ingreso', 'fecha_prevista_alta', 'urgencia'))
        visible = [name for name in preferred if name in pane.grid.columns]
        if visible:
            pane.grid.tree.configure(displaycolumns=visible)
            for name in visible:
                pane.grid.tree.heading(name, text=HEADINGS.get(name, name.replace('_', ' ').capitalize()))
        for urgency, color in COLORS.items():
            pane.grid.tree.tag_configure(urgency, background=color)
        for index, row in enumerate(pane.grid.rows):
            urgency = row.get('urgencia', '')
            if urgency in COLORS:
                pane.grid.tree.item(str(index), tags=(urgency,))
                if 'urgencia' in pane.grid.columns:
                    pane.grid.tree.set(str(index), 'urgencia', URGENCY_LABELS.get(urgency, urgency))
            for name in ('fecha_ingreso', 'fecha_prevista_alta', 'fecha_alta'):
                if name in pane.grid.columns and row.get(name) is not None:
                    value = row[name]
                    try:
                        value = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
                        pane.grid.tree.set(str(index), name, value.strftime('%d/%m/%Y %H:%M'))
                    except ValueError:
                        pass
        self._fit_columns(pane)

    def _fit_columns(self, pane):
        columns = pane.grid.tree.cget('displaycolumns')
        if not columns or columns == ('#all',):
            return
        wanted = {'paciente': 190, 'expediente_clinico': 135, 'camilla': 90,
                  'habitacion': 110, 'urgencia': 160, 'disponibilidad': 145}
        width = max(380, pane.grid.tree.winfo_width() - 20)
        total = sum(wanted.get(name, 135) for name in columns)
        ratio = min(1, width / total)
        for name in columns:
            if name in pane.grid.columns:
                pane.grid.tree.column(name, width=max(65, int(wanted.get(name, 135) * ratio)),
                                      minwidth=65, stretch=True)

    def _can(self, action, target=None):
        if getattr(self.app, 'read_only', False):
            return False
        service = getattr(self.app, 'service', None)
        permission = getattr(service, 'can', None)
        return bool(callable(permission) and permission(action, target))

    def _update_controls(self):
        enabled = self._connected and not self._busy
        self.admit_button.configure(state='normal' if enabled and self._can('create', 'hospitalizaciones') else 'disabled')
        for section, pane in self.panes.items():
            for widget in (pane.search_entry, pane.search_button, pane.clear_button):
                widget.configure(state='normal' if enabled else 'disabled')
            pane.filter_picker.configure(state='readonly' if enabled else 'disabled')
            row = pane.grid.selected()
            stay = bool(row and row.get('hospitalizacion_id') and row.get('fecha_alta') is None and row.get('estado') != 'ALTA')
            pane.open_button.configure(state='normal' if enabled and row and row.get('paciente_id') else 'disabled')
            pane.plan_button.configure(state='normal' if enabled and stay and self.available and self._can('plan_discharge') else 'disabled')
            pane.discharge_button.configure(state='normal' if enabled and stay and self._can('workflow', 'alta_hospitalaria') else 'disabled')
            pane.bed_button.configure(state='normal' if enabled and row and (stay or section == 'camas')
                                      and self._can('workflow', 'asignar_camilla') else 'disabled')
            pane.export_button.configure(state='normal' if enabled and pane.grid.rows else 'disabled')
            result = pane.result or {}
            pane.previous_button.configure(state='normal' if enabled and pane.offset > 0 else 'disabled')
            pane.next_button.configure(state='normal' if enabled and pane.offset + len(result.get('rows', [])) < result.get('total', 0) else 'disabled')
        self.calendar.set_enabled(enabled and self.available)
        window = self.planning_window
        if window is not None and window.winfo_exists():
            for widget in window.controls:
                widget.configure(state='normal' if enabled else 'disabled')

    def _selection_changed(self, section):
        pane = self.panes[section]
        row = pane.grid.selected()
        if row and row.get('hospitalizacion_id') and row.get('fecha_alta') is None and row.get('estado') != 'ALTA':
            self._context_stay = (pane.service, row['hospitalizacion_id'])
        elif section != 'camas':
            self._context_stay = None
        self._update_controls()

    def _selected(self, section):
        if self._blocked():
            return None
        try:
            service = self.app._require_service()
            pane = self.panes[section]
            if pane.service is not service or not self._current_service(service):
                raise ValueError('La conexión cambió. Actualiza la lista antes de continuar.')
            row = pane.grid.selected()
            if row is None:
                raise ValueError('Selecciona un paciente o una cama de la lista.')
            return service, row
        except (ValueError, ServiceError) as error:
            self.app._error(str(error))
            return None

    def _open_stay(self, section, permission):
        selected = self._selected(section)
        if selected is None:
            return None
        service, row = selected
        if row.get('fecha_alta') is not None or row.get('estado') == 'ALTA' or not row.get('hospitalizacion_id'):
            self.app._error('Elige una estancia que todavía esté abierta.')
            return None
        if not self._can(*permission):
            self.app._error('Tu sesión permite consultar esta información, pero no realizar esa acción.')
            return None
        return service, row

    def admit_patient(self):
        if self._blocked():
            return
        if not self._can('create', 'hospitalizaciones'):
            return self.app._error('Tu sesión no permite ingresar pacientes.')
        self.app.new_hospitalization()

    def open_record(self, section):
        selected = self._selected(section)
        if selected and selected[1].get('paciente_id'):
            self.app.open_patient_record(selected[1]['paciente_id'])

    def confirm_discharge(self, section):
        selected = self._open_stay(section, ('workflow', 'alta_hospitalaria'))
        if selected:
            self.app.goto_workflow('alta_hospitalaria', initial={'hospitalizacion_id': selected[1]['hospitalizacion_id']})

    def assign_bed(self, section):
        selected = self._selected(section)
        if selected is None:
            return
        service, row = selected
        if not self._can('workflow', 'asignar_camilla'):
            return self.app._error('Tu sesión no permite asignar o trasladar camas.')
        initial = {}
        if row.get('hospitalizacion_id') and row.get('fecha_alta') is None and row.get('estado') != 'ALTA':
            initial['hospitalizacion_id'] = row['hospitalizacion_id']
        elif section != 'camas':
            return self.app._error('Elige una estancia que todavía esté abierta.')
        elif self._context_stay and self._context_stay[0] is service:
            initial['hospitalizacion_id'] = self._context_stay[1]
        if section == 'camas' and row.get('camilla_id') and row.get('disponibilidad') == 'DISPONIBLE':
            initial['camilla_id'] = row['camilla_id']
        self.app.goto_workflow('asignar_camilla', initial=initial)

    def plan_departure(self, section):
        selected = self._open_stay(section, ('plan_discharge',))
        if selected is None:
            return
        service, row = selected
        if not self.available:
            return self.app._error('La planificación de salidas necesita actualizar esta base.')
        if self.planning_window is not None and self.planning_window.winfo_exists():
            self.planning_window.lift()
            return
        window = tk.Toplevel(self)
        self.planning_window = window
        window.title('Programar salida prevista')
        window.geometry('620x360')
        window.minsize(580, 340)
        window.transient(self.winfo_toplevel())
        shell = ttk.Frame(window, padding=20)
        shell.pack(fill='both', expand=True)
        ttk.Label(shell, text=row.get('paciente', 'Paciente internado'), font=('Segoe UI', 15, 'bold')).pack(anchor='w')
        ttk.Label(shell, text='Esta fecha sirve para planificar. No da de alta al paciente ni libera su cama.',
                  wraplength=530).pack(anchor='w', pady=(8, 14))
        previous = row.get('fecha_prevista_alta')
        initial = previous or datetime.now().replace(microsecond=0)
        if isinstance(initial, datetime):
            initial = initial.isoformat(sep=' ', timespec='seconds')
        window.date_var = tk.StringVar(value=str(initial))
        field = ttk.Frame(shell)
        field.pack(fill='x')
        ttk.Label(field, text='Fecha y hora previstas').grid(row=0, column=0, sticky='w', padx=(0, 10))
        entry_box = ttk.Frame(field)
        entry_box.grid(row=0, column=1, sticky='w')
        entry = ttk.Entry(entry_box, textvariable=window.date_var, width=23)
        entry.grid(row=0, column=0, sticky='ew')
        calendar_button = attach_date_picker(entry_box, entry, kind='datetime')
        message = tk.StringVar(value='Calendario elige el día; revisa también la hora. Formato: AAAA-MM-DD HH:MM:SS.')
        ttk.Label(shell, textvariable=message, wraplength=530).pack(anchor='w', pady=(10, 14))
        buttons = ttk.Frame(shell)
        buttons.pack(side='bottom', fill='x')

        def close():
            if self._blocked():
                return
            window.destroy()
            self.planning_window = None

        def save(remove=False):
            if self._blocked():
                return
            try:
                if self.app._require_service() is not service or not self._current_service(service):
                    raise ValueError('La conexión cambió. Vuelve a abrir la planificación.')
                if not self._can('plan_discharge'):
                    raise ValueError('Tu sesión no permite programar salidas.')
                chosen = None if remove else planned_datetime(window.date_var.get())
            except (ValueError, ServiceError) as error:
                message.set(str(error))
                return

            def ready(_result):
                if not self._current_service(service):
                    return
                if window.winfo_exists():
                    window.destroy()
                self.planning_window = None
                self.invalidate()
                self.panes[section].offset = 0
                if section == 'salidas':
                    self._selected_day = chosen.date() if chosen is not None else None
                    self.upcoming_page.filter_var.set('Todos' if chosen is not None else 'Sin fecha')
                    if chosen is not None:
                        self.calendar.set_month(chosen.year, chosen.month)
                self.load(section)

            self.app._run('Guardando fecha prevista de salida...',
                          lambda: service.plan_discharge(row['hospitalizacion_id'], chosen), ready)

        save_button = ttk.Button(buttons, text='Guardar fecha', style='Accent.TButton', command=save)
        save_button.pack(side='right')
        cancel_button = ttk.Button(buttons, text='Cancelar', command=close)
        cancel_button.pack(side='right', padx=7)
        remove_button = ttk.Button(buttons, text='Sin fecha prevista', command=lambda: save(True))
        remove_button.pack(side='left')
        window.controls = [entry, save_button, cancel_button, remove_button]
        if calendar_button is not None:
            window.controls.append(calendar_button)
        window.save, window.close = save, close
        window.save_button, window.remove_button = save_button, remove_button
        window.protocol('WM_DELETE_WINDOW', close)
        window.bind('<Escape>', lambda _event: close())
        try:
            window.grab_set()
        except tk.TclError:
            pass
