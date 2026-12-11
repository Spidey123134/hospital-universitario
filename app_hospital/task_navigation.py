"""Inicio por tareas: un área y unas pocas acciones claras, sin consultas SQL."""
from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk


@dataclass(frozen=True)
class Task:
    key: str
    title: str
    description: str
    handler: str
    args: tuple = ()
    kwargs: tuple = ()
    permission: str = "read"
    target: str | None = None
    writes: bool = False
    denied: str = "Tu perfil necesita permiso para realizar esta tarea."

    def __post_init__(self):
        if self.permission != 'read' or self.target is not None:
            return
        target = {'open_administration': 'medicos', 'open_hospitalization': 'hospitalizaciones',
                  'open_agenda': 'citas', 'open_clinical_activity': 'consultas',
                  'open_patients': 'pacientes', 'open_billing': 'facturas'}.get(self.handler)
        if self.handler == 'goto_table' and self.args:
            target = self.args[0]
        elif self.handler == 'goto_report' and self.args:
            target = 'report:' + self.args[0]
        object.__setattr__(self, 'target', target)


def record(key, title, description, table, denied="Tu perfil necesita permiso para registrar estos datos."):
    return Task(key, title, description, "register_record", (table,), permission="create", target=table,
                writes=True, denied=denied)


def operation(key, title, description, name):
    return Task(key, title, description, "goto_workflow", (name,), permission="workflow", target=name,
                writes=True, denied="Esta operación requiere un perfil de su área.")


TASK_AREAS = {
    "Pacientes": (
        Task("patients", "Buscar paciente y abrir expediente", "Filtra por edad, diagnóstico, citas o pagos según tus permisos.", "open_patients"),
        Task("new_patient", "Registrar paciente", "Completa sus datos en un formulario.", "new_patient", permission="create", target="pacientes", writes=True,
             denied="Registrar pacientes requiere un perfil autorizado."),
        record("patient_contact", "Agregar contacto de emergencia", "Relaciona un contacto con un paciente.", "contactos_emergencia"),
        record("patient_insurance", "Agregar seguro a un paciente", "Elige al paciente y registra su póliza.", "polizas"),
    ),
    "Equipo médico": (
        Task("doctors", "Ver directorio completo de médicos", "Consulta nombres, cédulas y especialidades.", "open_administration"),
        Task("new_doctor", "Registrar médico", "Guarda sus datos y cédula en un solo paso.", "new_doctor", permission="doctor", writes=True,
             denied="El alta de médicos corresponde al superusuario."),
        record("new_staff", "Registrar personal", "Agrega a una persona del equipo del hospital.", "personal", "El alta de personal corresponde al superusuario."),
        record("doctor_specialty", "Asignar especialidad a un médico", "Elige al médico y una especialidad.", "medico_especialidad", "Las especialidades las asigna el superusuario."),
        Task("specialties", "Consultar especialidades", "Revisa las especialidades del hospital.", "goto_table", ("especialidades",)),
    ),
    "Hospitalización": (
        Task("inpatients", "Ver pacientes internados", "Consulta las estancias que siguen abiertas.", "open_hospitalization", ("internados",)),
        Task("discharges", "Ver próximas salidas", "Revisa el calendario y las fechas previstas.", "open_hospitalization", ("salidas",)),
        Task("beds", "Consultar camas", "Revisa disponibilidad y ocupación.", "open_hospitalization", ("camas",)),
        record("new_admission", "Registrar ingreso al hospital", "Relaciona el ingreso con su consulta médica.", "hospitalizaciones"),
        operation("bed_assignment", "Asignar o trasladar cama", "Elige una estancia y una cama disponible.", "asignar_camilla"),
        operation("discharge", "Dar alta a un paciente", "Cierra su estancia y libera su cama.", "alta_hospitalaria"),
    ),
    "Atención": (
        Task("appointments", "Ver todas las citas", "Abre la agenda completa con filtros opcionales.", "open_agenda", kwargs=(("clear", True),)),
        operation("new_appointment", "Agendar cita", "Elige paciente, médico, día y horario.", "agendar_cita"),
        Task("consultations", "Ver consultas médicas", "Consulta las atenciones que ya se registraron.", "open_clinical_activity"),
        record("new_consultation", "Registrar consulta médica", "Guarda una atención y sus datos clínicos.", "consultas"),
        record("new_prescription", "Registrar receta", "Relaciona una receta con su consulta.", "recetas"),
    ),
    "Estudios y laboratorio": (
        Task("study_orders", "Ver estudios solicitados", "Consulta las órdenes y su estado.", "goto_table", ("ordenes_procedimiento",)),
        record("new_study_order", "Agregar orden de estudio", "Relaciona el estudio con una consulta médica.", "ordenes_procedimiento"),
        record("new_study_result", "Registrar resultado", "Elige una orden y registra su resultado.", "resultados_procedimiento"),
        Task("study_results", "Ver resultados", "Consulta los informes de estudios registrados.", "goto_table", ("resultados_procedimiento",)),
        Task("study_catalog", "Catálogo de estudios", "Consulta los estudios disponibles en el hospital.", "goto_table", ("procedimientos",)),
        record("new_study", "Agregar estudio al catálogo", "Define el nombre y los datos de un estudio disponible.", "procedimientos"),
    ),
    "Enfermería": (
        Task("nursing_patients", "Ver pacientes internados", "Abre las estancias y sus expedientes.", "open_hospitalization", ("internados",)),
        Task("nursing_beds", "Consultar camas", "Revisa qué camas están disponibles u ocupadas.", "open_hospitalization", ("camas",)),
        operation("nursing_transfer", "Asignar o trasladar cama", "Elige una estancia y una cama disponible.", "asignar_camilla"),
        record("nursing_note", "Registrar nota de enfermería", "Elige la estancia y registra la observación.", "notas_enfermeria"),
    ),
    "Farmacia": (
        Task("stock", "Ver existencias", "Consulta los medicamentos y cantidades.", "goto_report", ("stock",)),
        Task("pharmacy_recipes", "Recetas y entregas", "Busca por paciente o medicamento, revisa las indicaciones y entrega lo pendiente.",
             "open_pharmacy", target="report:pendientes"),
        record("new_medicine", "Registrar medicamento", "Agrega un medicamento al catálogo.", "medicamentos"),
        record("new_batch", "Registrar lote de medicamento", "Indica medicamento, proveedor y caducidad.", "lotes_medicamento"),
        operation("inventory", "Registrar entrada o ajuste", "Actualiza cantidades con su motivo.", "registrar_movimiento"),
        operation("dispense", "Entregar medicamento de receta", "Registra la entrega y descuenta existencias.", "dispensar"),
    ),
    "Cobros": (
        Task("balances", "Facturas, cobros y tickets", "Abre las facturas del paciente y registra o consulta sus pagos.", "open_billing"),
    ),
    "Administración": (
        Task("doctor_directory", "Ver todos los médicos", "Abre el directorio con nombres, cédulas y especialidades.", "open_administration"),
        Task("create_account", "Crear cuenta", "Elige a la persona y define sus datos de acceso y sus roles.", "create_account", permission="users", writes=True,
             denied="Las cuentas las administra el superusuario."),
        Task("users", "Administrar usuarios y roles", "Busca una cuenta y cambia sus roles o su estado.", "open_users", permission="users", writes=True,
             denied="Las cuentas las administra el superusuario."),
        Task("audit_history", "Historial de cambios", "Consulta quién cambió un registro y qué datos se modificaron.",
             "open_audit_history", permission="admin", denied="El historial corresponde al superusuario."),
        Task("departments", "Consultar departamentos", "Revisa las áreas del hospital y sus datos.", "goto_table", ("departamentos",)),
        Task("insurers", "Consultar aseguradoras", "Revisa las aseguradoras de los pacientes.", "goto_table", ("aseguradoras",)),
    ),
}

