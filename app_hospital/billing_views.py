"""Panel de facturas, conceptos y pagos."""
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from .billing import (INVOICE_COLUMNS, LINE_COLUMNS, PAGE_SIZE, PAYMENT_COLUMNS, add_invoice_line,
                      create_invoice, invoice_detail, invoice_page, medicine_options, money,
                      payment_amount, printable)
from .db import ServiceError
from .reference_picker import show_reference_picker


_METHODS = ('EFECTIVO', 'TARJETA', 'TRANSFERENCIA', 'ASEGURADORA')
_HEADINGS = {
    'folio': ('Folio', 218), 'paciente': ('Paciente', 190), 'fecha': ('Fecha', 154),
    'estado': ('Estado', 88), 'total': ('Total', 101), 'pagado': ('Pagado', 101),
    'saldo': ('Saldo', 101), 'descripcion': ('Concepto', 290), 'cantidad': ('Cantidad', 85),
    'precio_unitario': ('Precio unitario', 121), 'descuento': ('Descuento', 101),
    'importe': ('Importe', 101), 'monto': ('Importe', 101), 'metodo': ('Método', 135),
    'referencia': ('Referencia', 210),
}


def fill_grid(grid, columns, rows):
    grid.fill(columns, rows)
    for name in columns:
        label, width = _HEADINGS[name]
        grid.tree.heading(name, text=label)
        grid.tree.column(name, width=width, stretch=name in ('paciente', 'descripcion', 'referencia'))


def select_row(grid, key, value):
    for index, row in enumerate(grid.rows):
        if row[key] == value:
            grid.tree.selection_set(str(index))
            grid.tree.see(str(index))
            return True
    return False


