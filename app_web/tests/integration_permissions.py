"""Comprueba cuentas, roles y acceso de solo consulta en un MySQL de pruebas."""
from contextlib import contextmanager
from dataclasses import replace
from secrets import token_hex, token_urlsafe

from app_hospital.db import quote
from app_web.app import create_app
from app_web.tests.integration_web import local_server, sessions, temporary_hospital


ROLE_PAGES = {
    'MEDICO': (('/atencion', '/registros/consultas/nuevo', '/operacion/agendar_cita', '/administracion/medicos'),
               ('/cobros', '/registros/pacientes/nuevo')),
    'RECEPCION': (('/pacientes', '/registros/pacientes/nuevo', '/cobros/nueva', '/administracion/medicos'),
                  ('/atencion', '/registros/consultas/nuevo')),
    'FARMACIA': (('/farmacia', '/registros/medicamentos/nuevo', '/operacion/registrar_movimiento'),
                 ('/pacientes', '/cobros')),
    'LABORATORIO': (('/laboratorio', '/registros/resultados_procedimiento/nuevo', '/registros/procedimientos/nuevo'),
                    ('/pacientes', '/atencion', '/cobros')),
    'ENFERMERIA': (('/enfermeria', '/registros/notas_enfermeria/nuevo', '/operacion/asignar_camilla'),
                   ('/citas', '/cobros', '/registros/consultas/nuevo')),
}


def sign_in(tab, url, username, password):
    tab.goto(url+'/entrar')
    tab.locator('[name=username]').fill(username)
    tab.locator('[name=password]').fill(password)
    tab.locator('form[action="/entrar"] button[type=submit]').click()


def test_accounts(browser, url, service, password):
    from playwright.sync_api import expect

    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT rol_id,nombre FROM roles')
        roles = {row['nombre']: row['rol_id'] for row in cursor.fetchall()}
        staff = {}
        for role in ('RECEPCION', 'FARMACIA', 'LABORATORIO', 'ENFERMERIA'):
            cursor.execute('SELECT personal_id,numero_empleado,email FROM personal '
                           'WHERE activo=1 AND puesto=%s AND email IS NOT NULL ORDER BY personal_id LIMIT 1', (role,))
            staff[role] = cursor.fetchone()

    admin = browser.new_page()
    sign_in(admin, url, 'admin_expo', password)
    expect(admin).to_have_url(url+'/')
    admin.get_by_role('link', name='Administración', exact=True).click()
    admin.get_by_role('link', name='Usuarios y roles', exact=False).click()
    admin.get_by_role('link', name='Crear cuenta', exact=True).click()
    receptionist = staff['RECEPCION']
    admin.locator('#account-person').fill(receptionist['numero_empleado'])
    admin.locator('[data-results]').get_by_role('button').click()
    expect(admin.locator('[name=email]')).to_have_value(receptionist['email'])
    admin.locator('[name=nombre_usuario]').fill('recepcion_expo')
    admin.get_by_role('checkbox', name='Recepción', exact=True).check()
    admin.locator('[name=password]').fill(password)
    admin.locator('[name=confirmation]').fill(password)
    admin.get_by_role('button', name='Guardar cuenta', exact=True).click()
    admin.get_by_role('link', name='recepcion_expo', exact=True).click()
    account_url = admin.url

    for role, person in staff.items():
        if role != 'RECEPCION':
            service.create_user_account(dict(personal_id=person['personal_id'], nombre_usuario=role.lower()+'_expo',
                                             password=password, email=person['email'], roles=[roles[role]]))

    for role, (allowed, denied) in ROLE_PAGES.items():
        tab = browser.new_page()
        sign_in(tab, url, role.lower()+'_expo', password)
        expect(tab).to_have_url(url+'/')
        tab.get_by_role('link', name='Registros e informes', exact=True).click()
        expect(tab.locator('h1')).to_have_text('Catálogos y registros')
        for path in allowed:
            assert tab.request.get(url+path, max_redirects=0).status == 200, (role, path)
        for path in (*denied, '/administracion/usuarios', '/administracion/usuarios/nuevo',
                     '/administracion/auditoria', '/administracion/respaldos'):
            assert tab.request.get(url+path, max_redirects=0).status == 403, (role, path)
        if role == 'RECEPCION':
            reception = tab
        else:
            tab.close()

    new_password = token_urlsafe(24)
    admin.get_by_role('checkbox', name='Enfermería', exact=True).check()
    admin.get_by_text('Cambiar contraseña', exact=True).click()
    admin.locator('[name=password]').fill(new_password)
    admin.locator('[name=confirmation]').fill(new_password)
    admin.get_by_role('button', name='Guardar cuenta', exact=True).click()
    expect(admin).to_have_url(url+'/administracion/usuarios')
    assert reception.request.get(url+'/cuenta', max_redirects=0).status == 303
    sign_in(reception, url, 'recepcion_expo', new_password)
    expect(reception).to_have_url(url+'/')
    assert reception.request.get(url+'/registros/notas_enfermeria/nuevo').ok
    assert reception.request.get(url+'/cobros').ok

    admin.goto(account_url)
    admin.get_by_role('checkbox', name='Cuenta activa').uncheck()
    admin.get_by_role('button', name='Guardar cuenta', exact=True).click()
    expect(admin).to_have_url(url+'/administracion/usuarios')
    assert reception.request.get(url+'/cuenta', max_redirects=0).status == 303
    sign_in(reception, url, 'recepcion_expo', new_password)
    expect(reception.get_by_role('alert')).to_be_visible()

    admin.goto(account_url)
    admin.get_by_role('checkbox', name='Cuenta activa').check()
    admin.get_by_role('button', name='Guardar cuenta', exact=True).click()
    expect(admin).to_have_url(url+'/administracion/usuarios')
    sign_in(reception, url, 'recepcion_expo', new_password)
    expect(reception).to_have_url(url+'/')
    reception.close()
    admin.close()


