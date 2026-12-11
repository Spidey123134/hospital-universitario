"""Recorrido de exposición con foco visible y navegación manual."""

import sys
import tkinter as tk

from .help_targets import help_widget


# Cada paso señala un control real (o una ruta de atributos desde la ventana principal).
# "pestana" y "subpestana" indican qué pantalla mostrar antes de buscarlo.
PASOS = [
    dict(widget=None, titulo="Hospital Universitario",
         texto="Bienvenidos. Vamos a seguir el camino de un paciente, desde que lo buscamos hasta que vemos su atención y su pago.", posicion="centro"),
    dict(widget="connection_button", titulo="Conectar el hospital",
         texto="Aquí se abre la conexión con MySQL, el archivero digital. El aviso confirma si está conectado. Cada persona entra con su cuenta y ve lo que puede usar.", posicion="auto"),
    dict(widget="cards", pestana="Inicio", titulo="Inicio",
         texto="Estas tarjetas son como el tablero de recepción. Muestran cuántos pacientes, médicos y recetas hay. Debajo están los accesos rápidos y las copias de respaldo.", posicion="auto"),
    dict(widget="patient_search_view.search_entry.master.master", pestana="Pacientes", titulo="Buscar pacientes",
         texto="Combina filtros como en una lista de compras. Prueba cardiopatía, de 45 a 70 años, con pago y cita. Aparecen quienes cumplen todas las condiciones.", posicion="auto"),
    dict(widget="expediente", pestana="Pacientes", titulo="Ver expediente",
         texto="Es la carpeta del paciente. Por ejemplo, en Diagnósticos ves qué tiene y en Medicamentos recetados qué le indicó el médico. Cada tema abre su propia lista.", posicion="auto"),
    dict(widget="agenda_view.calendar_button.master", pestana="Agenda", titulo="Agenda de citas",
         texto="Elige una fecha como en una agenda de papel. Si alguien llama porque no puede venir, aquí está el botón para cambiar su cita o cancelarla.", posicion="auto"),
    dict(widget="clinical_view.search_entry.master", pestana="Consultas", subpestana="clinical_page", titulo="Consultas médicas",
         texto="Aquí buscas atenciones que ya se registraron. Por ejemplo, escribe un expediente para ver cuándo se atendió a esa persona y abrir el detalle.", posicion="auto"),
    dict(widget="report_picker.master", pestana="Consultas", subpestana="report_page", titulo="Informes",
         texto="Elige una pregunta del hospital y revisa la lista de respuestas. Puedes exportarla a CSV, un archivo que se puede abrir como hoja de cálculo.", posicion="auto"),
    dict(widget="farmacia", pestana="Inicio", titulo="Recetas y entregas",
         texto="Busca por paciente, expediente o medicamento. Usa # seguido del número para abrir una receta exacta. Ver receta reúne las indicaciones. Parciales muestra lo que todavía queda por entregar.", posicion="auto"),
    dict(widget="billing_view.new_button.master", pestana="Cobros", subpestana="line_page", titulo="Facturas y cobros",
         texto="Selecciona una factura para consultar sus conceptos y su saldo.", posicion="auto"),
    dict(widget="billing_view.ticket_button", pestana="Cobros", subpestana="payment_page", titulo="Historial y ticket",
         texto="Historial de pagos muestra cada abono. Selecciona el pago y pulsa Guardar y abrir ticket para obtener su comprobante.", posicion="auto"),
    dict(widget="hospitalization_view.calendar", pestana="Hospitalización", subpestana="upcoming_page", titulo="Hospitalización",
         texto="Aquí se organiza la estancia. Puedes ver internados, salidas previstas en el calendario y camas. Por ejemplo, revisa qué día se planea liberar una cama.", posicion="auto"),
    dict(widget="admin_view.search_entry.master", pestana="Administración", subpestana="admin_main_page", titulo="Directorio del hospital",
         texto="Es la lista del personal. Por ejemplo, busca una especialidad para encontrar a sus médicos. Desde aquí también se registran personas y se actualizan las listas del hospital.", posicion="auto"),
    dict(widget="user_view.new_button.master", pestana="Administración", subpestana="users_page", titulo="Usuarios y roles",
         texto="Un rol es un permiso de trabajo. Por ejemplo, el médico consulta a sus propios pacientes. El superusuario crea cuentas y decide qué funciones puede usar cada persona.", posicion="auto"),
    dict(widget="table_picker.master", pestana="Registros", titulo="Otros registros",
         texto="Elige un tipo de dato, por ejemplo medicamentos, y busca en la tabla. Si tu cuenta tiene permiso, puedes agregar, editar o eliminar un registro.", posicion="auto"),
    dict(widget="workflow_picker", pestana="Operaciones", titulo="Operaciones", si_sin_farmacia=True,
         texto="Elige una tarea, como agendar una cita. Aparece una hoja con campos para llenarla. Al guardar, Python envía los datos al archivero del hospital.", posicion="auto"),
    dict(widget="guide_help_button", pestana="Guía", titulo="Gracias",
         texto="Ya vimos cómo encontrar a una persona, revisar su atención y consultar su pago. Si necesitas repetir un paso, el botón de ayuda reúne las preguntas frecuentes.", posicion="auto"),
]

