"""Widget locations and temporary highlighting for the in-app guide."""
from tkinter import TclError


TARGETS = {
    'connection': 'connection_button',
    'session': 'session_button',
    'open_hospital': 'open_button',
    'home_area': 'task_navigation.area_picker',
    'permissions': 'permissions_button',
    'password': 'password_button',
    'patient_search': 'patient_search_view.search_entry',
    'patient_diagnosis': 'patient_search_view.diagnosis_entry',
    'patient_record': 'patient_search_view.record_button',
    'patient_billing': 'patient_search_view.billing_button',
    'patient_appointments': 'patient_search_view.agenda_button',
    'patient_appointment_filter': 'patient_search_view.appointment_picker',
    'patient_payment_filter': 'patient_search_view.payment_picker',
    'agenda_calendar': 'agenda_view.calendar_button',
    'agenda_book': 'agenda_view.new_button',
    'agenda_cancel': 'agenda_view.cancel_button',
    'agenda_reschedule': 'agenda_view.reschedule_button',
    'agenda_search': 'agenda_view.search_entry',
    'billing_search': 'billing_view.search_entry',
    'billing_new': 'billing_view.new_button',
    'billing_details': 'billing_view.detail_tabs',
    'billing_ticket': 'billing_view.ticket_button',
    'hospital_sections': 'hospitalization_view.tabs',
    'consultations': 'clinical_view.search_entry',
    'reports': 'consultation_tabs',
    'doctor_directory': 'admin_view.search_entry',
    'account_tabs': 'administration_tabs',
    'account_new': 'user_view.new_button',
    'record_type': 'table_picker',
    'workflow_type': 'workflow_picker',
    'guide_open': 'guide_help_button',
}
BILLING_ACTIONS = {'billing_medicine': 'medicine', 'billing_issue': 'issue', 'billing_payment': 'pay'}


def help_widget(app, target):
    if target in BILLING_ACTIONS:
        return app.billing_view.mutation_buttons[BILLING_ACTIONS[target]]
    path = TARGETS.get(target)
    if path is None:
        return None
    widget = app
    for name in path.split('.'):
        widget = getattr(widget, name)
    return widget


class HelpHighlight:
    def __init__(self, app):
        self.app = app
        self._target = None
        self._timer = None

    def clear(self):
        if self._timer is not None:
            self.app.after_cancel(self._timer)
            self._timer = None
        if self._target is not None:
            widget, previous, marked = self._target
            self._target = None
            try:
                if widget.winfo_exists() and widget.cget('style') == marked:
                    widget.configure(style=previous)
            except TclError:
                pass

    def show(self, widget):
        self.clear()
        if widget is None or not widget.winfo_viewable():
            return False
        previous = widget.cget('style')
        style = 'HelpMarker.' + (previous or widget.winfo_class())
        light, edge, text = '#fff3bf', '#995c09', '#4b2b02'
        self.app.style.configure(style, background=light, fieldbackground=light, bordercolor=edge,
                                 lightcolor=edge, darkcolor=edge, foreground=text, focuscolor=edge)
        for option, color in (('background', light), ('fieldbackground', light), ('foreground', text)):
            self.app.style.map(style, **{option: [('disabled', color), ('active', color), ('readonly', color)]})
        if widget.winfo_class() == 'TNotebook':
            self.app.style.configure(style + '.Tab', background=light, foreground=text)
            self.app.style.map(style + '.Tab', background=[('selected', '#ffe18a'), ('active', light)])
        widget.configure(style=style)
        self._target = widget, previous, style
        self._timer = self.app.after(6000, self.clear)
        return True
