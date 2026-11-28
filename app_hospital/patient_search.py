"""Búsqueda combinada de pacientes y accesos a su atención."""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import messagebox, ttk

from .db import ServiceError
from .medical_access import patient_scope, scoped_doctor
from .read_models import SECTION_TABLES, _pagination


STATUS_LABELS = {'Todos': '', 'Activos': 'activos', 'Inactivos': 'inactivos'}
PAYMENT_LABELS = {
    'Cualquiera': '', 'Con pago registrado': 'con_pago', 'Con factura pagada': 'pagada',
    'Con saldo pendiente': 'con_saldo',
}
APPOINTMENT_LABELS = {
    'Cualquiera': '', 'Con cita registrada': 'con_cita', 'Con cita pendiente': 'pendiente',
    'Con cita confirmada': 'confirmada',
}
PAYMENT_CONDITIONS = {
    'con_pago': 'v.pagado>0', 'pagada': 'v.pagado>0 AND v.saldo<=0', 'con_saldo': 'v.saldo>0',
}
APPOINTMENT_CONDITIONS = {
    'con_cita': '1=1', 'pendiente': "a.estado IN ('PROGRAMADA','CONFIRMADA')",
    'confirmada': "a.estado='CONFIRMADA'",
}
NAME = "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno)"
AGE = 'TIMESTAMPDIFF(YEAR,p.fecha_nacimiento,CURDATE())'
DIAGNOSIS_QUERY = (
    ' FROM consultas c JOIN consulta_diagnosticos cd ON cd.consulta_id=c.consulta_id'
    ' JOIN diagnosticos d ON d.diagnostico_id=cd.diagnostico_id'
    " WHERE c.paciente_id=p.paciente_id AND LOCATE(%s,CONCAT_WS(' ',d.codigo,d.descripcion))>0"
)
BASE_COLUMNS = ('expediente_clinico', 'nombre_completo', 'edad', 'activo')


def _age(value):
    if value is None or value == '':
        return None
    if type(value) not in (int, str) or not re.fullmatch(r'[0-9]{1,3}', str(value).strip()):
        raise ServiceError('Escribe la edad en años completos, por ejemplo 45.')
    return int(value)


def _search_text(value, limit, label):
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ServiceError(f'Para {label} usa hasta {limit} caracteres.')
    return value.strip()


