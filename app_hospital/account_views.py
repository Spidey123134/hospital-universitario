"""Cambio de contraseña de la cuenta conectada, disponible para cada rol."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox

from .db import ServiceError
from .user_accounts import _validate_password
from .password_widgets import PasswordField


def show_change_password(app):
    try:
        service = app._require_service()
        if app.busy:
            return
        if service.session is None:
            raise ValueError("Inicia sesión para cambiar tu contraseña.")
        if app.read_only:
            raise ValueError("Esta conexión permite consultar. Para cambiar tu contraseña necesitas una conexión con permisos de escritura.")
    except (ValueError, ServiceError) as error:
        return app._error(str(error))
    settings, session = service.settings, service.session
    previous = getattr(app, 'active_form_window', None)
    if previous is not None and previous.winfo_exists():
        previous.lift(); previous.focus_set()
        if previous is not getattr(app, 'change_password_window', None):
            messagebox.showinfo('Formulario abierto', 'Guarda o cierra el formulario actual antes de cambiar tu contraseña.', parent=previous)
        return previous

    window = tk.Toplevel(app)
    window.title('Cambiar mi contraseña')
    window.geometry('650x500'); window.minsize(560, 450)
    window.transient(app); window.grab_set()
    app.change_password_window = window
    ttk.Label(window, text='Cambiar mi contraseña', font=('Segoe UI', 17, 'bold'), padding=(20, 14)).pack(anchor='w')
    username = getattr(service.session, 'username', '')
    if not isinstance(username, str): username = ''
    ttk.Label(window, text='Cuenta: ' + username, padding=(20, 0), wraplength=500).pack(anchor='w')
    footer = ttk.Frame(window, padding=(20, 14)); footer.pack(side='bottom', fill='x')
    form = ttk.Frame(window, padding=(20, 12)); form.pack(fill='both', expand=True)
    form.columnconfigure(1, weight=1)
    current, new, confirmation = tk.StringVar(), tk.StringVar(), tk.StringVar()
    message = tk.StringVar()
    entries = []
    password_fields = []
    for index, (label, variable) in enumerate((('Contraseña actual', current), ('Nueva contraseña', new), ('Repetir nueva contraseña', confirmation))):
        ttk.Label(form, text=label).grid(row=index, column=0, sticky='w', padx=(0, 14), pady=8)
        field = PasswordField(form, textvariable=variable, width=26)
        field.grid(row=index, column=1, sticky='ew', pady=8)
        entries.append(field.entry)
        password_fields.append(field)
    ttk.Label(form, text='La nueva contraseña debe tener entre 8 y 128 caracteres y ser diferente de la actual.', wraplength=500).grid(row=4, column=0, columnspan=2, sticky='w', pady=(5, 8))
    ttk.Label(form, textvariable=message, wraplength=500).grid(row=5, column=0, columnspan=2, sticky='w')
    app.active_form, app.active_form_window = form, window
    form.controls = dict(zip(('current_password', 'new_password', 'confirmation'), entries))

    def clear():
        for variable in (current, new, confirmation):
            try: variable.set('')
            except tk.TclError: pass
        for field in password_fields:
            try: field.hide()
            except tk.TclError: pass

    def detach(_event=None):
        if _event is not None and _event.widget is not window: return
        clear()
        if getattr(app, 'active_form_window', None) is window:
            app.active_form = app.active_form_window = None
        if getattr(app, 'change_password_window', None) is window:
            app.change_password_window = None

    def close():
        if app.busy:
            message.set('Espera a que termine el cambio de contraseña.'); return
        detach(); window.destroy()

    def save(_event=None):
        if app.busy: return
        try:
            if app._require_service() is not service:
                raise ValueError('La conexión cambió. Abre de nuevo el cambio de contraseña.')
            if service.settings != settings or service.session != session:
                raise ValueError('La sesión cambió. Abre de nuevo el cambio de contraseña.')
            if app.read_only: raise ValueError('La conexión actual permite consultar; no se puede guardar la contraseña.')
            old_secret, new_secret = current.get(), _validate_password(new.get())
            if not old_secret: raise ValueError('Escribe tu contraseña actual.')
            if new_secret != confirmation.get(): raise ValueError('Las contraseñas nuevas no coinciden.')
            if old_secret == new_secret: raise ValueError('La nueva contraseña debe ser diferente de la actual.')
        except (ValueError, ServiceError) as error:
            message.set(str(error)); return
        clear(); message.set('Guardando tu nueva contraseña…')
        def task():
            try:
                service.change_own_password(old_secret, new_secret)
                return True, None
            except (ValueError, ServiceError) as error:
                return False, str(error)
        def ready(result):
            if not window.winfo_exists() or app.service is not service: return
            ok, detail = result
            clear()
            if not ok:
                if service.session is None:
                    close(); return app._error(detail)
                message.set(detail); entries[0].focus_set(); return
            close()
            messagebox.showinfo('Contraseña actualizada', 'Tu contraseña se actualizó. Entra nuevamente con la nueva contraseña.', parent=app)
            app.reauthenticate_user()
        app._run('Actualizando tu contraseña...', task, ready)

    cancel_button = ttk.Button(footer, text='Cancelar', command=close); cancel_button.pack(side='right', padx=(8, 0))
    save_button = ttk.Button(footer, text='Guardar contraseña', style='Accent.TButton', command=save); save_button.pack(side='right')
    window.protocol('WM_DELETE_WINDOW', close)
    window.bind('<Destroy>', detach)
    entries[-1].bind('<Return>', save)
    entries[0].focus_set()
    form.current_var, form.new_var, form.confirmation_var = current, new, confirmation
    form.message_var = message
    form.password_fields = dict(zip(('current_password', 'new_password', 'confirmation'), password_fields))
    form.save, form.close = save, close
    form.save_button, form.cancel_button = save_button, cancel_button
    return window
