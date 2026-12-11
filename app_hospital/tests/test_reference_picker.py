"""Selector de referencias con pares en memoria y proveedores simulados."""
import gc
import threading
import time
import tkinter as tk
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app_hospital.reference_picker import show_reference_picker


class ReferencePickerTests(TestCase):
    def setUp(self):
        # Tk variables from earlier tests must be collected on the Tk thread,
        # before a provider worker can trigger Python's cyclic collector.
        gc.collect()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.update_idletasks()
        self.selected = Mock()
        self.worker_threads = []

        def tracked_thread(*args, **kwargs):
            thread = threading.Thread(*args, **kwargs)
            self.worker_threads.append(thread)
            return thread

        # Replace only this module's threading binding, not the shared Python
        # threading module or the worker target. Providers remain real threads.
        self.thread_patch = patch('app_hospital.reference_picker.threading',
                                  SimpleNamespace(Thread=tracked_thread))
        self.thread_patch.start()
        self.addCleanup(self.cleanup_tk)

    def cleanup_tk(self):
        alive = []
        try:
            self.root.update_idletasks()
            self.root.destroy()
        finally:
            # Per-test release.set cleanups run first (unittest uses LIFO), so
            # no simulated provider is left waiting while the root is released.
            for thread in self.worker_threads:
                thread.join(timeout=3)
                if thread.is_alive():
                    alive.append(thread.name)
            self.thread_patch.stop()
            self.worker_threads.clear()
            self.selected = None
            self.root = None
            gc.collect()
        self.assertEqual(alive, [], 'Un proveedor simulado siguió activo al terminar la prueba.')

    def join_worker(self, index):
        thread = self.worker_threads[index]
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive(), 'El proveedor simulado no terminó tras liberar su evento.')

    def picker(self, pairs=None, loader=None):
        if pairs is None:
            pairs = [(37, '37 | EXP-0037 | María Pérez'),
                     (12, '12 | EXP-0012 | Andrés León')]
        return show_reference_picker(self.root, 'Elegir paciente', pairs, self.selected, loader)

    def pump_until(self, predicate, timeout=2):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if predicate():
                return
            time.sleep(0.005)
        self.fail('La consulta simulada no terminó dentro del tiempo de prueba.')

    def test_initial_list_is_visible_without_remembering_or_typing_any_name(self):
        picker = self.picker()
        self.assertEqual(len(picker.tree.get_children()), 2)
        self.assertEqual(str(picker.choose_button.cget('state')), 'disabled')
        self.selected.assert_not_called()

    def test_keyboard_can_move_from_search_to_first_result_and_choose_it(self):
        self.root.attributes('-alpha', 0)
        self.root.deiconify()
        picker = self.picker()
        picker.search_var.set('maria')
        self.root.update()
        picker.search_entry.focus_force()
        picker.search_entry.event_generate('<Down>', when='now')
        self.assertEqual(picker.focus_get(), picker.tree)
        self.assertEqual(picker.tree.selection(), ('0',))
        self.selected.assert_not_called()
        picker.tree.event_generate('<Up>', when='now')
        self.assertEqual(picker.focus_get(), picker.search_entry)
        picker.search_entry.event_generate('<Down>', when='now')
        picker.tree.event_generate('<Return>', when='now')
        self.selected.assert_called_once_with(37, '37 | EXP-0037 | María Pérez')

    def test_double_click_only_confirms_the_row_under_the_pointer(self):
        self.root.attributes('-alpha', 0)
        self.root.deiconify()
        picker = self.picker()
        self.root.update()
        picker.tree.selection_set('0')
        picker._choose_clicked_row(SimpleNamespace(x=10, y=5))
        picker._choose_clicked_row(SimpleNamespace(x=10, y=picker.tree.winfo_height() - 2))
        self.selected.assert_not_called()
        x, y, _, height = picker.tree.bbox('1', 'registro')
        picker._choose_clicked_row(SimpleNamespace(x=x+10, y=y+height//2))
        self.selected.assert_called_once_with(12, '12 | EXP-0012 | Andrés León')

    def test_typing_filters_locally_without_accents_and_preserves_exact_source_id(self):
        picker = self.picker()
        picker.search_var.set('maria perez')
        self.assertEqual(len(picker.tree.get_children()), 1)
        iid = picker.tree.get_children()[0]
        picker.tree.selection_set(iid)
        picker.select_current()
        self.selected.assert_called_once_with(37, '37 | EXP-0037 | María Pérez')
        self.assertFalse(picker.winfo_exists())

    def test_expedient_part_filters_the_list_and_free_text_is_never_an_identifier(self):
        picker = self.picker()
        picker.search_var.set('EXP-0012')
        self.assertEqual(len(picker.tree.get_children()), 1)
        picker.select_current()
        self.selected.assert_not_called()
        picker.search_var.set('999999')
        picker.select_current()
        self.assertFalse(picker.tree.get_children())
        self.selected.assert_not_called()

    def test_duplicate_labels_still_return_the_identifier_of_the_selected_row(self):
        picker = self.picker([(1, 'Mismo nombre'), (2, 'Mismo nombre')])
        picker.tree.selection_set('1')
        picker.select_current()
        picker.select_current()
        self.selected.assert_called_once_with(2, 'Mismo nombre')

    def test_cancel_does_not_deliver_or_modify_the_parent_value(self):
        value = tk.StringVar(self.root, value='Selección anterior')
        callback = Mock(side_effect=lambda key, label: value.set(label))
        picker = show_reference_picker(self.root, 'Elegir', [(1, 'Opción')], callback)
        picker.tree.selection_set('0')
        picker.cancel_button.invoke()
        self.assertEqual(value.get(), 'Selección anterior')
        callback.assert_not_called()

    def test_malformed_and_missing_identifiers_cannot_be_selected(self):
        picker = self.picker([(None, 'Sin ID'), (True, 'Booleano'), (0, 'Cero'),
                              ('', 'Vacío'), (7, 'Registro válido'), (7, 'Duplicado')])
        self.assertEqual(len(picker.tree.get_children()), 1)
        picker.tree.selection_set('0')
        picker.select_current()
        self.selected.assert_called_once_with(7, 'Registro válido')

    def test_loader_runs_outside_tk_thread_and_blocks_selection_while_pending(self):
        release = threading.Event()
        started = threading.Event()
        threads = []

        def loader(term):
            threads.append(threading.get_ident())
            started.set()
            release.wait(2)
            return [(91, '91 | Resultado global ' + term)]

        self.addCleanup(release.set)
        picker = self.picker(loader=loader)
        picker.search_var.set('global')
        picker.search_now()
        self.assertTrue(started.wait(1))
        self.assertTrue(picker._pending)
        self.assertEqual(str(picker.choose_button.cget('state')), 'disabled')
        picker._focus_results()
        self.assertFalse(picker.tree.selection())
        picker.select_current()
        self.selected.assert_not_called()
        release.set()
        self.pump_until(lambda: not picker._pending)
        self.assertNotEqual(threads[0], threading.get_ident())
        picker.tree.selection_set('0')
        picker.select_current()
        self.selected.assert_called_once_with(91, '91 | Resultado global global')

    def test_fast_typing_debounces_server_requests_and_uses_only_the_latest_term(self):
        loader = Mock(return_value=[(4, 'María Pérez')])
        picker = self.picker(loader=loader)
        for term in ('m', 'ma', 'maria'):
            picker.search_var.set(term)
        self.assertTrue(picker._pending)
        loader.assert_not_called()
        self.pump_until(lambda: not picker._pending)
        loader.assert_called_once_with('maria')

    def test_stale_results_never_replace_the_latest_search(self):
        first_started, release_first = threading.Event(), threading.Event()

        def loader(term):
            if term == 'primero':
                first_started.set()
                release_first.wait(2)
                return [(1, 'primero')]
            return [(2, 'segundo')]

        self.addCleanup(release_first.set)
        picker = self.picker(loader=loader)
        picker.search_var.set('primero')
        picker.search_now()
        self.assertTrue(first_started.wait(1))
        picker.search_var.set('segundo')
        picker.search_now()
        self.pump_until(lambda: not picker._pending)
        self.assertEqual(picker._rows['0'], (2, 'segundo'))
        release_first.set()
        # Joining proves the old result was enqueued. Waiting to observe a
        # non-empty queue races with Tk's poll, which may already have drained it.
        self.join_worker(0)
        self.pump_until(lambda: picker._jobs.empty())
        self.assertEqual(picker._rows['0'], (2, 'segundo'))
        self.selected.assert_not_called()

    def test_closing_discards_inflight_results_and_cleans_scheduled_callbacks(self):
        started, release = threading.Event(), threading.Event()

        def loader(_term):
            started.set()
            release.wait(2)
            return [(3, 'Resultado tardío')]

        self.addCleanup(release.set)
        picker = self.picker(loader=loader)
        picker.search_var.set('tardío')
        picker.search_now()
        self.assertTrue(started.wait(1))
        picker.destroy()
        release.set()
        self.join_worker(0)
        self.root.update()
        self.assertTrue(picker._closed)
        self.assertIsNone(picker._poll_after)
        self.assertIsNone(picker._debounce_after)
        self.selected.assert_not_called()

    def test_failed_provider_keeps_local_options_without_exposing_exception_text(self):
        picker = self.picker(loader=Mock(side_effect=RuntimeError('DETAIL_NOT_FOR_UI')))
        picker.search_var.set('maria')
        picker.search_now()
        self.pump_until(lambda: not picker._pending)
        self.assertEqual(len(picker.tree.get_children()), 1)
        self.assertIn('No se pudo', picker.status_var.get())
        self.assertNotIn('DETAIL_NOT_FOR_UI', picker.status_var.get())

    def test_large_loaded_list_explains_how_to_find_other_matches(self):
        picker = self.picker([(number, f'Paciente {number}') for number in range(1, 501)])
        self.assertIn('500', picker.status_var.get())
        self.assertIn('afina', picker.status_var.get())


if __name__ == '__main__':
    main(verbosity=2)
