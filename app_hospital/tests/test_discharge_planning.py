"""Planificación separada del alta efectiva, sin servidor ni datos reales."""
from datetime import date, datetime
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.authentication import Session
from app_hospital.db import HospitalService, ServiceError, Settings


class DischargePlanningTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.connection, self.cursor = MagicMock(), MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.patch = patch.object(self.service, '_connection')
        self.open = self.patch.start()
        self.open.return_value.__enter__.return_value = self.connection
        self.addCleanup(self.patch.stop)

    def available(self):
        return {'kind':'datetime','nullable':'YES'}

    def hospital(self, planned=None, closed=None):
        return {'hospitalizacion_id':1,'paciente_id':3,'medico_id':5,'fecha_ingreso':datetime(2026,10,1),
                'fecha_prevista_alta':planned,'fecha_alta':closed}

    def test_legacy_overview_remains_readable_without_automatic_migration(self):
        self.cursor.fetchone.side_effect = [None, {'total':1,'internados':1,'sin_fecha':1}]
        self.cursor.fetchall.return_value = [self.hospital()]
        result = self.service.hospitalization_overview()
        self.assertFalse(result['available'])
        self.assertEqual(result['rows'][0]['urgencia'], 'SIN_FECHA')
        self.assertEqual(result['date_counts'], {})
        queries = [call.args[0] for call in self.cursor.execute.call_args_list]
        self.assertFalse(any('ALTER' in query or query.startswith('UPDATE') for query in queries))
        self.assertIn('NULL AS fecha_prevista_alta', queries[-1])
        self.connection.rollback.assert_called_once()

    def test_calendar_counts_are_aggregated_before_limiting_the_rows(self):
        self.cursor.fetchone.side_effect = [self.available(), {'total':201,'internados':201,'con_fecha':201,'hoy':201}]
        self.cursor.fetchall.side_effect = [[{'day':date(2026,11,7),'n':201}], [self.hospital(datetime(2026,11,7,10))]]
        with patch('app_hospital.discharge_planning._local_today', return_value=date(2026,11,7)):
            result = self.service.hospitalization_overview(date_from='2026-11-01',date_to='2026-11-30',limit=1)
        self.assertEqual(result['date_counts'], {'2026-11-07':201})
        self.assertEqual(result['rows'][0]['urgencia'],'HOY')
        self.assertEqual(result['total'],201)
        grouping = self.cursor.execute.call_args_list[-2]
        self.assertIn('GROUP BY DATE(h.fecha_prevista_alta)', grouping.args[0])
        self.assertNotIn('LIMIT',grouping.args[0])
        self.assertEqual(grouping.args[1],(datetime(2026,11,1),datetime(2026,12,1)))

    def test_planning_changes_only_expected_date_and_locks_open_stay(self):
        self.cursor.fetchone.side_effect = [self.available(),self.hospital()]
        result = self.service.plan_discharge(1,'2026-11-08 09:30')
        query, values = self.cursor.execute.call_args_list[-1].args
        self.assertEqual(query,'UPDATE hospitalizaciones SET fecha_prevista_alta=%s WHERE hospitalizacion_id=%s')
        self.assertEqual(values,(datetime(2026,11,8,9,30),1))
        self.assertEqual(result['hospitalizacion_id'],1)
        self.assertIn('FOR UPDATE',self.cursor.execute.call_args_list[-2].args[0])
        self.open.assert_called_once_with(transaction=True)

    def test_remove_plan_does_not_close_stay_or_release_a_bed(self):
        self.cursor.fetchone.side_effect = [self.available(),self.hospital()]
        self.service.plan_discharge(1,None)
        queries = [call.args[0] for call in self.cursor.execute.call_args_list]
        self.assertEqual(self.cursor.execute.call_args.args[1],(None,1))
        self.assertFalse(any('asignaciones_camilla' in query for query in queries))

    def test_closed_missing_or_pre_admission_plans_never_write(self):
        for row, planned in [(None,'2026-11-08'),(self.hospital(closed=datetime(2026,11,1)),'2026-11-08'),
                              (self.hospital(),'2026-09-30')]:
            with self.subTest(row=row,planned=planned):
                self.cursor.reset_mock()
                self.cursor.fetchone.side_effect = [self.available(),row]
                with self.assertRaises(ServiceError): self.service.plan_discharge(1,planned)
                self.assertFalse(any(call.args[0].startswith('UPDATE') for call in self.cursor.execute.call_args_list))

    def test_disabled_extension_requires_explicit_admin_upgrade_before_planning(self):
        self.cursor.fetchone.return_value=None
        with self.assertRaisesRegex(ServiceError,'no está habilitada'):
            self.service.plan_discharge(1,'2026-11-08')
        self.assertFalse(any(call.args[0].startswith('ALTER') for call in self.cursor.execute.call_args_list))

    def test_extension_migration_is_idempotent_and_refreshes_metadata(self):
        self.cursor.fetchone.side_effect = [{'acquired':1},self.available(),self.available()]
        self.service._metadata['hospitalizaciones']=['old']
        result = self.service.enable_discharge_planning()
        self.assertFalse(result['changed'])
        self.assertNotIn('hospitalizaciones',self.service._metadata)
        self.assertFalse(any(call.args[0].startswith('ALTER') for call in self.cursor.execute.call_args_list))

    def test_new_extension_adds_only_nullable_datetime_and_does_not_seed_dates(self):
        self.cursor.fetchone.side_effect = [{'acquired':1},None,self.available()]
        self.assertTrue(self.service.enable_discharge_planning()['changed'])
        statements=[call.args[0] for call in self.cursor.execute.call_args_list]
        self.assertEqual([s for s in statements if s.startswith('ALTER')],
                         ['ALTER TABLE hospitalizaciones ADD COLUMN fecha_prevista_alta DATETIME NULL AFTER fecha_alta'])
        self.assertFalse(any(s.startswith(('UPDATE','INSERT','DELETE')) for s in statements))

    def test_bed_filters_keep_occupancy_and_operating_state_separate(self):
        self.cursor.fetchone.side_effect = [None,{'total':3,'ocupadas':0,'disponibles':3,'mantenimiento':0,'fuera_servicio':0}]
        self.cursor.fetchall.return_value=[]
        result=self.service.bed_overview(status='disponibles',search="%_' OR 1=1 --")
        query,params=self.cursor.execute.call_args.args
        self.assertIn('a.asignacion_id IS NULL',query)
        self.assertIn("ca.estado_operativo='OPERATIVA'",query)
        self.assertNotIn("%_' OR 1=1 --",query)
        self.assertEqual(params,("%_' OR 1=1 --",200,0))
        self.assertEqual(result['total'],3)

    def test_admission_options_exclude_used_consultations_and_patients_already_admitted(self):
        self.cursor.fetchall.return_value=[{'consulta_id':2,'paciente_id':3,'medico_id':4,'fecha_consulta':datetime(2026,11,1),
            'paciente':'Ana Pérez','expediente_clinico':'EXP-3','medico':'Elena Márquez','motivo':'Ingreso de prueba'}]
        result=self.service.hospitalization_admission_options()
        query=self.cursor.execute.call_args.args[0]
        self.assertIn('h.consulta_ingreso_id=c.consulta_id',query)
        self.assertIn('h.paciente_id=c.paciente_id AND h.fecha_alta IS NULL',query)
        self.assertIn('Ana Pérez',result[0]['label'])
        self.assertEqual(result[0]['medico_id'],4)

    def test_plan_permission_excludes_nursing_and_migration_is_superuser_only(self):
        self.service.require_login=True
        for role,expected in [('MEDICO',True),('RECEPCION',True),('ADMINISTRACION',True),('ENFERMERIA',False),('FARMACIA',False)]:
            self.service.session=Session(1,'qa',1,frozenset((role,)),'fingerprint')
            self.assertEqual(self.service.can('plan_discharge'),expected)
            self.assertEqual(self.service.can('admin'),role=='ADMINISTRACION')

    def test_effective_future_discharge_points_to_planning_before_any_procedure_call(self):
        for strict in (False,True):
            self.service.require_login=strict
            with self.subTest(require_login=strict), patch.object(self.service,'_authorize'):
                with self.assertRaisesRegex(ServiceError,'Para una salida futura usa Programar salida'):
                    self.service.run_workflow('alta_hospitalaria',{'hospitalizacion_id':1,'fecha':'2099-01-01 10:00','resumen':'Prueba'})
        self.open.assert_not_called()

    def test_invalid_filters_and_identifiers_fail_before_connecting(self):
        for task in [lambda:self.service.plan_discharge(True,'2026-11-08'),lambda:self.service.plan_discharge(1,'no fecha'),
                     lambda:self.service.hospitalization_overview(status='otra'),
                     lambda:self.service.hospitalization_overview(date_from='2026-11-08',date_to='2026-11-01'),
                     lambda:self.service.bed_overview(status='otra')]:
            with self.assertRaises(ServiceError): task()
        self.open.assert_not_called()


if __name__=='__main__': main()
