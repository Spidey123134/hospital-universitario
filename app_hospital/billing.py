"""Consultas y operaciones del módulo de cobros."""
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape
from uuid import uuid4

from .db import ServiceError
from .medical_access import patient_scope, require_record_scope
from .read_models import _identifier


INVOICE_COLUMNS = ('folio', 'paciente', 'fecha', 'estado', 'total', 'pagado', 'saldo')
LINE_COLUMNS = ('descripcion', 'cantidad', 'precio_unitario', 'descuento', 'importe')
PAYMENT_COLUMNS = ('fecha', 'monto', 'metodo', 'referencia')
PAGE_SIZE = 100

_PATIENT_NAME = "CONCAT_WS(' ', p.nombre, p.apellido_paterno, p.apellido_materno)"
_INVOICE_FIELDS = ("f.factura_id,f.paciente_id,f.folio,f.fecha,f.estado,p.expediente_clinico,"
                   f"{_PATIENT_NAME} AS paciente,s.total,s.pagado,s.saldo")
_INVOICE_FROM = (" FROM facturas f JOIN pacientes p ON p.paciente_id=f.paciente_id"
                 " JOIN v_facturas_saldo s ON s.factura_id=f.factura_id")


def _authorize_billing(service):
    for table in ('pacientes', 'facturas', 'factura_detalle', 'pagos'):
        service._authorize('read', table)


def invoice_page(service, search='', patient_id=None, offset=0):
    _authorize_billing(service)
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError('Usa una búsqueda de hasta 200 caracteres.')
    limit, offset = service._page(PAGE_SIZE, offset)
    scope, params = patient_scope(service, 'p.paciente_id')
    clauses, params = ([scope] if scope else []), list(params)
    if patient_id is not None:
        clauses.append('f.paciente_id=%s')
        params.append(_identifier(patient_id, 'Paciente'))
    if search.strip():
        clauses.append(f"LOCATE(%s,CONCAT_WS(' ',f.folio,p.expediente_clinico,{_PATIENT_NAME}))>0")
        params.append(search.strip())
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    with service._connection() as conn, conn.cursor() as cur:
        cur.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        cur.execute('SELECT COUNT(*) AS n FROM facturas f JOIN pacientes p '
                    'ON p.paciente_id=f.paciente_id' + where, params)
        total = cur.fetchone()['n']
        cur.execute('SELECT ' + _INVOICE_FIELDS + _INVOICE_FROM + where +
                    ' ORDER BY f.fecha DESC,f.factura_id DESC LIMIT %s OFFSET %s',
                    params + [limit, offset])
        return {'rows': list(cur.fetchall()), 'total': total}


def invoice_detail(service, invoice_id):
    _authorize_billing(service)
    invoice_id = _identifier(invoice_id, 'Factura')
    scope, params = patient_scope(service, 'p.paciente_id')
    where = ' WHERE f.factura_id=%s' + (' AND ' + scope if scope else '')
    with service._connection() as conn, conn.cursor() as cur:
        cur.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        cur.execute('SELECT ' + _INVOICE_FIELDS + _INVOICE_FROM + where, (invoice_id, *params))
        invoice = cur.fetchone()
        if invoice is None:
            raise ServiceError('La factura ya no está disponible. Actualiza el listado.')
        cur.execute('SELECT renglon,descripcion,cantidad,precio_unitario,descuento,importe '
                    'FROM factura_detalle WHERE factura_id=%s ORDER BY renglon', (invoice_id,))
        lines = list(cur.fetchall())
        cur.execute('SELECT pago_id,fecha,monto,metodo,referencia FROM pagos '
                    'WHERE factura_id=%s ORDER BY fecha DESC,pago_id DESC', (invoice_id,))
        payments = list(cur.fetchall())
    return dict(invoice, lines=lines, payments=payments)


def create_invoice(service, patient_id):
    # The compact folio fits the existing unique column without a separate sequence table.
    folio = f'HU-{date.today():%Y%m%d}-{uuid4().hex[:16].upper()}'
    return service.create('facturas', {'paciente_id': patient_id, 'folio': folio})['lastrowid']


def _decimal(value, label, maximum, minimum):
    try:
        number = Decimal(str(value).strip().replace(',', '.'))
        if not number.is_finite() or not minimum <= number <= maximum or number != number.quantize(Decimal('0.01')):
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise ServiceError(f'Revisa {label}. Usa un número dentro del rango permitido, con hasta dos decimales.') from None
    return number


def payment_amount(value):
    return _decimal(value, 'el importe del pago', Decimal('999999999999.99'), Decimal('0.01'))


def _medicine_label(row):
    return f"{row['principio_activo']} · {row['concentracion']} · {row['presentacion']} ({row['codigo']})"


