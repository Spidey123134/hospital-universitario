"""Selector de relaciones: nombres visibles, búsqueda y selección de IDs reales.

El componente no conoce SQL. Un proveedor opcional recibe el texto de búsqueda
en un hilo de trabajo; únicamente el hilo de Tk actualiza la ventana.
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk
import unicodedata


def _normalized(value):
    return ' '.join(''.join(
        character for character in unicodedata.normalize('NFKD', str(value).casefold())
        if not unicodedata.combining(character)
    ).split())


def _valid_pairs(pairs):
    """Conserva el identificador y la etiqueta originales, sin deducir IDs."""
    if not isinstance(pairs, (list, tuple)):
        raise ValueError('El proveedor debe devolver una lista de opciones.')
    result, seen = [], set()
    for item in pairs:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        key, label = item
        if isinstance(key, bool) or not isinstance(key, (int, str)):
            continue
        if isinstance(key, int) and key <= 0:
            continue
        if isinstance(key, str) and not key.strip():
            continue
        if not isinstance(label, str) or not label.strip():
            continue
        identity = (type(key), key)
        if identity in seen:
            continue
        seen.add(identity)
        result.append((key, label))
    return result


class ReferencePicker(tk.Toplevel):
    def __init__(self, parent, title, pairs, on_select, loader=None):
        cleaned_pairs = _valid_pairs(pairs)
        if not callable(on_select):
            raise ValueError('La selección necesita un callback válido.')
        super().__init__(parent)
        self.title(title)
        self.geometry('800x520')
        self.minsize(560, 360)
        self.transient(parent.winfo_toplevel())
        self._on_select = on_select
        self._loader = loader if callable(loader) else None
        self._pairs = cleaned_pairs
        self._rows = {}
        self._closed = self._pending = self._delivered = False
        self._request_token = 0
        self._debounce_after = self._poll_after = None
        self._jobs = queue.Queue()
        self._previous_grab = self.grab_current()
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar()

        content = ttk.Frame(self, padding=16)
        content.pack(fill='both', expand=True)
        ttk.Label(content, text=title, font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(content, text='Escribe una parte del nombre, expediente o dato. Después elige una fila.',
                  wraplength=730).pack(anchor='w', pady=(5, 10))
        filters = ttk.Frame(content)
        filters.pack(fill='x')
        self.search_entry = ttk.Entry(filters, textvariable=self.search_var, width=35)
        self.search_entry.pack(side='left', fill='x', expand=True)
        self.search_button = ttk.Button(filters, text='Buscar', command=self.search_now)
        self.search_button.pack(side='left', padx=7)
        self.clear_button = ttk.Button(filters, text='Ver todas', command=lambda: self.search_var.set(''))
        self.clear_button.pack(side='left')
        self.search_entry.bind('<Return>', lambda _event: self.search_now())
        self.search_entry.bind('<KP_Enter>', lambda _event: self.search_now())
        self.search_entry.bind('<Down>', self._focus_results)
        ttk.Label(content, textvariable=self.status_var, wraplength=730).pack(anchor='w', pady=(9, 7))

        footer = ttk.Frame(content)
        footer.pack(side='bottom', fill='x', pady=(12, 0))
        self.cancel_button = ttk.Button(footer, text='Cancelar', command=self.destroy)
        self.cancel_button.pack(side='right')
        self.choose_button = ttk.Button(footer, text='Seleccionar registro', style='Accent.TButton',
                                        command=self.select_current)
        self.choose_button.pack(side='right', padx=(0, 8))
        table = ttk.Frame(content)
        table.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(table, columns=('registro',), show='headings', selectmode='browse')
        self.tree.heading('registro', text='Registro · nombre, expediente y datos relacionados')
        self.tree.column('registro', width=710, minwidth=300, stretch=True)
        vertical = ttk.Scrollbar(table, orient='vertical', command=self.tree.yview)
        horizontal = ttk.Scrollbar(table, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        self.tree.bind('<<TreeviewSelect>>', lambda _event: self._update_selection())
        self.tree.bind('<Double-1>', self._choose_clicked_row)
        self.tree.bind('<Return>', self._choose_with_key)
        self.tree.bind('<KP_Enter>', self._choose_with_key)
        self.tree.bind('<Up>', self._return_to_search)
        self.bind('<Escape>', self._cancel_event)
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self._search_trace = self.search_var.trace_add('write', self._search_changed)
        self._render()
        self._poll_after = self.after(80, self._poll_results)
        try:
            self.grab_set()
            self.search_entry.focus_set()
        except tk.TclError:
            # Hidden test parents and a closing parent need no modal grab.
            pass

    def _cancel_event(self, _event=None):
        self.destroy()
        return 'break'

    def _focus_results(self, _event=None):
        rows = self.tree.get_children()
        if rows and not self._pending:
            first = rows[0]
            self.tree.selection_set(first)
            self.tree.focus(first)
            self.tree.see(first)
            self.tree.focus_set()
        return 'break'

    def _return_to_search(self, _event=None):
        rows = self.tree.get_children()
        if rows and self.tree.focus() == rows[0]:
            self.search_entry.focus_set()
            return 'break'

    def _choose_with_key(self, _event=None):
        self.select_current()
        return 'break'

    def _choose_clicked_row(self, event):
        row = self.tree.identify_row(event.y)
        if row and self.tree.identify_region(event.x, event.y) == 'cell' and not self._pending:
            self.tree.selection_set(row)
            self.select_current()
        return 'break'

    def _update_selection(self):
        if self._closed:
            return
        selected = self.tree.selection()
        allowed = not self._pending and bool(selected) and selected[0] in self._rows
        self.choose_button.configure(state='normal' if allowed else 'disabled')

    def _render(self, error=False):
        if self._closed:
            return
        tokens = _normalized(self.search_var.get()).split()
        pairs = [(key, label) for key, label in self._pairs
                 if all(token in _normalized(str(key) + ' ' + label) for token in tokens)]
        self.tree.delete(*self.tree.get_children())
        self._rows.clear()
        for index, pair in enumerate(pairs):
            iid = str(index)
            self._rows[iid] = pair
            self.tree.insert('', 'end', iid=iid, values=(pair[1].replace(' | ', ' · '),))
        if self._pending:
            text = f'{len(pairs)} coincidencias en opciones cargadas. Buscando en el catálogo…'
        elif error:
            text = ('No se pudo actualizar el catálogo. Puedes elegir entre las opciones cargadas '
                    'o pulsar Buscar de nuevo.')
        elif not pairs:
            text = 'No hay coincidencias. Prueba otra parte del nombre o pulsa Ver todas.'
        else:
            text = f'{len(pairs)} opciones. Pulsa ↓ para ir a la lista y Enter para elegir, o selecciona una fila con el ratón.'
        if len(self._pairs) >= 500:
            text += ' La lista llega a 500 opciones; afina la búsqueda para encontrar otras coincidencias.'
        self.status_var.set(text)
        self._update_selection()

    def _cancel_debounce(self):
        if self._debounce_after is not None:
            try:
                self.after_cancel(self._debounce_after)
            except tk.TclError:
                pass
            self._debounce_after = None

    def _search_changed(self, *_args):
        if self._closed:
            return
        self._request_token += 1
        self._cancel_debounce()
        self._pending = self._loader is not None
        self._render()
        if self._loader is not None:
            token, term = self._request_token, self.search_var.get().strip()
            self._debounce_after = self.after(250, lambda: self._start_search(token, term))

    def search_now(self):
        if self._closed:
            return
        self._cancel_debounce()
        self._request_token += 1
        self._pending = self._loader is not None
        self._render()
        if self._loader is not None:
            self._start_search(self._request_token, self.search_var.get().strip())

    def _start_search(self, token, term):
        self._debounce_after = None
        if self._closed or token != self._request_token:
            return
        loader, jobs = self._loader, self._jobs

        def work():
            try:
                jobs.put((token, True, _valid_pairs(loader(term))))
            except Exception:
                # The provider's exception may contain connection details.
                jobs.put((token, False, None))

        threading.Thread(target=work, daemon=True).start()

    def _poll_results(self):
        self._poll_after = None
        if self._closed:
            return
        try:
            while True:
                token, success, pairs = self._jobs.get_nowait()
                if token != self._request_token:
                    continue
                self._pending = False
                if success:
                    self._pairs = pairs
                self._render(error=not success)
        except queue.Empty:
            pass
        self._poll_after = self.after(80, self._poll_results)

    def select_current(self):
        if self._closed or self._pending or self._delivered:
            return
        selection = self.tree.selection()
        pair = self._rows.get(selection[0]) if selection else None
        if pair is None:
            return
        self._delivered = True
        callback = self._on_select
        self.destroy()
        callback(*pair)

    def destroy(self):
        if self._closed:
            return
        self._closed = True
        self._request_token += 1
        self._cancel_debounce()
        if self._poll_after is not None:
            try:
                self.after_cancel(self._poll_after)
            except tk.TclError:
                pass
            self._poll_after = None
        try:
            self.search_var.trace_remove('write', self._search_trace)
            if self.grab_current() is self:
                self.grab_release()
        except tk.TclError:
            pass
        previous = self._previous_grab
        super().destroy()
        if previous is not None:
            try:
                if previous.winfo_exists():
                    previous.grab_set()
            except tk.TclError:
                pass


def show_reference_picker(parent, title, pairs, on_select, loader=None):
    """Devuelve una ventana; solo una selección explícita invoca on_select."""
    return ReferencePicker(parent, title, pairs, on_select, loader=loader)