ROLE_AREAS = {
    "ADMINISTRACION": ("Administración", *(area for area in TASK_AREAS if area != "Administración")),
    "RECEPCION": ("Pacientes", "Atención", "Hospitalización", "Cobros", "Equipo médico"),
    "MEDICO": ("Atención", "Pacientes", "Hospitalización", "Estudios y laboratorio", "Equipo médico"),
    "ENFERMERIA": ("Enfermería", "Hospitalización", "Pacientes", "Atención", "Estudios y laboratorio"),
    "LABORATORIO": ("Estudios y laboratorio",),
    "FARMACIA": ("Farmacia",),
}

OTHER_RECORDS = Task("other_records", "Agregar otro registro", "Elige otro formulario para registrar datos.",
                     "choose_new_record", permission="create", writes=True,
                     denied="Tu perfil necesita permiso para agregar registros.")
ADVANCED_RECORDS = Task("advanced_records", "Buscar en tablas", "Consulta los registros por tipo.", "_advanced")


class TaskNavigationView(ttk.Frame):
    """Ofrece accesos a las tareas del área y el perfil de la sesión."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.connected = self.busy = False
        self.area_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.action_buttons = []
        self.buttons_by_id = {}
        self._area = ""
        self._preferred_area = None
        self._visible_areas = {}
        self._visible_footer = ()
        heading = ttk.Frame(self)
        heading.pack(fill="x", pady=(0, 7))
        ttk.Label(heading, text="¿Qué necesitas hacer?", font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 16))
        ttk.Label(heading, text="Área").pack(side="left", padx=(0, 7))
        self.area_picker = ttk.Combobox(heading, textvariable=self.area_var, state="disabled", width=27)
        self.area_picker.pack(side="left", fill="x", expand=True)
        self.area_picker.bind("<<ComboboxSelected>>", self.select_area)
        self.task_frame = ttk.Frame(self)
        self.task_frame.pack(fill="x")
        for column in range(2):
            self.task_frame.columnconfigure(column, weight=1, uniform="task")
        footer = ttk.Frame(self)
        footer.pack(fill="x", pady=(8, 0))
        self.other_button = ttk.Button(footer, text=OTHER_RECORDS.title, command=lambda: self.invoke(OTHER_RECORDS.key))
        self.advanced_button = ttk.Button(footer, text=ADVANCED_RECORDS.title, command=lambda: self.invoke(ADVANCED_RECORDS.key))
        self._footer_buttons = ((OTHER_RECORDS, self.other_button, "left"),
                                (ADVANCED_RECORDS, self.advanced_button, "right"))
        ttk.Label(self, textvariable=self.status_var, wraplength=940, font=("Segoe UI", 9)).pack(anchor="w", pady=(5, 0))
        self.reset()

    @property
    def tasks(self):
        return self._visible_areas.get(self._area, ())

    @property
    def permitted_tasks(self):
        return dict(self._visible_areas)

    def _role_areas(self):
        session = getattr(getattr(self.app, "service", None), "session", None)
        roles = getattr(session, "roles", None)
        if not isinstance(roles, (tuple, list, set, frozenset)):
            return TASK_AREAS
        return dict.fromkeys(area for role, areas in ROLE_AREAS.items() if role in roles for area in areas)

    def _profile_allows(self, task):
        if task.handler == 'open_billing':
            return all(self.app._allowed('read', table) for table in ('pacientes', 'facturas', 'factura_detalle', 'pagos'))
        return (not task.writes or not self.app.read_only) and self.app._allowed(task.permission, task.target)

    def _sync_profile(self):
        visible = {}
        footer = ()
        if self.connected:
            for area in self._role_areas():
                tasks = tuple(task for task in TASK_AREAS[area] if self._profile_allows(task))
                if tasks:
                    visible[area] = tasks
            footer = tuple(task for task, _, _ in self._footer_buttons if self._profile_allows(task))
        area = self._area if self._preferred_area is None else self._preferred_area
        if area not in visible:
            area = next(iter(visible), "")
        if self.connected:
            self._preferred_area = None
        changed = (tuple(visible.items()) != tuple(self._visible_areas.items())
                   or footer != self._visible_footer or area != self._area)
        if changed:
            self._area, self._visible_areas, self._visible_footer = area, visible, footer
            self.area_picker.configure(values=tuple(visible))
            self.area_var.set(area)
            self._render()
        else:
            self._update_controls()

    def _reason(self, task):
        if not self.connected:
            return "Inicia sesión para usar esta tarea."
        if self.busy or self.app.busy:
            return "Espera a que termine la operación actual."
        if task.writes and self.app.read_only:
            return "La conexión actual permite consultar los datos."
        if not self.app._allowed(task.permission, task.target):
            return task.denied
        return ""

    def _render(self):
        for child in self.task_frame.winfo_children():
            child.destroy()
        self.action_buttons.clear()
        self.buttons_by_id.clear()
        for index, task in enumerate(self.tasks):
            card = ttk.Frame(self.task_frame, padding=(9, 6), relief="solid", borderwidth=1)
            card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=(0, 8 if index % 2 == 0 else 0), pady=(0, 6))
            button = ttk.Button(card, text=task.title, command=lambda key=task.key: self.invoke(key))
            button.pack(fill="x")
            ttk.Label(card, text=task.description, wraplength=400, font=("Segoe UI", 9), justify="left").pack(anchor="w", pady=(4, 0))
            self.action_buttons.append((button, task.writes))
            self.buttons_by_id[task.key] = button
        for task, button, side in self._footer_buttons:
            button.pack_forget()
            if task in self._visible_footer:
                button.pack(side=side)
                self.action_buttons.append((button, task.writes))
                self.buttons_by_id[task.key] = button
        self._update_controls()

    def _update_controls(self):
        blocked = self.busy or self.app.busy
        self.area_picker.configure(state="disabled" if blocked or not self._visible_areas else "readonly")
        for task in self.tasks:
            self.buttons_by_id[task.key].configure(state="disabled" if self._reason(task) else "normal")
        for task, button, _ in self._footer_buttons:
            button.configure(state="disabled" if self._reason(task) else "normal")
        if not self.connected:
            status = "Inicia sesión para ver las tareas de tu área."
        elif blocked:
            status = "Espera a que termine la operación actual."
        elif self.app.read_only:
            status = "Conexión de solo consulta."
        else:
            status = ""
        self.status_var.set(status)

    def set_connected(self, connected):
        self.connected = bool(connected)
        self._sync_profile()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self._update_controls()

    def reset(self, area=None):
        self._preferred_area = area or ""
        self._sync_profile()

    def load(self):
        self._sync_profile()

    def select_area(self, _event=None):
        if self.busy or self.app.busy or self.area_var.get() not in self._visible_areas:
            self.area_var.set(self._area)
            return
        self._area = self.area_var.get()
        self._render()

    def invoke(self, key):
        configured = TASK_AREAS.get(self._area, ())
        task = next((item for item in (*configured, OTHER_RECORDS, ADVANCED_RECORDS) if item.key == key), None)
        if task is None:
            return
        reason = self._reason(task)
        if reason:
            self.status_var.set(reason)
            return
        if task not in self.tasks and task not in self._visible_footer:
            return
        if task.handler == "_advanced":
            return self.app.tabs.select(self.app.pages["Registros"])
        return getattr(self.app, task.handler)(*task.args, **dict(task.kwargs))
