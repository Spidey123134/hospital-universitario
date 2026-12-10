"""Registros de apoyo, formularios por registro e informes con permisos originales."""
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import JSONResponse

from app_hospital.catalog import ACCESS_READONLY, DELETE_MODES, LABELS, NOTES, REPORTS, TABLES, TABLE_GROUPS, WORKFLOWS
from app_hospital.db import ServiceError, quote
from app_hospital.medical_access import record_scope

from .common import GuardedRoute, allow, csv_download, form_values, label, local_path, page, redirect, svc

router = APIRouter(route_class=GuardedRoute)
MAJOR = {
    'pacientes': '/pacientes', 'citas': '/citas', 'consultas': '/atencion', 'recetas': '/atencion',
    'hospitalizaciones': '/hospitalizacion', 'camillas': '/hospitalizacion',
    'notas_enfermeria': '/enfermeria', 'medicamentos': '/farmacia',
    'ordenes_procedimiento': '/laboratorio', 'facturas': '/cobros',
}
SHORT_COLUMNS = {
    'diagnosticos': ('codigo', 'descripcion'),
    'consultas': ('fecha', 'tipo', 'motivo'),
    'recetas': ('fecha_prescripcion', 'observaciones'),
    'medicamentos': ('principio_activo', 'concentracion', 'presentacion', 'stock_minimo'),
    'lotes_medicamento': ('numero_lote', 'fecha_caducidad', 'costo_unitario'),
    'procedimientos': ('codigo', 'nombre', 'tipo', 'precio_referencia'),
    'ordenes_procedimiento': ('estudio', 'paciente', 'fecha_programada', 'estado'),
    'resultados_procedimiento': ('estudio', 'paciente', 'fecha_resultado', 'informe'),
    'notas_enfermeria': ('fecha', 'observacion'),
}
RELATED = {
    'consultas': (('Registrar diagnóstico', 'consulta_diagnosticos', 'consulta_id'),
                  ('Solicitar estudio', 'ordenes_procedimiento', 'consulta_id')),
    'ordenes_procedimiento': (('Registrar resultado', 'resultados_procedimiento', 'orden_id'),),
}


def _table(table):
    if table not in TABLES:
        raise HTTPException(404, 'No se encontró ese tipo de registro.')
    return LABELS.get(table, label(table))


def _keys(fields, params):
    return {f['name']: params.get(f['name']) for f in fields if f['primary'] and f['name'] in params}


def _record(service, table, params):
    allow(service, 'read', table)
    service._authorize('read', table)
    info = service.columns(table)
    keys = service._keys(table, _keys(info, params))
    conditions, values = ['r.'+quote(name)+'=%s' for name in keys], list(keys.values())
    scope, scoped_values = record_scope(service, table, 'r', own=table == 'citas')
    if scope:
        conditions.append(scope)
        values.extend(scoped_values)
    columns = ','.join(quote(row['name']) for row in info if not row.get('sensitive'))
    sql = 'SELECT '+columns+' FROM '+quote(table)+' AS r WHERE '+' AND '.join(conditions)
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute(sql, values)
        item = cursor.fetchone()
    if item is None:
        raise HTTPException(404, 'No se encontró ese registro.')
    return item, keys


@router.get('/registros')
def directory(request: Request):
    service = svc(request)
    groups = {group: [(table, _table(table)) for table in names if service.can('read', table)]
              for group, names in TABLE_GROUPS.items()}
    return page(request, 'record_index.html', 'Catálogos y registros', groups=groups,
                doctors_access=service.can('read', 'medicos'), has_workflows=service.can('workflow'),
                reports=[(name, report[0]) for name, report in REPORTS.items() if service.can('read', 'report:'+name)])


def _sort_page(rows, column, descending):
    present, empty = [], []
    for row in rows:
        value = row.get(column)
        if value in (None, ''):
            empty.append(row)
        else:
            present.append((value.casefold() if isinstance(value, str) else value, row))
    present.sort(key=lambda item: item[0], reverse=descending)
    return [row for _, row in present] + empty


