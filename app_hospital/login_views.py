"""Inicio de sesión local y configuración inicial del superusuario."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .user_accounts import validate_username, _validate_password
from .db import ServiceError
from .validators import validate_email
from .password_widgets import PasswordField


def show_login(app, service, on_success, bootstrap=False, on_cancel=None):
    window = tk.Toplevel(app)
    window.title("Crear superusuario" if bootstrap else "Entrar al hospital")
    window.geometry("640x640" if bootstrap else "540x420")
    window.minsize(600 if bootstrap else 500, 600 if bootstrap else 390)
    window.transient(app)
    window.grab_set()
    frame = ttk.Frame(window, padding=24)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    title = "Crear el primer superusuario" if bootstrap else "Iniciar sesión en el hospital"
    ttk.Label(frame, text=title, font=("Segoe UI", 16, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
    text = ("Elige a la persona responsable y una contraseña para la aplicación. Esta configuración inicial se hace una sola vez."
            if bootstrap else "Usa tu cuenta de la aplicación. La contraseña tiene entre 8 y 128 caracteres y es distinta de la conexión a MySQL.")
    ttk.Label(frame, text=text, wraplength=510).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 16))
    username = tk.StringVar(value="superadmin" if bootstrap else "")
    password = tk.StringVar()
    confirmation = tk.StringVar()
    person = tk.StringVar()
    email = tk.StringVar()
    message = tk.StringVar()
    people = {}
    row = 2
    person_picker = None
    controls = []
    if bootstrap:
        ttk.Label(frame, text="Persona responsable").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
        person_picker = ttk.Combobox(frame, textvariable=person, state="disabled", width=35)
        person_picker.grid(row=row, column=1, sticky="ew", pady=6)
        row += 1
        ttk.Label(frame, text="Correo electrónico *").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
        email_entry = ttk.Entry(frame, textvariable=email)
        email_entry.grid(row=row, column=1, sticky="ew", pady=6)
        controls.append(email_entry)
        row += 1
    ttk.Label(frame, text="Usuario").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
    user_entry = ttk.Entry(frame, textvariable=username)
    user_entry.grid(row=row, column=1, sticky="ew", pady=6)
    controls.append(user_entry)
    row += 1
    ttk.Label(frame, text="Contraseña").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
    password_field = PasswordField(frame, textvariable=password)
    password_field.grid(row=row, column=1, sticky="ew", pady=6)
    password_entry = password_field.entry
    controls.append(password_field)
    password_fields = {'password': password_field}
    row += 1
    if bootstrap:
        ttk.Label(frame, text="Confirmar contraseña").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
        confirm_field = PasswordField(frame, textvariable=confirmation)
        confirm_field.grid(row=row, column=1, sticky="ew", pady=6)
        confirm_entry = confirm_field.entry
        controls.append(confirm_field)
        password_fields['confirmation'] = confirm_field
        row += 1
        ttk.Label(frame, text="Entre 8 y 128 caracteres. El superusuario podrá registrar cuentas y asignar roles.", wraplength=510).grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
        row += 1
    ttk.Label(frame, textvariable=message, wraplength=510).grid(row=row, column=0, columnspan=2, sticky="w", pady=(12, 0))
    buttons = ttk.Frame(frame)
    buttons.grid(row=row + 1, column=0, columnspan=2, sticky="e", pady=(18, 0))

    def clear_passwords():
        password.set("")
        confirmation.set("")
        for field in password_fields.values():
            field.hide()

    def close():
        if app.busy:
            message.set("Espera a que termine la comprobación.")
            return
        clear_passwords()
        window.destroy()
        if on_cancel is not None:
            on_cancel()

    def set_busy(value):
        for control in controls:
            control.configure(state="disabled" if value else "normal")
        if person_picker is not None:
            person_picker.configure(state="disabled" if value else "readonly")
        submit_button.configure(state="disabled" if value or (bootstrap and not people) else "normal")
        cancel_button.configure(state="disabled" if value else "normal")

    def submit(_event=None):
        if app.busy:
            return
        try:
            name = validate_username(username.get())
            secret = _validate_password(password.get())
            if bootstrap and secret != confirmation.get():
                raise ValueError("Las contraseñas no coinciden.")
            if bootstrap and person.get() not in people:
                raise ValueError("Selecciona la persona responsable.")
            clean_email = validate_email(email.get()) if bootstrap else None
            if bootstrap and not clean_email:
                raise ValueError("Escribe el correo electrónico de la persona responsable, por ejemplo nombre@dominio.com.")
        except (ValueError, ServiceError) as error:
            message.set(str(error))
            return
        selected_person = people.get(person.get())
        set_busy(True)
        clear_passwords()
        message.set("Comprobando la cuenta…")

        def task():
            try:
                session = (service.bootstrap_superuser({"personal_id": selected_person, "username": name, "password": secret, "email": clean_email})
                           if bootstrap else service.login(name, secret))
                return True, session
            except ServiceError as error:
                return False, "locked" if str(error).startswith("Demasiados intentos.") else None
            except Exception:
                return False, None

        def ready(result):
            if not window.winfo_exists():
                return
            ok, session = result
            if ok:
                clear_passwords()
                window.destroy()
                on_success(session)
            else:
                set_busy(False)
                message.set("No se pudo crear el superusuario. Revisa los datos o vuelve a abrir la conexión."
                            if bootstrap else "Demasiados intentos. Espera un minuto antes de volver a iniciar sesión."
                            if session == "locked" else "No se pudo iniciar sesión. Revisa tu usuario y contraseña; la cuenta y su persona deben estar activas.")
                password_entry.focus_set()

        app._run("Configurando superusuario..." if bootstrap else "Verificando cuenta...", task, ready)

    cancel_button = ttk.Button(buttons, text="Cancelar", command=close)
    cancel_button.pack(side="right", padx=(8, 0))
    submit_button = ttk.Button(buttons, text="Crear superusuario" if bootstrap else "Entrar", command=submit, style="Accent.TButton")
    submit_button.pack(side="right")
    password_entry.bind("<Return>", submit)
    window.protocol("WM_DELETE_WINDOW", close)
    if bootstrap:
        set_busy(True)

        def load_options():
            try:
                return service.bootstrap_options()
            except Exception:
                return []

        def options_ready(options):
            if not window.winfo_exists():
                return
            for personal_id, label in options:
                people[str(label)] = personal_id
            person_picker.configure(values=list(people))
            if people:
                person.set(next(iter(people)))
                message.set("")
            else:
                message.set("No hay una persona disponible para configurar el superusuario. Revisa los datos del hospital.")
            set_busy(False)

        app._run("Preparando configuración inicial...", load_options, options_ready)
    user_entry.focus_set()
    window.username_var, window.password_var, window.confirmation_var = username, password, confirmation
    window.person_var, window.person_picker, window.message_var = person, person_picker, message
    window.email_var = email
    window.password_fields = password_fields
    window.submit, window.cancel = submit, close
    return window
