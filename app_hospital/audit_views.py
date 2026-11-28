"""Consulta administrativa del historial y habilitación explícita de su extensión."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import messagebox, ttk

from .catalog import LABELS, TABLES
from .db import ServiceError


def show_audit_history(app):
    try:
        service = app._require_service()
        if not app._allowed('admin'):
            raise ServiceError('El historial de cambios corresponde al superusuario.')
    except (ServiceError, ValueError) as error:
        app._error(str(error))
        return None
    previous = getattr(app, 'audit_window', None)
    if previous is not None and previous.winfo_exists():
        previous.lift()
        return previous
    window = AuditHistoryWindow(app, service)
    app.audit_window = window
    window.refresh()
    return window


def _describe(value):
    if value is None:
        return 'Sin registro'
    return '\n'.join(f'{name}: {json.dumps(item, ensure_ascii=False)}' for name, item in value.items())


class AuditHistoryWindow(tk.Toplevel):
    PAGE_SIZE = 50

    def __init__(self, app, service):
        super().__init__(app)
        self.app, self.service = app, service
        self.offset, self.rows = 0, []
        self.state_var = tk.StringVar(value='Consultando el historial...')
        self.entity_var = tk.StringVar(value='Todos los registros')
        self.page_var = tk.StringVar()
        self.title('Historial de cambios')
        self.geometry('1120x700')
        self.minsize(840, 540)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.rowconfigure(5, weight=1)
        ttk.Label(self, text='Historial de cambios', font=('Segoe UI', 17, 'bold')).grid(
            row=0, column=0, sticky='w', padx=18, pady=(14, 7))
        ttk.Label(self, textvariable=self.state_var, wraplength=1000).grid(
            row=1, column=0, sticky='ew', padx=18, pady=(0, 8))
        bar = ttk.Frame(self)
        bar.grid(row=2, column=0, sticky='ew', padx=18, pady=(0, 8))
        ttk.Label(bar, text='Tipo de registro').pack(side='left', padx=(0, 7))
        self.labels = {'Todos los registros': None}
        self.labels.update({LABELS.get(name, name.replace('_', ' ').capitalize()): name for name in TABLES})
        self.entity_picker = ttk.Combobox(bar, textvariable=self.entity_var,
                                         values=list(self.labels), state='readonly', width=32)
        self.entity_picker.pack(side='left')
        self.entity_picker.bind('<<ComboboxSelected>>', lambda _event: self.refresh(reset=True))
        self.refresh_button = ttk.Button(bar, text='Actualizar', command=self.refresh)
        self.refresh_button.pack(side='left', padx=8)
        self.enable_button = ttk.Button(bar, text='Habilitar historial', command=self.enable)
        self.enable_button.pack(side='right')
        frame = ttk.Frame(self)
        frame.grid(row=3, column=0, sticky='nsew', padx=18)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        columns = ('fecha', 'persona', 'entidad', 'operacion', 'clave')
        self.tree = ttk.Treeview(frame, columns=columns, show='headings', height=8)
        for name, title, width in zip(columns, ('Fecha UTC', 'Persona', 'Registro', 'Acción', 'Identificador'),
                                      (180, 155, 185, 90, 230)):
            self.tree.heading(name, text=title)
            self.tree.column(name, width=width, minwidth=70)
        self.tree.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(frame, orient='vertical', command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.bind('<<TreeviewSelect>>', self.select)
        ttk.Label(self, text='Selecciona un cambio para ver los datos anteriores y posteriores.').grid(
            row=4, column=0, sticky='w', padx=18, pady=7)
        details = ttk.Frame(self)
        details.grid(row=5, column=0, sticky='nsew', padx=18)
        details.rowconfigure(0, weight=1)
        details.columnconfigure(0, weight=1)
        self.detail = tk.Text(details, height=7, wrap='word', state='disabled', font=('Consolas', 10))
        self.detail.grid(row=0, column=0, sticky='nsew')
        scroll = ttk.Scrollbar(details, orient='vertical', command=self.detail.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.detail.configure(yscrollcommand=scroll.set)
        footer = ttk.Frame(self)
        footer.grid(row=6, column=0, sticky='ew', padx=18, pady=12)
        ttk.Label(footer, textvariable=self.page_var).pack(side='left')
        ttk.Button(footer, text='Cerrar', command=self.destroy).pack(side='right')
        self.next_button = ttk.Button(footer, text='Siguiente', command=lambda: self.move(1))
        self.next_button.pack(side='right', padx=8)
        self.previous_button = ttk.Button(footer, text='Anterior', command=lambda: self.move(-1))
        self.previous_button.pack(side='right')

    def _current(self):
        if not self.winfo_exists():
            return False
        try:
            return self.app._require_service() is self.service
        except (ServiceError, ValueError):
            return False

    def refresh(self, reset=False):
        if not self._current() or self.app.busy:
            return
        if reset:
            self.offset = 0
        entity = self.labels[self.entity_var.get()]
        offset = self.offset
        def load():
            return (self.service.audit_log_status(),
                    self.service.read_audit_log(entity, self.PAGE_SIZE, offset))
        self.app._run('Consultando el historial de cambios...', load, self.loaded)

    def loaded(self, result):
        if not self._current():
            return
        state, self.rows = result
        enabled = bool(state.get('enabled'))
        self.state_var.set('Habilitado. Cada cambio futuro conserva persona, fecha y valores anteriores y nuevos.'
                           if enabled else
                           'Aún no está habilitado. Al habilitarlo se registran los cambios futuros; no se inventan los anteriores.')
        self.enable_button.configure(state='disabled' if enabled or self.app.read_only else 'normal')
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            self.tree.insert('', 'end', iid=str(i), values=(str(row['fecha_utc']), row['actor_nombre'],
                             LABELS.get(row['entidad'], row['entidad']), row['operacion'],
                             json.dumps(row['clave_json'], ensure_ascii=False)))
        self.page_var.set(f'Cambios {self.offset + 1}-{self.offset + len(self.rows)}' if self.rows else 'Sin cambios registrados en esta página')
        self.previous_button.configure(state='normal' if self.offset else 'disabled')
        self.next_button.configure(state='normal' if len(self.rows) == self.PAGE_SIZE else 'disabled')
        self._detail('')

    def enable(self):
        if not self._current() or self.app.busy or self.app.read_only:
            return
        if not messagebox.askyesno('Habilitar historial',
                'Se agregará el historial a esta base. Se conservarán los registros existentes y se guardarán los cambios futuros. ¿Continuar?', parent=self):
            return
        self.app._run('Habilitando el historial de cambios...', self.service.enable_audit_log,
                      lambda _result: self.after_idle(self.refresh) if self._current() else None)

    def move(self, direction):
        if self.app.busy:
            return
        self.offset = max(0, self.offset + direction * self.PAGE_SIZE)
        self.refresh()

    def _detail(self, text):
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('1.0', text)
        self.detail.configure(state='disabled')

    def select(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        row = self.rows[int(selection[0])]
        self._detail('ANTES\n' + _describe(row['antes']) + '\n\nDESPUÉS\n' + _describe(row['despues']))