@router.get('/registros/{table}')
def listing(request: Request, table: str, q: str = '', offset: int = 0, exportar: bool = False,
            todas: bool = False, orden: str = '', sentido: str = ''):
    title = _table(table)
    service = svc(request)
    allow(service, 'read', table)
    result = service.browse(table, q, limit=25, offset=offset)
    fields = service.columns(table)
    columns = result['columns']
    sensitive = {field['name'] for field in fields if field.get('sensitive')}
    available = tuple(key for key in columns if key not in sensitive)
    compact = SHORT_COLUMNS.get(table) or tuple(c['name'] for c in fields if not c.get('generated')
                                               and not c['name'].endswith('_id') and c['name'] in available)[:6]
    compact = tuple(key for key in compact if key in available) or available[:4]
    visible = available if todas else compact
    orden = orden if orden in visible else ''
    descending = sentido == 'desc'
    if orden:
        result['rows'] = _sort_page(result['rows'], orden, descending)
    if exportar:
        return csv_download(columns, result['rows'], table)
    ids = tuple(field['name'] for field in fields if field['primary'])
    return page(request, 'record_list.html', title, table=table, result=result, columns=visible, q=q,
                all_columns=todas, can_expand=compact != available, sort_column=orden, descending=descending,
                keys=ids, previous=MAJOR.get(table, '/registros'),
                can_create=table not in ACCESS_READONLY and any(f['editable_create'] for f in fields)
                and service.can('create', table))


@router.get('/registros/{table}/ver')
def details(request: Request, table: str):
    title = _table(table)
    service = svc(request)
    item, identity = _record(service, table, request.query_params)
    back = local_path(request.query_params.get('volver'), '/registros/'+table)
    self_url = '/registros/'+table+'/ver?'+urlencode({**identity,'volver':back})
    return page(request, 'record_detail.html', title, item=item, table=table, back=back, self_url=self_url,
                can_prescribe=service.can('create', 'recetas') and service.can('create', 'receta_detalle'),
                prescription_lines=_prescription_lines(service, item['receta_id']) if table == 'recetas' else None,
                key_query=urlencode({**identity,'volver':back}), notes=NOTES.get(table),
                relations=[(title, target, key, item[key]) for title,target,key in RELATED.get(table,())
                           if item.get(key) is not None and service.can('create', target)],
                can_edit=any(f['editable_update'] for f in service.columns(table)) and service.can('update',table),
                can_remove=table in DELETE_MODES and service.can('delete',table), identity=identity)


def _prescription_lines(service, recipe_id):
    if not all(service.can('read', name) for name in ('receta_detalle', 'medicamentos')):
        return None
    service._authorize('read', 'receta_detalle')
    scope, params = record_scope(service, 'receta_detalle', 'rd')
    deliveries = service.can('read', 'dispensacion_detalle')
    extra = ', v.cantidad_entregada, v.cantidad_pendiente' if deliveries else ''
    join = (' JOIN v_recetas_pendientes v ON v.receta_id=rd.receta_id AND v.renglon=rd.renglon'
            if deliveries else '')
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute('SELECT rd.*, m.principio_activo, m.concentracion'+extra+
                       ' FROM receta_detalle rd JOIN medicamentos m ON rd.medicamento_id=m.medicamento_id'+join+
                       ' WHERE rd.receta_id=%s'+(' AND '+scope if scope else '')+' ORDER BY rd.renglon',
                       (recipe_id, *params))
        return cursor.fetchall()


