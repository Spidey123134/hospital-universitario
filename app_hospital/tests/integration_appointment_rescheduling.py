"""Validate rescheduling against the isolated local MySQL instance.

Run from the project root: python -m app_hospital.tests.integration_appointment_rescheduling
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from pathlib import Path
from secrets import token_urlsafe
from threading import Barrier
import unittest
from uuid import uuid4

from app_hospital.db import HospitalService, ServiceError, Settings, quote
from app_hospital.read_models import clinical_calendar_counts


class AppointmentReschedulingIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = 'hospital_reschedule_' + uuid4().hex
        cls.settings = Settings('127.0.0.1', 33087, 'root', '', schema)
        cls.fixture = HospitalService(cls.settings)
        with cls.fixture._connection(database=False) as connection, connection.cursor() as cursor:
            cursor.execute('SELECT @@port AS port, @@datadir AS directory')
            server = cursor.fetchone()
            datadir = Path(__file__).resolve().parents[2] / '.qa/mysqlData'
            if server['port'] != 33087 or Path(server['directory']).resolve() != datadir.resolve():
                raise RuntimeError('La instancia de pruebas no está en la carpeta aislada del proyecto.')
            cursor.execute('SELECT 1 FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s', (schema,))
            if cursor.fetchone():
                raise RuntimeError('Ya existe el esquema reservado para la prueba.')
        cls.addClassCleanup(cls.drop_schema)
        cls.fixture.install_demo()
        cls.actors = {}
        cls.credentials = {}
        for role in ('ADMINISTRACION', 'RECEPCION', 'MEDICO', 'LABORATORIO'):
            username = 'qa.citas.' + role.lower()
            password = 'QA9!' + token_urlsafe(22)
            email = username + '@example.com'
            personal_id = cls.fixture.create('personal', {
                'numero_empleado': 'QA-CITA-' + role, 'departamento_id': 1,
                'nombre': 'Prueba', 'apellido_paterno': role, 'puesto': role, 'email': email,
            })['lastrowid']
            if role == 'MEDICO':
                cls.fixture.create('medicos', {'medico_id': personal_id, 'cedula_profesional': 'CITA-QA-MEDICO'})
            role_id = cls.sql('SELECT rol_id FROM roles WHERE nombre=%s', (role,))[0]['rol_id']
            cls.fixture.create_user_account({
                'personal_id': personal_id, 'username': username, 'password': password,
                'roles': [role_id], 'email': email,
            })
            cls.credentials[role] = (username, password)
            cls.actors[role] = cls.actor(role)
        cls.day = date.today() + timedelta(days=30)

    @classmethod
    def actor(cls, role):
        service = HospitalService(cls.settings, require_login=True)
        service.login(*cls.credentials[role])
        return service

    @classmethod
    def drop_schema(cls):
        with cls.fixture._connection(database=False) as connection, connection.cursor() as cursor:
            cursor.execute('DROP DATABASE IF EXISTS ' + quote(cls.settings.database))

    @classmethod
    def sql(cls, statement, parameters=()):
        with cls.fixture._connection() as connection, connection.cursor() as cursor:
            cursor.execute(statement, parameters)
            return list(cursor.fetchall()) if cursor.description else cursor.lastrowid

    def patient(self):
        return self.fixture.create('pacientes', {
            'expediente_clinico': 'CITA-' + uuid4().hex[:14], 'nombre': 'Prueba',
            'apellido_paterno': 'Reprogramación', 'sexo': 'F', 'fecha_nacimiento': '1987-06-11',
        })['lastrowid']

    def at(self, day_offset, hour, minute=0):
        return datetime.combine(self.day + timedelta(days=day_offset), time(hour, minute))

    @staticmethod
    def schedule(actor, patient, doctor, start, minutes=30):
        return actor.run_workflow('agendar_cita', {
            'paciente_id': patient, 'medico_id': doctor,
            'inicio': start, 'fin': start + timedelta(minutes=minutes),
            'motivo': 'Revisión de prueba',
        })['id']

    @staticmethod
    def reschedule(actor, appointment, start, minutes=30):
        return actor.run_workflow('reprogramar_cita', {
            'cita_id': appointment, 'inicio': start, 'fin': start + timedelta(minutes=minutes),
        })

    def row(self, appointment):
        return self.sql(
            'SELECT cita_id,paciente_id,medico_id,inicio,fin,motivo,estado FROM citas WHERE cita_id=%s',
            (appointment,),
        )[0]

    def test_reception_moves_confirmed_appointment_and_calendar(self):
        reception = self.actors['RECEPCION']
        patient = self.patient()
        original_day, new_day = self.at(0, 10), self.at(1, 11)
        appointment = self.schedule(reception, patient, 1, original_day)
        reception.run_workflow('confirmar_cita', {'cita_id': appointment})
        original = self.row(appointment)
        marks = clinical_calendar_counts(reception, 'citas', paciente_id=patient)
        self.assertEqual((marks(original_day.date()), marks(new_day.date())), (1, 0))

        self.assertTrue(self.reschedule(reception, appointment, new_day)['success'])
        self.assertEqual(self.row(appointment), dict(original, inicio=new_day, fin=new_day + timedelta(minutes=30)))
        marks = clinical_calendar_counts(reception, 'citas', paciente_id=patient)
        self.assertEqual((marks(original_day.date()), marks(new_day.date())), (0, 1))
        rows = reception.clinical_activity('citas', desde=new_day.date(), hasta=new_day.date(),
                                           paciente_id=patient)['rows']
        self.assertEqual([row['cita_id'] for row in rows], [appointment])

    def test_medical_role_can_move_and_laboratory_cannot(self):
        patient = self.patient()
        doctor = self.actors['MEDICO']
        laboratory = self.actors['LABORATORIO']
        appointment = self.schedule(self.actors['RECEPCION'], patient, doctor.session.personal_id, self.at(2, 9))
        original = self.row(appointment)
        self.assertFalse(laboratory.can('workflow', 'reprogramar_cita'))
        with self.assertRaises(ServiceError):
            self.reschedule(laboratory, appointment, self.at(2, 13))
        self.assertEqual(self.row(appointment), original)
        self.assertTrue(self.reschedule(doctor, appointment, self.at(2, 13))['success'])
        self.assertEqual(self.row(appointment)['estado'], 'PROGRAMADA')

    def test_medical_session_scopes_patient_reads_and_actions_in_mysql(self):
        doctor = self.actors['MEDICO']
        reception = self.actors['RECEPCION']
        admin = self.actors['ADMINISTRACION']
        doctor_id = doctor.session.personal_id
        previous_patients = {row['paciente_id'] for row in doctor.browse('pacientes')['rows']}
        previous_appointments = {row['cita_id'] for row in doctor.clinical_activity('citas')['rows']}
        own, foreign = self.patient(), self.patient()
        start = self.at(8, 10)
        own_appointment = self.schedule(reception, own, doctor_id, start)
        foreign_appointment = self.schedule(reception, foreign, 1, self.at(9, 10))
        own_consultation = admin.create('consultas', {
            'paciente_id': own, 'medico_id': 1, 'fecha': start,
            'tipo': 'SEGUIMIENTO', 'motivo': 'Historial previo del paciente autorizado',
        })['lastrowid']
        admin.create('consultas', {'paciente_id': foreign, 'medico_id': 1, 'fecha': start,
                                  'tipo': 'SEGUIMIENTO', 'motivo': 'Consulta de otro paciente'})

        self.assertEqual(doctor.counts()['pacientes'], len(previous_patients) + 1)
        self.assertEqual({row['paciente_id'] for row in doctor.browse('pacientes')['rows']}, previous_patients | {own})
        self.assertEqual({row['cita_id'] for row in doctor.clinical_activity('citas')['rows']}, previous_appointments | {own_appointment})
        self.assertEqual(doctor.appointments_for_day(start.date())['total'], 1)
        self.assertEqual(doctor.appointments_for_day(self.at(9, 10).date())['total'], 0)
        calendar = clinical_calendar_counts(doctor, 'citas')
        self.assertEqual((calendar(start.date()), calendar(self.at(9, 10).date())), (1, 0))
        self.assertEqual({key for key, _ in doctor.reference_options('pacientes', 'paciente_id')}, previous_patients | {own})
        self.assertEqual([key for key, _ in doctor.workflow_options('agendar_cita', 'medico_id')], [doctor_id])
        self.assertEqual(doctor.report('expedientes')['rows'][0]['consulta_id'], own_consultation)
        for table in ('consultas', 'hospitalizaciones', 'asignaciones_camilla', 'notas_enfermeria', 'recetas',
                      'receta_detalle', 'dispensaciones', 'dispensacion_detalle', 'ordenes_procedimiento',
                      'resultados_procedimiento'):
            self.assertIsInstance(doctor.browse(table)['rows'], list, table)
        self.assertEqual([row['consulta_id'] for row in doctor.patient_record(own)['sections']['consultas']['rows']],
                         [own_consultation])
        self.assertFalse(doctor.clinical_activity('consultas')['rows'])
        self.assertTrue(all(row['paciente_id'] in (own, None) for row in doctor.bed_overview()['rows']))
        self.assertGreater(admin.counts()['pacientes'], doctor.counts()['pacientes'])

        with self.assertRaises(ServiceError):
            doctor.patient_record(foreign)
        with self.assertRaises(ServiceError):
            self.schedule(doctor, foreign, doctor_id, self.at(10, 9))
        with self.assertRaises(ServiceError):
            self.schedule(doctor, own, 1, self.at(10, 9))
        with self.assertRaises(ServiceError):
            self.reschedule(doctor, foreign_appointment, self.at(10, 9))
        with self.assertRaises(ServiceError):
            doctor.run_workflow('cancelar_cita', {'cita_id': foreign_appointment})
        with self.assertRaises(ServiceError):
            doctor.create('recetas', {'consulta_id': own_consultation, 'fecha_prescripcion': start})
        allergy = doctor.create('alergias_paciente', {'paciente_id': own, 'sustancia': 'Prueba',
                                                     'reaccion': 'Erupción de prueba',
                                                     'fecha_registro': start.date()})['lastrowid']
        with self.assertRaises(ServiceError):
            doctor.update('alergias_paciente', {'alergia_id': allergy}, {'paciente_id': foreign})
        self.assertTrue(self.schedule(doctor, own, doctor_id, self.at(10, 9)))

    def test_overlap_is_checked_for_doctor_and_patient_and_abutting_is_allowed(self):
        reception = self.actors['RECEPCION']
        patient, another_patient = self.patient(), self.patient()
        appointment = self.schedule(reception, patient, 1, self.at(3, 9))
        self.schedule(reception, another_patient, 1, self.at(3, 11))
        self.schedule(reception, patient, 2, self.at(3, 12))
        original = self.row(appointment)
        for start in (self.at(3, 10, 45), self.at(3, 11, 45)):
            with self.subTest(start=start), self.assertRaises(ServiceError):
                self.reschedule(reception, appointment, start)
            self.assertEqual(self.row(appointment), original)
        # Endpoints may touch, and the row moved in place is excluded from the lookup.
        self.assertTrue(self.reschedule(reception, appointment, self.at(3, 11, 30))['success'])
        self.assertTrue(self.reschedule(reception, appointment, self.at(3, 11, 40), minutes=20)['success'])

    def test_invalid_intervals_inactive_patients_and_finished_appointments_are_guarded(self):
        admin = self.actors['ADMINISTRACION']
        patient = self.patient()
        appointment = self.schedule(admin, patient, 1, self.at(4, 9))
        original = self.row(appointment)
        with self.assertRaises(ServiceError):
            self.reschedule(admin, appointment, self.at(4, 10), minutes=0)
        admin.delete('pacientes', {'paciente_id': patient})
        with self.assertRaises(ServiceError):
            self.reschedule(admin, appointment, self.at(4, 10))
        self.assertEqual(self.row(appointment), original)
        admin.update('pacientes', {'paciente_id': patient}, {'activo': 1})
        admin.run_workflow('cancelar_cita', {'cita_id': appointment})
        with self.assertRaises(ServiceError):
            self.reschedule(admin, appointment, self.at(4, 10))
        self.assertEqual(self.row(appointment), dict(original, estado='CANCELADA'))
        linked = self.schedule(admin, patient, 1, self.at(4, 11))
        admin.create('consultas', {'cita_id': linked, 'paciente_id': patient, 'medico_id': 1,
                                  'fecha': self.at(4, 11, 5), 'tipo': 'PROGRAMADA', 'motivo': 'Prueba'})
        linked_row = self.row(linked)
        with self.assertRaises(ServiceError):
            self.reschedule(admin, linked, self.at(4, 12))
        self.assertEqual(self.row(linked), linked_row)

    def test_agendar_and_reprogramar_cannot_occupy_the_same_interval(self):
        reception, second_reception = self.actors['RECEPCION'], self.actor('RECEPCION')
        for day in (5, 6):
            with self.subTest(day=day):
                patient, another_patient = self.patient(), self.patient()
                appointment = self.schedule(reception, patient, 1, self.at(day, 9))
                start = self.at(day, 11)
                simultaneous = Barrier(2)

                def attempt(operation):
                    simultaneous.wait(timeout=10)
                    try:
                        operation()
                    except ServiceError as error:
                        return str(error)
                    return None

                with ThreadPoolExecutor(max_workers=2) as pool:
                    moved = pool.submit(attempt, lambda: self.reschedule(reception, appointment, start))
                    booked = pool.submit(attempt, lambda: self.schedule(
                        second_reception, another_patient, 1, start + timedelta(minutes=5)))
                    outcomes = (moved.result(), booked.result())
                self.assertEqual(outcomes.count(None), 1, outcomes)
                self.assertEqual(len(self.sql(
                    "SELECT cita_id FROM citas WHERE medico_id=1 AND estado<>'CANCELADA' AND inicio<%s AND fin>%s",
                    (start + timedelta(minutes=35), start))), 1)


if __name__ == '__main__':
    unittest.main()
