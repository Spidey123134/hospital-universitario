"""Comprueba tareas del navegador contra un esquema académico temporal."""
from argparse import ArgumentParser
from contextlib import contextmanager
from csv import DictReader
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from secrets import token_hex, token_urlsafe
import socket
from threading import Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlencode, urlsplit

import uvicorn

from app_hospital.db import HospitalService, quote, split_sql_script
from app_web.app import create_app


@contextmanager
def temporary_hospital(settings):
    schema = 'hu_web_prueba_' + token_hex(8)
    service = HospitalService(replace(settings, database=schema))
    snapshot = Path(__file__).resolve().parents[2] / 'entrega_base/hospital_universitario_exposicion.sql'
    sql = snapshot.read_text(encoding='utf-8-sig').replace('hospital_universitario_exposicion', schema)
    created = False
    try:
        with service._connection(database=False) as connection, connection.cursor() as cursor:
            for statement in split_sql_script(sql):
                cursor.execute(statement)
                if statement.startswith('CREATE DATABASE'):
                    created = True
                while cursor.nextset():
                    pass
        service.validate_schema()
        yield service
    finally:
        if created:
            with service._connection(database=False) as connection, connection.cursor() as cursor:
                cursor.execute(f'DROP DATABASE {quote(schema)}')


@contextmanager
def local_server(app):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level='error'))
        runner = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        runner.start()
        try:
            deadline = monotonic() + 10
            while not server.started and runner.is_alive() and monotonic() < deadline:
                sleep(.05)
            if not server.started:
                raise RuntimeError('El servidor de prueba no inició.')
            yield f'http://127.0.0.1:{port}'
        finally:
            server.should_exit = True
            runner.join(10)


def sessions(service):
    password = token_urlsafe(24)
    person, _label = service.bootstrap_options()[0]
    service.bootstrap_superuser(dict(personal_id=person, username='admin_expo',
                                     password=password, email='admin.expo@example.com'))
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT rol_id FROM roles WHERE nombre='MEDICO'")
        role = cursor.fetchone()['rol_id']
        cursor.execute('SELECT personal_id FROM personal WHERE puesto=%s AND personal_id<>%s ORDER BY personal_id LIMIT 1',
                       ('MEDICO', person))
        physician = cursor.fetchone()['personal_id']
    service.create_user_account(dict(personal_id=physician, nombre_usuario='medico_expo',
                                     email='medico.expo@example.com', password=password,
                                     roles=[role], activo=True))
    return password, int(physician)