def search_patients(service, *, search='', diagnosis='', min_age=None, max_age=None,
                    status='', payment='', appointment='', limit=100, offset=0):
    service._require_permission('read', 'pacientes')
    search = _search_text(search, 200, 'el nombre o expediente')
    diagnosis = _search_text(diagnosis, 250, 'el diagnóstico')
    min_age, max_age = _age(min_age), _age(max_age)
    if min_age is not None and max_age is not None and min_age > max_age:
        raise ServiceError('La edad mínima debe ser menor o igual a la máxima.')
    for value, choices in ((status, STATUS_LABELS), (payment, PAYMENT_LABELS),
                           (appointment, APPOINTMENT_LABELS)):
        if not isinstance(value, str) or value not in choices.values():
            raise ServiceError('Elige un filtro de la lista.')
    if diagnosis:
        for table in SECTION_TABLES['consultas']:
            service._require_permission('read', table)
    if payment:
        for table in SECTION_TABLES['facturas']:
            service._require_permission('read', table)
    if appointment:
        service._require_permission('read', 'citas')
    limit, offset = _pagination(service, limit, offset)

    fields = ['p.paciente_id', 'p.expediente_clinico', NAME + ' AS nombre_completo',
              AGE + ' AS edad', 'p.activo']
    columns, selected_params = list(BASE_COLUMNS), []
    clauses, params = [], []
    scope, scope_params = patient_scope(service, 'p.paciente_id')
    if scope:
        clauses.append(scope)
        params.extend(scope_params)
    if search:
        clauses.append("LOCATE(%s,CONCAT_WS(' ',p.expediente_clinico," + NAME + '))>0')
        params.append(search)
    if min_age is not None:
        clauses.append(AGE + ' >= %s')
        params.append(min_age)
    if max_age is not None:
        clauses.append(AGE + ' <= %s')
        params.append(max_age)
    if status:
        clauses.append('p.activo=%s')
        params.append(int(status == 'activos'))
    if diagnosis:
        clauses.append('EXISTS (SELECT 1' + DIAGNOSIS_QUERY + ')')
        params.append(diagnosis)
        fields.append("(SELECT CONCAT_WS(' · ',d.codigo,d.descripcion)" + DIAGNOSIS_QUERY
                      + ' ORDER BY c.fecha DESC,c.consulta_id DESC,d.codigo LIMIT 1) AS diagnostico')
        selected_params.append(diagnosis)
        columns.append('diagnostico')
    if payment:
        conditions = (" FROM v_facturas_saldo v WHERE v.paciente_id=p.paciente_id"
                      " AND v.estado='EMITIDA' AND " + PAYMENT_CONDITIONS[payment])
        clauses.append('EXISTS (SELECT 1' + conditions + ')')
        fields.append('(SELECT COUNT(*)' + conditions + ') AS facturas')
        columns.append('facturas')
    if appointment:
        conditions = (' FROM citas a WHERE a.paciente_id=p.paciente_id AND ' +
                      APPOINTMENT_CONDITIONS[appointment])
        doctor_id = scoped_doctor(service)
        if doctor_id is not None:
            conditions += ' AND a.medico_id=%s'
            params.append(doctor_id)
            selected_params.append(doctor_id)
        clauses.append('EXISTS (SELECT 1' + conditions + ')')
        fields.append('(SELECT MIN(a.inicio)' + conditions + ') AS cita')
        columns.append('cita')
    source = ' FROM pacientes p' + (' WHERE ' + ' AND '.join(clauses) if clauses else '')
    order = ' ORDER BY p.apellido_paterno,p.apellido_materno,p.nombre,p.paciente_id'
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        try:
            cursor.execute('SELECT COUNT(*) AS total' + source, tuple(params))
            total = cursor.fetchone()['total']
            offset = min(offset, ((total - 1) // limit) * limit) if total else 0
            cursor.execute('SELECT ' + ','.join(fields) + source + order + ' LIMIT %s OFFSET %s',
                           (*selected_params, *params, limit, offset))
            return {'columns': columns, 'rows': list(cursor.fetchall()), 'total': total,
                    'offset': offset, 'limit': limit}
        finally:
            conn.rollback()


class PatientSearchView(ttk.Frame):
    """Filtros y acciones de un paciente en una sola pantalla."""

    def __init__(self, parent, app, grid_factory):
        super().__init__(parent)
        self.app = app
        self._connected = self._busy = False
        self._display_service = self._criteria = self._result = None
        self.status = tk.StringVar(value='Abre el hospital para consultar los pacientes.')

        header = ttk.Frame(self)
        header.pack(fill='x', pady=(0, 10))
        ttk.Label(header, text='Pacientes', font=('Segoe UI', 17, 'bold')).pack(side='left')
        self.new_button = ttk.Button(header, text='Registrar paciente', command=app.new_patient)
        self.new_button.pack(side='right')

        filters = ttk.Frame(self)
        filters.pack(fill='x', pady=(0, 10))
        filters.columnconfigure(0, weight=1)
        filters.columnconfigure(1, weight=1)
        self.search_entry = self._entry(filters, 0, 0, 'Nombre o expediente', 1)
        self.diagnosis_entry = self._entry(filters, 0, 1, 'Diagnóstico o código', 1)
        self.min_entry = self._entry(filters, 0, 2, 'Edad mínima', 10)
        self.max_entry = self._entry(filters, 0, 3, 'Edad máxima', 10)
        self.active_picker = self._picker(filters, 1, 0, 'Estado del paciente', STATUS_LABELS)
        self.payment_picker = self._picker(filters, 1, 1, 'Facturación', PAYMENT_LABELS)
        self.appointment_picker = self._picker(filters, 1, 2, 'Citas', APPOINTMENT_LABELS, span=2)
        self._entries = (self.search_entry, self.diagnosis_entry, self.min_entry, self.max_entry)
        self._pickers = (self.active_picker, self.payment_picker, self.appointment_picker)

        buttons = ttk.Frame(self)
        buttons.pack(fill='x', pady=(0, 8))
        self.search_button = ttk.Button(buttons, text='Buscar pacientes', style='Accent.TButton', command=self.search)
        self.clear_button = ttk.Button(buttons, text='Limpiar filtros', command=self.clear)
        self.search_button.pack(side='left')
        self.clear_button.pack(side='left', padx=(6, 0))

        self.grid = grid_factory(self)
        self.grid.pack(fill='both', expand=True)
        self.grid.tree.bind('<<TreeviewSelect>>', lambda _event: self._update_controls())
        self.grid.tree.bind('<Double-1>', lambda event: self.open_record()
                            if self.grid.tree.identify_row(event.y) else None)
        self.grid.tree.bind('<Return>', lambda _event: self.open_record())

        actions = ttk.Frame(self)
        actions.pack(fill='x', pady=(8, 0))
        self.record_button = ttk.Button(actions, text='Ver expediente', command=self.open_record)
        self.agenda_button = ttk.Button(actions, text='Ver citas', command=self.open_agenda)
        self.billing_button = ttk.Button(actions, text='Facturas y pagos', command=self.open_billing)
        self.status_button = ttk.Button(actions, text='Dar de baja', command=self.change_status)
        for button in (self.record_button, self.agenda_button, self.billing_button):
            button.pack(side='left', padx=(0, 6))

        footer = ttk.Frame(self)
        footer.pack(fill='x', pady=(8, 0))
        ttk.Label(footer, textvariable=self.status).pack(side='left', fill='x', expand=True)
        self.previous_button = ttk.Button(footer, text='Anterior', command=lambda: self.page(-1))
        self.next_button = ttk.Button(footer, text='Siguiente', command=lambda: self.page(1))
        self.previous_button.pack(side='left', padx=(0, 6))
        self.next_button.pack(side='left')
        self._update_controls()

    def _filter_frame(self, parent, row, column, label, span=1):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=column, columnspan=span, sticky='ew', padx=(0, 10), pady=(0, 5))
        ttk.Label(frame, text=label).pack(anchor='w', pady=(0, 2))
        return frame

    def _entry(self, parent, row, column, label, width):
        entry = ttk.Entry(self._filter_frame(parent, row, column, label), width=width)
        entry.pack(fill='x')
        entry.bind('<Return>', lambda _event: self.search())
        return entry

    def _picker(self, parent, row, column, label, values, span=1):
        picker = ttk.Combobox(self._filter_frame(parent, row, column, label, span),
                              state='readonly', values=tuple(values), width=23)
        picker.current(0)
        picker.pack(fill='x')
        picker.bind('<Return>', lambda _event: self.search())
        return picker

    def _can_read(self, *tables):
        return self._connected and all(self.app._allowed('read', table) for table in tables)

    def _update_controls(self):
        enabled = self._connected and not self._busy
        state = 'normal' if enabled else 'disabled'
        for widget in (*self._entries, self.search_button, self.clear_button):
            widget.configure(state=state)
        for widget in self._pickers:
            widget.configure(state='readonly' if enabled else 'disabled')
        domains = (
            (self.diagnosis_entry, SECTION_TABLES['consultas']),
            (self.payment_picker, SECTION_TABLES['facturas']),
            (self.appointment_picker, ('citas',)),
        )
        for widget, tables in domains:
            if self._can_read(*tables):
                widget.master.grid()
            else:
                widget.master.grid_remove()
        selected = enabled and self.grid.selected() is not None
        for button, allowed in ((self.record_button, self._can_read('patient_record')),
                                (self.agenda_button, self._can_read('citas')),
                                (self.billing_button, self._can_read(*SECTION_TABLES['facturas']))):
            if allowed and not button.winfo_manager():
                button.pack(side='left', padx=(0, 6))
            elif not allowed:
                button.pack_forget()
            button.configure(state='normal' if allowed and selected else 'disabled')
        row = self.grid.selected()
        can_change = row is not None and self._can_change_status(row)
        if can_change and not self.status_button.winfo_manager():
            self.status_button.pack(side='left', padx=(0, 6))
        elif not can_change:
            self.status_button.pack_forget()
        if row is not None:
            self.status_button.configure(text='Dar de baja' if row['activo'] else 'Reactivar paciente')
        self.status_button.configure(state='normal' if enabled and can_change else 'disabled')
        can_create = self._connected and not self.app.read_only and self.app._allowed('create', 'pacientes')
        if can_create and not self.new_button.winfo_manager():
            self.new_button.pack(side='right')
        elif not can_create:
            self.new_button.pack_forget()
        self.new_button.configure(state='normal' if enabled and can_create else 'disabled')
        result = self._result or {}
        offset = result.get('offset', 0)
        self.previous_button.configure(state='normal' if enabled and offset else 'disabled')
        has_next = offset + len(self.grid.rows) < result.get('total', 0)
        self.next_button.configure(state='normal' if enabled and has_next else 'disabled')

    def set_connected(self, connected):
        self._connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self._busy = bool(busy)
        self._update_controls()

    def reset(self):
        for entry in self._entries:
            state = entry.cget('state')
            entry.configure(state='normal')
            entry.delete(0, 'end')
            entry.configure(state=state)
        for picker in self._pickers:
            picker.current(0)
        self._display_service = self._criteria = self._result = None
        self.grid.fill([], [])
        self.status.set('Pulsa Buscar pacientes para consultar.' if self._connected
                        else 'Abre el hospital para consultar los pacientes.')
        self._update_controls()

    def clear(self):
        if not self._busy and not self.app.busy:
            self.reset()
            self.search()

    def focus_search(self):
        self.search_entry.focus_set()

    def load(self):
        if self._criteria is None:
            self.search()
        else:
            self._load_page(self._criteria, self._result['offset'])

    def search(self, *, on_loaded=None):
        criteria = {
            'search': self.search_entry.get(), 'min_age': self.min_entry.get(),
            'max_age': self.max_entry.get(), 'status': STATUS_LABELS[self.active_picker.get()],
        }
        if self._can_read(*SECTION_TABLES['consultas']):
            criteria['diagnosis'] = self.diagnosis_entry.get()
        if self._can_read(*SECTION_TABLES['facturas']):
            criteria['payment'] = PAYMENT_LABELS[self.payment_picker.get()]
        if self._can_read('citas'):
            criteria['appointment'] = APPOINTMENT_LABELS[self.appointment_picker.get()]
        self._load_page(criteria, 0, on_loaded=on_loaded)

    def load_example(self, filters, *, on_loaded):
        self.reset()
        for entry, key in ((self.diagnosis_entry, 'diagnosis'), (self.min_entry, 'min_age'),
                           (self.max_entry, 'max_age')):
            entry.insert(0, str(filters[key]))
        for picker, choices, key in ((self.payment_picker, PAYMENT_LABELS, 'payment'),
                                     (self.appointment_picker, APPOINTMENT_LABELS, 'appointment')):
            picker.set(next(label for label, value in choices.items() if value == filters[key]))
        self.search(on_loaded=on_loaded)

    def selected_matching_search(self, filters):
        if self._display_service is not self.app.service or self._criteria is None:
            return None
        expected = {'search': '', 'status': '', **filters}
        if any(str(self._criteria.get(key, '')) != str(value) for key, value in expected.items()):
            return None
        return self.grid.selected()

    def page(self, step):
        if self._criteria is not None:
            self._load_page(self._criteria, max(0, self._result['offset'] + step * self._result['limit']))

    def _load_page(self, criteria, offset, *, on_loaded=None):
        if not self._connected or self._busy or self.app.busy:
            return
        try:
            service = self.app._require_service()
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))

        def success(result):
            if not self._connected or self.app.service is not service:
                return
            self._display_service, self._criteria, self._result = service, criteria, result
            self.grid.fill(result['columns'], result['rows'], presentation='pacientes')
            labels = {'expediente_clinico': ('Expediente', 137), 'nombre_completo': ('Paciente', 235),
                      'edad': ('Edad', 60), 'activo': ('Estado', 84), 'diagnostico': ('Diagnóstico encontrado', 218),
                      'cita': ('Primera cita según el filtro', 151), 'facturas': ('Facturas según el filtro', 145)}
            for column in self.grid.columns:
                label, width = labels[column]
                self.grid.tree.heading(column, text=label)
                self.grid.tree.column(column, width=width, minwidth=width, stretch=column == 'nombre_completo')
            total, count, start = result['total'], len(result['rows']), result['offset']
            self.status.set(f'{start + 1}–{start + count} de {total} pacientes' if total
                            else 'No se encontraron pacientes con estos filtros.')
            self._update_controls()
            if on_loaded is not None:
                on_loaded(result)

        self.app._run('Buscando pacientes...', lambda: search_patients(service, **criteria, offset=offset), success)

    def _selected(self):
        if not self._connected or self._busy or self.app.busy:
            return None
        try:
            if self.app._require_service() is not self._display_service:
                raise ValueError('Actualiza la lista antes de abrir un paciente.')
            row = self.grid.selected()
            if row is None:
                raise ValueError('Selecciona un paciente de la lista.')
            return row
        except (ValueError, ServiceError) as error:
            self.app._error(str(error))
            return None

    def open_record(self):
        row = self._selected()
        if row:
            self.app.open_patient_record(row['paciente_id'])

    def open_agenda(self):
        row = self._selected()
        if row and self._can_read('citas'):
            self.app.open_patient_agenda(row['paciente_id'], row['nombre_completo'])

    def open_billing(self):
        row = self._selected()
        if row and self._can_read(*SECTION_TABLES['facturas']):
            self.app.open_billing(row['paciente_id'], row['nombre_completo'])

    def _can_change_status(self, row):
        action = 'delete' if row['activo'] else 'update'
        return (self._connected and not self.app.read_only and self.app._allowed(action, 'pacientes'))

    def change_status(self):
        row = self._selected()
        if row is None or not self._can_change_status(row):
            return
        service = self._display_service
        key = {'paciente_id': row['paciente_id']}
        name = row['nombre_completo']
        if row['activo']:
            if not messagebox.askyesno('Dar de baja', f'¿Dar de baja a {name}? Se conservará su historial.',
                                       default='no', parent=self.app):
                return
            def task():
                return service.delete('pacientes', key)
        else:
            def task():
                return service.update('pacientes', key, {'activo': 1})
        try:
            if self.app._require_service() is not service or not self._can_change_status(row):
                return
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))

        def saved(_result):
            self.app._counts_dirty = True
            self.app._invalidate_activity_choices()
            self.app._report_loaded = False
            self.load()

        self.app._run('Guardando el estado del paciente...', task, saved)
