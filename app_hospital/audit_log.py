"""Bitacora opcional por triggers y con la misma transaccion del cambio.

La activacion explicita exige administracion. Las bases heredadas siguen
funcionando sin esta extension. No se inventan eventos anteriores, se registran
solo escrituras posteriores. Un administrador de MySQL conserva autoridad sobre
el servidor; esta bitacora academica no es un registro externo inviolable.
"""
from __future__ import annotations

import json
import re
import hashlib
from datetime import datetime

from .catalog import TABLES

TABLE = 'bitacora_auditoria'
VERSION = 1
COLUMNS = ('auditoria_id', 'fecha_utc', 'actor_usuario_id', 'actor_nombre', 'origen',
           'cuenta_mysql', 'entidad', 'operacion', 'clave_json', 'antes', 'despues')
EVENTS = ('INSERT', 'UPDATE', 'DELETE')
SENSITIVE = re.compile(r'password|contrasena|contraseña|secret|token|credential|hash', re.I)


def _error(message):
    from .db import ServiceError
    return ServiceError(message)


def _quote(name):
    from .db import quote
    return quote(name)


def _literal(value):
    # Todos los nombres proceden del catalogo cerrado y metadatos validados.
    _quote(value)
    return "'" + value + "'"


def _metadata(cur, database):
    cur.execute('SELECT TABLE_NAME AS entity,COLUMN_NAME AS name,COLUMN_KEY AS col_key '
                'FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s ORDER BY ORDINAL_POSITION', (database,))
    result = {table: [] for table in TABLES}
    for row in cur.fetchall():
        if row['entity'] in result:
            _quote(row['name'])
            result[row['entity']].append(row)
    if any(not rows or not any(r['col_key'] == 'PRI' for r in rows) for rows in result.values()):
        raise _error('La auditoría requiere las 36 tablas operativas completas con sus claves primarias.')
    return result


def _json_expr(alias, columns):
    safe = [c for c in columns if not SENSITIVE.search(c)]
    return 'JSON_OBJECT(' + ','.join(_literal(c) + ',' + alias + '.' + _quote(c) for c in safe) + ')'


def trigger_statements(metadata):
    """Genera DDL cerrado para cada columna real, incluida planificacion si existe."""
    statements = {}
    for entity in TABLES:
        columns = [r['name'] for r in metadata[entity]]
        primary = [r['name'] for r in metadata[entity] if r['col_key'] == 'PRI']
        for event in EVENTS:
            name = 'tr_audit_' + entity + '_' + event.lower()
            alias = 'OLD' if event == 'DELETE' else 'NEW'
            before = 'NULL' if event == 'INSERT' else _json_expr('OLD', columns)
            after = 'NULL' if event == 'DELETE' else _json_expr('NEW', columns)
            body = ('BEGIN INSERT INTO ' + _quote(TABLE) + ' '
                    '(fecha_utc,actor_usuario_id,actor_nombre,origen,cuenta_mysql,entidad,operacion,clave_json,antes,despues) '
                    'VALUES (UTC_TIMESTAMP(6),@hospital_actor_id,LEFT(@hospital_actor_nombre,80),'
                    "CASE WHEN @hospital_actor_id IS NOT NULL THEN 'APLICACION' "
                    "WHEN @hospital_origen='SERVICIO' THEN 'SERVICIO' ELSE 'MYSQL' END,"
                    'USER(),' + _literal(entity) + ',' + _literal(event) + ',' +
                    _json_expr(alias, primary) + ',' + before + ',' + after + '); END')
            statements[name] = {'entity': entity, 'event': event, 'body': body,
                                'sql': 'CREATE TRIGGER ' + _quote(name) + ' AFTER ' + event +
                                       ' ON ' + _quote(entity) + ' FOR EACH ROW ' + body}
    return statements


def _normalize(sql):
    return re.sub(r'\s+', '', sql).replace('`', '').casefold()