def browser_checks(url, service, password, doctor, captures):
    from playwright.sync_api import expect, sync_playwright

    def sign_in(tab, user):
        tab.goto(url+'/entrar')
        tab.locator('[name=username]').fill(user)
        tab.locator('[name=password]').fill(password)
        tab.locator('form[action="/entrar"] button[type=submit]').click()
        expect(tab).to_have_url(url+'/')

    def fill_choice(tab, name, text):
        area = tab.locator('[data-lookup]').filter(has=tab.locator(f'input[name="{name}"]'))
        area.locator('[data-query]').fill(text)
        found = area.locator('[data-results] button').filter(has_text=text).first
        expect(found).to_be_visible()
        found.click()

    def save(tab):
        tab.get_by_role('button', name='Guardar', exact=True).click()

    def download_rows(tab, name, filename):
        with tab.expect_download() as pending:
            tab.get_by_role('link', name=name, exact=True).click()
        download = pending.value
        assert download.suggested_filename == filename
        return list(DictReader(download.path().read_text(encoding='utf-8-sig').splitlines(keepends=True)))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        client = browser.new_context(viewport={'width':1366,'height':768})
        tab = client.new_page()
        uncaught = []
        tab.on('pageerror', lambda error: uncaught.append(str(error)))
        sign_in(tab, 'admin_expo')
        assert tab.locator('#home-patient option').count() > 1
        for title, path in [('Inicio','/'),('Pacientes','/pacientes'),('Citas','/citas'),
                            ('Atención médica','/atencion'),('Hospitalización','/hospitalizacion'),
                            ('Enfermería','/enfermeria'),('Farmacia','/farmacia'),
                            ('Estudios','/laboratorio'),('Cobros','/cobros'),('Administración','/administracion')]:
            result = tab.goto(url+path, wait_until='networkidle')
            assert result.status == 200, (path,result.status)
            if path in ('/pacientes','/citas','/atencion','/hospitalizacion','/enfermeria','/farmacia','/laboratorio','/cobros'):
                expect(tab.locator('details.list-filters').first).to_be_visible()
                assert not tab.locator('details.list-filters[open]').count(), path
            if captures:
                filename = 'inicio' if path == '/' else path[1:]
                tab.screenshot(path=str(captures/f'{filename}.png'), animations='disabled')
        tab.goto(url+'/pacientes')
        tab.get_by_role('link',name='Registrar paciente').click()
        for field, value in {'nombre':'Alma Prueba','apellido_paterno':'Luna',
                             'apellido_materno':'Ríos','expediente_clinico':'WEB-VERIF-01',
                             'fecha_nacimiento':'1973-01-23','email':'alma@example.com'}.items():
            tab.locator(f'[name="{field}"]').fill(value)
        tab.locator('[name=sexo]').select_option('F')
        save(tab)
        expect(tab.locator('h1')).to_have_text('Alma Prueba Luna Ríos')
        record_path = tab.url.removeprefix(url)
        patient_id = int(record_path.rsplit('/',1)[1])
        tab.goto(url+'/pacientes?q=WEB-VERIF-01')
        tab.get_by_role('link',name='Alma Prueba Luna Ríos').click()
        expect(tab.get_by_role('link', name='Volver a pacientes')).to_have_attribute('href', '/pacientes?q=WEB-VERIF-01')
        tab.get_by_role('link', name='Dar de baja', exact=True).click()
        expect(tab.get_by_text('WEB-VERIF-01', exact=False)).to_be_visible()
        tab.get_by_role('link', name='Cancelar', exact=True).click()
        expect(tab.get_by_text('Activo', exact=True)).to_be_visible()
        tab.get_by_role('link', name='Dar de baja', exact=True).click()
        tab.get_by_role('button', name='Dar de baja', exact=True).click()
        expect(tab.get_by_role('status')).to_have_text('Paciente dado de baja.')
        expect(tab.get_by_text('Inactivo', exact=True)).to_be_visible()
        expect(tab.get_by_role('link', name='Agendar cita', exact=True)).to_have_count(0)
        tab.get_by_role('link', name='Reactivar', exact=True).click()
        tab.get_by_role('button', name='Reactivar', exact=True).click()
        expect(tab.get_by_role('status')).to_have_text('Paciente reactivado.')
        expect(tab.get_by_role('link', name='Volver a pacientes')).to_have_attribute('href', '/pacientes?q=WEB-VERIF-01')
        tab.get_by_role('link',name='Agendar cita',exact=True).click()
        with service._connection() as connection, connection.cursor() as cursor:
            cursor.execute('SELECT nombre,apellido_paterno,apellido_materno FROM personal WHERE personal_id=%s', (doctor,))
            parts = cursor.fetchone()
        doctor_name = ' '.join(part for part in parts.values() if part)
        chooser = tab.locator('[data-lookup]').filter(has=tab.locator('[name=medico_id]'))
        chooser.get_by_role('button', name='Ver opciones').click()
        expect(chooser.locator('[data-results] button').filter(has_text=doctor_name).first).to_be_visible()
        fill_choice(tab, 'medico_id', doctor_name)
        appointment_day = date.today()-timedelta(days=2)
        tab.locator('[name=inicio]').fill(f'{appointment_day}T08:30')
        tab.locator('[name=fin]').fill(f'{appointment_day}T09:00')
        tab.locator('[name=motivo]').fill('Revisión académica')
        save(tab)
        expect(tab).to_have_url(url+record_path)
        agenda_params = dict(q='WEB-VERIF-01', paciente_id=patient_id, medico_id=doctor, estado='PROGRAMADA')
        tab.goto(url+'/citas?'+urlencode(dict(agenda_params, dia='2026-01-31', mes='2026-01', offset=25)))
        tab.get_by_role('link', name='Día siguiente', exact=True).click()
        assert parse_qs(urlsplit(tab.url).query) == {
            key: [str(value)] for key, value in dict(agenda_params, dia='2026-02-01', mes='2026-02').items()
        }
        expect(tab.get_by_role('heading', name='Febrero de 2026')).to_be_visible()
        tab.get_by_role('link', name='Día anterior', exact=True).click()
        expect(tab.locator('[name=dia]')).to_have_value('2026-01-31')
        tab.get_by_role('link', name='Hoy', exact=True).click()
        expect(tab.locator('[name=dia]')).to_have_value(date.today().isoformat())
        tab.goto(url+'/citas?'+urlencode(dict(agenda_params, dia=appointment_day, mes=appointment_day.strftime('%Y-%m'))))
        expect(tab.get_by_role('link', name=f'{appointment_day:%d/%m/%Y}, 1 registros')).to_be_visible()
        appointments = download_rows(tab, 'Exportar página a CSV', 'citas.csv')
        assert [row['Motivo'] for row in appointments] == ['Revisión académica']
        tab.goto(url+'/citas?offset=25')
        page_patients = tab.locator('[data-tour="activity-list"] h2').all_text_contents()
        assert page_patients
        assert [row['Paciente'] for row in download_rows(tab, 'Exportar página a CSV', 'citas.csv')] == page_patients
        tab.goto(url+record_path)
        tab.locator('details > summary').filter(has_text='Citas').first.click()
        patient_appointments = download_rows(tab, 'Exportar CSV de Citas', f'expediente-{patient_id}-citas.csv')
        assert [row['Motivo'] for row in patient_appointments] == ['Revisión académica']
        tab.get_by_role('link',name='Ver citas',exact=True).first.click()
        tab.get_by_role('link',name='Registrar consulta',exact=True).click()
        expect(tab.locator('[name=tipo]')).to_have_value('PROGRAMADA')
        tab.locator('[name=motivo]').fill('Consulta académica')
        save(tab)
        expect(tab.get_by_role('link',name='Emitir receta')).to_be_visible()
        tab.get_by_role('link',name='Emitir receta').click()
        with service._connection() as connection, connection.cursor() as cursor:
            cursor.execute('SELECT medicamento_id, principio_activo FROM medicamentos ORDER BY medicamento_id LIMIT 1')
            medicine = cursor.fetchone()
        tab.locator('[name=medicamento_id]').select_option(str(medicine['medicamento_id']))
        for field, value in {'dosis':'Una unidad','frecuencia':'Según indicación',
                             'duracion_dias':'1','via_administracion':'Oral','cantidad_prescrita':'1'}.items():
            tab.locator(f'[name="{field}"]').fill(value)
        tab.get_by_role('button', name='Guardar receta', exact=True).click()
        expect(tab.get_by_role('status')).to_contain_text('guardado')
        expect(tab.get_by_role('heading',name=medicine['principio_activo'],exact=False)).to_be_visible()
        expect(tab.get_by_text('0 de 1 entregadas · 1 pendientes')).to_be_visible()
        tab.goto(url+f'/atencion?paciente_id={patient_id}&tipo=PROGRAMADA')
        consultations = download_rows(tab, 'Exportar página a CSV', 'consultas.csv')
        assert [row['Motivo'] for row in consultations] == ['Consulta académica']

        doctor_client = browser.new_context(viewport={'width':1024,'height':768})
        physician = doctor_client.new_page()
        sign_in(physician, 'medico_expo')
        assume = physician.goto(url+record_path)
        assert assume.status == 200
        expect(physician.locator('h1')).to_have_text('Alma Prueba Luna Ríos')
        expect(physician.get_by_role('link', name='Dar de baja', exact=True)).to_have_count(0)
        assert physician.goto(url+f'{record_path}/estado/baja').status == 403
        assert physician.get_by_role('navigation',name='Navegación principal').get_by_text('Cobros').count() == 0
        assert physician.goto(url+'/cobros').status == 403
        assert physician.goto(url+'/administracion/usuarios').status == 403
        assert physician.request.post(url+'/registros/pacientes/nuevo',form={'nombre':'sin permiso'}).status == 403
        with service._connection() as conn, conn.cursor() as cur:
            cur.execute('SELECT paciente_id FROM pacientes WHERE paciente_id<>%s AND paciente_id NOT IN ('
                        'SELECT paciente_id FROM consultas WHERE medico_id=%s UNION SELECT paciente_id FROM citas WHERE medico_id=%s '
                        'UNION SELECT paciente_id FROM hospitalizaciones WHERE medico_responsable_id=%s) LIMIT 1',
                        (patient_id,doctor,doctor,doctor))
            outside=cur.fetchone()['paciente_id']
        denied=physician.goto(url+f'/pacientes/{outside}')
        assert denied.status in (403, 404, 422)
        assert physician.request.get(url+f'{record_path}/exportar/facturas').status == 404
        assert physician.request.get(url+f'/pacientes/{outside}/exportar/consultas').status in (403, 404, 422)
        outside_export = physician.request.get(url+f'/atencion?paciente_id={outside}&exportar=1')
        assert outside_export.ok and len(outside_export.text().splitlines()) == 1
        physician.goto(url+'/cuenta')
        guard_fields = {name: physician.locator(f'form[data-dirty] [name={name}]').input_value()
                        for name in ('_csrf', '_accion')}
        assert physician.request.post(url+f'{record_path}/estado/baja', form=guard_fields).status == 403
        physician.get_by_text('Mis permisos', exact=True).click()
        expect(physician.get_by_text('Reprogramar cita', exact=True)).to_be_visible()
        expect(physician.get_by_text('Registrar pago y obtener el ticket', exact=True)).to_have_count(0)
        expect(physician.get_by_text('Dar de baja a un paciente', exact=True)).to_have_count(0)
        expect(physician.get_by_text('Puedes consultar tus pacientes vinculados', exact=False)).to_be_visible()
        tab.goto(url+'/cuenta')
        tab.get_by_text('Mis permisos', exact=True).click()
        expect(tab.get_by_text('Dar de baja a un paciente', exact=True)).to_be_visible()
        expect(tab.get_by_text('Registrar pago y obtener el ticket', exact=True)).to_be_visible()
        expect(tab.get_by_text('Registros que puedes consultar', exact=True)).to_be_visible()

        tab.goto(url+'/registros/diagnosticos')
        expect(tab.get_by_role('columnheader', name='Diagnóstico', exact=True)).to_have_count(0)
        tab.get_by_role('link', name='Todas las columnas', exact=True).click()
        expect(tab.get_by_role('columnheader', name='Diagnóstico', exact=True)).to_be_visible()
        code_header = tab.get_by_role('columnheader', name='Codigo', exact=True)
        for direction in ('ascending', 'descending'):
            code_header.get_by_role('link', name='Codigo', exact=True).click()
            expect(code_header).to_have_attribute('aria-sort', direction)
            codes = tab.locator('tbody td:nth-child(2)').all_text_contents()
            assert len(codes) > 1 and codes == sorted(codes, key=str.casefold, reverse=direction == 'descending')
        expect(tab.get_by_role('link', name='Ver detalle', exact=True).first).to_be_visible()
        tab.get_by_role('link', name='Vista compacta', exact=True).click()
        expect(tab.get_by_role('columnheader', name='Diagnóstico', exact=True)).to_have_count(0)
        assert not uncaught, uncaught

        tab.goto(url+'/')
        tab.keyboard.press('F1')
        expect(tab.get_by_role('dialog')).to_be_visible()
        tab.keyboard.press('ArrowRight')
        expect(tab.get_by_role('dialog')).to_be_visible()
        tab.keyboard.press('Escape')
        expect(tab.get_by_role('dialog')).to_have_count(0)
        browser.close()
    print('Playwright: 10 secciones, expediente, navegación por día, CSV, cita, consulta, receta, permisos y columnas.')


def main():
    from app_web.__main__ import settings_from_operator

    parser = ArgumentParser()
    parser.add_argument('--capturas', type=Path)
    args = parser.parse_args()
    if args.capturas:
        args.capturas.mkdir(parents=True, exist_ok=True)
    with temporary_hospital(settings_from_operator()) as service:
        password, doctor = sessions(service)
        with local_server(create_app(service.settings)) as url:
            browser_checks(url, service, password, doctor, args.capturas)


if __name__ == '__main__':
    main()
