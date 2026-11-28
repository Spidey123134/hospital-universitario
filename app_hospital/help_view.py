"""Guía de pantalla y preguntas frecuentes de la aplicación."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
import unicodedata

from .help_content import FAQ, SCREEN_GUIDES
from .help_example import EXAMPLE_INTRO, EXAMPLE_STEPS, EXAMPLE_TITLE


def _search_text(text):
    decomposed = unicodedata.normalize('NFD', text.casefold())
    return ''.join(char for char in decomposed if not unicodedata.combining(char))


def _readable_text(parent):
    frame = ttk.Frame(parent)
    frame.pack(fill='both', expand=True)
    widget = tk.Text(
        frame, wrap='word', width=1, height=1, padx=12, pady=10,
        font=('Segoe UI', 11), relief='flat', borderwidth=1,
        highlightthickness=1, highlightbackground='#BCCBD4', highlightcolor='#266080',
        background='white', foreground='#19364A', state='disabled',
    )
    scrollbar = ttk.Scrollbar(frame, orient='vertical', command=widget.yview)
    widget.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side='right', fill='y')
    widget.pack(side='left', fill='both', expand=True)
    return widget


def _set_text(widget, text):
    widget.configure(state='normal')
    widget.delete('1.0', 'end')
    widget.insert('1.0', text)
    widget.configure(state='disabled')
    widget.see('1.0')


class HelpWindow(tk.Toplevel):
    """Ayuda no modal que se actualiza cuando cambia la pantalla principal."""

    def __init__(self, parent, *, screen, allows, open_destination, point,
                 run_example=None, has_example=None):
        super().__init__(parent)
        self.title('Ayuda del hospital')
        self.transient(parent)
        self.geometry('740x550')
        self.minsize(585, 435)
        self._allows = allows
        self._open_destination = open_destination
        self._point = point
        self._run_example = run_example
        self._has_example = has_example
        self._screen = None
        self._steps = ()
        self._step_index = 0
        self._example_index = 0
        self._example_access = None
        self._questions = ()

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill='both', expand=True)
        header = ttk.Frame(frame)
        header.pack(fill='x', pady=(0, 10))
        symbol = tk.Canvas(header, width=36, height=36, background='#fff', highlightthickness=0)
        symbol.create_oval(1, 1, 35, 35, fill='#08717E', outline='')
        symbol.create_text(18, 18, text='?', fill='white', font=('Segoe UI', 16, 'bold'))
        symbol.pack(side='left', padx=(0, 8))
        ttk.Label(header, text='Ayuda del hospital', font=('Segoe UI', 17, 'bold')).pack(side='left')
        self.close_button = ttk.Button(header, text='Cerrar', command=self.destroy)
        self.close_button.pack(side='right')

        self.tabs = ttk.Notebook(frame)
        self.tabs.pack(fill='both', expand=True)
        self.guide_page = ttk.Frame(self.tabs, padding=12)
        self.example_page = ttk.Frame(self.tabs, padding=12)
        self.faq_page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.guide_page, text='Esta pantalla')
        self.tabs.add(self.example_page, text='Ejemplo guiado')
        self.tabs.add(self.faq_page, text='Preguntas frecuentes')
        self._build_guide()
        self._build_example()
        self._build_faq()

        self.feedback = tk.StringVar(self)
        feedback_label = ttk.Label(frame, textvariable=self.feedback, anchor='w', wraplength=650)
        feedback_label.pack(fill='x', pady=(8, 0))
        feedback_label.bind('<Configure>', lambda event: feedback_label.configure(wraplength=event.width))
        self.tabs.bind('<<NotebookTabChanged>>', lambda _event: self.feedback.set(''))
        self.bind('<Escape>', lambda _event: self.destroy())
        self.bind('<F1>', lambda _event: self.focus_help())
        self.bind('<Control-f>', self.focus_faq_search)
        self.show_screen(screen)

    def _build_guide(self):
        self.screen_title = tk.StringVar(self)
        self.step_title = tk.StringVar(self)
        self.step_count = tk.StringVar(self)
        ttk.Label(self.guide_page, textvariable=self.screen_title).pack(anchor='w')
        ttk.Label(self.guide_page, textvariable=self.step_title, font=('Segoe UI', 13, 'bold')).pack(
            anchor='w', pady=(6, 8))
        self.step_text = _readable_text(self.guide_page)
        controls = ttk.Frame(self.guide_page)
        controls.pack(fill='x', pady=(12, 0))
        self.point_button = ttk.Button(controls, text='Señalar en pantalla', command=self.point_step)
        self.point_button.pack(side='left')
        self.next_button = ttk.Button(controls, text='Siguiente', command=lambda: self.move_step(1))
        self.next_button.pack(side='right')
        self.previous_button = ttk.Button(controls, text='Anterior', command=lambda: self.move_step(-1))
        self.previous_button.pack(side='right', padx=6)
        ttk.Label(controls, textvariable=self.step_count).pack(side='right', padx=6)

    def _build_example(self):
        self.example_title = tk.StringVar(self)
        self.example_count = tk.StringVar(self)
        self.example_status = tk.StringVar(self)
        ttk.Label(self.example_page, text=EXAMPLE_TITLE,
                  font=('Segoe UI', 13, 'bold')).pack(anchor='w')
        ttk.Label(self.example_page, textvariable=self.example_title,
                  font=('Segoe UI', 11, 'bold')).pack(anchor='w', pady=(6, 7))
        self.example_text = _readable_text(self.example_page)
        actions = ttk.Frame(self.example_page)
        actions.pack(fill='x', pady=(9, 0))
        self.example_action_button = ttk.Button(actions, text='Mostrar en el hospital',
                                                style='Accent.TButton', command=self.run_example_step)
        self.example_action_button.pack(side='left')
        status = ttk.Label(actions, textvariable=self.example_status, justify='left', wraplength=360)
        status.pack(side='left', fill='x', expand=True, padx=(8, 0))
        status.bind('<Configure>', lambda event: status.configure(wraplength=max(100, event.width)))
        controls = ttk.Frame(self.example_page)
        controls.pack(fill='x', pady=(7, 0))
        self.example_restart_button = ttk.Button(controls, text='Volver al inicio', command=self.restart_example)
        self.example_restart_button.pack(side='left')
        self.example_next_button = ttk.Button(controls, text='Siguiente', command=lambda: self.move_example(1))
        self.example_next_button.pack(side='right')
        self.example_previous_button = ttk.Button(controls, text='Anterior', command=lambda: self.move_example(-1))
        self.example_previous_button.pack(side='right', padx=6)
        ttk.Label(controls, textvariable=self.example_count).pack(side='right', padx=6)

    def _build_faq(self):
        filters = ttk.Frame(self.faq_page)
        filters.pack(fill='x', pady=(0, 10))
        ttk.Label(filters, text='Buscar en preguntas').pack(side='left', padx=(0, 8))
        self.faq_query = tk.StringVar(self)
        self.faq_search = ttk.Entry(filters, textvariable=self.faq_query)
        self.faq_search.pack(side='left', fill='x', expand=True)
        ttk.Button(filters, text='Limpiar', command=lambda: self.faq_query.set('')).pack(
            side='left', padx=(8, 0))

        body = ttk.Frame(self.faq_page)
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1, uniform='faq')
        body.columnconfigure(1, weight=1, uniform='faq')
        body.rowconfigure(0, weight=1)
        question_frame = ttk.Frame(body)
        question_frame.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
        self.faq_list = tk.Listbox(
            question_frame, exportselection=False, selectmode='browse', width=1,
            font=('Segoe UI', 10), takefocus=True, activestyle='dotbox',
        )
        bar = ttk.Scrollbar(question_frame, orient='vertical', command=self.faq_list.yview)
        self.faq_list.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        self.faq_list.pack(side='left', fill='both', expand=True)
        self.faq_list.bind('<<ListboxSelect>>', lambda _event: self._show_answer())
        self.faq_list.bind('<Return>', self._focus_answer)
        self.faq_search.bind('<Down>', self._focus_questions)

        answer_frame = ttk.Frame(body)
        answer_frame.grid(row=0, column=1, sticky='nsew')
        self.faq_title = tk.StringVar(self)
        title = ttk.Label(answer_frame, textvariable=self.faq_title, font=('Segoe UI', 11, 'bold'), wraplength=260)
        title.pack(anchor='w', fill='x', pady=(0, 7))
        title.bind('<Configure>', lambda event: title.configure(wraplength=event.width))
        self.faq_open_button = ttk.Button(answer_frame, command=self.open_question_destination)
        self.faq_open_button.pack(side='bottom', anchor='w', pady=(8, 0))
        self.faq_answer = _readable_text(answer_frame)
        self._faq_trace = self.faq_query.trace_add('write', self._refresh_questions)

    def destroy(self):
        self.faq_query.trace_remove('write', self._faq_trace)
        super().destroy()

    @property
    def question(self):
        selection = self.faq_list.curselection()
        return self._questions[selection[0]] if selection else None

    def show_screen(self, screen):
        if screen != self._screen:
            self._step_index = 0
            self.feedback.set('')
        self._screen = screen
        self._steps = tuple(step for step in SCREEN_GUIDES.get(screen, ())
                            if self._allows(step.permission, step.writes))
        self._step_index = min(self._step_index, max(0, len(self._steps) - 1))
        self.screen_title.set('Otros registros' if screen == 'Registros' else screen)
        self._show_step()
        self._show_example()
        self._refresh_questions()

    def focus_help(self):
        self.deiconify()
        self.lift()
        if self.tabs.select() == str(self.faq_page):
            self.faq_search.focus_set()
        elif self.tabs.select() == str(self.example_page):
            self.example_text.focus_set()
        else:
            self.step_text.focus_set()

    def focus_faq_search(self, _event=None):
        self.tabs.select(self.faq_page)
        self.faq_search.focus_set()
        return 'break'

    def _focus_questions(self, _event=None):
        self.faq_list.focus_set()
        return 'break'

    def _focus_answer(self, _event=None):
        self.faq_answer.focus_set()
        return 'break'

    def move_step(self, delta):
        next_step = self._step_index + delta
        if 0 <= next_step < len(self._steps):
            self._step_index = next_step
            self.feedback.set('')
            self._show_step()

    def _show_step(self):
        step = self._steps[self._step_index] if self._steps else None
        self.step_title.set(step.title if step else 'Tu guía de la aplicación')
        _set_text(self.step_text, step.text if step else 'Abre Preguntas frecuentes para buscar una tarea.')
        self.step_count.set(f'{self._step_index + 1} de {len(self._steps)}' if step else '')
        self.point_button.configure(state='normal' if step and step.target else 'disabled')
        self.previous_button.configure(state='normal' if self._step_index else 'disabled')
        self.next_button.configure(state='normal' if self._step_index + 1 < len(self._steps) else 'disabled')

    def point_step(self):
        if not self._steps:
            return
        step = self._steps[self._step_index]
        if step.target and self._allows(step.permission, step.writes):
            if self._point(step.target):
                self.feedback.set('El control quedó señalado en la ventana principal.')
            else:
                self.feedback.set('Este control aparecerá al abrir la sección o seleccionar un registro.')

    def _show_example(self):
        available = bool(self._run_example and self._has_example and self._has_example())
        if available != self._example_access:
            self._example_access = available
            self._example_index = 0
            self.example_status.set('')
        if not available:
            self.example_status.set('Para probarlo, inicia sesión con acceso a diagnósticos, citas y facturas.')
        step = EXAMPLE_STEPS[self._example_index]
        text = f'{EXAMPLE_INTRO}\n\n{step.instruction}' if self._example_index == 0 else step.instruction
        if self.example_title.get() != step.title:
            _set_text(self.example_text, text)
        self.example_title.set(step.title)
        self.example_count.set(f'{self._example_index + 1} de {len(EXAMPLE_STEPS)}')
        state = 'normal' if self._example_index else 'disabled'
        self.example_restart_button.configure(state=state)
        self.example_previous_button.configure(state=state)
        self.example_next_button.configure(
            state='normal' if self._example_index + 1 < len(EXAMPLE_STEPS) else 'disabled')
        self.example_action_button.configure(
            text=step.action_label, state='normal' if available else 'disabled')

    def move_example(self, delta):
        index = self._example_index + delta
        if 0 <= index < len(EXAMPLE_STEPS):
            self._example_index = index
            self.example_status.set('')
        self._show_example()

    def restart_example(self):
        self._example_index = 0
        self.example_status.set('')
        self._show_example()

    def run_example_step(self):
        self._show_example()
        if self._example_access:
            self.example_status.set('')
            message = self._run_example(EXAMPLE_STEPS[self._example_index].action)
            if not self.example_status.get():
                self.set_example_feedback(message)

    def set_example_feedback(self, message):
        if self.winfo_exists() and self._example_access:
            self.example_status.set(message)

    def _refresh_questions(self, *_variable):
        selected = self.question
        words = _search_text(self.faq_query.get()).split()
        self._questions = tuple(question for question in FAQ if self._allows(question.permission, question.writes)
                                and all(word in _search_text(question.title + ' ' + question.answer)
                                        for word in words))
        self.faq_list.delete(0, 'end')
        for question in self._questions:
            self.faq_list.insert('end', question.title)
        if self._questions:
            index = self._questions.index(selected) if selected in self._questions else 0
            self.faq_list.selection_set(index)
            self.faq_list.activate(index)
            self.faq_list.see(index)
        self._show_answer()

    def _show_answer(self):
        question = self.question
        self.feedback.set('')
        self.faq_title.set(question.title if question else 'No se encontraron preguntas')
        _set_text(self.faq_answer, question.answer if question else 'Prueba con una palabra más corta o pulsa Limpiar.')
        destination = question.destination if question else None
        if destination:
            self.faq_open_button.configure(text=f'Abrir {destination}', state='normal')
        else:
            self.faq_open_button.configure(text='Abrir sección', state='disabled')

    def open_question_destination(self):
        question = self.question
        if question and question.destination and self._allows(question.permission, question.writes):
            if not self._open_destination(question.destination, question.target):
                self.feedback.set('Abre el hospital o espera a que termine la operación para ir a esa sección.')
