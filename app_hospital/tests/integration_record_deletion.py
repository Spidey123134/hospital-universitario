"""Validate deletion only in an isolated MySQL instance and a disposable schema.

Run from the project root: python -m app_hospital.tests.integration_record_deletion
"""
from pathlib import Path
import secrets
import unittest
from uuid import uuid4

import pymysql

from app_hospital.db import HospitalService, ServiceError, Settings, quote
from app_hospital.user_accounts import hash_password


DELETE_TABLES = {
    'ADMINISTRACION': {'pacientes', 'personal', 'departamentos', 'especialidades', 'habitaciones',
                       'camillas', 'contactos_emergencia', 'aseguradoras', 'diagnosticos',
                       'medicamentos', 'proveedores', 'lotes_medicamento', 'procedimientos', 'factura_detalle'},
    'MEDICO': {'diagnosticos'},
    'RECEPCION': {'pacientes', 'contactos_emergencia', 'aseguradoras', 'factura_detalle'},
    'FARMACIA': {'medicamentos', 'proveedores', 'lotes_medicamento'},
    'LABORATORIO': {'procedimientos'},
    'ENFERMERIA': set(),
}


class RecordDeletionIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = 'hospital_delete_' + uuid4().hex
        settings = Settings('127.0.0.1', 33087, 'root', '', schema)
        cls.connection = pymysql.connect(host=settings.host, port=settings.port, user=settings.user,
                                         autocommit=True, cursorclass=pymysql.cursors.DictCursor)
        cls.addClassCleanup(cls.connection.close)
        project = Path(__file__).resolve().parents[2]
        server = cls.sql('SELECT @@port AS port, @@datadir AS datadir')[0]
        if server['port'] != 33087 or Path(server['datadir']).resolve() != (project / '.qa/mysqlData').resolve():
            raise RuntimeError('La instancia de pruebas no coincide con la carpeta aislada del proyecto.')
        if cls.sql('SELECT 1 FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s', (schema,)):
            raise RuntimeError('El esquema reservado para esta prueba ya existe.')
        cls.addClassCleanup(cls.sql, 'DROP DATABASE IF EXISTS ' + quote(schema))
        cls.fixture = HospitalService(settings)
        cls.fixture.install_demo()
        cls.sql('USE ' + quote(schema))

        cls.actors = {}
        for role in DELETE_TABLES:
            username = 'qa.delete.' + role.lower()
            password = 'Prueba9!' + secrets.token_hex(16)
            personal_id = cls.sql('INSERT INTO personal(numero_empleado,departamento_id,nombre,apellido_paterno,puesto) '
                                  'VALUES(%s,1,%s,%s,%s)', ('DEL-' + role, 'Prueba', 'Eliminación', role))
            user_id = cls.sql('INSERT INTO usuarios(personal_id,nombre_usuario,password_hash) VALUES(%s,%s,%s)',
                              (personal_id, username, hash_password(password)))
            cls.sql('INSERT INTO usuario_roles(usuario_id,rol_id) SELECT %s,rol_id FROM roles WHERE nombre=%s',
                    (user_id, role))
            actor = HospitalService(settings, require_login=True)
            actor.login(username, password)
            cls.actors[role] = actor

    @classmethod
    def sql(cls, query, parameters=()):
        with cls.connection.cursor() as cursor:
            cursor.execute(query, parameters)
            return list(cursor.fetchall()) if cursor.description else cursor.lastrowid

    def test_role_metadata_and_direct_history_access(self):
        for role, allowed in DELETE_TABLES.items():
            with self.subTest(role=role):
                actor = self.actors[role]
                tables = {table['name']: table for table in actor.tables() if table['can_delete']}
                self.assertEqual(set(tables), allowed)
                for name, table in tables.items():
                    self.assertEqual(table['delete_mode'], 'deactivate' if name in ('pacientes', 'personal') else 'delete')
                with self.assertRaisesRegex(ServiceError, 'perfil no tiene permiso'):
                    actor.delete('consultas', {'consulta_id': 1})
        with self.assertRaisesRegex(ServiceError, 'conserva sus registros'):
            self.fixture.delete('consultas', {'consulta_id': 1})

    def test_patient_deactivation_preserves_history_and_admin_self_protection(self):
        reception = self.actors['RECEPCION']
        patient = self.sql('SELECT paciente_id FROM consultas LIMIT 1')[0]
        history = self.sql('SELECT consulta_id FROM consultas WHERE paciente_id=%s', (patient['paciente_id'],))
        self.assertEqual(reception.delete('pacientes', patient), {'affected': 1})
        self.assertEqual(self.sql('SELECT activo FROM pacientes WHERE paciente_id=%s', (patient['paciente_id'],)),
                         [{'activo': 0}])
        self.assertEqual(self.sql('SELECT consulta_id FROM consultas WHERE paciente_id=%s', (patient['paciente_id'],)),
                         history)
        admin = self.actors['ADMINISTRACION']
        with self.assertRaisesRegex(ServiceError, 'registro personal actual'):
            admin.delete('personal', {'personal_id': admin.session.personal_id})

    def test_laboratory_deletes_only_unused_laboratory_studies(self):
        laboratory = self.actors['LABORATORIO']
        studied = self.sql("SELECT p.procedimiento_id FROM procedimientos p JOIN ordenes_procedimiento o "
                           "USING(procedimiento_id) WHERE p.tipo='LABORATORIO' LIMIT 1")[0]
        with self.assertRaisesRegex(ServiceError, 'datos relacionados'):
            laboratory.delete('procedimientos', studied)
        imaging = self.sql("INSERT INTO procedimientos(codigo,nombre,tipo,precio_referencia) "
                           "VALUES('DEL-IMG','Prueba','IMAGEN',5)")
        with self.assertRaisesRegex(ServiceError, 'tipo Laboratorio'):
            laboratory.delete('procedimientos', {'procedimiento_id': imaging})
        disposable = laboratory.create('procedimientos', {'codigo': 'DEL-LAB', 'nombre': 'Prueba',
                                                           'tipo': 'LABORATORIO', 'precio_referencia': 5})['lastrowid']
        key = {'procedimiento_id': disposable}
        self.assertEqual(laboratory.delete('procedimientos', key), {'affected': 1})
        with self.assertRaisesRegex(ServiceError, 'ya no existe'):
            laboratory.delete('procedimientos', key)

    def test_invoice_requires_complete_key_and_open_state(self):
        reception = self.actors['RECEPCION']
        closed = self.sql("SELECT d.factura_id,d.renglon FROM factura_detalle d JOIN facturas f USING(factura_id) "
                          "WHERE f.estado<>'ABIERTA' LIMIT 1")[0]
        with self.assertRaisesRegex(ServiceError, 'factura ABIERTA'):
            reception.delete('factura_detalle', closed)
        invoice = reception.create('facturas', {'folio': 'DEL-PRUEBA', 'paciente_id': 1})['lastrowid']
        for line in (1, 2):
            reception.create('factura_detalle', {'factura_id': invoice, 'renglon': line,
                             'descripcion': 'Prueba', 'cantidad': 1, 'precio_unitario': 5})
        with self.assertRaisesRegex(ServiceError, 'identificador completo'):
            reception.delete('factura_detalle', {'factura_id': invoice})
        self.assertEqual(reception.delete('factura_detalle', {'factura_id': invoice, 'renglon': 1}), {'affected': 1})
        self.assertEqual(self.sql('SELECT renglon FROM factura_detalle WHERE factura_id=%s', (invoice,)), [{'renglon': 2}])

    def test_pharmacy_keeps_lots_with_movement_history(self):
        pharmacy = self.actors['FARMACIA']
        used = self.sql('SELECT lote_id FROM movimientos_inventario LIMIT 1')[0]
        with self.assertRaisesRegex(ServiceError, 'datos relacionados'):
            pharmacy.delete('lotes_medicamento', used)
        lot = pharmacy.create('lotes_medicamento', {'medicamento_id': 1, 'proveedor_id': 1,
                              'numero_lote': 'DEL-LOTE', 'fecha_recepcion': '2026-01-01',
                              'fecha_caducidad': '2030-01-01', 'costo_unitario': 5})['lastrowid']
        self.assertEqual(pharmacy.delete('lotes_medicamento', {'lote_id': lot}), {'affected': 1})
        self.assertEqual(self.sql('SELECT lote_id FROM lotes_medicamento WHERE lote_id=%s', (used['lote_id'],)), [used])

    def test_nonstandard_cascade_is_blocked(self):
        nursery = self.fixture.create('departamentos', {'codigo': 'DEL-CAS', 'nombre': 'Prueba de relación'})['lastrowid']
        self.sql('CREATE TABLE prueba_cascada (departamento_id INT UNSIGNED PRIMARY KEY, '
                 'FOREIGN KEY (departamento_id) REFERENCES departamentos(departamento_id) ON DELETE CASCADE) ENGINE=InnoDB')
        self.addCleanup(self.sql, 'DROP TABLE prueba_cascada')
        self.sql('INSERT INTO prueba_cascada VALUES(%s)', (nursery,))
        with self.assertRaisesRegex(ServiceError, 'configuración de relaciones'):
            self.actors['ADMINISTRACION'].delete('departamentos', {'departamento_id': nursery})
        self.assertEqual(self.sql('SELECT departamento_id FROM prueba_cascada'), [{'departamento_id': nursery}])


if __name__ == '__main__':
    unittest.main()