@router.api_route('/recetar', methods=['GET', 'POST'])
def prescribe(request: Request, consulta_id: int | None = None, receta_id: int | None = None,
              medicamento_id: int | None = None):
    service = svc(request)
    allow(service, 'create', 'receta_detalle')
    if receta_id is None:
        allow(service, 'create', 'recetas')
    else:
        _record(service, 'recetas', {'receta_id': receta_id})
    back = local_path(request.query_params.get('volver'), '/atencion')
    values = {'consulta_id': consulta_id or '', 'medicamento_id': medicamento_id or ''}
    error = ''
    if request.method == 'POST':
        values = form_values(request)
        medicine = {name: values.get(name, '') for name in
                    ('medicamento_id', 'dosis', 'frecuencia', 'duracion_dias', 'via_administracion', 'cantidad_prescrita')}
        try:
            if receta_id is None:
                receta_id = service.prescribe({'consulta_id': values.get('consulta_id'),
                                               'observaciones': values.get('observaciones', '')}, medicine)
            else:
                service.prescribe_another(receta_id, medicine)
        except ServiceError as exc:
            error = str(exc)
        else:
            request.state.web.message = 'Medicamento guardado en la receta.'
            return redirect('/registros/recetas/ver?'+urlencode({'receta_id': receta_id, 'volver': back}))
    medicines = service.browse('medicamentos', limit=1000)['rows']
    medicines.sort(key=lambda item: (item['principio_activo'].casefold(), item['concentracion']))
    selected = values.get('consulta_id')
    consultation = ''
    if selected and receta_id is None:
        options = service.fk_options('recetas', 'consulta_id', str(selected), limit=40)
        consultation = next((text for key, text in options if str(key) == str(selected)), '')
    return page(request, 'prescribe.html', 'Emitir receta' if receta_id is None else 'Agregar medicamento',
                values=values, medicines=medicines, consultation=consultation, new=receta_id is None,
                back=back, error=error, status_code=422 if error else 200)


def _form_fields(service, fields, values, option_path, get_options):
    result = []
    for field in fields:
        name = field['name']
        current = values.get(name)
        field = dict(field)
        field['value'] = '' if current is None else str(current)
        field['required'] = not field['nullable'] and field['default'] is None
        field['caption'] = field['label'] if field.get('type') else label(name)
        reference = field.get('reference')
        if reference:
            field['endpoint'] = option_path + name
            field['selected_label'] = ''
            if current not in (None, ''):
                options = get_options(name, str(current), limit=30)
                field['selected_label'] = next((caption for key, caption in options if str(key)==str(current)),
                                               'Registro vinculado' if not options else 'Selección vinculada')
        elif field['data_type'] in ('datetime', 'timestamp'):
            field['value'] = field['value'].replace(' ', 'T')[:19]
        result.append(field)
    return result


@router.api_route('/registros/{table}/{mode}', methods=['GET','POST'])
def edit(request: Request, table: str, mode: str):
    title = _table(table)
    service = svc(request)
    action = {'nuevo':'create','editar':'update','eliminar':'delete'}.get(mode)
    if action is None:
        raise HTTPException(404, 'La acción solicitada no existe.')
    allow(service, action, table)
    back = local_path(request.query_params.get('volver'), '/registros/'+table)
    item, identity = ({}, {}) if action == 'create' else _record(service, table, request.query_params)
    if action == 'delete':
        deactivate = DELETE_MODES.get(table) == 'deactivate'
        if request.method == 'POST':
            service.delete(table, identity)
            request.state.web.message = 'Registro desactivado.' if deactivate else 'Registro eliminado.'
            return redirect(back)
        return page(request, 'record_confirm.html', 'Desactivar registro' if deactivate else 'Eliminar registro',
                    back=back, item=item, deactivate=deactivate)
    fields = [f for f in service.columns(table) if f['editable_'+action]]
    if not fields:
        raise HTTPException(403, 'Este registro se administra desde su sección de trabajo.')
    values = item if action=='update' else {f['name']: request.query_params.get(f['name'],'') for f in fields}
    error = ''
    if request.method == 'POST':
        submitted = form_values(request)
        values = {f['name']: submitted[f['name']] for f in fields if f['name'] in submitted}
        try:
            result = service.create(table, values) if action=='create' else service.update(table, identity, values)
        except ServiceError as exc:
            error = str(exc)
        else:
            request.state.web.message = 'Registro guardado.'
            if action == 'create' and table in ('pacientes', 'consultas', 'recetas') and result.get('lastrowid'):
                record_id = result['lastrowid']
                if table=='pacientes':
                    return redirect(f'/pacientes/{record_id}')
                key = 'consulta_id' if table=='consultas' else 'receta_id'
                return redirect(f'/registros/{table}/ver?'+urlencode({key:record_id,'volver':back}))
            return redirect(back)
    return page(request, 'record_form.html', ('Registrar ' if action=='create' else 'Editar ')+title.lower(),
                fields=_form_fields(service, fields, values, f'/opciones/registro/{table}/',
                                    lambda name,q,limit: service.fk_options(table,name,q,limit)),
                back=back, error=error, status_code=422 if error else 200)


