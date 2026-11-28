"""Administración de demostración: altas guiadas y acceso al catálogo."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
import unicodedata

from .db import ServiceError
from .doctor_registration import DOCTOR_COLUMNS


def _writable_service(app):
    if app.busy:
        return None
    try:
        service = app._require_service()
        if app.read_only:
            raise ValueError("Tu conexión permite consultar. Para agregar registros necesitas una cuenta MySQL con permisos de escritura.")
        return service
    except (ValueError, ServiceError) as error:
        app._error(str(error))
        return None


class AdministrationView(ttk.Frame):
    def __init__(self, parent, app, grid_factory):
        super().__init__(parent)
        self.app = app
        self.connected = False
        self.busy = False
        self.offset = 0
        self.total = 0
        self.loaded = False
        self.search_var = tk.StringVar()
        self.state_var = tk.StringVar(value="Todos")
        self.mode_var = tk.StringVar()
        self.directory_title = tk.StringVar(value="Directorio médico")
        self.note_var = tk.StringVar()
        self.pagination_var = tk.StringVar()
        ttk.Label(self, text="Personal del hospital", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(self, textvariable=self.mode_var, wraplength=1040).pack(anchor="w", pady=(5, 4))
        ttk.Label(self, text="Agrega médicos, personal y catálogos desde aquí. Usuarios permite al superusuario administrar las cuentas y sus roles.",
                  wraplength=1040).pack(anchor="w", pady=(0, 12))
        shortcuts = ttk.Frame(self)
        shortcuts.pack(fill="x", pady=(0, 14))
        self.actions = []
        specs = (
            ("Ver médicos", self.search, False),
            ("Nuevo médico", lambda: show_doctor_form(app), True),
            ("Personal", lambda: self._open_table("personal"), False),
            ("Departamentos", lambda: self._open_table("departamentos"), False),
            ("Especialidades", lambda: self._open_table("especialidades"), False),
            ("Asignar especialidad", self.assign_specialty, True),
            ("Otros registros", lambda: show_record_chooser(app), True),
            ("Usuarios", lambda: app.open_users(), False),
        )
        for index, (label, command, writes) in enumerate(specs):
            column = index % 4
            shortcuts.columnconfigure(column, weight=1)
            button = ttk.Button(shortcuts, text=label, command=command,
                                style="Accent.TButton" if label == "Nuevo médico" else "TButton")
            button.grid(row=index // 4, column=column, sticky="ew", padx=(0, 8), pady=(0, 7))
            self.actions.append((button, writes))
        ttk.Label(self, textvariable=self.directory_title, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=(8, 8))
        ttk.Label(filters, text="Buscar nombre, cédula o especialidad").pack(side="left", padx=(0, 8))
        self.search_entry = ttk.Entry(filters, textvariable=self.search_var, width=28)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<Return>", lambda _event: self.search())
        self.state_picker = ttk.Combobox(filters, textvariable=self.state_var,
                                        values=("Todos", "Activos", "Inactivos"), state="readonly", width=12)
        self.state_picker.pack(side="left", padx=8)
        self.state_picker.bind("<<ComboboxSelected>>", lambda _event: self.search())
        self.search_button = ttk.Button(filters, text="Buscar", command=self.search)
        self.search_button.pack(side="left")
        self.clear_button = ttk.Button(filters, text="Limpiar", command=self.clear_filters)
        self.clear_button.pack(side="left", padx=(8, 0))
        ttk.Label(self, textvariable=self.note_var, wraplength=1040).pack(anchor="w", pady=(0, 8))
        self.grid = grid_factory(self)
        footer = ttk.Frame(self)
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.pagination_var).pack(side="left")
        self.export_button = ttk.Button(footer, text="Exportar página a CSV", command=lambda: app.export_grid(self.grid))
        self.export_button.pack(side="right")
        self.next_button = ttk.Button(footer, text="Siguiente", command=lambda: self._page(200))
        self.next_button.pack(side="right", padx=6)
        self.prev_button = ttk.Button(footer, text="Anterior", command=lambda: self._page(-200))
        self.prev_button.pack(side="right")
        self.grid.pack(fill="both", expand=True)
        self.reset()

    def _update_controls(self):
        available = self.connected and not self.busy
        for button, writes in self.actions:
            allowed = available and not (writes and self.app.read_only)
            if button.cget("text") == "Usuarios":
                allowed = allowed and not self.app.read_only and self.app.service is not None and self.app.service.can("users")
            button.configure(state="normal" if allowed else "disabled")
        self.search_entry.configure(state="normal" if available else "disabled")
        self.state_picker.configure(state="readonly" if available else "disabled")
        for button in (self.search_button, self.clear_button):
            button.configure(state="normal" if available else "disabled")
        self.export_button.configure(state="normal" if available and self.grid.rows else "disabled")
        self.prev_button.configure(state="normal" if available and self.offset > 0 else "disabled")
        self.next_button.configure(state="normal" if available and self.offset + len(self.grid.rows) < self.total else "disabled")
        self.mode_var.set("Solo consulta" if self.connected and self.app.read_only
                          else "" if self.connected else "Abre el hospital para consultar el directorio.")

    def set_connected(self, connected):
        self.connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self._update_controls()

    def reset(self):
        self.search_var.set("")
        self.state_var.set("Todos")
        self.offset = self.total = 0
        self.loaded = False
        self.grid.fill(list(DOCTOR_COLUMNS), [])
        self.directory_title.set("Directorio médico")
        self.note_var.set("Ver médicos muestra el directorio completo. Puedes buscar y elegir activos, inactivos o todos.")
        self.pagination_var.set("")
        self._update_controls()

    def search(self):
        self.offset = 0
        self.load()

    def clear_filters(self):
        self.search_var.set("")
        self.state_var.set("Todos")
        self.search()

    def _page(self, delta):
        if not self.busy and not self.app.busy:
            self.offset = max(0, self.offset + delta)
            self.load()

    def _open_table(self, name):
        if self.connected and not self.busy and not self.app.busy:
            self.app.goto_table(name)

    def assign_specialty(self):
        if _writable_service(self.app) is not None:
            self.app.goto_table("medico_especialidad", after_load=self.app.new_record)

    def load(self):
        if not self.connected or self.busy or self.app.busy:
            return
        try:
            service = self.app._require_service()
            settings = service.settings
            if self.state_var.get() not in ("Todos", "Activos", "Inactivos"):
                raise ValueError("Elige todos, activos o inactivos.")
            active = {"Todos": None, "Activos": 1, "Inactivos": 0}[self.state_var.get()]
            term, offset = self.search_var.get().strip(), self.offset
        except (ValueError, ServiceError) as error:
            return self.app._error(str(error))

        def ready(result):
            try:
                if self.app._require_service() is not service or service.settings != settings:
                    return
            except (ValueError, ServiceError):
                return
            self.grid.fill(result["columns"], result["rows"])
            self.grid.presentation = "medicos"
            widths = {"nombre_completo": 260, "cedula_profesional": 150,
                      "especialidades": 240, "departamento": 180, "activo": 95}
            self.grid.tree.configure(displaycolumns=tuple(name for name in widths if name in self.grid.columns))
            for name, width in widths.items():
                if name in self.grid.columns:
                    self.grid.tree.column(name, width=width, stretch=name == "nombre_completo")
            cell_value = getattr(self.grid, "cell_value", lambda column, row: str(row.get(column, "")))
            for index, row in enumerate(self.grid.rows):
                self.grid.tree.item(str(index), values=[str(cell_value(column, row))[:1500] for column in self.grid.columns])
            self.total = result["total"]
            self.directory_title.set(f"Directorio médico · {self.total} en la lista")
            self.loaded = True
            count = len(result["rows"])
            self.pagination_var.set(f"{offset + 1 if count else 0}–{offset + count} de {self.total} médicos · Hasta 200 por página")
            self.note_var.set("Directorio con nombres, cédulas, departamento y especialidades. Personal permite actualizar datos de contacto y estado."
                              if count else "No hay médicos para estos filtros. Pulsa Limpiar para ver todo el directorio."
                              + (" Nuevo médico permite registrar uno." if not self.app.read_only else ""))
            self._update_controls()

        self.app._run("Cargando directorio médico...",
                      lambda: service.doctor_directory(search=term, active=active, limit=200, offset=offset), ready)


_DOCTOR_LABELS = {
    "numero_empleado": "Número de empleado", "nombre": "Nombre(s)",
    "apellido_paterno": "Apellido paterno", "apellido_materno": "Apellido materno",
    "departamento_id": "Departamento", "telefono": "Teléfono", "email": "Correo electrónico",
    "fecha_contratacion": "Fecha de contratación", "cedula_profesional": "Cédula profesional",
    "especialidad_id": "Especialidad (opcional)",
}


def _doctor_fields(metadata):
    staff, doctors, specialties = metadata
    staff = {field["name"]: field for field in staff if field.get("editable_create")}
    order = ("numero_empleado", "nombre", "apellido_paterno", "apellido_materno", "departamento_id",
             "telefono", "email", "fecha_contratacion")
    fields = [dict(staff[name]) for name in order if name in staff]
    fields.append(dict(next(field for field in doctors if field["name"] == "cedula_profesional")))
    specialty = dict(next(field for field in specialties if field["name"] == "especialidad_id"))
    specialty.update(nullable=True, required=False, default=None)
    fields.append(specialty)
    for field in fields:
        field["label"] = _DOCTOR_LABELS.get(field["name"], field.get("label", field["name"]))
        field["required"] = not field.get("nullable", False) and field.get("default") is None
    return fields


def show_doctor_form(app):
    service = _writable_service(app)
    if service is None:
        return
    previous = getattr(app, "active_form_window", None)
    if previous is not None and previous.winfo_exists():
        previous.lift()
        previous.focus_set()
        return previous

    def ready(metadata):
        from .main import DataForm, ScrollFrame
        try:
            fields = _doctor_fields(metadata)
        except (KeyError, StopIteration):
            return app._error("No se encontraron los campos necesarios para registrar médicos. Revisa la estructura del hospital.")
        window = tk.Toplevel(app)
        window.title("Nuevo médico")
        window.geometry("940x740")
        window.minsize(760, 560)
        window.transient(app)
        window.grab_set()
        ttk.Label(window, text="Registrar médico", font=("Segoe UI", 17, "bold"), padding=(18, 12)).pack(anchor="w")
        ttk.Label(window, text="Completa sus datos y guarda el médico. Quedará activo para agendar citas. La especialidad es opcional y puedes asignar otras después.",
                  padding=(18, 0), wraplength=860).pack(anchor="w")
        scroll = ScrollFrame(window)
        scroll.pack(fill="both", expand=True, padx=16, pady=12)

        def options(field, search):
            reference = field["reference"]
            return service.reference_options(reference["table"], reference["column"], search=search)

        try:
            form = DataForm(scroll.body, fields, options)
            form.pack(fill="both", expand=True)
        except (ValueError, ServiceError):
            window.destroy()
            raise
        app.active_form = form
        app.active_form_window = window

        def close_form():
            if app.busy:
                messagebox.showinfo("Guardado en curso", "Espera a que termine el guardado antes de cerrar el formulario.", parent=window)
                return
            window.destroy()
            if getattr(app, "active_form_window", None) is window:
                app.active_form = app.active_form_window = None

        def save():
            current = _writable_service(app)
            if current is None:
                return
            if current is not service:
                return app._error("Cambió la conexión. Abre de nuevo el formulario del médico.")
            try:
                values = form.values()
            except ValueError as error:
                return messagebox.showerror("Revisa el formulario", str(error), parent=window)

            def saved(_result):
                close_form()
                app._counts_dirty = True
                if hasattr(app, "_invalidate_activity_choices"):
                    app._invalidate_activity_choices()
                app.status.set("Médico guardado. Ya está disponible para agendar citas.")
                view = getattr(app, "admin_view", None)
                if view is not None:
                    view.search_var.set(values.get("numero_empleado", ""))
                    view.state_var.set("Todos")
                    view.offset = 0
                    view.load()
                messagebox.showinfo("Médico guardado", "Se guardaron el médico y sus datos. Puedes encontrarlo en Administración y al agendar citas.", parent=app)

            app._run("Guardando médico...", lambda: service.create_doctor(values), saved)

        window.protocol("WM_DELETE_WINDOW", close_form)
        buttons = ttk.Frame(window, padding=16)
        buttons.pack(side="bottom", before=scroll, fill="x")
        ttk.Label(buttons, text="Los campos con * son obligatorios.").pack(side="left")
        ttk.Button(buttons, text="Cancelar", command=close_form).pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text="Guardar médico", style="Accent.TButton", command=save).pack(side="right")
        form.save, form.close = save, close_form
        return window

    app._run("Preparando alta de médico...",
             lambda: (service.columns("personal"), service.columns("medicos"), service.columns("medico_especialidad")), ready)


def _normalized(value):
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(char))


def show_record_chooser(app):
    if _writable_service(app) is None:
        return
    previous = getattr(app, "record_chooser_window", None)
    if previous is not None and previous.winfo_exists():
        previous.lift()
        previous.focus_set()
        return previous
    catalog = [table for table in app.catalog if table.get("can_create")]
    window = tk.Toplevel(app)
    window.title("Agregar otro registro")
    window.geometry("760x580")
    window.minsize(640, 470)
    window.transient(app)
    window.grab_set()
    app.record_chooser_window = window
    frame = ttk.Frame(window, padding=20)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="¿Qué quieres agregar?", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(frame, text="Elige el tipo de registro para abrir su formulario.").pack(anchor="w", pady=(6, 12))
    filters = ttk.Frame(frame)
    filters.pack(fill="x", pady=(0, 10))
    search = tk.StringVar()
    area = tk.StringVar(value="Todas las áreas")
    ttk.Label(filters, text="Buscar").pack(side="left", padx=(0, 7))
    entry = ttk.Entry(filters, textvariable=search)
    entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
    areas = ["Todas las áreas"] + sorted({table["module"] for table in catalog})
    ttk.Combobox(filters, textvariable=area, values=areas, state="readonly", width=23).pack(side="left")
    list_frame = ttk.Frame(frame)
    list_frame.pack(fill="both", expand=True)
    choices = tk.Listbox(list_frame, height=12, activestyle="dotbox", exportselection=False,
                         font=("Segoe UI", 11), relief="solid", borderwidth=1)
    scrollbar = ttk.Scrollbar(list_frame, command=choices.yview)
    choices.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    choices.pack(side="left", fill="both", expand=True)
    note = tk.StringVar()
    ttk.Label(frame, textvariable=note, wraplength=680).pack(anchor="w", pady=(10, 8))
    ttk.Label(frame, text="Citas, pagos y entregas se registran desde Operaciones.", wraplength=680).pack(anchor="w")
    footer = ttk.Frame(frame)
    footer.pack(fill="x", pady=(16, 0))
    filtered = []

    def selected_note(_event=None):
        selection = choices.curselection()
        note.set(filtered[selection[0]].get("note", "") if selection else "No hay registros para estos filtros.")

    def filter_choices(*_args):
        nonlocal filtered
        needle = _normalized(search.get().strip())
        filtered = sorted((table for table in catalog
                           if (area.get() == "Todas las áreas" or table["module"] == area.get())
                           and needle in _normalized(table["label"] + " " + table["module"])),
                          key=lambda table: (table["module"], table["label"]))
        choices.delete(0, "end")
        for table in filtered:
            choices.insert("end", table["label"] + " · " + table["module"])
        if filtered:
            choices.selection_set(0)
        open_button.configure(state="normal" if filtered else "disabled")
        selected_note()

    def open_form(_event=None):
        if _writable_service(app) is None:
            return
        selection = choices.curselection()
        if not selection:
            return
        name = filtered[selection[0]]["name"]
        window.destroy()
        if name == "medicos":
            show_doctor_form(app)
        else:
            app.goto_table(name, after_load=app.new_record)

    ttk.Button(footer, text="Cancelar", command=window.destroy).pack(side="right", padx=(8, 0))
    open_button = ttk.Button(footer, text="Abrir formulario", command=open_form, style="Accent.TButton")
    open_button.pack(side="right")
    choices.bind("<<ListboxSelect>>", selected_note)
    choices.bind("<Double-1>", open_form)
    choices.bind("<Return>", open_form)
    search.trace_add("write", filter_choices)
    area.trace_add("write", filter_choices)
    filter_choices()
    entry.focus_set()
    window.choices, window.search_var, window.area_var = choices, search, area
    window.open_form = open_form
    return window


def _user_service(app, report_error=True):
    if app.busy:
        return None
    try:
        service = app._require_service()
        if app.read_only or not service.can("users"):
            raise ValueError("Solo el superusuario puede administrar las cuentas del hospital.")
        return service
    except (ValueError, ServiceError) as error:
        if report_error:
            app._error(str(error))
        return None


class UserAccountsView(ttk.Frame):
    """Directorio sin hashes y formularios específicos para el superusuario."""
    def __init__(self, parent, app, grid_factory):
        super().__init__(parent)
        self.app = app
        self.connected = self.busy = self.loaded = False
        self.offset = self.total = 0
        self.search_var = tk.StringVar()
        self.state_var = tk.StringVar(value="Todos")
        self.note_var = tk.StringVar()
        self.pagination_var = tk.StringVar()
        ttk.Label(self, text="Usuarios de la aplicación", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(self, text="El superusuario registra cuentas, asigna roles y configura contraseñas. ADMINISTRACION es el rol de Superusuario.", wraplength=1000).pack(anchor="w", pady=(5, 12))
        filters = ttk.Frame(self)
        filters.pack(fill="x")
        ttk.Label(filters, text="Buscar usuario o persona").pack(side="left", padx=(0, 8))
        self.search_entry = ttk.Entry(filters, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<Return>", lambda _event: self.search())
        self.state_picker = ttk.Combobox(filters, textvariable=self.state_var, values=("Todos", "Activos", "Inactivos"), state="readonly", width=12)
        self.state_picker.pack(side="left", padx=8)
        self.state_picker.bind("<<ComboboxSelected>>", lambda _event: self.search())
        self.search_button = ttk.Button(filters, text="Buscar", command=self.search)
        self.search_button.pack(side="left")
        self.clear_button = ttk.Button(filters, text="Ver todo", command=self.clear_filters)
        self.clear_button.pack(side="left", padx=(8, 0))
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=10)
        self.new_button = ttk.Button(actions, text="Crear cuenta", style="Accent.TButton", command=lambda: show_user_form(app))
        self.new_button.pack(side="left")
        self.edit_button = ttk.Button(actions, text="Gestionar cuenta", command=self.manage_selected)
        self.edit_button.pack(side="left", padx=8)
        ttk.Label(self, textvariable=self.note_var, wraplength=1000).pack(anchor="w", pady=(0, 8))
        self.grid = grid_factory(self)
        self.grid.tree.bind("<<TreeviewSelect>>", lambda _event: self._update_controls())
        self.grid.tree.bind("<Double-1>", lambda _event: self.manage_selected())
        footer = ttk.Frame(self)
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.pagination_var).pack(side="left")
        self.export_button = ttk.Button(footer, text="Exportar página a CSV", command=lambda: app.export_grid(self.grid))
        self.export_button.pack(side="right")
        self.next_button = ttk.Button(footer, text="Siguiente", command=lambda: self.page(200))
        self.next_button.pack(side="right", padx=6)
        self.prev_button = ttk.Button(footer, text="Anterior", command=lambda: self.page(-200))
        self.prev_button.pack(side="right")
        self.grid.pack(fill="both", expand=True)
        self.reset()

    def _allowed(self):
        service = getattr(self.app, "service", None)
        return self.connected and not self.busy and not self.app.busy and not self.app.read_only and service is not None and service.can("users")

    def _update_controls(self):
        allowed = self._allowed()
        self.search_entry.configure(state="normal" if allowed else "disabled")
        self.state_picker.configure(state="readonly" if allowed else "disabled")
        for button in (self.search_button, self.clear_button, self.new_button):
            button.configure(state="normal" if allowed else "disabled")
        self.edit_button.configure(state="normal" if allowed and self.grid.selected() is not None else "disabled")
        self.export_button.configure(state="normal" if allowed and self.grid.rows else "disabled")
        self.prev_button.configure(state="normal" if allowed and self.offset > 0 else "disabled")
        self.next_button.configure(state="normal" if allowed and self.offset + len(self.grid.rows) < self.total else "disabled")

    def set_connected(self, connected):
        self.connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self._update_controls()

    def reset(self):
        from .user_accounts import USER_COLUMNS
        self.search_var.set("")
        self.state_var.set("Todos")
        self.offset = self.total = 0
        self.loaded = False
        self.grid.fill(list(USER_COLUMNS), [])
        self.note_var.set("Selecciona una cuenta para gestionar su estado, roles o contraseña. Cada persona tiene una cuenta.")
        self.pagination_var.set("")
        self._update_controls()

    def search(self):
        self.offset = 0
        self.load()

    def clear_filters(self):
        self.search_var.set("")
        self.state_var.set("Todos")
        self.search()

    def page(self, delta):
        if self._allowed():
            self.offset = max(0, self.offset + delta)
            self.load()

    def load(self):
        if not self._allowed():
            self.note_var.set("Solo el superusuario puede consultar y administrar las cuentas.")
            return
        service = _user_service(self.app, report_error=False)
        if service is None:
            return
        try:
            active = {"Todos": None, "Activos": 1, "Inactivos": 0}[self.state_var.get()]
        except KeyError:
            return self.app._error("Elige todos, activos o inactivos.")
        settings, term, offset = service.settings, self.search_var.get().strip(), self.offset

        def ready(result):
            try:
                if self.app._require_service() is not service or service.settings != settings or not service.can("users"):
                    return
            except (ServiceError, ValueError):
                return
            self.grid.fill(result["columns"], result["rows"])
            visible = ("nombre_usuario", "nombre_personal", "email", "roles", "activo")
            self.grid.tree.configure(displaycolumns=tuple(name for name in visible if name in self.grid.columns))
            for name, width in (("nombre_usuario", 150), ("nombre_personal", 220), ("email", 230), ("roles", 240), ("activo", 90)):
                if name in self.grid.columns:
                    self.grid.tree.column(name, width=width, stretch=name == "nombre_personal")
            if "email" in self.grid.columns:
                self.grid.tree.heading("email", text="Correo electrónico")
            for index, row in enumerate(self.grid.rows):
                values = [("Activo" if row.get(name) else "Inactivo") if name == "activo"
                          else str(row.get(name, "")).replace("ADMINISTRACION", "Superusuario") if name == "roles"
                          else str(row.get(name, "")) for name in self.grid.columns]
                self.grid.tree.item(str(index), values=values)
            self.total, self.loaded = result["total"], True
            count = len(result["rows"])
            self.pagination_var.set(f"{offset + 1 if count else 0}–{offset + count} de {self.total} cuentas")
            self.note_var.set("Selecciona una cuenta para gestionar su estado, roles o contraseña. El listado no incluye contraseñas."
                              if count else "No hay cuentas con estos filtros. Pulsa Ver todo o Nuevo usuario.")
            self._update_controls()

        self.app._run("Consultando cuentas...", lambda: service.user_directory(search=term, active=active, limit=200, offset=offset), ready)

    def manage_selected(self):
        if _user_service(self.app) is None:
            return
        row = self.grid.selected()
        if row is None:
            return self.app._error("Selecciona una cuenta para gestionarla.")
        show_user_form(self.app, row)


def show_user_form(app, row=None):
    service = _user_service(app)
    if service is None:
        return
    settings = service.settings
    previous = getattr(app, "active_form_window", None)
    if previous is not None and previous.winfo_exists():
        previous.lift()
        previous.focus_set()
        return previous

    def ready(options):
        if _user_service(app, report_error=False) is not service or service.settings != settings:
            return
        from .main import ScrollFrame
        from .user_accounts import validate_username, _validate_password
        from .validators import validate_email
        from .password_widgets import PasswordField
        window = tk.Toplevel(app)
        window.title("Gestionar cuenta" if row else "Crear cuenta")
        window.geometry("820x720")
        window.minsize(700, 560)
        window.transient(app)
        window.grab_set()
        ttk.Label(window, text="Gestionar cuenta" if row else "Registrar usuario", font=("Segoe UI", 17, "bold"), padding=(18, 12)).pack(anchor="w")
        ttk.Label(window, text="La cuenta permite entrar a esta aplicación. ADMINISTRACION corresponde al Superusuario.", wraplength=740, padding=(18, 0)).pack(anchor="w")
        scroll = ScrollFrame(window)
        scroll.pack(fill="both", expand=True, padx=16, pady=12)
        form = ttk.Frame(scroll.body, padding=16)
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)
        username = tk.StringVar(value=row["nombre_usuario"] if row else "")
        password, confirmation = tk.StringVar(), tk.StringVar()
        email = tk.StringVar(value=(row.get("email") or "") if row else "")
        personal = tk.StringVar(value=row.get("nombre_personal", "") if row else "")
        active = tk.BooleanVar(value=bool(row.get("activo", 1)) if row else True)
        staff_map = {str(label): personal_id for personal_id, label in options["personal"]}
        emails = options.get("emails", {})
        ttk.Label(form, text="Persona del hospital *").grid(row=0, column=0, sticky="w", padx=(0, 16), pady=8)
        if row:
            ttk.Entry(form, textvariable=personal, state="readonly").grid(row=0, column=1, sticky="ew", pady=8)
        else:
            staff_picker = ttk.Combobox(form, textvariable=personal, values=list(staff_map), state="readonly")
            staff_picker.grid(row=0, column=1, sticky="ew", pady=8)
            def selected_person(_event=None):
                email.set(emails.get(staff_map.get(personal.get())) or "")
            staff_picker.bind("<<ComboboxSelected>>", selected_person)
            ttk.Label(form, text="Se muestran personas activas que todavía no tienen una cuenta. Registra primero a la persona desde Personal si hace falta.", wraplength=620).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(form, text="Nombre de usuario *").grid(row=2, column=0, sticky="w", padx=(0, 16), pady=8)
        ttk.Entry(form, textvariable=username, state="readonly" if row else "normal").grid(row=2, column=1, sticky="ew", pady=8)
        ttk.Label(form, text="Correo electrónico *").grid(row=3, column=0, sticky="w", padx=(0, 16), pady=8)
        email_box = ttk.Frame(form); email_box.grid(row=3, column=1, sticky="ew", pady=8)
        email_box.columnconfigure(0, weight=1)
        email_entry = ttk.Entry(email_box, textvariable=email)
        email_entry.grid(row=0, column=0, sticky="ew")
        ttk.Label(email_box, text="Ejemplo: nombre@dominio.com", font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", pady=(3, 0))
        ttk.Label(form, text="Nueva contraseña" if row else "Contraseña *").grid(row=4, column=0, sticky="w", padx=(0, 16), pady=8)
        password_field = PasswordField(form, textvariable=password)
        password_field.grid(row=4, column=1, sticky="ew", pady=8)
        ttk.Label(form, text="Confirmar contraseña").grid(row=5, column=0, sticky="w", padx=(0, 16), pady=8)
        confirmation_field = PasswordField(form, textvariable=confirmation)
        confirmation_field.grid(row=5, column=1, sticky="ew", pady=8)
        ttk.Label(form, text="Entre 8 y 128 caracteres." + (" Deja ambos campos vacíos para conservarla." if row else ""), wraplength=620).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Checkbutton(form, text="Cuenta activa", variable=active).grid(row=7, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(form, text="Roles de la cuenta *", font=("Segoe UI", 11, "bold")).grid(row=8, column=0, columnspan=2, sticky="w")
        assigned = {int(value) for value in row.get("rol_ids", "").split(",") if value} if row else set()
        role_vars = {}
        for index, (role_id, name, description) in enumerate(options["roles"], start=9):
            variable = tk.BooleanVar(value=role_id in assigned)
            role_vars[role_id] = variable
            label = "Superusuario (ADMINISTRACION)" if name == "ADMINISTRACION" else name.replace("_", " ").capitalize()
            role_frame = ttk.Frame(form)
            role_frame.grid(row=index, column=0, columnspan=2, sticky="ew", pady=5)
            ttk.Checkbutton(role_frame, text=label, variable=variable).pack(anchor="w")
            ttk.Label(role_frame, text=description, wraplength=580).pack(anchor="w", padx=(24, 0))
        app.active_form, app.active_form_window = form, window

        def clear_passwords():
            password.set("")
            confirmation.set("")
            password_field.hide()
            confirmation_field.hide()

        def close_form():
            if app.busy:
                return
            clear_passwords()
            window.destroy()
            if getattr(app, "active_form_window", None) is window:
                app.active_form = app.active_form_window = None

        def save():
            if _user_service(app) is not service:
                return
            if service.settings != settings:
                return app._error("La conexión cambió. Abre de nuevo el formulario de la cuenta.")
            try:
                name = validate_username(username.get())
                selected_email = validate_email(email.get())
                if selected_email is None:
                    email_entry.focus_set()
                    raise ValueError("Escribe un correo electrónico, por ejemplo nombre@dominio.com.")
                selected_roles = [role_id for role_id, variable in role_vars.items() if variable.get()]
                if not selected_roles:
                    raise ValueError("Selecciona al menos un rol para la cuenta.")
                secret = password.get()
                if not row or secret or confirmation.get():
                    _validate_password(secret)
                    if secret != confirmation.get():
                        raise ValueError("Las contraseñas no coinciden.")
                else:
                    secret = None
                if not row and personal.get() not in staff_map:
                    raise ValueError("Selecciona a la persona del hospital.")
            except (ServiceError, ValueError) as error:
                return messagebox.showerror("Revisa la cuenta", str(error), parent=window)
            current_id = service.session.user_id if service.session is not None else None
            own_changed = bool(row and row["usuario_id"] == current_id and (secret is not None or set(selected_roles) != assigned))
            selected_active = int(active.get())
            values = {"personal_id": staff_map.get(personal.get()), "nombre_usuario": name,
                      "password": secret, "roles": selected_roles, "activo": selected_active, "email": selected_email}
            clear_passwords()

            def task():
                return (service.update_user_account(row["usuario_id"], selected_roles, selected_active, password=secret, email=selected_email)
                        if row else service.create_user_account(values))

            def saved(_result):
                values.pop("password", None)
                close_form()
                app._counts_dirty = True
                messagebox.showinfo("Cuenta guardada", "La cuenta y sus roles se guardaron." + (" Vuelve a iniciar sesión para continuar con tu cuenta actualizada." if own_changed else ""), parent=app)
                if own_changed and hasattr(app, "reauthenticate_user"):
                    app.reauthenticate_user()
                    return
                view = getattr(app, "user_view", None)
                if view is not None:
                    view.search_var.set(name)
                    view.state_var.set("Todos")
                    view.offset = 0
                    view.load()

            app._run("Guardando cuenta...", task, saved)

        window.protocol("WM_DELETE_WINDOW", close_form)
        buttons = ttk.Frame(window, padding=16)
        buttons.pack(side="bottom", before=scroll, fill="x")
        ttk.Button(buttons, text="Cancelar", command=close_form).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Guardar cuenta", command=save, style="Accent.TButton").pack(side="right")
        form.username_var, form.password_var, form.confirmation_var = username, password, confirmation
        form.password_fields = {'password': password_field, 'confirmation': confirmation_field}
        form.email_var, form.email_entry = email, email_entry
        if not row: form.personal_picker = staff_picker
        form.personal_var, form.active_var, form.role_vars = personal, active, role_vars
        form.staff_map, form.save, form.close = staff_map, save, close_form
        return window

    app._run("Preparando cuenta...", service.user_account_options, ready)