def _status(cur, database, definitions=None):
    cur.execute('SELECT COLUMN_NAME AS name FROM information_schema.COLUMNS '
                'WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s ORDER BY ORDINAL_POSITION', (database, TABLE))
    columns = tuple(r['name'] for r in cur.fetchall())
    cur.execute('SELECT TRIGGER_NAME AS name,ACTION_STATEMENT AS body,EVENT_MANIPULATION AS event,'
                'EVENT_OBJECT_TABLE AS entity,ACTION_TIMING AS timing FROM information_schema.TRIGGERS '
                'WHERE TRIGGER_SCHEMA=%s AND LEFT(TRIGGER_NAME,9)=%s', (database, 'tr_audit_'))
    present = {r['name']: r for r in cur.fetchall()}
    if definitions is None:
        definitions = trigger_statements(_metadata(cur, database))
    matching = {name for name, d in definitions.items() if name in present and
                present[name]['event'] == d['event'] and present[name]['entity'] == d['entity'] and
                present[name]['timing'] == 'AFTER' and _normalize(present[name]['body']) == _normalize(d['body'])}
    return {'enabled': columns == COLUMNS and len(matching) == len(definitions),
            'table_exists': bool(columns), 'table_compatible': columns == COLUMNS,
            'trigger_count': len(matching), 'expected_triggers': len(definitions),
            'operational_tables': len(TABLES), 'technical_tables': int(bool(columns)),
            'needs_refresh': bool(columns) and len(matching) != len(definitions)}


def status(service):
    service._authorize('admin')
    with service._connection() as conn, conn.cursor() as cur:
        return _status(cur, service.settings.database)


def _install(cur, service):
    database = service.settings.database
    definitions = trigger_statements(_metadata(cur, database))
    state = _status(cur, database, definitions)
    if state['table_exists'] and not state['table_compatible']:
        raise _error('Existe una tabla de auditoría incompatible. No se reemplazó; conserve su respaldo y solicite revisión.')
    for sql in service._script('09_auditoria.sql'):
        cur.execute(sql)
    # DDL confirma implicitamente en MySQL. Una interrupcion puede dejar la
    # extension parcial; la comprobacion final y la reactivacion la detectan.
    cur.execute('SELECT TRIGGER_NAME AS name FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=%s', (database,))
    present = {r['name'] for r in cur.fetchall()}
    for name, definition in definitions.items():
        if name in present:
            cur.execute('SELECT ACTION_STATEMENT AS body,EVENT_OBJECT_TABLE AS entity,'
                        'EVENT_MANIPULATION AS event,ACTION_TIMING AS timing FROM information_schema.TRIGGERS '
                        'WHERE TRIGGER_SCHEMA=%s AND TRIGGER_NAME=%s', (database, name))
            previous = cur.fetchone()
            if (previous['entity'] != definition['entity'] or previous['event'] != definition['event'] or
                    previous['timing'] != 'AFTER' or TABLE not in previous['body'] or '@hospital_actor_id' not in previous['body']):
                raise _error('Un nombre de trigger de auditoría está ocupado por otra regla. No se reemplazó.')
            if _normalize(previous['body']) == _normalize(definition['body']):
                continue
            # Refresca solo nuestros nombres conocidos, por ejemplo tras
            # agregar fecha_prevista_alta mediante una migracion explicita.
            cur.execute('DROP TRIGGER ' + _quote(name))
        cur.execute(definition['sql'])
    result = _status(cur, database, definitions)
    if not result['enabled']:
        raise _error('La auditoría no quedó completa. La extensión es aditiva; revise permisos y vuelva a activarla.')
    return result


def enable(service):
    service._authorize('admin')
    with service._connection() as conn, conn.cursor() as cur:
        lock_name = 'hospital_audit:' + hashlib.sha256(service.settings.database.encode()).hexdigest()[:48]
        cur.execute('SELECT GET_LOCK(%s,10) AS acquired', (lock_name,))
        if cur.fetchone()['acquired'] != 1:
            raise _error('Otra activación de auditoría está en curso. Espere y vuelva a intentar.')
        try:
            return _install(cur, service)
        finally:
            cur.execute('SELECT RELEASE_LOCK(%s)', (lock_name,))


