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


def record(key, title, description, table, denied="Tu perfil necesita permiso para registrar estos datos."):
    return Task(key, title, description, "register_record", (table,), permission="create", target=table,
                writes=True, denied=denied)


def operation(key, title, description, name):
    return Task(key, title, description, "goto_workflow", (name,), permission="workflow", target=name,
                writes=True, denied="Esta operación requiere un perfil de su área.")


TASK_AREAS = {
    "Pacientes": (
        Task("patients", "Ver pacientes", "Busca una persona y abre su expediente.", "goto_table", ("pacientes",)),
        Task("new_patient", "Registrar paciente", "Completa sus datos en un formulario.", "new_patient", permission="create", target="pacientes", writes=True,
             denied="Registrar pacientes requiere un perfil autorizado."),
        record("patient_contact", "Agregar contacto de emergencia", "Relaciona un contacto con un paciente.", "contactos_emergencia"),
        record("patient_insurance", "Agregar seguro a un paciente", "Elige al paciente y registra su póliza.", "polizas"),
    ),
    "Equipo médico": (
        Task("doctors", "Ver equipo médico", "Consulta nombres, cédulas y especialidades.", "open_administration"),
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
        record("new_study_order", "Solicitar estudio", "Relaciona el estudio con una consulta médica.", "ordenes_procedimiento"),
        record("new_study_result", "Registrar resultado", "Elige una orden y registra su resultado.", "resultados_procedimiento"),
        Task("study_catalog", "Consultar estudios disponibles", "Revisa los procedimientos del hospital.", "goto_table", ("procedimientos",)),
    ),
    "Enfermería": (
        Task("nursing_patients", "Ver pacientes internados", "Abre las estancias y sus expedientes.", "open_hospitalization", ("internados",)),
        Task("nursing_beds", "Consultar camas", "Revisa qué camas están disponibles u ocupadas.", "open_hospitalization", ("camas",)),
        operation("nursing_transfer", "Asignar o trasladar cama", "Elige una estancia y una cama disponible.", "asignar_camilla"),
        record("nursing_note", "Registrar nota de enfermería", "Elige la estancia y registra la observación.", "notas_enfermeria"),
    ),
    "Farmacia": (
        Task("stock", "Ver existencias", "Consulta los medicamentos y cantidades.", "goto_report", ("stock",)),
        record("new_medicine", "Registrar medicamento", "Agrega un medicamento al catálogo.", "medicamentos"),
        record("new_batch", "Registrar lote de medicamento", "Indica medicamento, proveedor y caducidad.", "lotes_medicamento"),
        operation("inventory", "Registrar entrada o ajuste", "Actualiza cantidades con su motivo.", "registrar_movimiento"),
        operation("dispense", "Entregar medicamento de receta", "Registra la entrega y descuenta existencias.", "dispensar"),
    ),
    "Cobros": (
        Task("balances", "Ver facturas y saldos", "Consulta importes, pagos y saldos pendientes.", "goto_report", ("saldos",)),
        record("new_invoice", "Crear factura", "Abre una factura para un paciente.", "facturas"),
        record("invoice_item", "Agregar concepto a una factura", "Añade lo que se cobrará en la factura.", "factura_detalle"),
        operation("issue_invoice", "Emitir factura", "Confirma la factura cuando tenga conceptos.", "emitir_factura"),
        operation("payment", "Registrar pago", "Elige la factura, importe y forma de pago.", "registrar_pago"),
    ),
    "Administración": (
        Task("users", "Administrar usuarios y roles", "Registra cuentas y gestiona sus permisos.", "open_users", permission="users", writes=True,
             denied="Las cuentas las administra el superusuario."),
        Task("departments", "Consultar departamentos", "Revisa las áreas del hospital y sus datos.", "goto_table", ("departamentos",)),
        Task("insurers", "Consultar aseguradoras", "Revisa las aseguradoras de los pacientes.", "goto_table", ("aseguradoras",)),
    ),
}

OTHER_RECORDS = Task("other_records", "Otros registros y catálogos", "Elige otro formulario para registrar datos.",
                     "choose_new_record", permission="create", writes=True,
                     denied="Tu perfil necesita permiso para agregar registros.")
ADVANCED_RECORDS = Task("advanced_records", "Consulta avanzada", "Consulta los registros por tipo.", "_advanced")


