"""Ingreso guiado: una consulta identifica al paciente y a su médico."""
from __future__ import annotations

from datetime import datetime
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from .db import ServiceError
from .ui_widgets import attach_date_picker


def admission_values(consultation, entered_at, reason):
    """Deriva las relaciones de la consulta elegida, sin pedir identificadores."""
    if not isinstance(consultation, dict):
        raise ValueError("Elige la consulta del paciente que va a ingresar.")
    try:
        identities = {target: consultation[source] for target, source in (
            ('consulta_ingreso_id', 'consulta_id'), ('paciente_id', 'paciente_id'),
            ('medico_responsable_id', 'medico_id'))}
        if any(not isinstance(value, int) or isinstance(value, bool) or value <= 0
               for value in identities.values()):
            raise ValueError()
        start = datetime.fromisoformat(str(entered_at).strip())
        original = consultation['fecha_consulta']
        original = original if isinstance(original, datetime) else datetime.fromisoformat(str(original))
        if start.tzinfo is not None or original.tzinfo is not None:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise ValueError("Revisa la consulta y la fecha de ingreso. Usa AAAA-MM-DD HH:MM:SS.") from None
    if start < original:
        raise ValueError("El ingreso debe ser posterior o igual a la consulta seleccionada.")
    reason = str(reason or '').strip()
    if not reason or len(reason) > 250:
        raise ValueError("Escribe el motivo del ingreso, de hasta 250 caracteres.")
    return dict(identities, fecha_ingreso=start, motivo=reason)