class BillingView(ttk.Frame):
    def __init__(self, parent, app, grid_factory):
        super().__init__(parent)
        self.app = app
        self.connected = self.busy = False
        self.search_var = tk.StringVar()
        self.context_var = tk.StringVar()
        self.pharmacy_note = tk.StringVar()
        self.list_note = tk.StringVar()
        self.detail_note = tk.StringVar()

        ttk.Label(self, text='Facturas y pagos', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        controls = ttk.Frame(self)
        controls.pack(fill='x', pady=(9, 7))
        ttk.Label(controls, text='Folio, paciente o expediente').pack(side='left', padx=(0, 7))
        self.search_entry = ttk.Entry(controls, textvariable=self.search_var)
        self.search_entry.pack(fill='x', expand=True, side='left')
        self.search_entry.bind('<Return>', lambda _event: self.search())
        self.search_button = ttk.Button(controls, text='Buscar', command=self.search)
        self.search_button.pack(side='left', padx=7)
        self.all_button = ttk.Button(controls, text='Ver todas', command=self.show_patient)
        self.all_button.pack(side='left')
        self.new_button = ttk.Button(controls, text='Nueva factura', style='Accent.TButton', command=self.new_invoice)
        self.new_button.pack(side='right', padx=(10, 0))
        ttk.Label(self, textvariable=self.context_var).pack(anchor='w')
        self.pharmacy_label = ttk.Label(self, textvariable=self.pharmacy_note)

        split = ttk.Panedwindow(self, orient='vertical')
        self.billing_panes = split
        split.pack(fill='both', expand=True)
        upper = ttk.Frame(split, padding=(0, 3))
        lower = ttk.Frame(split, padding=(0, 7, 0, 0))
        split.add(upper, weight=3)
        split.add(lower, weight=4)
        self.invoices = grid_factory(upper)
        self.invoices.tree.configure(height=5)
        self.invoices.tree.bind('<<TreeviewSelect>>', lambda _event: self.load_invoice())
        self.invoices.tree.bind('<Return>', lambda _event: self.load_invoice())
        self.invoices.pack(fill='both', expand=True)
        footer = ttk.Frame(upper)
        footer.pack(fill='x', pady=(5, 0))
        ttk.Label(footer, textvariable=self.list_note).pack(side='left')
        self.next_button = ttk.Button(footer, text='Siguiente', command=lambda: self.page(PAGE_SIZE))
        self.next_button.pack(side='right')
        self.prev_button = ttk.Button(footer, text='Anterior', command=lambda: self.page(-PAGE_SIZE))
        self.prev_button.pack(side='right', padx=6)

        ttk.Label(lower, textvariable=self.detail_note, font=('Segoe UI', 11, 'bold')).pack(anchor='w', pady=(0, 6))
        actions = ttk.Frame(lower)
        actions.pack(fill='x', pady=(0, 7))
        self.mutation_buttons = {}
        for column, (key, label, callback) in enumerate((
            ('concept', 'Agregar concepto', self.add_concept),
            ('medicine', 'Agregar medicamento', self.choose_medicine),
            ('remove', 'Quitar concepto', self.remove_concept),
            ('issue', 'Emitir factura', lambda: self.change_invoice('emitir_factura')),
            ('pay', 'Registrar pago', self.register_payment),
            ('void', 'Anular factura', lambda: self.change_invoice('anular_factura')),
        )):
            button = ttk.Button(actions, text=label, command=callback)
            button.grid(row=column // 4, column=column % 4, sticky='w', padx=(0, 6), pady=(0, 4))
            self.mutation_buttons[key] = button
        self.print_invoice_button = ttk.Button(actions, text='Guardar factura', command=self.save_printable)
        self.print_invoice_button.grid(row=1, column=2, sticky='w', padx=(0, 6), pady=(0, 4))
        self.pharmacy_button = ttk.Button(actions, text='Agregar medicamento de Farmacia', command=self.add_pharmacy_medicine)

        self.detail_tabs = ttk.Notebook(lower)
        self.detail_tabs.pack(fill='both', expand=True)
        line_page = ttk.Frame(self.detail_tabs, padding=6)
        payment_page = ttk.Frame(self.detail_tabs, padding=6)
        self.payment_page = payment_page
        self.line_page = line_page
        self.detail_tabs.add(line_page, text='Conceptos')
        self.detail_tabs.add(payment_page, text='Historial de pagos')
        self.lines = grid_factory(line_page)
        self.lines.tree.configure(height=4)
        self.lines.tree.bind('<<TreeviewSelect>>', lambda _event: self._update_controls())
        self.lines.pack(fill='both', expand=True)
        self.ticket_button = ttk.Button(payment_page, text='Guardar y abrir ticket',
                                        command=lambda: self.save_printable(ticket=True))
        self.ticket_button.pack(side='bottom', anchor='e', pady=(6, 0))
        self.payments = grid_factory(payment_page)
        self.payments.tree.configure(height=4)
        self.payments.tree.bind('<<TreeviewSelect>>', lambda _event: self._update_controls())
        self.payments.pack(fill='both', expand=True)
        self.reset()

    def set_connected(self, connected):
        self.connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self._update_controls()

    def reset(self):
        self.patient_id = None
        self.pharmacy_medicine = None
        self.pharmacy_quantity = 1
        self.offset = self.total = 0
        self.loaded = False
        self.invoice = None
        self.search_var.set('')
        self.context_var.set('Todas las facturas')
        self.pharmacy_label.pack_forget()
        self.list_note.set('')
        fill_grid(self.invoices, INVOICE_COLUMNS, [])
        self._clear_invoice()
        self._update_controls()

    def _available(self):
        return self.connected and not self.busy and not self.app.busy

    def _allowed(self, action, target):
        return self.connected and self.app._allowed(action, target) and (action == 'read' or not self.app.read_only)

    def _update_controls(self):
        ready = self._available()
        invoice = self.invoice
        selected = invoice is not None and self._selected_invoice_id() == invoice['factura_id']
        writable = ready and selected
        opened = writable and invoice['estado'] == 'ABIERTA'
        can_void = writable and invoice['estado'] != 'ANULADA' and not invoice['payments']
        can_pay = writable and invoice['estado'] == 'EMITIDA' and invoice['saldo'] > 0
        permissions = {
            'concept': ('create', 'factura_detalle', opened),
            'medicine': ('create', 'factura_detalle', opened),
            'remove': ('delete', 'factura_detalle', opened and self.lines.selected() is not None),
            'issue': ('workflow', 'emitir_factura', opened and bool(invoice['lines'])),
            'pay': ('workflow', 'registrar_pago', can_pay),
            'void': ('workflow', 'anular_factura', can_void),
        }
        for key, (action, target, enabled) in permissions.items():
            button = self.mutation_buttons[key]
            if self._allowed(action, target):
                button.grid()
                button.configure(state='normal' if enabled else 'disabled')
            else:
                button.grid_remove()
        if self.pharmacy_medicine and self._allowed('create', 'factura_detalle'):
            self.pharmacy_button.grid(row=2, column=0, columnspan=3, sticky='w', pady=(0, 4))
            self.pharmacy_button.configure(state='normal' if opened else 'disabled')
        else:
            self.pharmacy_button.grid_remove()
        self.new_button.configure(state='normal' if ready and self._allowed('create', 'facturas') else 'disabled')
        for widget in (self.search_entry, self.search_button, self.all_button):
            widget.configure(state='normal' if ready else 'disabled')
        self.prev_button.configure(state='normal' if ready and self.offset else 'disabled')
        self.next_button.configure(state='normal' if ready and self.offset + len(self.invoices.rows) < self.total else 'disabled')
        self.print_invoice_button.configure(state='normal' if ready and selected else 'disabled')
        self.ticket_button.configure(state='normal' if ready and selected and self.payments.selected() else 'disabled')

    def _service(self, action='read', target='facturas'):
        if not self._available():
            return None
        try:
            service = self.app._require_service()
            if not self._allowed(action, target):
                raise ServiceError('Tu perfil no permite realizar esta acción de cobros.')
            return service
        except (ServiceError, ValueError) as error:
            self.app._error(str(error))
            return None

    def _clear_invoice(self):
        self.invoice = None
        self.detail_note.set('Selecciona una factura para ver sus conceptos y pagos.')
        fill_grid(self.lines, LINE_COLUMNS, [])
        fill_grid(self.payments, PAYMENT_COLUMNS, [])

    def show_patient(self, patient_id=None, patient_name='', *, medicine=None, quantity=1):
        self.patient_id = patient_id
        self.pharmacy_medicine = medicine if patient_id is not None else None
        self.pharmacy_quantity = quantity
        self.search_var.set('')
        self.context_var.set(f'Facturas de {patient_name or "paciente seleccionado"}'
                             if patient_id is not None else 'Todas las facturas')
        if self.pharmacy_medicine:
            self.pharmacy_note.set(f'Medicamento elegido en Farmacia: {self.pharmacy_medicine[1]}')
            self.pharmacy_label.pack(anchor='w', before=self.billing_panes)
        else:
            self.pharmacy_label.pack_forget()
        self.search()

    def search(self):
        self.offset = 0
        self.load()

    def page(self, delta):
        if self._available():
            self.offset = max(0, self.offset + delta)
            self.load()

    def load(self, select_invoice=None, select_payment=None, *, ticket=False):
        service = self._service()
        if service is None:
            return
        patient_id, search, offset = self.patient_id, self.search_var.get().strip(), self.offset
        self.loaded = False
        fill_grid(self.invoices, INVOICE_COLUMNS, [])
        self._clear_invoice()

        def ready(data):
            if self.app.service is not service:
                return
            rows, self.total = data['rows'], data['total']
            if not rows and offset and self.total <= offset:
                self.offset = max(0, ((self.total - 1) // PAGE_SIZE) * PAGE_SIZE)
                return self.load(select_invoice, select_payment, ticket=ticket)
            self.loaded = True
            fill_grid(self.invoices, INVOICE_COLUMNS, rows)
            self.list_note.set(f'{offset + 1}–{offset + len(rows)} de {self.total} facturas'
                               if rows else 'Sin facturas para esta búsqueda.')
            if select_invoice is not None and select_row(self.invoices, 'factura_id', select_invoice):
                self.load_invoice(select_payment=select_payment, ticket=ticket)
            elif ticket:
                self.save_payment_ticket(select_invoice, select_payment)
            self._update_controls()

        self.app._run('Buscando facturas...', lambda: invoice_page(service, search, patient_id, offset), ready)

    def _selected_invoice_id(self):
        row = self.invoices.selected()
        return row['factura_id'] if row else None

    def load_invoice(self, select_payment=None, *, ticket=False):
        invoice_id = self._selected_invoice_id()
        if invoice_id is None:
            self._clear_invoice()
            self._update_controls()
            return
        if self.invoice and invoice_id == self.invoice['factura_id']:
            return
        service = self._service()
        if service is None:
            return
        self._clear_invoice()

        def ready(invoice):
            if service is not self.app.service:
                return
            if invoice_id != self._selected_invoice_id():
                if ticket:
                    self.write_payment_ticket(invoice, select_payment)
                return self.load_invoice()
            self.invoice = invoice
            self.detail_note.set(f"{invoice['folio']} · {invoice['estado']} · Total {money(invoice['total'])}"
                                 f" · Pagado {money(invoice['pagado'])} · Saldo {money(invoice['saldo'])}")
            fill_grid(self.lines, LINE_COLUMNS, invoice['lines'])
            fill_grid(self.payments, PAYMENT_COLUMNS, invoice['payments'])
            if select_payment is not None:
                self.detail_tabs.select(self.payment_page)
                select_row(self.payments, 'pago_id', select_payment)
            self._update_controls()
            if ticket:
                self.write_payment_ticket(invoice, select_payment)

        self.app._run('Consultando conceptos y pagos...', lambda: invoice_detail(service, invoice_id), ready)

    def _pick(self, service, title, loader, on_choose):
        def ready(pairs):
            if service is self.app.service:
                show_reference_picker(self, title, pairs, on_choose, loader=loader)

        self.app._run('Cargando opciones...', lambda: loader(''), ready)

    def new_invoice(self):
        service = self._service('create', 'facturas')
        if service is None:
            return

        def create(patient_id, label):
            if self._service('create', 'facturas') is not service:
                return
            if not messagebox.askyesno('Nueva factura', f'¿Crear una factura abierta para {label}?',
                                       parent=self.winfo_toplevel()):
                return

            def saved(invoice_id):
                self.app._counts_dirty = True
                self.app._report_loaded = False
                self.search_var.set('')
                self.offset = 0
                self.detail_tabs.select(self.line_page)
                self.load(select_invoice=invoice_id)

            self.app._run('Creando factura...', lambda: create_invoice(service, patient_id), saved)

        if self.patient_id is not None:
            return create(self.patient_id, self.context_var.get().removeprefix('Facturas de '))
        self._pick(service, 'Elegir paciente para la factura',
                   lambda search: service.reference_options('pacientes', 'paciente_id', search=search, limit=150),
                   create)

    def _selected(self, action, target, allowed_states):
        service = self._service(action, target)
        invoice = self.invoice
        if service is None or invoice is None or invoice['factura_id'] != self._selected_invoice_id():
            return None, None
        if invoice['estado'] not in allowed_states:
            self.app._error('El estado de la factura no permite esta acción.')
            return None, None
        return service, invoice

    def add_concept(self):
        service, invoice = self._selected('create', 'factura_detalle', ('ABIERTA',))
        if service is not None:
            self._line_form(service, invoice)

    def choose_medicine(self):
        service, invoice = self._selected('create', 'factura_detalle', ('ABIERTA',))
        if service is not None:
            self._pick(service, 'Elegir medicamento para la factura', lambda search: medicine_options(service, search),
                       lambda key, label: self._line_form(service, invoice, key, label))

    def add_pharmacy_medicine(self):
        service, invoice = self._selected('create', 'factura_detalle', ('ABIERTA',))
        if service is not None and self.pharmacy_medicine and invoice['paciente_id'] == self.patient_id:
            self._line_form(service, invoice, *self.pharmacy_medicine, quantity=self.pharmacy_quantity, from_pharmacy=True)

    def _line_form(self, service, invoice, medicine_id=None, label='', *, quantity=1, from_pharmacy=False):
        invoice_id = invoice['factura_id']
        fields = [('Cantidad', str(quantity), ()), ('Precio unitario', '', ())]
        if medicine_id is None:
            fields.insert(0, ('Descripción', '', ()))
        title = 'Agregar medicamento' if medicine_id is not None else 'Agregar concepto'

        def submit(values, close):
            if self._service('create', 'factura_detalle') is not service:
                return
            description = values.get('Descripción', '')

            def saved():
                close()
                if from_pharmacy:
                    self.pharmacy_medicine = None
                    self.pharmacy_label.pack_forget()

            self._change(invoice_id, 'Agregando concepto...',
                         lambda: add_invoice_line(service, invoice_id, values['Cantidad'],
                                                  values['Precio unitario'], description, medicine_id), close=saved)

        self._form(title, label or f"Factura {invoice['folio']}", fields, submit)

    def remove_concept(self):
        service, invoice = self._selected('delete', 'factura_detalle', ('ABIERTA',))
        row = self.lines.selected()
        if service is None or row is None:
            return
        invoice_id = invoice['factura_id']
        if messagebox.askyesno('Quitar concepto', f"¿Quitar «{row['descripcion']}» de esta factura abierta?",
                               default='no', parent=self.winfo_toplevel()):
            keys = {'factura_id': invoice_id, 'renglon': row['renglon']}
            self._change(invoice_id, 'Quitando concepto...', lambda: service.delete('factura_detalle', keys))

    def change_invoice(self, action):
        issuing = action == 'emitir_factura'
        states = ('ABIERTA',) if issuing else ('ABIERTA', 'EMITIDA')
        service, invoice = self._selected('workflow', action, states)
        if service is None:
            return
        if not issuing and invoice['payments']:
            return self.app._error('Una factura con pagos registrados no puede anularse.')
        title = 'Emitir factura' if issuing else 'Anular factura'
        note = 'Después de emitirla puedes registrar pagos.' if issuing else 'La factura conservará su folio en el historial.'
        if not messagebox.askyesno(title, f"¿{title} {invoice['folio']}?\n\n{note}",
                                   default='no', parent=self.winfo_toplevel()):
            return
        invoice_id = invoice['factura_id']
        self._change(invoice_id, 'Guardando estado...',
                     lambda: service.run_workflow(action, {'factura_id': invoice_id}))

    def register_payment(self):
        service, invoice = self._selected('workflow', 'registrar_pago', ('EMITIDA',))
        if service is None or invoice['saldo'] <= 0:
            return
        invoice_id = invoice['factura_id']
        fields = [('Importe', str(invoice['saldo']), ()), ('Método', _METHODS[0], _METHODS),
                  ('Referencia (opcional)', '', ())]

        def submit(values, close, *, ticket=False):
            if self._service('workflow', 'registrar_pago') is not service:
                return
            amount = payment_amount(values['Importe'])
            if amount > invoice['saldo']:
                raise ServiceError('El importe supera el saldo pendiente.')
            payload = {'factura_id': invoice_id, 'monto': amount, 'metodo': values['Método'],
                       'referencia': values['Referencia (opcional)'].strip() or None,
                       'fecha': datetime.now().replace(microsecond=0)}
            self._change(invoice_id, 'Registrando pago...',
                         lambda: service.run_workflow('registrar_pago', payload), close=close, payment=True, ticket=ticket)

        self._form('Registrar pago', f"Factura {invoice['folio']} · Saldo pendiente {money(invoice['saldo'])}",
                   fields, submit, alternate=('Registrar y sacar ticket', lambda values, close: submit(values, close, ticket=True)))

    def _change(self, invoice_id, label, action, *, close=None, payment=False, ticket=False):
        def saved(result):
            if close:
                close()
            self.app._counts_dirty = True
            self.app._report_loaded = False
            self.load(select_invoice=invoice_id, select_payment=result['id'] if payment else None, ticket=ticket)

        self.app._run(label, action, saved)

    def _form(self, title, context, fields, submit, *, alternate=None):
        window = tk.Toplevel(self.winfo_toplevel())
        window.title(title)
        window.transient(self.winfo_toplevel())
        window.resizable(False, False)
        body = ttk.Frame(window, padding=18)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text=title, font=('Segoe UI', 15, 'bold')).pack(anchor='w')
        ttk.Label(body, text=context, wraplength=450).pack(anchor='w', pady=(5, 10))
        variables, entries = {}, []
        for name, initial, choices in fields:
            ttk.Label(body, text=name).pack(anchor='w')
            var = variables[name] = tk.StringVar(value=initial)
            if choices:
                entry = ttk.Combobox(body, textvariable=var, values=choices, state='readonly', width=42)
            else:
                entry = ttk.Entry(body, textvariable=var, width=45)
            entry.pack(fill='x', pady=(2, 8))
            entries.append(entry)
        actions = ttk.Frame(body)
        actions.pack(fill='x')

        def close():
            if window.winfo_exists():
                window.destroy()

        def save(_event=None, *, action=submit):
            if not self._available():
                return
            try:
                action({name: var.get() for name, var in variables.items()}, close)
            except (ValueError, ServiceError) as error:
                messagebox.showerror('Revisa los datos', str(error), parent=window)

        window.protocol('WM_DELETE_WINDOW', lambda: close() if not self.app.busy else None)
        window.bind('<Escape>', lambda _event: close() if not self.app.busy else None)
        window.bind('<Return>', save)
        ttk.Button(actions, text='Cancelar', command=lambda: close() if not self.app.busy else None).pack(side='right')
        ttk.Button(actions, text='Guardar', style='Accent.TButton', command=save).pack(side='right', padx=7)
        if alternate is not None:
            label, action = alternate
            ttk.Button(actions, text=label, command=lambda: save(action=action)).pack(side='right')
        window.grab_set()
        entries[0].focus_set()

    def save_printable(self, ticket=False):
        service = self._service()
        invoice_id = self._selected_invoice_id()
        payment = self.payments.selected() if ticket else None
        if service is None or invoice_id is None or (ticket and payment is None):
            return
        if ticket:
            return self.save_payment_ticket(invoice_id, payment['pago_id'])

        def ready(invoice):
            if service is self.app.service:
                self.write_printable(invoice)

        self.app._run('Preparando comprobante...', lambda: invoice_detail(service, invoice_id), ready)

    def save_payment_ticket(self, invoice_id, payment_id):
        service = self._service()
        if service is None:
            return

        def ready(invoice):
            if service is self.app.service:
                self.write_payment_ticket(invoice, payment_id)

        self.app._run('Preparando ticket...', lambda: invoice_detail(service, invoice_id), ready)

    def write_payment_ticket(self, invoice, payment_id):
        payment = next((row for row in invoice['payments'] if row['pago_id'] == payment_id), None)
        if payment is None:
            return self.app._error('El pago ya no está disponible. Actualiza la factura.')
        self.write_printable(invoice, payment)

    def write_printable(self, invoice, payment=None):
        stem = f"ticket_pago_{payment['pago_id']}" if payment else f"factura_{invoice['factura_id']}"
        name = filedialog.asksaveasfilename(parent=self.winfo_toplevel(), title='Guardar comprobante',
                                            initialfile=stem + '.html', defaultextension='.html',
                                            filetypes=[('Página imprimible', '*.html')])
        if not name:
            return
        path = Path(name)
        try:
            path.write_text(printable(invoice, payment), encoding='utf-8')
            opened = webbrowser.open(path.resolve().as_uri())
        except OSError as error:
            return self.app._error(str(error))
        if opened:
            self.app.status.set('Comprobante guardado. Usa Ctrl+P en el navegador para imprimir.')
        else:
            messagebox.showinfo('Comprobante guardado', 'Abre el archivo guardado y usa Ctrl+P para imprimir.',
                                parent=self.winfo_toplevel())