class TaskNavigationView(ttk.Frame):
    """Solo muestra las acciones del área seleccionada y nunca escribe datos."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.connected = self.busy = False
        self.area_var = tk.StringVar(value=next(iter(TASK_AREAS)))
        self.status_var = tk.StringVar()
        self.action_buttons = []
        self.buttons_by_id = {}
        self._task_widgets = []
        self._area = self.area_var.get()
        heading = ttk.Frame(self)
        heading.pack(fill="x", pady=(0, 7))
        ttk.Label(heading, text="¿Qué necesitas hacer?", font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 16))
        ttk.Label(heading, text="Área").pack(side="left", padx=(0, 7))
        self.area_picker = ttk.Combobox(heading, textvariable=self.area_var, values=list(TASK_AREAS), state="readonly", width=27)
        self.area_picker.pack(side="left", fill="x", expand=True)
        self.area_picker.bind("<<ComboboxSelected>>", self.select_area)
        self.task_frame = ttk.Frame(self)
        self.task_frame.pack(fill="x")
        for column in range(2):
            self.task_frame.columnconfigure(column, weight=1, uniform="task")
        footer = ttk.Frame(self)
        footer.pack(fill="x", pady=(8, 0))
        self.other_button = ttk.Button(footer, text=OTHER_RECORDS.title, command=lambda: self.invoke(OTHER_RECORDS.key))
        self.other_button.pack(side="left")
        self.advanced_button = ttk.Button(footer, text=ADVANCED_RECORDS.title, command=lambda: self.invoke(ADVANCED_RECORDS.key))
        self.advanced_button.pack(side="right")
        ttk.Label(self, textvariable=self.status_var, wraplength=940, font=("Segoe UI", 9)).pack(anchor="w", pady=(5, 0))
        self.reset()

    @property
    def tasks(self):
        return TASK_AREAS[self._area]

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
        self._task_widgets.clear()
        for index, task in enumerate(self.tasks):
            card = ttk.Frame(self.task_frame, padding=(9, 6), relief="solid", borderwidth=1)
            card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=(0, 8 if index % 2 == 0 else 0), pady=(0, 6))
            button = ttk.Button(card, text=task.title, command=lambda key=task.key: self.invoke(key))
            button.pack(fill="x")
            description = tk.StringVar()
            ttk.Label(card, textvariable=description, wraplength=400, font=("Segoe UI", 9), justify="left").pack(anchor="w", pady=(4, 0))
            self.action_buttons.append((button, task.writes))
            self.buttons_by_id[task.key] = button
            self._task_widgets.append((task, button, description))
        self.action_buttons.extend(((self.other_button, True), (self.advanced_button, False)))
        self.buttons_by_id.update({OTHER_RECORDS.key: self.other_button, ADVANCED_RECORDS.key: self.advanced_button})
        self._update_controls()

    def _update_controls(self):
        blocked = self.busy or self.app.busy
        self.area_picker.configure(state="disabled" if blocked else "readonly")
        for task, button, description in self._task_widgets:
            reason = self._reason(task)
            button.configure(state="disabled" if reason else "normal")
            description.set(task.description + ("\n" + reason if reason else ""))
        for task, button in ((OTHER_RECORDS, self.other_button), (ADVANCED_RECORDS, self.advanced_button)):
            button.configure(state="disabled" if self._reason(task) else "normal")
        self.status_var.set("Elige un área y una tarea. Los botones atenuados explican el permiso que falta."
                            if self.connected else "Inicia sesión y elige el área donde quieres trabajar.")

    def set_connected(self, connected):
        self.connected = bool(connected)
        self._update_controls()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self._update_controls()

    def reset(self):
        self._area = next(iter(TASK_AREAS))
        self.area_var.set(self._area)
        self._render()

    def load(self):
        self._update_controls()

    def select_area(self, _event=None):
        if self.busy or self.app.busy or self.area_var.get() not in TASK_AREAS:
            self.area_var.set(self._area)
            return
        self._area = self.area_var.get()
        self._render()

    def invoke(self, key):
        task = next((item for item in (*self.tasks, OTHER_RECORDS, ADVANCED_RECORDS) if item.key == key), None)
        if task is None:
            return
        reason = self._reason(task)
        if reason:
            self.status_var.set(reason)
            return
        if task.handler == "_advanced":
            return self.app.tabs.select(self.app.pages["Registros"])
        return getattr(self.app, task.handler)(*task.args, **dict(task.kwargs))
