"""Lecturas generales con filtros opcionales, sin servidor ni datos del usuario."""
from datetime import date, datetime
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.read_models import APPOINTMENT_STATES, CONSULTATION_TYPES, clinical_calendar_counts


class ClinicalActivityTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.connection = MagicMock()
        self.cursor = MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.open_patch = patch.object(self.service, '_connection')
        self.open_connection = self.open_patch.start()
        self.open_connection.return_value.__enter__.return_value = self.connection
        self.addCleanup(self.open_patch.stop)

    def rows(self, grouped, page):
        self.cursor.fetchall.side_effect = [grouped, page]

    def test_no_filters_lists_all_dates_and_people_including_inactive_history(self):
        self.rows([{'estado': 'PROGRAMADA', 'n': 203}, {'estado': 'ATENDIDA', 'n': 2}],
                  [{'cita_id': 9, 'paciente_id': 5, 'medico_id': 7}])
        result = self.service.clinical_activity('citas', limit=1, offset=200)
        grouped_query, params = self.cursor.execute.call_args_list[1].args
        self.assertNotIn(' WHERE ', grouped_query)
        self.assertNotIn('activo', grouped_query)
        self.assertEqual(params, ())
        self.assertIsNone(result['date_from'])
        self.assertIsNone(result['date_to'])
        self.assertEqual((result['total'], len(result['rows']), result['offset']), (205, 1, 200))
        self.assertEqual(set(result['counts']), set(APPOINTMENT_STATES))
        self.assertIn('paciente_id', result['columns'])
        self.assertIn('medico_id', result['columns'])
        self.connection.rollback.assert_called_once()

    def test_blank_filters_mean_all_and_do_not_require_remembering_a_name(self):
        self.rows([], [])
        result = self.service.clinical_activity('citas', desde=' ', hasta='', estado='',
                                               paciente_id='', medico_id=' ', search='   ')
        query, params = self.cursor.execute.call_args_list[1].args
        self.assertNotIn(' WHERE ', query)
        self.assertEqual(params, ())
        self.assertEqual(result['total'], 0)

    def test_appointment_range_is_inclusive_and_includes_cross_midnight_intervals(self):
        self.rows([], [])
        self.service.clinical_activity('citas', desde='2032-02-29', hasta=date(2032, 3, 1))
        query, params = self.cursor.execute.call_args_list[1].args
        self.assertIn('c.fin>%s', query)
        self.assertIn('c.inicio<%s', query)
        self.assertEqual(params, (datetime(2032, 2, 29), datetime(2032, 3, 2)))

    def test_one_sided_ranges_do_not_add_an_implicit_other_bound(self):
        for arguments, clause, parameter in (
            ({'desde': '2026-11-01'}, 'c.fecha>=%s', datetime(2026, 11, 1)),
            ({'hasta': '2026-11-06'}, 'c.fecha<%s', datetime(2026, 11, 7)),
        ):
            with self.subTest(arguments=arguments):
                self.cursor.reset_mock()
                self.rows([], [])
                self.service.clinical_activity('consultas', **arguments)
                query, params = self.cursor.execute.call_args_list[1].args
                self.assertIn(clause, query)
                self.assertEqual(params, (parameter,))

    def test_consultations_combine_optional_patient_doctor_type_and_literal_text(self):
        needle = "%_' OR 1=1 --"
        self.rows([{'tipo': 'URGENCIA', 'n': 5}], [{'consulta_id': 8, 'notas': 'Nota íntegra'}])
        result = self.service.clinical_activity('consultas', desde='2026-11-01', hasta='2026-11-06',
                                               tipo='URGENCIA', paciente_id='12', medico_id=3,
                                               search=needle, limit=2, offset=4)
        grouped_query, grouped_params = self.cursor.execute.call_args_list[1].args
        query, params = self.cursor.execute.call_args_list[2].args
        self.assertNotIn(needle, query)
        self.assertIn('LOCATE(%s,', query)
        self.assertIn('c.paciente_id=%s', query)
        self.assertIn('c.medico_id=%s', query)
        self.assertIn('c.tipo=%s', query)
        self.assertNotIn('c.estado', query)
        self.assertEqual(params, (datetime(2026, 11, 1), datetime(2026, 11, 7),
                                  'URGENCIA', 12, 3, needle, 2, 4))
        self.assertEqual(grouped_params, params[:-2])
        self.assertEqual(set(result['counts']), set(CONSULTATION_TYPES))
        self.assertEqual(result['total'], 5)
        self.assertIn('notas', result['columns'])
        self.assertIn('ORDER BY c.fecha DESC,c.consulta_id DESC', query)

    def test_empty_page_preserves_total_and_applies_same_state_filter_to_count(self):
        self.rows([{'estado': 'CONFIRMADA', 'n': 3}], [])
        result = self.service.clinical_activity('citas', estado='CONFIRMADA', limit=1, offset=20)
        self.assertEqual(result['rows'], [])
        self.assertEqual(result['total'], 3)
        for call in self.cursor.execute.call_args_list[1:]:
            self.assertIn('c.estado=%s', call.args[0])
            self.assertEqual(call.args[1][0], 'CONFIRMADA')
        self.assertIn('ORDER BY c.inicio DESC,c.cita_id DESC', self.cursor.execute.call_args_list[2].args[0])

    def test_calendar_counts_aggregate_overlaps_without_page_or_date_restrictions(self):
        first, overlap, last = date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)
        self.cursor.fetchall.return_value = [
            {'day_start': first, 'day_end': overlap, 'n': 250},
            {'day_start': overlap, 'day_end': last, 'n': 2},
        ]
        counts = clinical_calendar_counts(self.service, 'citas', estado='CONFIRMADA',
                                           paciente_id=12, medico_id=3, search='Control')
        query, params = self.cursor.execute.call_args.args
        self.assertNotIn('LIMIT', query)
        self.assertIn('c.fin - INTERVAL 1 MICROSECOND', query)
        self.assertIn('c.estado=%s', query)
        self.assertIn('LOCATE(%s,', query)
        self.assertEqual(params, ('CONFIRMADA', 12, 3, 'Control'))
        self.assertEqual([counts(day) for day in (first, overlap, last, date(2027, 1, 3))],
                         [250, 252, 2, 0])

    def test_calendar_counts_require_the_same_read_permission_as_the_list(self):
        with patch.object(self.service, '_require_permission', side_effect=ServiceError('Acceso denegado')) as require:
            with self.assertRaisesRegex(ServiceError, 'Acceso denegado'):
                clinical_calendar_counts(self.service, 'consultas')
        require.assert_called_once_with('read', 'consultas')
        self.open_connection.assert_not_called()

    def test_invalid_filters_fail_before_any_connection(self):
        invalid = [
            ('otro', {}), (None, {}),
            ('citas', {'desde': '2026-02-29'}),
            ('citas', {'hasta': datetime(2026, 11, 6)}),
            ('citas', {'hasta': '9999-12-31'}),
            ('citas', {'desde': '2026-11-07', 'hasta': '2026-11-06'}),
            ('citas', {'estado': "PROGRAMADA' OR 1=1"}),
            ('citas', {'tipo': 'URGENCIA'}),
            ('consultas', {'estado': 'ATENDIDA'}),
            ('consultas', {'tipo': 'CIRUGIA'}),
            ('citas', {'paciente_id': True}), ('citas', {'paciente_id': 0}),
            ('consultas', {'medico_id': '1 OR 1=1'}),
            ('consultas', {'medico_id': 4294967296}),
            ('citas', {'search': None}), ('citas', {'search': 'x' * 201}),
            ('citas', {'limit': True}), ('citas', {'limit': 1.5}),
            ('consultas', {'offset': -1}), ('consultas', {'limit': 1001}),
        ]
        for kind, kwargs in invalid:
            with self.subTest(kind=kind, kwargs=kwargs), self.assertRaises(ServiceError):
                self.service.clinical_activity(kind, **kwargs)
        self.open_connection.assert_not_called()

    def test_query_failure_still_rolls_back_the_readonly_snapshot(self):
        self.cursor.execute.side_effect = [None, RuntimeError('fallo simulado')]
        with self.assertRaises(RuntimeError):
            self.service.clinical_activity('consultas')
        self.connection.rollback.assert_called_once()
        self.assertEqual(self.cursor.execute.call_args_list[0].args[0],
                         'START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')

    def test_doctor_browse_reuses_named_directory_and_preserves_primary_key(self):
        directory = {'columns': ['medico_id', 'nombre_completo', 'cedula_profesional'],
                     'rows': [{'medico_id': 5, 'nombre_completo': 'Elena Márquez',
                               'cedula_profesional': 'CED-5'}], 'total': 1, 'limit': 10, 'offset': 0}
        with patch.object(self.service, 'doctor_directory', return_value=directory) as doctors:
            self.assertEqual(self.service.browse('medicos', search='Elena', limit=10), directory)
        doctors.assert_called_once_with(search='Elena', limit=10, offset=0)
        self.open_connection.assert_not_called()

    def test_registering_existing_personnel_excludes_already_registered_doctors(self):
        metadata = [{'name': 'medico_id', 'reference': {'table': 'personal', 'column': 'personal_id'}}]
        self.cursor.fetchall.return_value = [{'value': 6, 'label': 'EMP-6 | Elena Márquez | Clínica'}]
        with patch.object(self.service, 'columns', return_value=metadata):
            result = self.service.fk_options('medicos', 'medico_id', search='%_', limit=10)
        query, params = self.cursor.execute.call_args.args
        self.assertIn("p.puesto='MEDICO' AND p.activo=1", query)
        self.assertIn('NOT EXISTS (SELECT 1 FROM medicos', query)
        self.assertNotIn('%_', query)
        self.assertEqual(params, ['%_', 10])
        self.assertEqual(result[0][0], 6)


class ReportFilterTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.connection = MagicMock()
        self.cursor = MagicMock()
        self.cursor.description = [('medico_id',), ('nombre',), ('cedula_profesional',)]
        self.cursor.fetchone.return_value = {'total': 23}
        self.cursor.fetchall.return_value = [{'medico_id': 9, 'nombre': 'Elena'}]
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.open_patch = patch.object(self.service, '_connection')
        self.open_connection = self.open_patch.start()
        self.open_connection.return_value.__enter__.return_value = self.connection
        self.addCleanup(self.open_patch.stop)

    def test_report_search_and_pagination_apply_to_all_rows_on_the_server(self):
        needle = "%_' OR 1=1 --"
        result = self.service.report('medicos', limit=2, search=needle, offset=20)
        count_query, count_params = self.cursor.execute.call_args_list[2].args
        page_query, page_params = self.cursor.execute.call_args_list[3].args
        self.assertIn('SELECT COUNT(*) AS total', count_query)
        self.assertIn("LOCATE(%s,CONCAT_WS(' ',", count_query)
        self.assertIn('CAST(informe.`nombre` AS CHAR)', count_query)
        self.assertNotIn(needle, page_query)
        self.assertEqual(count_params, (needle,))
        self.assertEqual(page_params, count_params + (2, 20))
        self.assertTrue(page_query.endswith('ORDER BY medico_id LIMIT %s OFFSET %s'))
        self.assertEqual((result['total'], result['limit'], result['offset']), (23, 2, 20))
        self.connection.rollback.assert_called_once()

    def test_report_accepts_full_names_split_across_name_and_surname_columns(self):
        self.cursor.description = [('medico_id',), ('nombre',), ('apellido_paterno',), ('apellido_materno',)]
        full_name = 'Elena Márquez Torres'
        self.service.report('medicos', search=full_name)
        count_query, params = self.cursor.execute.call_args_list[2].args
        self.assertIn('CAST(informe.`nombre` AS CHAR),CAST(informe.`apellido_paterno` AS CHAR),CAST(informe.`apellido_materno` AS CHAR)', count_query)
        self.assertIn("CONCAT_WS(' ',", count_query)
        self.assertNotIn(' OR ', count_query)
        self.assertEqual(params, (full_name,))

    def test_report_without_filters_preserves_original_positional_limit_contract(self):
        result = self.service.run_report('medicos', 500)
        count_query, params = self.cursor.execute.call_args_list[2].args
        self.assertNotIn('LOCATE', count_query)
        self.assertEqual(params, ())
        self.assertEqual(result['columns'], ['medico_id', 'nombre', 'cedula_profesional'])
        self.assertEqual(result['offset'], 0)

    def test_empty_report_page_keeps_filtered_total(self):
        self.cursor.fetchall.return_value = []
        result = self.service.report('medicos', limit=2, offset=24)
        self.assertEqual(result['rows'], [])
        self.assertEqual(result['total'], 23)

    def test_invalid_report_filters_fail_before_connecting(self):
        for name, kwargs in [('desconocido', {}), ([], {}),
                             ('medicos', {'search': None}), ('medicos', {'search': 'x' * 201}),
                             ('medicos', {'offset': -1}), ('medicos', {'limit': True}),
                             ('medicos', {'offset': 1.5})]:
            with self.subTest(name=name, kwargs=kwargs), self.assertRaises(ServiceError):
                self.service.report(name, **kwargs)
        self.open_connection.assert_not_called()

    def test_report_query_failure_closes_the_read_snapshot(self):
        self.cursor.execute.side_effect = [None, None, RuntimeError('fallo simulado')]
        with self.assertRaises(RuntimeError):
            self.service.report('medicos')
        self.connection.rollback.assert_called_once()


if __name__ == '__main__':
    main()
