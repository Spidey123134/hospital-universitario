"""Small Tkinter helpers for choosing dates and reading lists comfortably.

Only standard-library modules are used. These controls never connect to MySQL
and never write a value unless the person explicitly chooses a date.
"""
from __future__ import annotations

import calendar
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from numbers import Real
import re
import tkinter as tk
from tkinter import ttk


MONTHS = (
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
)
WEEKDAYS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")


def _initial_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return date.today()


def date_entry_value(current, selected, kind="date"):
    """Return an ISO field value, keeping an existing valid clock time.

    A newly chosen date fixes an invalid date without inventing a clock time
    from an invalid time. Datetime fields without a valid time use 09:00:00.
    """
    if kind not in ("date", "datetime", "timestamp"):
        raise ValueError("El calendario se usa con campos de fecha o fecha y hora.")
    if isinstance(selected, datetime):
        selected = selected.date()
    if not isinstance(selected, date):
        raise ValueError("Selecciona una fecha válida.")
    if kind == "date":
        return selected.isoformat()
    clock = time(9, 0)
    if isinstance(current, datetime):
        if current.tzinfo is None:
            clock = current.time().replace(microsecond=0)
    else:
        # Field validation in the application uses a local, timezone-free
        # date and time. An offset or arbitrary suffix is not silently kept.
        match = re.search(r"(?:^|[ T])(\d{2}:\d{2}(?::\d{2})?)$", str(current or "").strip())
        if match:
            try:
                clock = time.fromisoformat(match.group(1))
            except ValueError:
                pass
    return selected.isoformat() + " " + clock.strftime("%H:%M:%S")