def medicine_options(service, search=''):
    service._authorize('create', 'factura_detalle')
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError('Busca el medicamento con hasta 200 caracteres.')
    with service._connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT medicamento_id,codigo,principio_activo,concentracion,presentacion FROM medicamentos "
                    "WHERE LOCATE(%s,CONCAT_WS(' ',codigo,principio_activo,concentracion,presentacion))>0 "
                    "ORDER BY principio_activo,codigo LIMIT 150", (search.strip(),))
        return [(row['medicamento_id'], _medicine_label(row)) for row in cur.fetchall()]


def add_invoice_line(service, invoice_id, quantity, unit_price, description='', medicine_id=None):
    service._authorize('create', 'factura_detalle')
    invoice_id = _identifier(invoice_id, 'Factura')
    quantity = _decimal(quantity, 'la cantidad', Decimal('99999999.99'), Decimal('0.01'))
    unit_price = _decimal(unit_price, 'el precio unitario', Decimal('9999999999.99'), Decimal(0))
    if (quantity * unit_price).quantize(Decimal('0.01')) > Decimal('999999999999.99'):
        raise ServiceError('El importe del concepto excede el límite de la factura.')
    if medicine_id is None and (not isinstance(description, str) or not 1 <= len(description.strip()) <= 250):
        raise ServiceError('Escribe un concepto de hasta 250 caracteres.')
    with service._connection(transaction=True) as conn, conn.cursor() as cur:
        service._lock_open_invoice(cur, invoice_id)
        require_record_scope(service, cur, 'facturas', 'factura_id', invoice_id)
        if medicine_id is not None:
            cur.execute('SELECT codigo,principio_activo,concentracion,presentacion FROM medicamentos '
                        'WHERE medicamento_id=%s', (_identifier(medicine_id, 'Medicamento'),))
            medicine = cur.fetchone()
            if not medicine:
                raise ServiceError('Selecciona un medicamento del catálogo.')
            description = f"Medicamento · {_medicine_label(medicine)}"[:250]
        cur.execute('SELECT COALESCE(MAX(renglon),0)+1 AS next_line FROM factura_detalle '
                    'WHERE factura_id=%s', (invoice_id,))
        line = cur.fetchone()['next_line']
        if line > 65535:
            raise ServiceError('La factura alcanzó el límite de conceptos.')
        cur.execute('INSERT INTO factura_detalle(factura_id,renglon,descripcion,cantidad,precio_unitario) '
                    'VALUES(%s,%s,%s,%s,%s)', (invoice_id, line, description.strip(), quantity, unit_price))
    return line


def money(value):
    return f'${value:,.2f}'


def printable(invoice, payment=None):
    def value(data):
        return escape(str(data)) if data is not None else '—'

    title = 'Factura del hospital' if payment is None else 'Ticket de pago'
    fields = [('Folio de factura', invoice['folio']), ('Fecha de factura', invoice['fecha']),
              ('Paciente', invoice['paciente']), ('Expediente', invoice['expediente_clinico'])]
    if payment is not None:
        fields += [('Pago registrado', payment['pago_id']), ('Fecha del pago', payment['fecha']),
                   ('Método', payment['metodo']), ('Referencia', payment['referencia']),
                   ('Importe del pago', money(payment['monto']))]
    else:
        fields += [('Estado', invoice['estado'])]
    fields += [('Total de factura', money(invoice['total'])), ('Total pagado', money(invoice['pagado'])),
               ('Saldo actual', money(invoice['saldo']))]
    summary = ''.join(f'<p><strong>{label}</strong><br>{value(data)}</p>' for label, data in fields)
    details = ''
    if payment is None:
        rows = ''.join(
            f"<tr><td>{value(row['descripcion'])}</td><td>{value(row['cantidad'])}</td>"
            f"<td>{money(row['precio_unitario'])}</td><td>{money(row['descuento'])}</td>"
            f"<td>{money(row['importe'])}</td></tr>" for row in invoice['lines'])
        details = ('<table><thead><tr><th>Concepto</th><th>Cantidad</th><th>Precio unitario</th>'
                   '<th>Descuento</th><th>Importe</th></tr></thead><tbody>' + rows + '</tbody></table>')
    return f"""<!doctype html>
<html lang="es"><meta charset="utf-8"><title>{title}</title>
<style>
body {{ max-width: 620px; margin: 36px auto; padding: 20px; font: 16px system-ui, sans-serif; color: #19364a; }}
header {{ border-bottom: 2px solid; margin-bottom: 16px; }}
h1 {{ margin: 0 0 12px; }}
table {{ width: 100%; border-collapse: collapse; }}
td, th {{ padding: 6px; border-bottom: 1px solid #999; text-align: left; }}
@media print {{ body {{ color: black; margin: 0 auto; padding: 0; }} }}
</style>
<header><strong>Hospital Universitario</strong><h1>{title}</h1></header>
{summary}{details}
<p>Comprobante interno del hospital. Sin validez fiscal.</p>
</html>
"""