@router.get('/operaciones')
def workflows(request: Request):
    service = svc(request)
    return page(request, 'workflow_index.html', 'Operaciones avanzadas', workflows=service.workflows())


@router.api_route('/operacion/{name}', methods=['GET','POST'])
def workflow(request: Request, name: str):
    if name not in WORKFLOWS:
        raise HTTPException(404, 'La operación solicitada no existe.')
    service = svc(request)
    allow(service, 'workflow', name)
    spec = WORKFLOWS[name]
    back = local_path(request.query_params.get('volver'), '/operaciones')
    values = {f['name']: request.query_params.get(f['name'],'') for f in spec['fields']}
    error = ''
    confirm = name in ('cancelar_cita', 'alta_hospitalaria', 'anular_factura')
    if request.method == 'POST':
        submitted = form_values(request)
        values = {f['name']:submitted.get(f['name'], '') for f in spec['fields']}
        try:
            if confirm and submitted.get('confirmacion') != '1':
                raise ServiceError('Confirma esta operación para continuar.')
            service.run_workflow(name, values)
        except ServiceError as exc:
            error = str(exc)
        else:
            request.state.web.message = 'Operación registrada.'
            return redirect(back)
    return page(request, 'record_form.html', spec['label'], back=back, error=error,
                status_code=422 if error else 200,
                fields=_form_fields(service, spec['fields'], values, f'/opciones/flujo/{name}/',
                                    lambda field,q,limit: service.workflow_options(name,field,q,limit)),
                confirm=confirm)


def _options(options):
    return JSONResponse({'options':[{'id':key, 'label':value} for key,value in options]})


@router.get('/referencias/{table}/{column}')
def references(request: Request, table: str, column: str, q: str = ''):
    service = svc(request)
    allow(service, 'reference', table+'.'+column)
    return _options(service.reference_options(table,column,q,limit=40 if q else 100))


@router.get('/opciones/registro/{table}/{field}')
def field_choices(request: Request, table: str, field: str, q: str = ''):
    _table(table)
    service = svc(request)
    allow(service, 'create', table)
    return _options(service.fk_options(table,field,q,limit=40 if q else 100))


@router.get('/opciones/flujo/{name}/{field}')
def workflow_choices(request: Request, name: str, field: str, q: str = ''):
    service = svc(request)
    allow(service, 'workflow', name)
    return _options(service.workflow_options(name,field,q,limit=40 if q else 100))


@router.get('/informes/{name}')
def report(request: Request, name: str, q: str = '', offset: int = 0, exportar: bool = False):
    if name not in REPORTS:
        raise HTTPException(404, 'No se encontró ese informe.')
    service = svc(request)
    allow(service, 'read', 'report:'+name)
    data = service.report(name,limit=25,offset=offset,search=q)
    if exportar:
        return csv_download(data['columns'], data['rows'], name)
    return page(request, 'report.html', REPORTS[name][0], result=data, q=q)
