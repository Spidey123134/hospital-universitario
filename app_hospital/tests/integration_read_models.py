"""Prueba las nuevas lecturas en una base UUID propia, nunca en la del equipo.

Uso: python -m app_hospital.tests.integration_read_models --user root --port 3306
La contraseña se obtiene de MYSQL_PWD. Solo se eliminan la base y la cuenta
efímeras creadas y verificadas por esta ejecución.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import uuid

import pymysql

from app_hospital.catalog import TABLES
from app_hospital.db import HospitalService, PROJECT, ServiceError, Settings, quote
from app_hospital.read_models import clinical_calendar_counts


class ReadModelsQA:
    def __init__(self, args):
        self.args, self.checks = args, []
        self.database = 'hospital_prueba_' + uuid.uuid4().hex
        self.password = os.environ.get('MYSQL_PWD', '')
        self.settings = Settings(args.host,args.port,args.user,self.password,self.database)
        self.service = HospitalService(self.settings)
        self.admin = pymysql.connect(host=args.host,port=args.port,user=args.user,password=self.password,
            charset='utf8mb4',autocommit=True,cursorclass=pymysql.cursors.DictCursor)
        self.owned = False
        self.account = None
        self.account_host = None
        self.owned_account = False
        self.report = {'inicio_utc':datetime.now(timezone.utc).isoformat(), 'base_temporal':self.database}

    def sql(self, statement, params=None):
        with self.admin.cursor() as cursor:
            cursor.execute(statement.replace('@DB@', quote(self.database)), params)
            return list(cursor.fetchall()) if cursor.description else []

    def scalar(self, statement, params=None):
        return next(iter(self.sql(statement,params)[0].values()))

    def check(self, label, condition):
        self.checks.append({'nombre':label,'correcta':bool(condition)})
        if not condition:
            raise AssertionError(label)

    def reject(self, label, task):
        try:
            task()
        except ServiceError:
            self.check(label,True)
        else:
            self.check(label,False)

    def snapshot(self, database):
        with self.admin.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) AS n FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s',(database,))
            if not cursor.fetchone()['n']:
                return None
            result = {}
            for table in TABLES:
                cursor.execute('SELECT * FROM '+quote(database)+'.'+quote(table))
                rows=sorted(json.dumps(row,sort_keys=True,ensure_ascii=False,default=str) for row in cursor.fetchall())
                result[table]=hashlib.sha256('\n'.join(rows).encode('utf-8')).hexdigest()
            return result

    def invoice(self, label, amount, state='ABIERTA', paid=None):
        invoice=self.service.create('facturas',{'paciente_id':1,'folio':'QA-LECT-'+label+'-'+uuid.uuid4().hex[:8],
            'fecha':'2037-02-10 09:00:00'})['lastrowid']
        self.service.create('factura_detalle',{'factura_id':invoice,'renglon':1,'descripcion':'Consulta de revisión',
            'cantidad':1,'precio_unitario':str(amount)})
        if state=='EMITIDA':
            self.service.run_workflow('emitir_factura',{'factura_id':invoice})
        elif state=='ANULADA':
            self.service.run_workflow('anular_factura',{'factura_id':invoice})
        if paid is not None:
            self.service.run_workflow('registrar_pago',{'factura_id':invoice,'fecha':'2037-02-10 10:00:00',
                'monto':str(paid),'metodo':'EFECTIVO','referencia':None})
        return invoice

    def prepare(self):
        self.check('La base UUID propia estaba libre',self.scalar('SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s',(self.database,))==0)
        self.owned=True
        installed=self.service.install_demo()
        self.check('La copia de prueba empieza con 36 tablas y 789 filas',installed['table_count']==36 and installed['total_rows']==789)
        self.balance_before=self.scalar("SELECT COALESCE(SUM(saldo),0) FROM @DB@.v_facturas_saldo WHERE paciente_id=1 AND estado='EMITIDA'")
        self.open_invoice=self.invoice('ABIERTA',Decimal('100.00'))
        self.annulled_invoice=self.invoice('ANULADA',Decimal('50.00'),'ANULADA')
        self.issued_invoice=self.invoice('EMITIDA',Decimal('30.00'),'EMITIDA',Decimal('10.00'))
        self.new_consult=self.service.create('consultas',{'paciente_id':1,'medico_id':1,'tipo':'URGENCIA',
            'fecha':'2037-02-10 11:00:00','motivo':'Revisión del historial'})['lastrowid']
        self.empty_recipe=self.service.create('recetas',{'consulta_id':self.new_consult,'fecha_prescripcion':'2037-02-10 11:10:00'})['lastrowid']
        self.empty_patient=self.service.create('pacientes',{'expediente_clinico':'QA-SIN-'+uuid.uuid4().hex[:8],
            'nombre':'Teresa','apellido_paterno':'Pérez','fecha_nacimiento':'1990-01-01','sexo':'F'})['lastrowid']
        self.literal_patient=self.service.create('pacientes',{'expediente_clinico':'QA-LIT-'+uuid.uuid4().hex[:8],
            'nombre':'Agenda %_ Literal','apellido_paterno':'García','fecha_nacimiento':'1990-01-01','sexo':'F'})['lastrowid']
        self.service.update('pacientes',{'paciente_id':self.empty_patient},{'activo':0})
        self.day=date(2037,2,12)
        def appointment(patient,doctor,start,end):
            return self.service.run_workflow('agendar_cita',{'paciente_id':patient,'medico_id':doctor,
                'inicio':start,'fin':end,'motivo':'Consulta de seguimiento'})['id']
        self.previous_night=appointment(1,1,'2037-02-11 23:45:00','2037-02-12 00:15:00')
        self.same_day=appointment(1,1,'2037-02-12 10:00:00','2037-02-12 10:30:00')
        self.next_night=appointment(1,1,'2037-02-12 23:45:00','2037-02-13 00:15:00')
        self.ends_at_midnight=appointment(2,2,'2037-02-11 22:00:00','2037-02-12 00:00:00')
        self.starts_next_midnight=appointment(2,2,'2037-02-13 00:00:00','2037-02-13 00:30:00')
        self.literal_appointment=appointment(self.literal_patient,1,'2037-02-12 14:00:00','2037-02-12 14:30:00')
        self.service.run_workflow('confirmar_cita',{'cita_id':self.same_day})

    def patient_tests(self):
        before=self.snapshot(self.database)
        record=self.service.patient_record(1,limit=1)
        self.check('El expediente devuelve identidad y nombre completo',record['patient']['paciente_id']==1 and bool(record['patient']['nombre_completo']))
        self.check('El expediente contiene las nueve secciones acordadas',set(record['sections'])=={'contactos','alergias','polizas','citas','consultas','recetas','estudios','hospitalizaciones','facturas'})
        self.check('Las secciones ofrecen columnas utilizables también cuando están vacías',all(section['columns'] and all(set(section['columns']).issubset(row) for row in section['rows']) for section in record['sections'].values()))
        self.check('El límite de una fila no sustituye el total de contactos',len(record['sections']['contactos']['rows'])==1 and record['sections']['contactos']['total']==2 and record['sections']['contactos']['truncated'])
        self.check('Ninguna sección supera su límite',all(len(section['rows'])<=1 for section in record['sections'].values()))
        expected_consults=self.scalar('SELECT COUNT(*) FROM @DB@.consultas WHERE paciente_id=1')
        expected_recipes=self.scalar('SELECT COUNT(*) FROM @DB@.recetas r JOIN @DB@.consultas c ON c.consulta_id=r.consulta_id WHERE c.paciente_id=1')
        self.check('El resumen cuenta consultas y encabezados sin multiplicarlos',record['summary']['consultas_count']==expected_consults and record['summary']['recetas_count']==expected_recipes)
        self.check('El resumen excluye cuentas abiertas y anuladas del saldo exigible',record['summary']['saldo_pendiente']==self.balance_before+Decimal('20.00'))
        self.check('El saldo mantiene precisión decimal',isinstance(record['summary']['saldo_pendiente'],Decimal))
        full=self.service.patient_record(1)
        self.check('Una receta sin medicamentos aparece en el expediente',any(row['receta_id']==self.empty_recipe and row['renglon'] is None for row in full['sections']['recetas']['rows']))
        self.check('Los renglones de medicamentos no se confunden con encabezados',full['sections']['recetas']['total']>full['summary']['recetas_count'] and 'fila' in full['sections']['recetas']['description'])
        self.check('Las facturas conservan sus estados individuales',{'ABIERTA','EMITIDA','ANULADA'}.issubset({row['estado'] for row in full['sections']['facturas']['rows']}))
        empty=self.service.patient_record(self.empty_patient)
        self.check('Un paciente inactivo puede consultar su historial',empty['patient']['activo']==0)
        self.check('Un expediente sin historial devuelve secciones vacías y totales cero',all(section['total']==0 and section['rows']==[] and not section['truncated'] for section in empty['sections'].values()))
        self.reject('Un paciente inexistente produce un mensaje comprensible',lambda:self.service.patient_record(4294967295))
        self.check('Leer expedientes no cambia ninguna fila de la copia',self.snapshot(self.database)==before)

    def agenda_tests(self):
        before=self.snapshot(self.database)
        agenda=self.service.appointments_for_day(self.day)
        expected={self.previous_night,self.same_day,self.next_night,self.literal_appointment}
        returned={row['cita_id'] for row in agenda['rows']}
        self.check('La agenda incluye las citas que cruzan medianoche por ambos lados',returned==expected)
        self.check('Los límites de medianoche son exclusivos',self.ends_at_midnight not in returned and self.starts_next_midnight not in returned)
        self.check('La agenda muestra nombres y expediente',all(row['paciente'] and row['medico'] and row['expediente_clinico'] for row in agenda['rows']))
        self.check('Los conteos por estado corresponden al total filtrado',agenda['total']==4 and sum(agenda['counts'].values())==4 and agenda['counts']['CONFIRMADA']==1 and agenda['counts']['PROGRAMADA']==3)
        first=self.service.appointments_for_day(self.day,limit=2)
        second=self.service.appointments_for_day(self.day,limit=2,offset=2)
        self.check('La paginación tiene orden estable y conserva el total',first['total']==4 and second['total']==4 and len(first['rows'])==2 and len(second['rows'])==2 and {row['cita_id'] for row in first['rows']}.isdisjoint(row['cita_id'] for row in second['rows']) and first['rows']+second['rows']==agenda['rows'])
        distant=self.service.appointments_for_day(self.day,limit=2,offset=100)
        self.check('Una página posterior al final sigue informando el total',distant['rows']==[] and distant['total']==4)
        confirmed=self.service.appointments_for_day(self.day,estado='CONFIRMADA',medico_id=1)
        self.check('Estado y médico se filtran en la base',confirmed['total']==1 and confirmed['rows'][0]['cita_id']==self.same_day and confirmed['counts']['CONFIRMADA']==1)
        literal=self.service.appointments_for_day(self.day,search='%_')
        self.check('Porcentaje y guion bajo se buscan literalmente',literal['total']==1 and literal['rows'][0]['cita_id']==self.literal_appointment)
        injected=self.service.appointments_for_day(self.day,search="%' OR 1=1 --")
        self.check('El texto de búsqueda no puede convertirse en SQL',injected['total']==0 and injected['rows']==[])
        none=self.service.appointments_for_day('2037-03-01')
        self.check('Un día sin citas tiene cero en todos los estados',none['total']==0 and none['rows']==[] and all(n==0 for n in none['counts'].values()))
        previous, following = self.day - timedelta(days=1), self.day + timedelta(days=1)
        marks = clinical_calendar_counts(self.service, 'citas')
        one_row = self.service.clinical_activity('citas', desde=self.day, hasta=self.day, limit=1)
        self.check('El calendario cuenta las citas de cada día aunque se muestre una sola fila',
                   len(one_row['rows']) == 1 and one_row['total'] == marks(self.day)
                   and [marks(day) for day in (previous, self.day, following)] == [2, 4, 2])
        exclusive = clinical_calendar_counts(self.service, 'citas', paciente_id=2, medico_id=2,
                                             estado='PROGRAMADA', search='seguimiento')
        self.check('El calendario respeta filtros y no suma al día siguiente una cita que termina a medianoche',
                   [exclusive(day) for day in (previous, self.day, following)] == [1, 0, 1])
        consultations = clinical_calendar_counts(self.service, 'consultas', paciente_id=1,
                                                 tipo='URGENCIA', search='Revisión del historial')
        self.check('El calendario de consultas marca la fecha registrada según tipo, paciente y búsqueda',
                   consultations(date(2037, 2, 10)) == 1 and consultations(date(2037, 2, 11)) == 0)
        self.check('Leer la agenda no cambia ninguna fila de la copia',self.snapshot(self.database)==before)

    def readonly_tests(self):
        self.account='hospital_read_'+uuid.uuid4().hex[:16]
        self.account_host=self.scalar("SELECT SUBSTRING_INDEX(USER(),'@',-1)")
        password=secrets.token_urlsafe(28)
        self.sql('CREATE USER %s@%s IDENTIFIED BY %s',(self.account,self.account_host,password))
        self.owned_account=True
        self.sql('GRANT SELECT, SHOW VIEW ON '+quote(self.database)+'.* TO %s@%s',(self.account,self.account_host))
        reader=HospitalService(Settings(self.args.host,self.args.port,self.account,password,self.database))
        self.check('La cuenta de consulta se reconoce como solo lectura',reader.validate_schema()['read_only'])
        self.check('La cuenta SELECT puede abrir un expediente completo',len(reader.patient_record(1)['sections'])==9)
        self.check('La cuenta SELECT puede consultar la agenda',reader.appointments_for_day(self.day)['total']==4)
        self.check('La cuenta SELECT puede consultar las marcas del calendario',
                   clinical_calendar_counts(reader, 'citas')(self.day) == 4)
        before=self.snapshot(self.database)
        self.reject('La cuenta SELECT sigue sin poder editar pacientes',lambda:reader.update('pacientes',{'paciente_id':1},{'nombre':'No permitido'}))
        self.check('El intento de escritura SELECT conserva todas las filas',self.snapshot(self.database)==before)

    def run(self):
        original=self.snapshot('hospital_universitario')
        try:
            for phase in (self.prepare,self.patient_tests,self.agenda_tests,self.readonly_tests):
                self.report['etapa']=phase.__name__
                phase()
            self.report['etapa']='completada'
        except Exception as error:
            self.report['tipo_error']=type(error).__name__
            self.checks.append({'nombre':'La secuencia completa termina','correcta':False})
        finally:
            try:
                self.check('La base original del equipo permanece intacta',self.snapshot('hospital_universitario')==original)
            except Exception:
                self.checks.append({'nombre':'Se pudo verificar la base original','correcta':False})
            if self.owned_account:
                try:
                    self.sql('DROP USER %s@%s',(self.account,self.account_host))
                    self.checks.append({'nombre':'Se elimina solo la cuenta efímera propia','correcta':True})
                except Exception:
                    self.checks.append({'nombre':'Se elimina solo la cuenta efímera propia','correcta':False})
            if self.owned and re.fullmatch(r'hospital_prueba_[a-f0-9]{32}',self.database):
                try:
                    self.sql('DROP DATABASE '+quote(self.database))
                    gone=self.scalar('SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s',(self.database,))==0
                    self.checks.append({'nombre':'Se elimina solo la base UUID propia','correcta':gone})
                except Exception:
                    self.checks.append({'nombre':'Se elimina solo la base UUID propia','correcta':False})
            self.admin.close()
        total=len(self.checks);passed=sum(check['correcta'] for check in self.checks)
        self.report.update(fin_utc=datetime.now(timezone.utc).isoformat(),estado='APROBADO' if passed==total else 'FALLIDO',
            resumen={'total':total,'correctas':passed,'fallidas':total-passed},pruebas=self.checks,
            huellas_sha256={name:hashlib.sha256((PROJECT/name).read_bytes()).hexdigest() for name in (
                'app_hospital/db.py','app_hospital/read_models.py','app_hospital/tests/integration_read_models.py','hospital_demostracion.sql')})
        self.args.output.write_text(json.dumps(self.report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'estado':self.report['estado'],'resumen':self.report['resumen'],'etapa':self.report['etapa']},ensure_ascii=False))
        return 0 if passed==total else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=3306)
    parser.add_argument('--user',required=True)
    parser.add_argument('--output',type=Path,default=PROJECT/'VALIDACION_LECTURAS.json')
    return ReadModelsQA(parser.parse_args()).run()


if __name__=='__main__':
    raise SystemExit(main())
