"""Campos de contraseña con visibilidad local y validación sin recortes."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

ACCOUNT_PASSWORD_MAX = 128


def _eye_image(master, crossed=False):
    """Icono propio pequeño: no depende de que una fuente incluya emojis."""
    image = tk.PhotoImage(master=master, width=20, height=16)
    ink = '#486173'
    for x in range(2, 18):
        edge = round(4 * (1 - ((x - 9.5) / 7.5) ** 2))
        for y in (7 - edge, 7 + edge):
            image.put(ink, (x, y))
    for x in range(8, 12):
        for y in range(5, 10):
            if (x - 9.5) ** 2 + (y - 7) ** 2 <= 4:
                image.put(ink, (x, y))
    if crossed:
        for x in range(3, 17):
            y = round(13 - (x - 3) * 11 / 13)
            image.put(ink, (x, y))
    return image


class PasswordField(ttk.Frame):
    """Entrada y botón accesible; cada instancia controla solo su campo.

    El máximo se aplica a tecleo y pegado mediante validación de Tk. Nunca
    trunca: un intento demasiado largo se rechaza entero. Los cambios por
    StringVar siguen llegando a la validación final del servicio. La clave
    técnica de MySQL utiliza max_length=None para no imponer el límite de las
    cuentas de la aplicación.
    """
    def __init__(self, master, *, textvariable=None, width=20,
                 max_length=ACCOUNT_PASSWORD_MAX, frame_style=None):
        super().__init__(master, **({'style': frame_style} if frame_style else {}))
        self.max_length = max_length
        self.variable = textvariable if textvariable is not None else tk.StringVar(master=self)
        self.visible = tk.BooleanVar(master=self, value=False)
        self.columnconfigure(0, weight=1)
        self.entry = ttk.Entry(self, textvariable=self.variable, show='*', width=width)
        if max_length is not None:
            validation = (self.register(self._valid_input), '%P', '%V')
            self.entry.configure(validate='key', validatecommand=validation,
                                 invalidcommand=self.bell)
        self.entry.grid(row=0, column=0, sticky='ew')
        self._open_eye = _eye_image(self)
        self._crossed_eye = _eye_image(self, crossed=True)
        self.toggle_button = ttk.Button(self, text='Mostrar', image=self._open_eye,
                                        compound='left', width=9, takefocus=True,
                                        command=self.toggle_visibility)
        self.toggle_button.grid(row=0, column=1, padx=(6, 0))
        self._visibility_trace = self.visible.trace_add('write', self._render_visibility)
        self.bind('<Destroy>', self._forget_trace, add='+')

    def _valid_input(self, proposed, reason):
        return reason != 'key' or self.max_length is None or len(proposed) <= self.max_length

    def _render_visibility(self, *_args):
        if not self.entry.winfo_exists():
            return
        showing = self.visible.get()
        self.entry.configure(show='' if showing else '*')
        self.toggle_button.configure(text='Ocultar' if showing else 'Mostrar',
                                     image=self._crossed_eye if showing else self._open_eye)

    def toggle_visibility(self):
        if self.entry.instate(('disabled',)):
            return
        self.visible.set(not self.visible.get())
        self.entry.focus_set()

    def hide(self):
        self.visible.set(False)

    def _forget_trace(self, event):
        if event.widget is self:
            self.visible.trace_remove('write', self._visibility_trace)

    def configure(self, cnf=None, **kwargs):
        # Los formularios existentes deshabilitan sus controles mientras guardan.
        # El botón acompaña al campo y nunca queda activo por separado.
        if cnf is None and not kwargs:
            return super().configure()
        if isinstance(cnf, str):
            return self.entry.configure('state') if cnf == 'state' else super().configure(cnf)
        if cnf is not None:
            kwargs = dict(cnf, **kwargs)
        state = kwargs.pop('state', None)
        if state is not None:
            self.entry.configure(state=state)
            self.toggle_button.configure(state=state)
            if state == 'disabled':
                self.hide()
        return super().configure(**kwargs) if kwargs else None

    config = configure