def read(service, entity=None, limit=100, offset=0):
    service._authorize('admin')
    if entity is not None and entity not in TABLES:
        raise _error('Elija una entidad operativa del hospital.')
    limit, offset = service._page(limit, offset)
    with service._connection() as conn, conn.cursor() as cur:
        state = _status(cur, service.settings.database)
        if not state['table_exists']:
            return []
        if not state['table_compatible']:
            raise _error('La tabla de auditoría no corresponde a esta extensión.')
        sql = 'SELECT ' + ','.join(map(_quote, COLUMNS)) + ' FROM ' + _quote(TABLE)
        params = []
        if entity is not None:
            sql += ' WHERE entidad=%s'
            params.append(entity)
        sql += ' ORDER BY auditoria_id DESC LIMIT %s OFFSET %s'
        cur.execute(sql, (*params, limit, offset))
        result = list(cur.fetchall())
        for row in result:
            for name in ('clave_json', 'antes', 'despues'):
                if isinstance(row[name], str):
                    row[name] = json.loads(row[name])
        return result


def backup(cur, service):
    state = _status(cur, service.settings.database)
    if not state['table_exists']:
        return None
    if not state['table_compatible']:
        raise _error('No se puede omitir una bitácora incompatible del respaldo. Solicite revisión.')
    cur.execute('SELECT ' + ','.join(map(_quote, COLUMNS)) + ' FROM ' + _quote(TABLE) + ' ORDER BY auditoria_id')
    rows = [[r[n].isoformat(sep=' ', timespec='microseconds') if isinstance(r[n], datetime)
             else service._json_value(r[n]) for n in COLUMNS] for r in cur.fetchall()]
    return {'version': VERSION, 'enabled': state['enabled'], 'columns': list(COLUMNS), 'rows': rows}


def validate_backup(section):
    if not isinstance(section, dict) or set(section) != {'version', 'enabled', 'columns', 'rows'} or section['version'] != VERSION or not isinstance(section['enabled'], bool) or section['columns'] != list(COLUMNS) or not isinstance(section['rows'], list):
        raise _error('La extensión de auditoría del respaldo no es compatible.')
    seen = set()
    for row in section['rows']:
        if not isinstance(row, list) or len(row) != len(COLUMNS) or any(v is not None and not isinstance(v, (str, int, float, bool)) for v in row):
            raise _error('La bitácora del respaldo contiene un registro inválido.')
        record = dict(zip(COLUMNS, row))
        if not isinstance(record['auditoria_id'], int) or record['auditoria_id'] < 1 or record['auditoria_id'] in seen or record['entidad'] not in TABLES or record['operacion'] not in EVENTS or record['origen'] not in ('APLICACION', 'SERVICIO', 'MYSQL'):
            raise _error('La bitácora del respaldo contiene una identidad o evento inválido.')
        seen.add(record['auditoria_id'])
        for name in ('clave_json', 'antes', 'despues'):
            if record[name] is None and name != 'clave_json':
                continue
            try:
                value = json.loads(record[name])
            except (TypeError, ValueError):
                raise _error('La bitácora del respaldo contiene JSON inválido.') from None
            if not isinstance(value, dict) or any(SENSITIVE.search(key) for key in value):
                raise _error('La bitácora del respaldo contiene campos sensibles o un formato no permitido.')
    return len(section['rows'])


def restore(service, section):
    """Recarga historia antes de crear triggers; no registra la importacion."""
    service._authorize('admin')
    validate_backup(section)
    with service._connection() as conn, conn.cursor() as cur:
        for sql in service._script('09_auditoria.sql'):
            cur.execute(sql)
    with service._connection(transaction=True) as conn, conn.cursor() as cur:
        if section['rows']:
            cur.executemany('INSERT INTO ' + _quote(TABLE) + ' (' + ','.join(map(_quote, COLUMNS)) +
                            ') VALUES (' + ','.join(['%s'] * len(COLUMNS)) + ')', section['rows'])
    if section['enabled']:
        return enable(service)
    return status(service)