AZUL = "#123b65"
CLARO = "#f7fbff"
PULSO = ("#48c8ff", "#69d6ff", "#8be4ff", "#69d6ff")
MARGEN = 12
PUNTA = 12


def _caja(widget):
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    return x, y, x + widget.winfo_width(), y + widget.winfo_height()


def _limitar(value, minimum, maximum):
    return max(minimum, min(value, maximum))


def _colocar(limites, hueco, ancho, alto, preferencia):
    """Devuelve la posición y el lado libre más cercano al elemento."""
    l, t, r, b = limites
    centro = ((l+r-ancho)//2, (t+b-alto)//2, None)
    if not hueco or preferencia == "centro":
        return centro
    x0, y0, x1, y1 = hueco
    x = _limitar((x0+x1-ancho)//2, l+MARGEN, r-ancho-MARGEN)
    y = _limitar((y0+y1-alto)//2, t+MARGEN, b-alto-MARGEN)
    distancia = PUNTA + 6
    posibles = {
        "abajo": (x, y1+distancia, y1+distancia+alto <= b-MARGEN),
        "arriba": (x, y0-distancia-alto, y0-distancia-alto >= t+MARGEN),
        "izquierda": (x0-distancia-ancho, y, x0-distancia-ancho >= l+MARGEN),
        "derecha": (x1+distancia, y, x1+distancia+ancho <= r-MARGEN),
    }
    orden = dict.fromkeys((preferencia, *posibles))
    for lado in orden:
        if lado in posibles and posibles[lado][2]:
            return *posibles[lado][:2], lado
    # Si el elemento es grande, preservamos la mayor parte del recorte.
    espacio = {"abajo": b-y1, "arriba": y0-t, "izquierda": x0-l, "derecha": r-x1}
    lado = max(espacio, key=espacio.get)
    px, py, _ = posibles[lado]
    return (_limitar(px, l+MARGEN, r-ancho-MARGEN),
            _limitar(py, t+MARGEN, b-alto-MARGEN), lado)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _user = ctypes.WinDLL("user32", use_last_error=True)
    _gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    _user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    _user.GetAncestor.restype = wintypes.HWND
    _user.SetWindowRgn.argtypes = (wintypes.HWND, wintypes.HRGN, wintypes.BOOL)
    _user.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    _user.MonitorFromWindow.restype = wintypes.HANDLE

    class _Monitor(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    _user.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Monitor))
    _gdi.CreateRectRgn.argtypes = (ctypes.c_int,) * 4
    _gdi.CreateRoundRectRgn.argtypes = (ctypes.c_int,) * 6
    _gdi.CreateRectRgn.restype = _gdi.CreateRoundRectRgn.restype = wintypes.HRGN
    _gdi.CombineRgn.argtypes = (wintypes.HRGN, wintypes.HRGN, wintypes.HRGN, ctypes.c_int)
    _gdi.DeleteObject.argtypes = (wintypes.HANDLE,)

    def _handle(window):
        return _user.GetAncestor(window.winfo_id(), 2) or window.winfo_id()

    def _pantalla(app):
        info = _Monitor()
        info.size = ctypes.sizeof(info)
        monitor = _user.MonitorFromWindow(_handle(app), 2)
        if _user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            rect = info.monitor
            return rect.left, rect.top, rect.right, rect.bottom
        return 0, 0, app.winfo_screenwidth(), app.winfo_screenheight()

    def _recorte(window, exterior, interior=None, radio=0):
        """Windows transfiere el control de la región a la ventana al aplicarla."""
        region = (_gdi.CreateRoundRectRgn(*exterior, radio, radio)
                  if radio else _gdi.CreateRectRgn(*exterior))
        if interior:
            hole = _gdi.CreateRoundRectRgn(*interior, 14, 14)
            _gdi.CombineRgn(region, region, hole, 4)  # Resta el hueco.
            _gdi.DeleteObject(hole)
        if not _user.SetWindowRgn(_handle(window), region, True):
            _gdi.DeleteObject(region)

else:
    def _pantalla(app):
        return 0, 0, app.winfo_screenwidth(), app.winfo_screenheight()


class SpotlightTour:
    def __init__(self, app, header):
        self.app = app
        self.active = False
        self.button = tk.Button(header, text="🎓 Iniciar recorrido", font=("Segoe UI", 10, "bold"),
                                bg=AZUL, fg="white", activebackground="#205385", activeforeground="white",
                                relief="flat", padx=10, pady=4, command=self.start)
        self.button.pack(side="right", padx=(8, 0))
        self.preview = None
        self.run_number = 0

    def start(self, _event=None):
        if self.active or self.app.busy or self.app.grab_current() is not None:
            return "break"
        self.active = True
        self.run_number += 1
        self.previous_focus = self.app.focus_get()
        self.index = 0
        self.phase = 0
        self.paint_id = None
        self.pulse_id = None
        self.notebooks = {}
        self.scrolls = {}
        self.previous_area = None
        self.guard_tag = f"Spotlight{self.button.winfo_id()}_{self.run_number}"
        self.app.bind_class(self.guard_tag, "<<NotebookTabChanged>>", lambda event: "break")
        self.steps = [step for step in PASOS if self._available(step)]
        self.scrims = [self._window("#080f1b", .73) for _ in range(1 if sys.platform == "win32" else 4)]
        self.rings = [self._window(PULSO[0]) for _ in range(1 if sys.platform == "win32" else 4)]
        self.tip = self._window(CLARO)
        self._build_tip()
        self.arrow = self._window(CLARO)
        self.pointer = tk.Canvas(self.arrow, bg=CLARO, highlightthickness=0)
        self.pointer.pack(fill="both", expand=True)
        if sys.platform == "win32":
            self.pointer.configure(bg="#fd00fc")
            self.arrow.attributes("-transparentcolor", "#fd00fc")
        self.resize_id = self.app.bind("<Configure>", self._resized, add="+")
        self.unmap_id = self.app.bind("<Unmap>", self._unmap, add="+")
        self._step(0)
        self._pulse()
        return "break"

    def _window(self, color, alpha=1):
        window = tk.Toplevel(self.app)
        window.withdraw()
        window.overrideredirect(True)
        window.transient(self.app)
        window.configure(bg=color)
        window.attributes("-alpha", alpha)
        return window

    def _build_tip(self):
        box = tk.Frame(self.tip, bg=CLARO, padx=20, pady=12)
        box.pack(fill="both", expand=True)
        top = tk.Frame(box, bg=CLARO)
        top.pack(fill="x")
        self.counter = tk.Label(top, bg=CLARO, fg=AZUL, font=("Segoe UI", 17, "bold"), anchor="w")
        self.counter.pack(side="left")
        skip = self._control(top, "Saltar recorrido", self.close)
        skip.pack(side="right")
        self.progress = tk.Canvas(box, height=9, bg=CLARO, highlightthickness=0)
        self.progress.pack(fill="x", pady=(4, 7))
        self.title = tk.Label(box, bg=CLARO, fg="#10263d", font=("Segoe UI", 28, "bold"),
                              justify="left", anchor="w")
        self.title.pack(fill="x")
        self.body = tk.Label(box, bg=CLARO, fg="#10263d", font=("Segoe UI", 21), justify="left", anchor="w")
        self.body.pack(fill="x", pady=(3, 8))
        nav = tk.Frame(box, bg=CLARO)
        nav.pack(fill="x")
        self.back = self._control(nav, "← Anterior", lambda: self._step(-1))
        self.forward = self._control(nav, "Siguiente →", self._next, primary=True)
        self.forward.pack(side="right")
        for keys, action in ((("<Right>", "<Return>", "<KP_Enter>", "<space>"), self._next),
                             (("<Left>",), lambda: self._step(-1)),
                             (("<Escape>",), self.close), (("<F1>",), lambda: None)):
            for key in keys:
                # El enlace del widget se ejecuta antes que el de la clase Button.
                for child in (self.tip, self.back, self.forward, skip):
                    child.bind(key, lambda event, fn=action: (fn(), "break")[1])

    def _control(self, parent, label, command, primary=False):
        return tk.Button(parent, text=label, command=command, font=("Segoe UI", 16, "bold" if primary else "normal"),
                         bg=AZUL if primary else "#e3eef8", fg="white" if primary else AZUL,
                         activebackground="#285783" if primary else "#c9e3f7",
                         activeforeground="white" if primary else AZUL, relief="flat", padx=10, pady=5)

    def _resolve(self, path):
        obj = self.app
        for key in path.split("."):
            obj = getattr(obj, key)
        return obj

    def _tabs(self, step):
        page = step.get("pestana")
        if page is None:
            return []
        notebook = self.app.tabs
        pairs = [(notebook, self.app.pages[page])]
        sub = step.get("subpestana")
        if sub:
            prefix = {
                "Consultas": ("consultation_tabs", ""),
                "Administración": ("administration_tabs", ""),
                "Cobros": ("billing_view.detail_tabs", "billing_view."),
                "Hospitalización": ("hospitalization_view.tabs", "hospitalization_view."),
            }
            tabs, base = prefix[page]
            pairs.append((self._resolve(tabs), self._resolve(base + sub)))
        return pairs

    def _available(self, step):
        if step["widget"] == "farmacia" or step.get("si_sin_farmacia"):
            tasks = self.app.task_navigation.permitted_tasks.get("Farmacia", ())
            pharmacy = any(task.key == "pharmacy_recipes" for task in tasks)
            if (step["widget"] == "farmacia") != pharmacy:
                return False
        return all(tabs.tab(page, "state") == "normal" for tabs, page in self._tabs(step))

    def _next(self):
        if self.index == len(self.steps)-1:
            self.close()
        else:
            self._step(1)

    def _step(self, offset):
        if not self.active:
            return
        index = self.index + offset
        if not 0 <= index < len(self.steps):
            return
        self.index = index
        step = self.steps[index]
        path = step["widget"]
        if path != "farmacia":
            self._restore_area()
        self.target = None
        if self.preview is not None:
            self.preview.destroy()
            self.preview = None
        for tabs, page in self._tabs(step):
            if tabs not in self.notebooks:
                self.notebooks[tabs] = tabs.select(), tabs.bindtags()
                # Mostrar la pestaña sin recargar listas ni perder los filtros del usuario.
                tabs.bindtags((self.guard_tag, *tabs.bindtags()))
            tabs.select(page)
        text = step["texto"]
        if path == "expediente":
            self.target = self._preview_record()
        elif path == "farmacia":
            navigation = self.app.task_navigation
            self.previous_area = navigation.area_var.get()
            navigation.area_var.set("Farmacia")
            navigation.select_area()
            self.target = navigation.buttons_by_id.get("pharmacy_recipes")
            if (not self.app.read_only and self.app._allowed("workflow", "dispensar")
                    and self.app._allowed("read", "report:lotes")):
                text += " Al entregar, revisa el lote y la cantidad sugeridos."
                if self.app._can_open_billing() and self.app._allowed("create", "factura_detalle"):
                    text += " Puedes preparar el cobro con la cantidad entregada."
        elif path:
            self.target = self._resolve(path)
            if path == "cards" and not self.app._session_active():
                self.target = self.app.welcome_instructions
            elif path == "billing_view.new_button.master" and not self.app.read_only and self.app._allowed("create", "factura_detalle"):
                text += " Si está abierta, puedes agregar conceptos."
                if any(item["widget"] == "farmacia" for item in self.steps):
                    text += " Agregar medicamento de Farmacia conserva la cantidad. Revisa el precio antes de guardar."
            elif path == "billing_view.ticket_button" and not self.app.read_only and self.app._allowed("workflow", "registrar_pago"):
                text += " Registrar y sacar ticket prepara el comprobante del abono que acabas de guardar."
        self.counter.configure(text=f"Paso {index+1} de {len(self.steps)}")
        self.title.configure(text=step["titulo"])
        self.body.configure(text=text)
        self.forward.configure(text="Finalizar" if index == len(self.steps)-1 else "Siguiente →")
        if index:
            self.back.pack(side="left")
        else:
            self.back.pack_forget()
        self._queue_paint()

    def _restore_area(self):
        if self.previous_area is not None:
            navigation = self.app.task_navigation
            navigation.area_var.set(self.previous_area)
            navigation.select_area()
            self.previous_area = None

    def _preview_record(self):
        app = self.app
        fallback = help_widget(app, "patient_record")
        if not app._session_active() or not app._allowed("read", "patient_record"):
            return fallback
        from .main import GridTable
        from .patient_views import SECTION_LABELS, show_patient_record

        # La ventana es la de la aplicación. Su contenido proviene de este ejemplo en memoria.
        sections = {key: {"columns": [], "rows": [], "total": 0, "limit": 50, "truncated": False}
                    for key in SECTION_LABELS}
        sections["diagnosticos"].update(columns=["diagnostico"], rows=[{"diagnostico": "Cardiopatía"}], total=1)
        data = {"patient": {"nombre": "Paciente", "apellido_paterno": "de ejemplo",
                            "expediente_clinico": "Muestra de exposición", "activo": False},
                "sections": sections, "summary": {}}
        self.preview = show_patient_record(app, data, GridTable)
        l, t, r, b = _caja(app)
        self.preview.geometry(f"{min(880, r-l-48)}x{min(630, b-t-48)}+{l+24}+{t+24}")
        self.preview.select_section("diagnosticos")
        self.preview.protocol("WM_DELETE_WINDOW", self.close)
        self.preview.bind("<Configure>", self._resized, add="+")
        return self.preview.section_list

    def _resized(self, event):
        if event.widget is self.app or event.widget is self.preview:
            self._queue_paint()

    def _unmap(self, event):
        if event.widget is self.app:
            self.close()

    def _queue_paint(self):
        if self.active and self.paint_id is None:
            self.paint_id = self.app.after_idle(self._paint)

    def _make_visible(self, widget):
        control = widget
        while control is not None and control is not self.app:
            if isinstance(control, tk.Canvas) and control.cget("scrollregion"):
                bbox = control.bbox("all")
                if bbox and not control.winfo_rooty() <= widget.winfo_rooty() < control.winfo_rooty()+control.winfo_height():
                    self.scrolls.setdefault(control, control.yview()[0])
                    control.yview_moveto((control.canvasy(0) + widget.winfo_rooty() - control.winfo_rooty()) /
                                         max(1, bbox[3]-bbox[1]))
                    self.app.update_idletasks()
            control = control.master

    @staticmethod
    def _show(window, rect):
        x0, y0, x1, y1 = rect
        if x1 <= x0 or y1 <= y0:
            window.withdraw()
            return
        width, height = x1-x0, y1-y0
        if window.state() == "withdrawn":
            window.geometry(f"{width}x{height}+{x0}+{y0}")
            window.deiconify()
        window.lift()
        # El prefijo + usa coordenadas desde la izquierda, aun en otro monitor.
        window.geometry(f"{width}x{height}+{x0}+{y0}")
        window.update_idletasks()

    def _paint(self):
        self.paint_id = None
        if not self.active:
            return
        self.app.update_idletasks()
        root = _caja(self.app)
        sx, sy, sr, sb = _pantalla(self.app)
        x0, y0, x1, y1 = (max(root[0], sx), max(root[1], sy), min(root[2], sr), min(root[3], sb))
        if x1 <= x0 or y1 <= y0:
            return
        hole = None
        widget = self.target
        if widget is not None and widget.winfo_viewable():
            self._make_visible(widget)
            wx, wy, wr, wb = _caja(widget)
            visible = (max(x0, wx-5), max(y0, wy-5), min(x1, wr+5), min(y1, wb+5))
            if visible[2]-visible[0] > 9 and visible[3]-visible[1] > 9:
                hole = visible
        self._shade((x0, y0, x1, y1), hole)

        width = min(520, x1-x0-2*MARGEN)
        self.title.configure(wraplength=width-42)
        self.body.configure(wraplength=width-42)
        self.tip.update_idletasks()
        height = self.tip.winfo_reqheight()
        px, py, side = _colocar((x0, y0, x1, y1), hole, width, height,
                                self.steps[self.index]["posicion"])
        self._pointer(hole, px, py, width, height, side)
        self._show(self.tip, (px, py, px+width, py+height))
        self.tip.update_idletasks()
        self.progress.delete("all")
        span = max(1, self.progress.winfo_width() // len(self.steps))
        for i in range(len(self.steps)):
            color = AZUL if i <= self.index else "#c5d9eb"
            self.progress.create_rectangle(i*span, 1, (i+1)*span-3, 8, fill=color, outline="")
        if self.tip.grab_current() is not self.tip:
            self.tip.grab_set()
            self.forward.focus_set()

    def _shade(self, bounds, hole):
        x0, y0, x1, y1 = bounds
        if sys.platform == "win32":
            scrim, = self.scrims
            self._show(scrim, bounds)
            local = tuple(value-origin for value, origin in zip(hole, (x0, y0, x0, y0))) if hole else None
            _recorte(scrim, (0, 0, x1-x0, y1-y0), local)
            ring, = self.rings
            if hole:
                w, h = hole[2]-hole[0], hole[3]-hole[1]
                self._show(ring, hole)
                _recorte(ring, (0, 0, w, h), (4, 4, w-4, h-4), radio=18)
            else:
                ring.withdraw()
            return
        if hole is None:
            self._show(self.scrims[0], bounds)
            for window in self.scrims[1:] + self.rings:
                window.withdraw()
            return
        l, t, r, b = hole
        strips = ((x0, y0, x1, t), (x0, b, x1, y1), (x0, t, l, b), (r, t, x1, b))
        borders = ((l, t, r, t+4), (l, b-4, r, b), (l, t, l+4, b), (r-4, t, r, b))
        for window, rect in zip(self.scrims+self.rings, strips+borders):
            self._show(window, rect)

    def _pointer(self, hole, x, y, w, h, side):
        if not side:
            self.arrow.withdraw()
            return
        if side in ("arriba", "abajo"):
            px = _limitar((hole[0]+hole[2])//2-PUNTA, x+12, x+w-36)
            py = y-PUNTA+1 if side == "abajo" else y+h-1
            rect = (px, py, px+2*PUNTA, py+PUNTA)
            points = (0, PUNTA, PUNTA, 0, 2*PUNTA, PUNTA) if side == "abajo" else (0, 0, PUNTA, PUNTA, 2*PUNTA, 0)
        else:
            py = _limitar((hole[1]+hole[3])//2-PUNTA, y+12, y+h-36)
            px = x-PUNTA+1 if side == "derecha" else x+w-1
            rect = (px, py, px+PUNTA, py+2*PUNTA)
            points = (PUNTA, 0, 0, PUNTA, PUNTA, 2*PUNTA) if side == "derecha" else (0, 0, PUNTA, PUNTA, 0, 2*PUNTA)
        self.pointer.delete("all")
        self.pointer.create_polygon(*points, fill=CLARO)
        self._show(self.arrow, rect)

    def _pulse(self):
        for window in self.rings:
            window.configure(bg=PULSO[self.phase])
        self.phase = (self.phase+1) % len(PULSO)
        self.pulse_id = self.app.after(180, self._pulse)

    def close(self):
        if not self.active:
            return
        self.active = False
        for event_id in (self.paint_id, self.pulse_id):
            if event_id is not None:
                self.app.after_cancel(event_id)
        self.paint_id = self.pulse_id = None
        self.app.unbind("<Configure>", self.resize_id)
        self.app.unbind("<Unmap>", self.unmap_id)
        self.tip.grab_release()
        for window in (*self.scrims, *self.rings, self.arrow, self.tip):
            window.destroy()
        if self.preview is not None:
            self.preview.destroy()
            self.preview = None
        self._restore_area()
        for canvas, pos in self.scrolls.items():
            if canvas.winfo_exists():
                canvas.yview_moveto(pos)
        for tabs, (page, _tags) in reversed(list(self.notebooks.items())):
            if tabs.winfo_exists() and page:
                tabs.select(page)
        saved = self.notebooks
        tag = self.guard_tag

        def restore_bindings():
            for tabs, (_page, tags) in saved.items():
                if tabs.winfo_exists() and tag in tabs.bindtags():
                    tabs.bindtags(tags)
            self.app.unbind_class(tag, "<<NotebookTabChanged>>")

        # Deja pasar el evento de restauración antes de devolver los enlaces originales.
        self.app.after_idle(restore_bindings)
        if self.previous_focus is not None and self.previous_focus.winfo_exists():
            self.previous_focus.focus_set()