class AdmissionForm(ttk.Frame):
    def __init__(self, parent, app, service, options):
        super().__init__(parent, padding=(20, 12))
        self.app, self.service = app, service
        self._lock = threading.Lock()
        self.options = {}
        self.labels = {}
        self._remember(options)
        self.columnconfigure(0, weight=1)
        ttk.Label(self, text="1. Elige la consulta del paciente", font=('Segoe UI', 11, 'bold')).grid(row=0, column=0, columnspan=2, sticky='w')
        self.consultation_var = tk.StringVar()
        self.consultation_picker = ttk.Combobox(self, textvariable=self.consultation_var,
            values=list(self.labels), state='readonly', width=64)
        self.consultation_picker.grid(row=1, column=0, sticky='ew', pady=(7, 4))
        self.consultation_picker.bind('<<ComboboxSelected>>', self._selected)
        self.choose_button = ttk.Button(self, text='Buscar paciente', command=self.choose)
        self.choose_button.grid(row=1, column=1, padx=(8, 0))
        self.context_var = tk.StringVar(value='El paciente y el médico se completan al elegir la consulta.')
        ttk.Label(self, textvariable=self.context_var, wraplength=670).grid(row=2, column=0, columnspan=2, sticky='w', pady=(4, 16))
        ttk.Label(self, text='2. Día y hora de ingreso', font=('Segoe UI', 11, 'bold')).grid(row=3, column=0, columnspan=2, sticky='w')
        date_box = ttk.Frame(self)
        date_box.grid(row=4, column=0, columnspan=2, sticky='ew', pady=(7, 4))
        date_box.columnconfigure(0, weight=1)
        self.date_entry = ttk.Entry(date_box)
        self.date_entry.insert(0, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        self.date_entry.grid(row=0, column=0, sticky='ew')
        attach_date_picker(date_box, self.date_entry, kind='datetime')
        ttk.Label(self, text='Puedes elegir el día en Calendario. Revisa también la hora.', wraplength=670).grid(row=5, column=0, columnspan=2, sticky='w', pady=(2, 16))
        ttk.Label(self, text='3. Motivo del ingreso', font=('Segoe UI', 11, 'bold')).grid(row=6, column=0, columnspan=2, sticky='w')
        self.reason_entry = tk.Text(self, height=3, wrap='word', font=('Segoe UI', 10))
        self.reason_entry.grid(row=7, column=0, columnspan=2, sticky='nsew', pady=(7, 6))
        self.rowconfigure(7, weight=1)
        self.controls = {'consulta_ingreso_id': self.consultation_picker,
                         'fecha_ingreso': self.date_entry, 'motivo': self.reason_entry}
        if not options:
            self.context_var.set('No hay consultas disponibles para un ingreso. Registra primero una consulta médica; los pacientes que ya están internados no aparecen aquí.')

    def _remember(self, options):
        with self._lock:
            for row in options:
                self.options[row['consulta_id']] = dict(row)
                self.labels[row['label']] = row['consulta_id']

    def _option(self):
        with self._lock:
            return self.options.get(self.labels.get(self.consultation_var.get()))

    def _selected(self, _event=None):
        option = self._option()
        if option is None: return
        self.context_var.set(f"Paciente: {option['paciente']} · Expediente: {option['expediente_clinico']}\nMédico responsable: {option['medico']}")
        if not self.reason_entry.get('1.0', 'end-1c').strip():
            self.reason_entry.insert('1.0', option.get('motivo') or '')

    def choose(self):
        if self.app.busy: return
        from .reference_picker import show_reference_picker
        source = self.service
        options_map, labels, lock = self.options, self.labels, self._lock
        def load(term):
            options = source.hospitalization_admission_options(search=term)
            with lock:
                for row in options:
                    options_map[row['consulta_id']] = dict(row)
                    labels[row['label']] = row['consulta_id']
            return [(row['consulta_id'], row['label']) for row in options]
        def chosen(key, label):
            if not self.winfo_exists() or self.app.service is not source: return
            with self._lock:
                self.labels[label] = key
            choices = list(self.consultation_picker.cget('values'))
            if label not in choices: choices.append(label)
            self.consultation_picker.configure(values=choices)
            self.consultation_var.set(label)
            self._selected()
        with self._lock:
            pairs = [(key, row['label']) for key, row in self.options.items()]
        return show_reference_picker(self.winfo_toplevel(), 'Elegir paciente y consulta para ingresar', pairs, chosen, loader=load)

    def values(self):
        return admission_values(self._option(), self.date_entry.get(), self.reason_entry.get('1.0', 'end-1c'))


def show_admission_form(app):
    try:
        service = app._require_service()
        if app.busy: return
        if app.read_only or not app._allowed('create', 'hospitalizaciones'):
            raise ValueError('Tu cuenta permite consultar las estancias; registrar un ingreso requiere un perfil autorizado.')
    except (ValueError, ServiceError) as error:
        return app._error(str(error))
    previous = getattr(app, 'active_form_window', None)
    if previous is not None and previous.winfo_exists():
        previous.lift(); previous.focus_set(); return previous

    def ready(options):
        if app.service is not service or app._settings() != service.settings: return
        window = tk.Toplevel(app)
        window.title('Ingresar paciente al hospital')
        window.geometry('790x610'); window.minsize(650, 540)
        window.transient(app); window.grab_set()
        ttk.Label(window, text='Ingresar paciente', font=('Segoe UI', 17, 'bold'), padding=(20, 12)).pack(anchor='w')
        ttk.Label(window, text='Elige su consulta y completa el ingreso. Después podrás asignarle una cama y programar su salida.', wraplength=710, padding=(20, 0)).pack(anchor='w')
        footer = ttk.Frame(window, padding=(20, 12)); footer.pack(side='bottom', fill='x')
        form = AdmissionForm(window, app, service, options); form.pack(fill='both', expand=True)
        app.active_form, app.active_form_window = form, window

        def close():
            if app.busy: return
            window.destroy()
            if getattr(app, 'active_form_window', None) is window:
                app.active_form = app.active_form_window = None

        def save():
            try:
                current = app._require_service()
                if app.busy: return
                if current is not service: raise ValueError('La conexión cambió. Abre de nuevo el formulario.')
                if app.read_only or not app._allowed('create', 'hospitalizaciones'):
                    raise ValueError('Tu perfil no permite registrar un ingreso.')
                values = form.values()
            except (ValueError, ServiceError) as error:
                return messagebox.showerror('Revisa el ingreso', str(error), parent=window)
            def saved(result):
                close(); app._counts_dirty = True
                app.status.set('Ingreso guardado. Puedes asignar una cama y programar la salida.')
                messagebox.showinfo('Ingreso guardado', 'El paciente ya aparece en Pacientes internados. Selecciónalo para asignar una cama o programar su salida.', parent=app)
                app.hospitalization_view.focus_hospitalization(result['lastrowid'])
                app.open_hospitalization('internados')
            app._run('Guardando el ingreso...', lambda: service.create('hospitalizaciones', values), saved)

        ttk.Button(footer, text='Cancelar', command=close).pack(side='right', padx=(8, 0))
        ttk.Button(footer, text='Guardar ingreso', style='Accent.TButton', command=save).pack(side='right')
        if not options:
            ttk.Button(footer, text='Registrar consulta médica', command=lambda: (close(), app.register_record('consultas'))).pack(side='left')
        form.save, form.close = save, close
        window.protocol('WM_DELETE_WINDOW', close)
        return window
    app._run('Buscando pacientes con consulta disponible para ingresar...', service.hospitalization_admission_options, ready)
