"""Búsqueda, detalle y entrega de recetas en la interfaz de escritorio."""
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

from .pharmacy import FILTERS, HISTORY_PERMISSIONS, delivery_history, delivery_options, recipes
from .patient_views import _show_row_detail


PAGE_SIZE = 50
HISTORY_PAGE_SIZE = 25
COLUMNS = (
    ('receta_id', 'Receta', 60),
    ('renglon', 'Renglón', 63),
    ('paciente', 'Paciente', 182),
    ('expediente_clinico', 'Expediente', 110),
    ('medicamento', 'Medicamento', 255),
    ('cantidad_prescrita', 'Indicados', 74),
    ('cantidad_entregada', 'Entregados', 82),
    ('cantidad_pendiente', 'Pendientes', 82),
)


class PharmacyView(tk.Toplevel):
    def __init__(self, app, service, grid_factory):
        super().__init__(app)
        self.app, self.source_service, self.grid_factory = app, service, grid_factory
        self.offset = self.total = 0
        self.criteria = ('', 'Pendientes')
        self.search = tk.StringVar(self)
        self.state = tk.StringVar(self, 'Pendientes')
        self.note = tk.StringVar(self)
        self.title('Farmacia · Recetas y entregas')
        self.geometry('980x540')
        self.minsize(740, 430)
        self.transient(app)
        body = ttk.Frame(self, padding=16)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='Recetas y entregas', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        filters = ttk.Frame(body)
        filters.pack(fill='x', pady=(10, 8))
        ttk.Label(filters, text='Paciente, expediente o medicamento').pack(side='left')
        self.query = ttk.Entry(filters, textvariable=self.search)
        self.query.pack(side='left', fill='x', expand=True, padx=6)
        self.query.bind('<Return>', self.find)
        self.state_picker = ttk.Combobox(filters, textvariable=self.state, values=list(FILTERS), state='readonly', width=13)
        self.state_picker.pack(side='left')
        self.state_picker.bind('<<ComboboxSelected>>', self.find)
        self.search_button = ttk.Button(filters, text='Buscar', command=self.find)
        self.search_button.pack(side='left', padx=(6, 0))
        self.clear_button = ttk.Button(filters, text='Limpiar', command=self.clear)
        self.clear_button.pack(side='left', padx=(6, 0))
        ttk.Label(body, text='Usa # seguido del número para buscar una receta exacta · Ctrl+F para buscar').pack(anchor='w')
        self.grid_view = grid_factory(body)
        self.grid_view.pack(fill='both', expand=True)
        self.grid_view.tree.bind('<<TreeviewSelect>>', lambda _event: self.update_controls())
        self.grid_view.tree.bind('<Double-1>', lambda _event: self.detail())
        self.grid_view.tree.bind('<Return>', lambda _event: self.detail())
        pager = ttk.Frame(body)
        pager.pack(fill='x', pady=(7, 0))
        ttk.Label(pager, textvariable=self.note).pack(side='left')
        self.next_button = ttk.Button(pager, text='Siguiente', command=lambda: self.load(self.offset + PAGE_SIZE))
        self.next_button.pack(side='right')
        self.previous_button = ttk.Button(pager, text='Anterior', command=lambda: self.load(self.offset - PAGE_SIZE))
        self.previous_button.pack(side='right', padx=6)
        actions = ttk.Frame(body)
        actions.pack(fill='x', pady=(8, 0))
        self.detail_button = ttk.Button(actions, text='Ver receta', command=self.detail)
        self.detail_button.pack(side='left')
        self.history_button = ttk.Button(actions, text='Historial de entregas', command=self.history)
        if self.can_read_history():
            self.history_button.pack(side='left', padx=(6, 0))
        self.delivery_button = ttk.Button(actions, text='Entregar medicamento', style='Accent.TButton', command=self.deliver)
        if self.can_deliver():
            self.delivery_button.pack(side='left', padx=6)
        self.billing_button = ttk.Button(actions, text='Cobrar este medicamento', command=self.bill)
        if self.can_bill():
            self.billing_button.pack(side='left', padx=6)
        ttk.Button(actions, text='Cerrar', command=self.destroy).pack(side='right')
        self.bind('<Escape>', lambda _event: self.destroy())
        self.bind('<Control-f>', self.focus_search)
        self.bind('<F5>', self.refresh)
        self.query.focus_set()
        self.update_controls()
        self.load(0)

    def can_deliver(self):
        return (not self.app.read_only and self.app._allowed('workflow', 'dispensar')
                and self.app._allowed('read', 'report:lotes'))

    def can_bill(self):
        return (not self.app.read_only and self.app._can_open_billing()
                and self.app._allowed('create', 'factura_detalle'))

    def can_read_history(self):
        return all(self.app._allowed(action, target) for action, target in HISTORY_PERMISSIONS)

    def service(self):
        if self.app.busy:
            return None
        try:
            service = self.app._require_service()
        except ValueError as error:
            self.app._error(str(error))
            return None
        return service if service is self.source_service else None

    def update_controls(self):
        row = self.grid_view.selected()
        ready = not self.app.busy and self.app.service is self.source_service
        enabled = (
            (self.detail_button, ready and row),
            (self.history_button, ready and row and (row['cantidad_entregada'] or 0) > 0 and self.can_read_history()),
            (self.delivery_button, ready and row and (row['cantidad_pendiente'] or 0) > 0 and self.can_deliver()),
            (self.billing_button, ready and row and row['medicamento_id'] and self.can_bill()),
            (self.previous_button, ready and self.offset > 0),
            (self.next_button, ready and self.offset + len(self.grid_view.rows) < self.total),
        )
        for button, active in enabled:
            button.configure(state='normal' if active else 'disabled')
        for widget in (self.query, self.search_button, self.clear_button):
            widget.configure(state='normal' if ready else 'disabled')
        self.state_picker.configure(state='readonly' if ready else 'disabled')
        if ready and self.note.get() == 'Buscando recetas…':
            self.note.set('Pulsa Buscar para actualizar la lista.')

    def focus_search(self, _event=None):
        self.query.focus_set()
        self.query.selection_range(0, 'end')
        return 'break'

    def refresh(self, _event=None):
        row = self.grid_view.selected()
        key = (row['receta_id'], row['renglon']) if row else None
        self.load(self.offset, recipe_line=key)
        return 'break'

    def clear(self):
        self.search.set('')
        self.state.set('Pendientes')
        self.find()

    def find(self, _event=None):
        if self.app.busy:
            return
        self.criteria = (self.search.get().strip(), self.state.get())
        self.load(0)

    def load(self, offset, *, recipe_line=None):
        service = self.service()
        if service is None:
            return
        search, state = self.criteria
        self.grid_view.fill([], [])
        self.note.set('Buscando recetas…')

        def ready(result):
            if not self.winfo_exists() or self.app.service is not service:
                return
            rows, total = result['rows'], result['total']
            if not rows and offset and offset >= total:
                return self.load(max(0, ((total - 1) // PAGE_SIZE) * PAGE_SIZE), recipe_line=recipe_line)
            self.offset, self.total = offset, total
            self.grid_view.fill([name for name, _, _ in COLUMNS], rows)
            for name, label, width in COLUMNS:
                self.grid_view.tree.heading(name, text=label)
                self.grid_view.tree.column(name, width=width, minwidth=width, stretch=name in ('paciente', 'medicamento'))
            if recipe_line is not None:
                recipe_id, line = recipe_line
                chosen = next((index for index, row in enumerate(rows)
                               if (row['receta_id'], row['renglon']) == recipe_line), None)
                if chosen is None:
                    chosen = next((index for index, row in enumerate(rows)
                                   if row['receta_id'] == recipe_id and row['renglon'] != line
                                   and (row['cantidad_pendiente'] or 0) > 0), None)
                if chosen is not None:
                    item = str(chosen)
                    self.grid_view.tree.selection_set(item)
                    self.grid_view.tree.focus(item)
                    self.grid_view.tree.see(item)
            self.note.set(f'{offset + 1}–{offset + len(rows)} de {total} renglones' if total
                          else 'Sin coincidencias. Cambia la búsqueda o elige Todos.')
            self.update_controls()

        self.app._run('Consultando recetas…', lambda: recipes(service, search, state, PAGE_SIZE, offset), ready)

    def detail(self):
        service = self.service()
        row = self.grid_view.selected()
        if service is None or not row:
            return
        recipe_id = row['receta_id']

        def ready(result):
            if not self.winfo_exists() or self.app.service is not service:
                return
            rows = result['rows']
            if not rows:
                messagebox.showinfo('Receta', 'La receta ya no está disponible. Actualiza la lista.', parent=self)
                return
            header = rows[0]
            detail = {'Paciente': header['paciente'], 'Expediente': header['expediente_clinico'],
                      'Médico': header['medico'], 'Fecha': header['fecha_prescripcion'],
                      'Observaciones': header['observaciones']}
            if header['renglon'] is None:
                detail['Medicamentos'] = 'Todavía no hay medicamentos registrados.'
            else:
                for line in rows:
                    detail[f"Renglón {line['renglon']} · {line['medicamento']}"] = (
                        f"Dosis: {line['dosis']}\nFrecuencia: {line['frecuencia']}\n"
                        f"Duración: {line['duracion_dias']} días · Vía: {line['via_administracion']}\n"
                        f"Indicados: {line['cantidad_prescrita']} · Entregados: {line['cantidad_entregada']}"
                        f" · Pendientes: {line['cantidad_pendiente']}"
                    )
            if result['total'] > len(rows):
                detail['Más renglones'] = 'Busca el número de receta y elige Todos para ver la lista completa.'
            _show_row_detail(self, f'Receta {recipe_id}', detail)

        self.app._run('Abriendo la receta…',
                      lambda: recipes(service, state='Todos', limit=200, recipe_id=recipe_id), ready)

    def history(self):
        service, row = self.service(), self.grid_view.selected()
        if service is None or not row or not (row['cantidad_entregada'] or 0) or not self.can_read_history():
            return
        recipe_id, line = row['receta_id'], row['renglon']
        window = tk.Toplevel(self)
        window.title(f'Historial de entregas · Receta {recipe_id}, renglón {line}')
        window.transient(self)
        window.geometry('760x405')
        window.minsize(570, 325)
        body = ttk.Frame(window, padding=14)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text=f"Receta {recipe_id} · {row['paciente']}", font=('Segoe UI', 13, 'bold')).pack(anchor='w')
        ttk.Label(body, text=row['medicamento']).pack(anchor='w', pady=(3, 8))
        grid = self.grid_factory(body)
        grid.pack(fill='both', expand=True)
        footer = ttk.Frame(body)
        footer.pack(fill='x', pady=(8, 0))
        note = tk.StringVar(window)
        ttk.Label(footer, textvariable=note).pack(side='left')
        ttk.Button(footer, text='Cerrar', command=window.destroy).pack(side='right')
        previous = ttk.Button(footer, text='Anterior')
        following = ttk.Button(footer, text='Siguiente')
        following.pack(side='right', padx=6)
        previous.pack(side='right')
        columns = ('dispensacion_id', 'fecha', 'numero_lote', 'cantidad', 'responsable')

        def load_history(offset):
            if self.service() is not service:
                return
            note.set('Consultando entregas…')
            for button in (previous, following):
                button.configure(state='disabled')

            def ready(result):
                if not window.winfo_exists() or self.app.service is not service:
                    return
                rows, more = result
                grid.fill(columns, rows)
                grid.tree.heading('dispensacion_id', text='Entrega')
                grid.tree.heading('numero_lote', text='Lote')
                grid.tree.column('responsable', width=210, stretch=True)
                note.set(f'{offset + 1}–{offset + len(rows)} entregas' if rows else 'Sin entregas registradas.')
                previous.configure(state='normal' if offset else 'disabled',
                                   command=lambda: load_history(offset - HISTORY_PAGE_SIZE))
                following.configure(state='normal' if more else 'disabled',
                                    command=lambda: load_history(offset + HISTORY_PAGE_SIZE))

            self.app._run('Consultando historial…',
                          lambda: delivery_history(service, recipe_id, line, HISTORY_PAGE_SIZE, offset), ready)

        window.bind('<Escape>', lambda _event: window.destroy())
        load_history(0)

    def bill(self):
        row = self.grid_view.selected()
        if self.service() is None or not row or not row['medicamento_id'] or not self.can_bill():
            return
        self.open_billing(row)

    def open_billing(self, row, quantity=1):
        self.destroy()
        self.app.open_billing(row['paciente_id'], row['paciente'],
                              medicine=(row['medicamento_id'], row['medicamento']), quantity=quantity)

    def deliver(self):
        service, row = self.service(), self.grid_view.selected()
        if service is None or not row or (row['cantidad_pendiente'] or 0) <= 0 or not self.can_deliver():
            return
        recipe_id, line = row['receta_id'], row['renglon']

        def ready(options):
            if not self.winfo_exists() or self.app.service is not service:
                return
            pending, lots, staff = options
            if not lots or not staff:
                text = ('No hay lotes vigentes con existencias para este medicamento.' if not lots
                        else 'No hay empleados activos de Farmacia para registrar la entrega.')
                messagebox.showinfo('Entrega', text, parent=self)
                return
            self.delivery_form(service, row, pending, lots, staff)

        self.app._run('Buscando lotes disponibles…', lambda: delivery_options(service, recipe_id, line), ready)

    def delivery_form(self, service, row, pending, lots, staff):
        window = tk.Toplevel(self)
        window.title('Entregar medicamento')
        window.transient(self)
        body = ttk.Frame(window, padding=16)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text=f"Receta {row['receta_id']} · {row['paciente']}", font=('Segoe UI', 13, 'bold')).pack(anchor='w')
        ttk.Label(body, text=f"{row['medicamento']} · Pendientes: {pending}", wraplength=500).pack(anchor='w', pady=6)
        ttk.Label(body, text='Lote, caducidad y existencias').pack(anchor='w')
        lot_picker = ttk.Combobox(body, state='readonly', width=56, values=[
            f"{lot['numero_lote']} · {lot['fecha_caducidad']:%d/%m/%Y} · {lot['stock']} disponibles" for lot in lots])
        lot_picker.pack(fill='x')
        lot_picker.current(0)
        ttk.Label(body, text='Cantidad a entregar').pack(anchor='w', pady=(7, 0))
        quantity = ttk.Entry(body, width=14)
        quantity.pack(anchor='w')
        recommendation = ttk.Label(body)
        recommendation.pack(anchor='w')

        def suggest_quantity(_event=None):
            suggested = min(pending, lots[lot_picker.current()]['stock'])
            quantity.delete(0, 'end')
            quantity.insert(0, str(suggested))
            recommendation.configure(text=f'Sugerencia para este lote: {suggested} de {pending} pendientes. Puedes cambiarla.')

        lot_picker.bind('<<ComboboxSelected>>', suggest_quantity)
        suggest_quantity()
        ttk.Label(body, text='Empleado de Farmacia').pack(anchor='w', pady=(7, 0))
        employee = ttk.Combobox(body, state='readonly', width=56, values=[label for _, label in staff])
        employee.pack(fill='x')
        current_person = getattr(service.session, 'personal_id', None)
        default = next((index for index, (key, _) in enumerate(staff) if key == current_person), -1)
        if default >= 0 or len(staff) == 1:
            employee.current(max(0, default))
        prepare_bill = tk.BooleanVar(window, False)
        if self.can_bill():
            ttk.Checkbutton(body, text='Preparar cobro con la cantidad entregada', variable=prepare_bill).pack(
                anchor='w', pady=(8, 0))

        def close():
            if not self.app.busy:
                window.destroy()

        def escape(_event):
            close()
            return 'break'

        def save(_event=None):
            if self.service() is not service or not self.can_deliver():
                return
            lot = lots[lot_picker.current()]
            try:
                amount = int(quantity.get())
            except ValueError:
                amount = 0
            if not 1 <= amount <= min(pending, lot['stock']) or employee.current() < 0:
                messagebox.showwarning('Revisa la entrega',
                                       'Elige al empleado e indica una cantidad válida para el lote y la receta.', parent=window)
                return
            if not messagebox.askyesno('Confirmar entrega', f"¿Entregar {amount} de {row['medicamento']} "
                                       f"a {row['paciente']}? Se descontará del lote {lot['numero_lote']}.", parent=window):
                return
            values = {'receta_id': row['receta_id'], 'renglon': row['renglon'], 'lote_id': lot['lote_id'],
                      'cantidad': amount, 'personal_id': staff[employee.current()][0],
                      'fecha': datetime.now().replace(microsecond=0)}
            bill_after_delivery = prepare_bill.get()

            def saved(result):
                self.app._counts_dirty = True
                self.app._report_loaded = False
                messagebox.showinfo('Entrega registrada', f"Entrega {result['id']} guardada. Se actualizó el inventario.",
                                    parent=window)
                window.destroy()
                if bill_after_delivery and self.can_bill():
                    self.open_billing(row, quantity=amount)
                else:
                    self.load(self.offset, recipe_line=(row['receta_id'], row['renglon']))

            self.app._run('Registrando entrega…', lambda: service.run_workflow('dispensar', values), saved)

        actions = ttk.Frame(body)
        actions.pack(fill='x', pady=(12, 0))
        ttk.Button(actions, text='Cancelar', command=close).pack(side='right')
        ttk.Button(actions, text='Confirmar entrega', style='Accent.TButton', command=save).pack(side='right', padx=6)
        window.protocol('WM_DELETE_WINDOW', close)
        window.bind('<Escape>', escape)
        window.bind('<Return>', save)
        window.grab_set()
        quantity.focus_set()
        quantity.selection_range(0, 'end')
