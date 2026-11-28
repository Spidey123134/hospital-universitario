"""Read-only practice case for the in-app help."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExampleStep:
    title: str
    instruction: str
    action: str
    action_label: str


EXAMPLE_TITLE = 'Encuentra un paciente con cita y factura pagada'
EXAMPLE_INTRO = 'Practica una búsqueda de la exposición y comprueba lo que encontraste en el expediente, la agenda y los cobros.'
EXAMPLE_FILTERS = {
    'diagnosis': 'DEMO-04',
    'min_age': 50,
    'max_age': 59,
    'payment': 'pagada',
    'appointment': 'pendiente',
}
DEMO_EXAMPLE_FILTERS = {**EXAMPLE_FILTERS, 'diagnosis': 'DX-004'}
EXAMPLE_NO_MATCH = (
    'La búsqueda devolvió 0 pacientes en esta base. Puedes seguir leyendo el recorrido o hacer otra búsqueda '
    'desde Pacientes y abrir los resultados que encuentres ahí.'
)

EXAMPLE_STEPS = (
    ExampleStep(
        'Ubica el buscador en Pacientes',
        'Pulsa Abrir Pacientes. Los filtros están arriba, los resultados en la tabla central y las acciones '
        'para el paciente elegido debajo de la tabla.',
        'open_patients',
        'Abrir Pacientes',
    ),
    ExampleStep(
        'Busca con los cuatro filtros',
        'Pulsa Cargar filtros y buscar para completar y ejecutar esta consulta.\n\n'
        '• Revisa el código en Diagnóstico o código. La base de demostración usa DX-004.\n'
        '• Indica 50 en Edad mínima y 59 en Edad máxima.\n'
        '• Elige Con factura pagada en Facturación.\n'
        '• Elige Con cita pendiente en Citas.\n\n'
        'Cuando termine la búsqueda, revisa Edad y Diagnóstico encontrado. '
        'Las columnas Facturas según el filtro y Primera cita según el filtro te ayudan a comprobar '
        'que la fila corresponde al caso. Si hay coincidencias, elige una fila para seguir.',
        'load_filters',
        'Cargar filtros y buscar',
    ),
    ExampleStep(
        'Comprueba el diagnóstico en el expediente',
        'En Pacientes, selecciona la fila del resultado y pulsa Ver expediente. En la lista del expediente, '
        'abre Diagnósticos y localiza el mismo código que se usó en la búsqueda. Ahí podrás ver cuándo se registró. '
        'Cierra el expediente para pasar al siguiente paso.',
        'show_record',
        'Ver expediente',
    ),
    ExampleStep(
        'Localiza la cita pendiente',
        'Pulsa Ver citas para abrir Agenda con el paciente de la práctica seleccionado en el filtro Paciente. '
        'Busca una cita con Estado PROGRAMADA o CONFIRMADA y revisa la columna Inicio. '
        'Si quieres consultar la hora de fin o el motivo, selecciona esa cita y pulsa Ver detalle.',
        'show_appointments',
        'Ver citas',
    ),
    ExampleStep(
        'Revisa la factura y sus pagos',
        'Pulsa Facturas y pagos para abrir Cobros con el mismo paciente. Selecciona una factura EMITIDA '
        'con un importe mayor que cero en Pagado y Saldo de $0.00. '
        'Abre Historial de pagos y comprueba la fecha, el importe y el método. '
        'Así puedes explicar qué pago corresponde al folio de la factura.',
        'show_billing',
        'Facturas y pagos',
    ),
)
