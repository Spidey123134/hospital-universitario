"""Contrato y validación de las nuevas lecturas, sin servidor ni credenciales."""
from datetime import date, datetime
from decimal import Decimal
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.db import HospitalService, ServiceError, Settings
from app_hospital.read_models import APPOINTMENT_STATES


class ReadModelTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.connection = MagicMock()
        self.cursor = MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.patch = patch.object(self.service, '_connection')
        self.open_connection = self.patch.start()
        self.open_connection.return_value.__enter__.return_value = self.connection
        self.addCleanup(self.patch.stop)

    def test_patient_identifier_is_validated_before_connecting(self):
        for value in (None, True, 0, -1, 1.2, '1 OR 1=1', '1.0', '9'*5000, 4294967296):
            with self.subTest(value=str(value)[:40]), self.assertRaises(ServiceError):
                self.service.patient_record(value)
        self.open_connection.assert_not_called()

    def test_patient_limit_is_a_bounded_integer(self):
        for value in (0, 1001, -1, True, 1.5, '1.5', None):
            with self.subTest(value=value), self.assertRaises(ServiceError):
                self.service.patient_record(1, limit=value)
        self.open_connection.assert_not_called()

    def test_invalid_agenda_dates_never_connect(self):
        for value in ('2026-02-29', '20261102', '2026-W45-1', '2026-11-02 10:00:00',
                      datetime(2026, 11, 2), '0999-12-31', '9999-12-31', None):
            with self.subTest(value=value), self.assertRaises(ServiceError):
                self.service.appointments_for_day(value)
        self.open_connection.assert_not_called()

    def test_invalid_agenda_filters_never_connect(self):
        for values in ({'estado':'OTRA'}, {'estado':"ATENDIDA' OR 1=1"}, {'medico_id':True},
                       {'medico_id':0}, {'medico_id':'1; DROP TABLE citas'}, {'search':'x'*201},
                       {'search':None}, {'limit':1001}, {'offset':-1}, {'offset':1.2}, {'limit':True}):
            with self.subTest(values=values), self.assertRaises(ServiceError):
                self.service.appointments_for_day('2026-11-02', **values)
        self.open_connection.assert_not_called()

    def test_agenda_covers_overlapping_intervals_and_leap_day(self):
        self.cursor.fetchall.side_effect = [[{'estado':'CONFIRMADA','n':1}],
            [{'cita_id':7,'paciente':'María López','medico':'Elena Márquez','estado':'CONFIRMADA'}]]
        result = self.service.appointments_for_day(date(2032,2,29))
        calls = self.cursor.execute.call_args_list
        grouped_query, grouped_params = calls[1].args
        self.assertIn('c.inicio<%s', grouped_query)
        self.assertIn('c.fin>%s', grouped_query)
        self.assertEqual(grouped_params, (datetime(2032,3,1), datetime(2032,2,29)))
        self.assertEqual(result['date'],date(2032,2,29))
        self.assertEqual(result['total'],1)
        self.assertEqual(result['counts']['CONFIRMADA'],1)
        self.assertEqual(sum(result['counts'].values()),1)
        self.assertEqual(set(result['counts']),set(APPOINTMENT_STATES))
        self.connection.rollback.assert_called_once()

    def test_search_is_literal_parameter_and_pagination_totals_are_not_row_count(self):
        needle = "%_' OR 1=1 --"
        self.cursor.fetchall.side_effect = [[{'estado':'PROGRAMADA','n':7}], [{'cita_id':9}]]
        result = self.service.appointments_for_day('2026-11-02', estado='PROGRAMADA', medico_id='2',
                                                    search=needle, limit=1, offset=3)
        query, params = self.cursor.execute.call_args_list[-1].args
        self.assertNotIn(needle,query)
        self.assertIn('LOCATE(%s,',query)
        self.assertIn(needle,params)
        self.assertEqual(params[-2:],(1,3))
        self.assertEqual(params[2:4],('PROGRAMADA',2))
        self.assertEqual((result['total'],len(result['rows']),result['limit'],result['offset']),(7,1,1,3))
        self.assertEqual(result['counts']['PROGRAMADA'],7)

    def test_agenda_empty_page_keeps_filtered_total(self):
        self.cursor.fetchall.side_effect = [[{'estado':'ATENDIDA','n':2}], []]
        result = self.service.appointments_for_day('2026-11-02', limit=1, offset=50)
        self.assertEqual(result['rows'],[])
        self.assertEqual(result['total'],2)
        self.assertEqual(result['offset'],50)

    def test_unknown_patient_rolls_back_read_snapshot(self):
        self.cursor.fetchone.return_value=None
        with self.assertRaisesRegex(ServiceError,'paciente'):
            self.service.patient_record(5)
        self.connection.rollback.assert_called_once()
        self.cursor.fetchall.assert_not_called()

    def test_patient_sections_use_totals_and_prescription_headers_are_separate(self):
        patient={'paciente_id':1,'nombre':'Ana','apellido_paterno':'Soto','nombre_completo':'Ana Soto','activo':0}
        summary={'consultas_count':3,'recetas_count':2,'estudios_count':1,
                 'hospitalizaciones_abiertas':0,'saldo_pendiente':Decimal('35.00')}
        # La sección Recetas contiene renglones, no encabezados: cinco no es dos.
        counts=(2,0,0,0,3,0,5,1,0,0)
        self.cursor.fetchone.side_effect=[patient,summary]+[{'total':n} for n in counts]
        self.cursor.fetchall.side_effect=[[{'contacto_id':1}],[],[],[],[{'consulta_id':1}],[],
                                         [{'receta_id':1,'renglon':1}], [{'orden_id':1}],[],[]]
        result=self.service.patient_record('1',limit=1)
        self.assertEqual(set(result['sections']),{'contactos','alergias','polizas','citas','consultas','diagnosticos',
                                                  'recetas','estudios','hospitalizaciones','facturas'})
        self.assertEqual(result['patient']['activo'],0)
        self.assertEqual(result['sections']['contactos']['total'],2)
        self.assertTrue(result['sections']['contactos']['truncated'])
        self.assertEqual(result['sections']['alergias']['total'],0)
        self.assertFalse(result['sections']['alergias']['truncated'])
        self.assertEqual(result['summary']['recetas_count'],2)
        self.assertEqual(result['sections']['recetas']['total'],5)
        self.assertEqual(result['sections']['recetas']['limit'],1)
        self.assertIn('fila',result['sections']['recetas']['description'])
        self.open_connection.assert_called_once_with()
        self.connection.rollback.assert_called_once()

    def test_patient_balance_counts_only_issued_invoices_and_methods_never_write(self):
        self.cursor.fetchone.side_effect=[{'paciente_id':1}, {'saldo_pendiente':Decimal('0.00')}]+[{'total':0}]*10
        self.cursor.fetchall.return_value=[]
        self.service.patient_record(1)
        calls=self.cursor.execute.call_args_list
        self.assertIn("estado='EMITIDA'",calls[2].args[0])
        for call in calls:
            query=call.args[0].upper()
            self.assertTrue(query.startswith(('SELECT ','START TRANSACTION ')))
            self.assertNotIn('FOR UPDATE',query)
            self.assertNotIn('PASSWORD_HASH',query)
        self.assertEqual(calls[0].args[0],'START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        self.connection.commit.assert_not_called()


if __name__=='__main__':
    main()
