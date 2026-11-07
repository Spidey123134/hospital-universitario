"""Los proveedores no son dueños de callbacks ni de variables del intérprete Tk."""
import gc
import sys
import threading
import time
import tkinter as tk
from unittest import TestCase, main
from unittest.mock import patch

from app_hospital import main as ui


class WorkerLifecycleTests(TestCase):
    def setUp(self):
        gc.collect()
        self.patches = [patch.object(ui.HospitalApp, '_read_config', return_value={}),
                        patch.object(ui.HospitalApp, '_save_config')]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.app = ui.HospitalApp()
        self.app.withdraw()
        self.app.update_idletasks()
        self.addCleanup(self.cleanup_app)

    def cleanup_app(self):
        self.app.destroy()
        gc.collect()

    def pump_until(self, predicate, timeout=4):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update()
            if predicate():
                return
            time.sleep(.005)
        self.fail('El proveedor simulado no terminó.')

    def test_destroyed_form_variable_cycles_are_collected_on_tk_thread_before_worker(self):
        finalized, unraisable, worker_ids, results = [], [], [], []
        main_thread = threading.get_ident()

        class TracedVariable(tk.StringVar):
            def __del__(self):
                try:
                    super().__del__()
                finally:
                    finalized.append(threading.get_ident())

        # Suspend automatic collection only while creating the regression's
        # unreachable cycle; the worker explicitly collects to reproduce it.
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            window = tk.Toplevel(self.app)
            variable = TracedVariable(window, value='Dato de prueba')
            cycle = [variable]
            cycle.append(cycle)
            window.destroy()
            del cycle, variable, window

            def provider():
                worker_ids.append(threading.get_ident())
                gc.collect()
                return 7

            with patch.object(sys, 'unraisablehook', side_effect=lambda event: unraisable.append(event.exc_type)):
                self.app._run('Prueba', provider, results.append)
                self.pump_until(lambda: results == [7])
            self.assertEqual(finalized, [main_thread])
            self.assertNotEqual(worker_ids, [main_thread])
            self.assertEqual(unraisable, [])
        finally:
            if was_enabled:
                gc.enable()

    def test_callbacks_and_nested_jobs_run_on_tk_thread_and_release_ownership(self):
        callbacks, providers = [], []
        main_thread = threading.get_ident()

        def provider(number):
            providers.append(threading.get_ident())
            return number

        def first_ready(value):
            callbacks.append((value, threading.get_ident()))
            self.app._run('Segundo', lambda: provider(2),
                          lambda result: callbacks.append((result, threading.get_ident())))

        self.app._run('Primero', lambda: provider(1), first_ready)
        self.pump_until(lambda: len(callbacks) == 2 and not self.app.busy)
        self.assertEqual(callbacks, [(1, main_thread), (2, main_thread)])
        self.assertTrue(all(identifier != main_thread for identifier in providers))
        self.assertEqual(self.app._pending_ui_jobs, {})

    def test_service_errors_keep_existing_busy_and_error_behavior(self):
        errors = []

        def provider():
            raise ui.ServiceError('Error de prueba')

        with patch.object(self.app, '_error', side_effect=errors.append):
            self.app._run('Prueba fallida', provider, lambda _value: self.fail('No debe ejecutarse'))
            self.pump_until(lambda: errors and not self.app.busy)
        self.assertEqual(errors, ['Error de prueba'])
        self.assertEqual(self.app._pending_ui_jobs, {})

    def test_programmatic_destroy_waits_for_provider_and_discards_ui_callback(self):
        started, release = threading.Event(), threading.Event()
        callbacks = []

        def provider():
            started.set()
            release.wait(3)
            return 'terminado'

        self.addCleanup(release.set)
        self.app._run('Prueba cierre', provider, callbacks.append)
        self.assertTrue(started.wait(1))
        self.app.destroy()
        self.assertTrue(self.app._closing)
        self.assertFalse(getattr(self.app, '_destroyed', False))
        release.set()
        self.pump_until(lambda: getattr(self.app, '_destroyed', False))
        self.assertEqual(callbacks, [])
        self.assertEqual(self.app._pending_ui_jobs, {})


if __name__ == '__main__':
    main(verbosity=2)