class DatePickerDialog(tk.Toplevel):
    """A nonblocking calendar. ``on_select`` receives a ``datetime.date``."""

    def __init__(self, parent, initial, on_select, *, mark_day=None, mark_label="Día con registros"):
        if not callable(on_select):
            raise TypeError("on_select debe ser una función.")
        super().__init__(parent)
        self.withdraw()
        self.title("Elegir fecha")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self._on_select = on_select
        self._mark_day = mark_day
        self._closed = False
        self._previous_grab = self.grab_current()
        self.cursor_date = _initial_date(initial)
        self.year, self.month = self.cursor_date.year, self.cursor_date.month
        self.year_var = tk.StringVar(value=str(self.year))
        self.month_var = tk.StringVar(value=MONTHS[self.month - 1])
        self.error_var = tk.StringVar(value="Elige un día. Cancelar conserva el valor anterior.")
        self.day_buttons = {}
        self._calendar = calendar.Calendar(firstweekday=calendar.MONDAY)

        style = ttk.Style(self)
        style.configure("Calendar.TButton", padding=(5, 5))
        style.configure("Calendar.Selected.TButton", padding=(5, 5),
                        background="#155e75", foreground="white")
        style.map("Calendar.Selected.TButton", background=[("active", "#0f4b5e")],
                  foreground=[("active", "white")])

        shell = ttk.Frame(self, padding=16)
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="Selecciona la fecha", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        navigation = ttk.Frame(shell)
        navigation.pack(fill="x", pady=(12, 10))
        self.previous_button = ttk.Button(navigation, text="Anterior", command=lambda: self.change_month(-1))
        self.previous_button.grid(row=0, column=0, padx=(0, 8))
        self.month_picker = ttk.Combobox(navigation, values=MONTHS, textvariable=self.month_var,
                                        width=12, state="readonly")
        self.month_picker.grid(row=0, column=1, padx=(0, 6))
        self.month_picker.bind("<<ComboboxSelected>>", self._jump)
        self.year_picker = ttk.Spinbox(navigation, from_=1, to=9999, width=6,
                                       textvariable=self.year_var, command=self._jump)
        self.year_picker.grid(row=0, column=2, padx=(0, 8))
        self.year_picker.bind("<Return>", self._jump)
        self.year_picker.bind("<FocusOut>", self._jump)
        self.next_button = ttk.Button(navigation, text="Siguiente", command=lambda: self.change_month(1))
        self.next_button.grid(row=0, column=3)
        self.days = ttk.Frame(shell)
        self.days.pack(fill="x")
        for column, label in enumerate(WEEKDAYS):
            self.days.columnconfigure(column, weight=1, uniform="day")
            ttk.Label(self.days, text=label, anchor="center", font=("Segoe UI", 9, "bold")).grid(
                row=0, column=column, sticky="ew", pady=(0, 4))
        if mark_day is not None:
            ttk.Label(shell, text=f"• {mark_label}").pack(anchor="w", pady=(6, 0))
        ttk.Label(shell, textvariable=self.error_var, wraplength=405).pack(anchor="w", pady=(9, 12))
        actions = ttk.Frame(shell)
        actions.pack(fill="x")
        ttk.Button(actions, text="Hoy", command=lambda: self.choose(date.today())).pack(side="left")
        ttk.Button(actions, text="Cancelar", command=self.cancel).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _event: self.cancel())
        self._render()
        self.update_idletasks()
        owner = parent.winfo_toplevel()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        x = max(0, owner.winfo_rootx() + (owner.winfo_width() - width) // 2)
        y = max(0, owner.winfo_rooty() + (owner.winfo_height() - height) // 2)
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        self._activate_job = self.after_idle(self._activate)

    def _activate(self):
        self._activate_job = None
        if self._closed or not self.winfo_exists():
            return
        if self.winfo_viewable():
            self.grab_set()
            button = self.day_buttons.get(self.cursor_date)
            if button is not None:
                button.focus_set()

    def _jump(self, _event=None):
        if self._closed:
            return "break"
        try:
            year = int(self.year_var.get())
            month = MONTHS.index(self.month_var.get()) + 1
            self.set_month(year, month)
            self.error_var.set("Elige un día. Cancelar conserva el valor anterior.")
        except (ValueError, TypeError):
            self.error_var.set("Escribe un año entre 1 y 9999 y elige un mes.")
        return "break"

    def set_month(self, year, month):
        """Display a valid month; changing months does not select a date."""
        date(year, month, 1)
        day = min(self.cursor_date.day, calendar.monthrange(year, month)[1])
        self.year, self.month = year, month
        self.cursor_date = date(year, month, day)
        self.year_var.set(str(year))
        self.month_var.set(MONTHS[month - 1])
        self._render()

    def change_month(self, delta):
        absolute = (self.year - 1) * 12 + self.month - 1 + delta
        if not 0 <= absolute < 9999 * 12:
            return
        self.set_month(absolute // 12 + 1, absolute % 12 + 1)

    def _move_day(self, delta):
        try:
            next_date = self.cursor_date + timedelta(days=delta)
        except OverflowError:
            return "break"
        self.cursor_date = next_date
        self.set_month(next_date.year, next_date.month)
        self.day_buttons[next_date].focus_set()
        return "break"

    def _render(self):
        for child in self.days.winfo_children():
            if int(child.grid_info().get("row", 0)) > 0:
                child.destroy()
        self.day_buttons = {}
        weeks = self._calendar.monthdayscalendar(self.year, self.month)
        for row in range(6):
            for column in range(7):
                day = weeks[row][column] if row < len(weeks) else 0
                if not day:
                    ttk.Label(self.days, text="", width=4).grid(row=row+1, column=column, sticky="nsew", padx=2, pady=2)
                    continue
                value = date(self.year, self.month, day)
                chosen = value == self.cursor_date
                text = f"{day} •" if self._mark_day is not None and self._mark_day(value) else str(day)
                button = ttk.Button(self.days, text=text, width=4,
                    style="Calendar.Selected.TButton" if chosen else "Calendar.TButton",
                    command=lambda value=value: self.choose(value))
                button.grid(row=row+1, column=column, sticky="nsew", padx=2, pady=2)
                button.bind("<Return>", lambda _event, value=value: self.choose(value))
                button.bind("<KP_Enter>", lambda _event, value=value: self.choose(value))
                for event, delta in (("<Left>", -1), ("<Right>", 1), ("<Up>", -7), ("<Down>", 7)):
                    button.bind(event, lambda _event, delta=delta: self._move_day(delta))
                self.day_buttons[value] = button
                button.bind("<FocusIn>", lambda _event, value=value: self._focus_day(value))
        self.previous_button.configure(state="disabled" if (self.year, self.month) == (1, 1) else "normal")
        self.next_button.configure(state="disabled" if (self.year, self.month) == (9999, 12) else "normal")

    def _focus_day(self, value):
        # Tab may move focus to a different day before an arrow is pressed.
        # Keep keyboard navigation based on the focused day, not the initial
        # date, without rebuilding or destroying the focused button.
        self.cursor_date = value
        for day, button in self.day_buttons.items():
            button.configure(style="Calendar.Selected.TButton" if day == value else "Calendar.TButton")

    def _dismiss(self):
        if self._closed:
            return False
        self._closed = True
        if self._activate_job is not None:
            self.after_cancel(self._activate_job)
            self._activate_job = None
        if self.grab_current() is self:
            self.grab_release()
        previous = self._previous_grab
        self.destroy()
        if previous is not None:
            try:
                if previous.winfo_exists() and previous.winfo_viewable():
                    previous.grab_set()
            except tk.TclError:
                pass
        return True

    def choose(self, value):
        if isinstance(value, datetime):
            value = value.date()
        if not isinstance(value, date):
            raise ValueError("Selecciona una fecha válida.")
        if self._dismiss():
            self._on_select(value)

    def cancel(self):
        self._dismiss()


def pick_date(parent, initial, on_select, *, mark_day=None, mark_label="Día con registros"):
    """Open and immediately return a calendar; callback receives a date."""
    return DatePickerDialog(parent, initial, on_select, mark_day=mark_day, mark_label=mark_label)


def attach_date_picker(parent, entry, kind="date"):
    """Place a Calendar button next to an Entry in grid row 0, column 1."""
    if kind not in ("date", "datetime", "timestamp"):
        raise ValueError("Tipo de fecha no admitido.")
    def open_picker():
        if not entry.winfo_exists() or str(entry.cget("state")) in ("disabled", "readonly"):
            return
        current = entry.get()
        def selected(value):
            if entry.winfo_exists():
                entry.delete(0, "end")
                entry.insert(0, date_entry_value(current, value, kind))
                entry.focus_set()
        return pick_date(entry.winfo_toplevel(), current, selected)
    button = ttk.Button(parent, text="Calendario", command=open_picker)
    button.grid(row=0, column=1, padx=(8, 0), sticky="ns")
    entry.date_picker_button = button
    return button


def reference_label(key, text):
    """Show one identifier followed by its human-readable description."""
    identifier = "" if key is None else str(key).strip()
    label = "" if text is None else str(text).strip()
    if not identifier:
        return label
    prefix = re.compile(r"^" + re.escape(identifier) + r"\s*[·|]\s*")
    while True:
        reduced, count = prefix.subn("", label, count=1)
        if not count:
            break
        label = reduced.strip()
    if not label or label == identifier:
        return identifier
    return identifier + " · " + label


def _sort_value(value):
    if isinstance(value, bool):
        return 0, Decimal(int(value))
    if isinstance(value, (Decimal, Real)):
        try:
            number = value if isinstance(value, Decimal) else Decimal(str(value))
            if number.is_finite():
                return 0, number
        except (InvalidOperation, ValueError):
            pass
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return 1, (value.toordinal(), value.hour, value.minute, value.second, value.microsecond)
    if isinstance(value, date):
        return 1, (value.toordinal(), 0, 0, 0, 0)
    if isinstance(value, time):
        seconds = value.hour*3600 + value.minute*60 + value.second + value.microsecond/1_000_000
        if value.utcoffset() is not None:
            seconds -= value.utcoffset().total_seconds()
        return 2, seconds
    if isinstance(value, timedelta):
        return 3, value.total_seconds()
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return 4, str(value).casefold()


def sorted_rows(rows, column, descending=False):
    """Stably sort a visible page without changing its original dictionaries.

    Native numeric and date types keep their meaning. NULL/missing values stay
    at the bottom in both directions; equal values keep their previous order.
    """
    if not isinstance(column, str) or not column:
        raise ValueError("Elige una columna para ordenar.")
    copied = list(rows)
    if not all(isinstance(row, Mapping) for row in copied):
        raise TypeError("Cada fila debe ser un diccionario de columnas.")
    filled = [row for row in copied if row.get(column) is not None]
    empty = [row for row in copied if row.get(column) is None]
    return sorted(filled, key=lambda row: _sort_value(row[column]), reverse=bool(descending)) + empty
