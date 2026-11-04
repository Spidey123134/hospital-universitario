"""Usability helpers: dates, reference labels and ordering; no MySQL needed."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import TestCase, main
from unittest.mock import Mock, patch
import tkinter as tk
from tkinter import ttk

from app_hospital.ui_widgets import (
    DatePickerDialog, attach_date_picker, date_entry_value, pick_date,
    reference_label, sorted_rows,
)


class DateValueTests(TestCase):
    def test_date_field_returns_only_selected_iso_date(self):
        self.assertEqual(date_entry_value('invalid', date(2026, 11, 2)), '2026-11-02')

    def test_datetime_keeps_existing_time_when_date_changes(self):
        for current in ('2026-10-10 14:37:22', '2026-10-10T14:37:22', datetime(2026, 10, 10, 14, 37, 22)):
            with self.subTest(current=current):
                self.assertEqual(date_entry_value(current, date(2026, 11, 2), 'datetime'), '2026-11-02 14:37:22')

    def test_invalid_date_can_be_fixed_without_discarding_valid_time(self):
        self.assertEqual(date_entry_value('2026-02-30 16:25', date(2026, 2, 28), 'timestamp'), '2026-02-28 16:25:00')

    def test_missing_or_invalid_time_uses_visible_nine_am(self):
        for current in ('', '2026-11-02', '2026-11-02 29:00:00', 'texto', '2026-11-02 14:00:00+03:00'):
            with self.subTest(current=current):
                self.assertEqual(date_entry_value(current, date(2026, 11, 3), 'datetime'), '2026-11-03 09:00:00')

    def test_unsupported_kind_and_non_date_are_rejected(self):
        with self.assertRaises(ValueError):
            date_entry_value('', date(2026, 1, 1), 'int')
        with self.assertRaises(ValueError):
            date_entry_value('', '2026-01-01')


class ReferenceLabelTests(TestCase):
    def test_duplicate_prefixes_are_removed_without_losing_identifier(self):
        for original in ('1 | Elena Márquez', '1 · Elena Márquez', '1 · 1 | Elena Márquez', '1 | 1 | Elena Márquez'):
            with self.subTest(original=original):
                self.assertEqual(reference_label(1, original), '1 · Elena Márquez')

    def test_similar_or_embedded_numbers_are_preserved(self):
        self.assertEqual(reference_label(1, '11 | Ana'), '1 · 11 | Ana')
        self.assertEqual(reference_label(1, 'EXP-0001 | Daniela'), '1 · EXP-0001 | Daniela')
        self.assertEqual(reference_label(1, '1 persona de contacto'), '1 · 1 persona de contacto')
        self.assertEqual(reference_label('01', '1 | Ana'), '01 · 1 | Ana')

    def test_empty_descriptions_do_not_show_a_dangling_separator(self):
        self.assertEqual(reference_label(9, None), '9')
        self.assertEqual(reference_label(9, '9'), '9')
        self.assertEqual(reference_label(None, 'Andrea Pérez'), 'Andrea Pérez')


class RowOrderingTests(TestCase):
    def test_numbers_sort_numerically_and_null_stays_last_both_directions(self):
        rows = [{'id': 1, 'v': 10}, {'id': 2, 'v': None}, {'id': 3, 'v': Decimal('2.50')}, {'id': 4, 'v': -1}]
        self.assertEqual([r['id'] for r in sorted_rows(rows, 'v')], [4, 3, 1, 2])
        self.assertEqual([r['id'] for r in sorted_rows(rows, 'v', True)], [1, 3, 4, 2])
        self.assertEqual([r['id'] for r in rows], [1, 2, 3, 4])
        self.assertIs(sorted_rows(rows, 'v')[0], rows[3])

    def test_text_sort_is_case_insensitive_and_ties_are_stable(self):
        rows = [{'v': 'bravo', 'id': 1}, {'v': 'Ana', 'id': 2}, {'v': 'ana', 'id': 3}]
        self.assertEqual([r['id'] for r in sorted_rows(rows, 'v')], [2, 3, 1])
        self.assertEqual([r['id'] for r in sorted_rows(rows, 'v', True)], [1, 2, 3])

    def test_dates_and_datetimes_use_actual_time_order(self):
        rows = [{'v': datetime(2026, 11, 2, 14)}, {'v': date(2026, 11, 2)}, {'v': datetime(2026, 11, 1, 23)}]
        self.assertEqual([r['v'] for r in sorted_rows(rows, 'v')], [rows[2]['v'], rows[1]['v'], rows[0]['v']])

    def test_booleans_durations_and_missing_columns_are_safe(self):
        self.assertEqual([r['v'] for r in sorted_rows([{'v': True}, {'v': False}], 'v')], [False, True])
        rows = [{'v': timedelta(hours=12)}, {'v': timedelta(hours=3)}, {}]
        self.assertEqual(sorted_rows(rows, 'v'), [rows[1], rows[0], rows[2]])
        self.assertEqual(sorted_rows([{'v': Decimal('NaN')}, {'v': 2}], 'v')[0]['v'], 2)


class CalendarTests(TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.update_idletasks()
        self.addCleanup(self._close_root)
        self.callback = Mock()

    def _close_root(self):
        # Flush Tk's pending theme notifications while its interpreter exists.
        self.root.update_idletasks()
        self.root.destroy()

    def dialog(self, initial):
        dialog = pick_date(self.root, initial, self.callback)
        self.addCleanup(lambda: dialog.cancel() if dialog.winfo_exists() else None)
        return dialog

    def test_february_has_only_real_days_in_leap_and_non_leap_years(self):
        leap = self.dialog(date(2024, 2, 15))
        self.assertIn(date(2024, 2, 29), leap.day_buttons)
        self.assertEqual(len(leap.day_buttons), 29)
        leap.cancel()
        normal = self.dialog('2026-02-15')
        self.assertEqual(len(normal.day_buttons), 28)
        self.assertNotIn(date(2026, 3, 1), normal.day_buttons)

    def test_december_january_navigation_and_shorter_month(self):
        dialog = self.dialog(date(2026, 12, 31))
        dialog.change_month(1)
        self.assertEqual((dialog.year, dialog.month, dialog.cursor_date.day), (2027, 1, 31))
        dialog.change_month(1)
        self.assertEqual(dialog.cursor_date, date(2027, 2, 28))
        dialog.set_month(2026, 1)
        dialog.change_month(-1)
        self.assertEqual((dialog.year, dialog.month), (2025, 12))
        self.callback.assert_not_called()

    def test_selecting_day_reports_a_date_once_and_cancel_reports_nothing(self):
        dialog = self.dialog('2026-11-02 15:00:00')
        dialog.day_buttons[date(2026, 11, 5)].invoke()
        self.callback.assert_called_once_with(date(2026, 11, 5))
        self.callback.reset_mock()
        cancelled = self.dialog(date(2026, 11, 2))
        cancelled.cancel()
        self.callback.assert_not_called()

    def test_keyboard_movement_crosses_months_without_picking(self):
        dialog = self.dialog(date(2026, 11, 30))
        dialog._move_day(1)
        self.assertEqual(dialog.cursor_date, date(2026, 12, 1))
        dialog._move_day(-7)
        self.assertEqual(dialog.cursor_date, date(2026, 11, 24))
        self.callback.assert_not_called()

    def test_arrow_navigation_uses_day_focused_by_tab(self):
        dialog = self.dialog(date(2026, 11, 2))
        dialog.day_buttons[date(2026, 11, 17)].event_generate('<FocusIn>')
        dialog._move_day(1)
        self.assertEqual(dialog.cursor_date, date(2026, 11, 18))
        self.callback.assert_not_called()

    def test_invalid_year_does_not_replace_current_month(self):
        dialog = self.dialog(date(2026, 11, 2))
        dialog.year_var.set('no')
        dialog._jump()
        self.assertEqual((dialog.year, dialog.month), (2026, 11))
        self.assertIn('1 y 9999', dialog.error_var.get())

    def test_calendar_year_limits_and_nonblocking_return(self):
        dialog = self.dialog(date(1, 1, 1))
        self.assertIsInstance(dialog, DatePickerDialog)
        dialog.change_month(-1)
        self.assertEqual((dialog.year, dialog.month), (1, 1))
        self.assertEqual(str(dialog.previous_button.cget('state')), 'disabled')
        dialog.set_month(9999, 12)
        dialog.change_month(1)
        self.assertEqual((dialog.year, dialog.month), (9999, 12))
        self.assertEqual(str(dialog.next_button.cget('state')), 'disabled')

    def test_attached_button_preserves_time_and_cancel_leaves_entry_untouched(self):
        box = ttk.Frame(self.root)
        entry = ttk.Entry(box)
        entry.grid(row=0, column=0)
        entry.insert(0, '2026-11-02 14:35:22')
        button = attach_date_picker(box, entry, 'datetime')
        self.assertEqual(int(button.grid_info()['column']), 1)
        with patch('app_hospital.ui_widgets.pick_date') as opened:
            button.invoke()
            self.assertEqual(entry.get(), '2026-11-02 14:35:22')
            selected = opened.call_args.args[2]
            selected(date(2026, 11, 6))
            self.assertEqual(entry.get(), '2026-11-06 14:35:22')
        for state in ('disabled', 'readonly'):
            entry.configure(state=state)
            with patch('app_hospital.ui_widgets.pick_date') as opened:
                button.invoke()
                opened.assert_not_called()


if __name__ == '__main__':
    main()