@contextmanager
def read_only_mysql(service):
    username, password = 'hu_read_' + token_hex(8), token_urlsafe(24)
    identity = (username, '127.0.0.1')
    with service._connection(database=False) as connection, connection.cursor() as cursor:
        cursor.execute('CREATE USER %s@%s IDENTIFIED BY %s', (*identity, password))
        try:
            cursor.execute('GRANT SELECT, SHOW VIEW ON ' + quote(service.settings.database) + '.* TO %s@%s', identity)
            yield replace(service.settings, user=username, password=password)
        finally:
            cursor.execute('DROP USER %s@%s', identity)


def test_read_only(browser, url, password):
    from playwright.sync_api import expect

    tab = browser.new_page()
    sign_in(tab, url, 'admin_expo', password)
    expect(tab).to_have_url(url+'/')
    expect(tab.get_by_text('Solo consulta', exact=True)).to_be_visible()
    tab.goto(url+'/pacientes')
    expect(tab.get_by_role('link', name='Registrar paciente', exact=True)).to_have_count(0)
    assert tab.request.get(url+'/registros/pacientes/nuevo').status == 403
    assert tab.request.get(url+'/registros/pacientes?exportar=1').ok
    tab.goto(url+'/administracion/usuarios')
    expect(tab.get_by_role('link', name='Crear cuenta', exact=True)).to_have_count(0)
    tab.get_by_role('link', name='admin_expo', exact=True).last.click()
    expect(tab.get_by_text('Roles', exact=True)).to_be_visible()
    expect(tab.get_by_role('button', name='Guardar cuenta', exact=True)).to_have_count(0)
    tab.goto(url+'/cuenta')
    expect(tab.get_by_role('button', name='Guardar contraseña', exact=True)).to_have_count(0)
    tab.get_by_text('Mis permisos', exact=True).click()
    expect(tab.get_by_text('Consultar usuarios y roles', exact=True)).to_be_visible()
    expect(tab.get_by_text('Dar de baja a un paciente', exact=True)).to_have_count(0)
    form = {name: tab.locator(f'form[action="/salir"] [name={name}]').input_value()
            for name in ('_csrf', '_accion')}
    denied = tab.request.post(url+'/cuenta', form=form)
    assert denied.status == 403 and 'solo consulta' in denied.text()
    tab.get_by_role('button', name='Cerrar sesión', exact=True).click()
    expect(tab).to_have_url(url+'/entrar')
    tab.close()


def main():
    from playwright.sync_api import sync_playwright
    from app_web.__main__ import settings_from_operator

    with temporary_hospital(settings_from_operator()) as service, sync_playwright() as playwright:
        password, _ = sessions(service)
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        with local_server(create_app(service.settings)) as url:
            test_accounts(browser, url, service, password)
        with read_only_mysql(service) as settings, local_server(create_app(settings)) as url:
            test_read_only(browser, url, password)
        browser.close()
    print('Seis roles, gestión de cuentas y conexión MySQL de solo consulta comprobados en Edge.')


if __name__ == '__main__':
    main()
