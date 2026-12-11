"""Text and navigation targets for on-screen help."""

from dataclasses import dataclass


Permission = tuple[str, str | None]


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    target: str | None = None
    permission: Permission | None = None
    writes: bool = False


@dataclass(frozen=True)
class Question:
    title: str
    answer: str
    destination: str | None = None
    target: str | None = None
    permission: Permission | None = None
    writes: bool = False


SCREEN_GUIDES = {
    'Conexión': (
        Step('Configurar conexión', 'Abre el panel para ver o cambiar los datos de tu servidor MySQL.', 'connection'),
        Step('Abrir hospital', 'Si configuraste la conexión, pulsa Abrir hospital para usar esa base.', 'open_hospital'),
        Step('Iniciar sesión', 'Escribe el usuario y la contraseña de tu cuenta del hospital.', 'session'),
    ),
    'Inicio': (
        Step('Elegir un área', 'En ¿Qué necesitas hacer?, elige un área y luego pulsa la tarea que buscas.', 'home_area'),
        Step('Estudios y laboratorio', 'En esta área puedes abrir las órdenes y los resultados de los estudios.', 'home_area',
             ('read', 'ordenes_procedimiento')),
        Step('Mis permisos', 'Abre la lista de tareas que permite tu cuenta y consulta tu perfil.', 'permissions'),
    ),
    'Pacientes': (
        Step('Buscar por nombre o expediente', 'Escribe parte del nombre o número de expediente y pulsa Buscar pacientes.', 'patient_search'),
        Step('Combinar diagnóstico y edad', 'Escribe el diagnóstico o su código. Usa Edad mínima y Edad máxima para acotar la búsqueda.',
             'patient_diagnosis', ('read', 'diagnosticos')),
        Step('Filtrar por facturación', 'En Facturación puedes elegir Con factura pagada o Con saldo pendiente.',
             'patient_payment_filter', ('read', 'facturas')),
        Step('Filtrar por citas', 'En Citas puedes elegir Con cita pendiente o Con cita confirmada.',
             'patient_appointment_filter', ('read', 'citas')),
        Step('Ver el expediente', 'Selecciona una fila y pulsa Ver expediente debajo de la tabla. En la lista de la izquierda, '
             'elige una sección como Diagnósticos o Citas. Selecciona un registro y pulsa Ver detalle para leerlo completo.',
             'patient_record', ('read', 'patient_record')),
        Step('Ir a las citas', 'Selecciona al paciente y pulsa Ver citas para abrir Agenda con su filtro.',
             'patient_appointments', ('read', 'citas')),
        Step('Ir a las facturas', 'Selecciona al paciente y pulsa Facturas y pagos para ver sus cobros.',
             'patient_billing', ('read', 'facturas')),
    ),
    'Agenda': (
        Step('Elegir un día', 'Pulsa Calendario junto a Desde. Un punto marca los días con citas según los filtros. '
             'Al elegir una fecha, la lista muestra las citas de ese día.',
             'agenda_calendar'),
        Step('Agendar cita', 'Pulsa Agendar cita y elige paciente, médico, fecha y horario.',
             'agenda_book', ('workflow', 'agendar_cita'), True),
        Step('Reprogramar cita', 'Selecciona una cita pendiente y pulsa Reprogramar cita. Indica la nueva fecha y hora de inicio.',
             'agenda_reschedule', ('workflow', 'reprogramar_cita'), True),
        Step('Cancelar cita', 'Selecciona una cita pendiente y pulsa Cancelar cita. Al confirmar, queda como cancelada en el historial.',
             'agenda_cancel', ('workflow', 'cancelar_cita'), True),
    ),
    'Cobros': (
        Step('Buscar una factura', 'Escribe el folio, el paciente o su expediente y pulsa Buscar. Selecciona la factura en la lista.',
             'billing_search'),
        Step('Ver conceptos y pagos', 'Selecciona una factura y abre Conceptos para ver qué se cobró o Historial de pagos '
             'para revisar cada movimiento. En el resumen, Pagado es la suma de los pagos y Saldo es el importe pendiente.',
             'billing_details'),
        Step('Nueva factura', 'Pulsa Nueva factura y elige al paciente. Aparecerá una factura abierta.',
             'billing_new', ('create', 'facturas'), True),
        Step('Agregar un medicamento', 'Selecciona una factura abierta y pulsa Agregar medicamento. Elige el medicamento y captura la cantidad y el precio unitario.',
             'billing_medicine', ('create', 'factura_detalle'), True),
        Step('Emitir la factura', 'Revisa los conceptos de la factura abierta y pulsa Emitir factura.',
             'billing_issue', ('workflow', 'emitir_factura'), True),
        Step('Registrar un pago', 'Una vez emitida la factura, selecciónala y pulsa Registrar pago. Completa el importe y el método.',
             'billing_payment', ('workflow', 'registrar_pago'), True),
        Step('Sacar el ticket', 'En Historial de pagos, selecciona el pago y pulsa Guardar y abrir ticket.',
             'billing_ticket', ('read', 'pagos')),
    ),
    'Hospitalización': (
        Step('Ver pacientes internados', 'Abre Pacientes internados para revisar las estancias. Selecciona una fila para abrir su expediente.',
             'hospital_sections'),
        Step('Consultar camas o próximas salidas', 'Elige Camas y camillas para ver disponibilidad o Próximas salidas para consultar las fechas previstas.',
             'hospital_sections'),
        Step('Programar la salida', 'Selecciona una estancia y pulsa Programar / cambiar salida para registrar la fecha prevista.',
             'hospital_sections', ('plan_discharge', None), True),
        Step('Registrar el alta', 'Cuando ocurra la salida, selecciona la estancia y pulsa Confirmar alta. El alta cierra la estancia.',
             'hospital_sections', ('workflow', 'alta_hospitalaria'), True),
    ),
    'Consultas': (
        Step('Buscar atenciones', 'En Consultas médicas, usa los filtros o escribe un nombre, expediente o motivo. Selecciona una consulta para ver su detalle.',
             'consultations', ('read', 'consultas')),
        Step('Ver informes', 'Abre Informes del hospital y elige uno de los informes disponibles para tu perfil.', 'reports'),
    ),
    'Administración': (
        Step('Consultar el directorio', 'En Directorio y catálogos, busca por nombre, cédula o especialidad. El cuadro de estado permite ver a todos los médicos.',
             'doctor_directory', ('read', 'medicos')),
        Step('Administrar cuentas', 'Abre Usuarios y roles para buscar cuentas y consultar los roles registrados.',
             'account_tabs', ('users', None)),
    ),
    'Usuarios y roles': (
        Step('Buscar una cuenta', 'Usa Buscar usuario o persona para encontrar a alguien y revisar los roles de su cuenta.', 'account_tabs',
             ('users', None)),
        Step('Crear una cuenta', 'Pulsa Crear cuenta, selecciona a la persona, completa sus datos de acceso y elige sus roles.',
             'account_new', ('users', None), True),
        Step('Cambiar una cuenta', 'Selecciona una cuenta y pulsa Gestionar cuenta para ajustar sus roles, estado o contraseña.',
             'account_tabs', ('users', None), True),
    ),
    'Registros': (
        Step('Elegir una tabla', 'En Otros registros, elige Área y Tipo de registro. Usa Buscar para acotar la lista.', 'record_type'),
        Step('Leer una fila', 'Selecciona la fila y pulsa Ver detalle para ver los datos completos.', 'record_type'),
    ),
    'Operaciones': (
        Step('Elegir una operación', 'Filtra las operaciones por área y selecciona la que necesitas. Su descripción aparece junto al formulario.',
             'workflow_type'),
        Step('Completar y revisar', 'Llena los campos del formulario, revisa la selección y pulsa Guardar operación para registrar el cambio.',
             'workflow_type', ('workflow', None), True),
    ),
    'Guía': (
        Step('Localizar la ayuda', 'Pulsa Abrir ayuda y preguntas frecuentes. También puedes usar el botón ? o la tecla F1 desde las demás pestañas.',
             'guide_open'),
        Step('Consultar los materiales', 'Abre la guía escrita, el tutorial en PDF o la carpeta del proyecto desde esta pestaña.'),
    ),
}


FAQ = (
    Question('¿Cómo inicio sesión?',
             '1. Si tienes configurada la conexión, pulsa Abrir hospital o Iniciar sesión.\n'
             '2. Ingresa el usuario y la contraseña de tu cuenta del hospital.\n'
             'Si necesitas revisar el servidor, pulsa Configurar conexión.',
             'Conexión', 'connection'),
    Question('¿Dónde veo qué puedo hacer con mi cuenta?',
             'Pulsa Mis permisos, junto a Cerrar sesión. Ahí ves tu perfil y las tareas disponibles para tu cuenta.',
             'Inicio', 'permissions', ('read', None)),
    Question('¿Cómo cambio mi contraseña?',
             'Pulsa Mi contraseña, junto a Cerrar sesión. Escribe la contraseña actual y confirma la nueva.',
             'Inicio', 'password', ('read', None), True),
    Question('¿Cómo busco combinando diagnóstico, edad, pago y cita?',
             'En Pacientes, escribe el diagnóstico o su código y completa Edad mínima y Edad máxima. '
             'Elige Con factura pagada en Facturación y Con cita pendiente en Citas. Pulsa Buscar pacientes.\n'
             'Para la exposición, abre Ejemplo guiado en la ayuda. El botón carga el caso disponible con edades de 50 a 59. '
             'Si buscas cardiopatía, el resultado depende de los diagnósticos registrados.',
             'Pacientes', 'patient_diagnosis', ('admin', None)),
    Question('¿Cómo abro el historial de un paciente?',
             'En Pacientes, escribe su nombre o expediente y pulsa Buscar pacientes. Selecciona la fila y pulsa Ver expediente. '
             'En la lista de secciones puedes elegir Consultas, Diagnósticos, Citas u otras secciones disponibles para tu cuenta.',
             'Pacientes', 'patient_search', ('read', 'patient_record')),
    Question('¿Por qué mi perfil Médico muestra solo algunos pacientes?',
             'Con el perfil Médico aparecen los pacientes vinculados a tu cuenta por una cita sin cancelar, '
             'una consulta o una hospitalización. Abre Mis permisos para comprobar con qué perfil entraste.',
             'Pacientes', 'permissions', ('read', 'pacientes')),
    Question('¿Cómo doy de baja o reactivo a un paciente?',
             'En Pacientes usa Estado del paciente para buscar activos o inactivos. '
             'Selecciona la fila y pulsa Dar de baja o Reactivar paciente, según su estado. El expediente conserva su historial.',
             'Pacientes', 'patient_search', ('update', 'pacientes'), True),
    Question('¿Cómo encuentro las citas de un paciente?',
             'Busca al paciente en Pacientes, selecciona la fila y pulsa Ver citas. También puedes buscar por nombre o expediente en Agenda.',
             'Agenda', 'agenda_search', ('read', 'citas')),
    Question('¿Cómo cancelo una cita?',
             'En Agenda, selecciona la cita pendiente, pulsa Cancelar cita y confirma. Puedes encontrarla después con el estado Cancelada.',
             'Agenda', 'agenda_cancel', ('workflow', 'cancelar_cita'), True),
    Question('¿Cómo cambio la fecha o la hora de una cita?',
             'En Agenda, selecciona una cita pendiente y pulsa Reprogramar cita. Elige la nueva fecha y hora de inicio. '
             'Al guardar, se conserva la duración y se comprueba que el médico y el paciente estén disponibles.',
             'Agenda', 'agenda_reschedule', ('workflow', 'reprogramar_cita'), True),
    Question('¿Cómo cobro un medicamento?',
             '1. En Cobros, abre una factura del paciente o pulsa Nueva factura.\n'
             '2. Selecciona la factura abierta y pulsa Agregar medicamento. Indica la cantidad y el precio unitario.\n'
             '3. Emite la factura y pulsa Registrar pago para cobrarla.',
             'Cobros', 'billing_search', ('create', 'factura_detalle'), True),
    Question('¿Cómo imprimo un ticket de pago?',
             '1. En Cobros, busca y selecciona la factura.\n'
             '2. Abre Historial de pagos, selecciona el pago y pulsa Guardar y abrir ticket.\n'
             '3. Con el comprobante abierto en el navegador, usa Ctrl+P para imprimir.',
             'Cobros', 'billing_details', ('read', 'pagos')),
    Question('¿Dónde consulto las camas y las próximas salidas?',
             'En Hospitalización elige Camas y camillas para ver la disponibilidad. Abre Próximas salidas para consultar las fechas previstas.',
             'Hospitalización', 'hospital_sections', ('read', 'hospitalizaciones')),
    Question('¿Cómo busco un estudio de laboratorio?',
             'En Inicio, elige Estudios y laboratorio en Área. Pulsa Ver estudios solicitados para revisar las órdenes o Ver resultados '
             'para abrir los informes disponibles.',
             'Inicio', 'home_area', ('read', 'ordenes_procedimiento')),
    Question('¿Cómo registro un resultado de laboratorio?',
             'En Inicio, elige Estudios y laboratorio y pulsa Registrar resultado. Selecciona la orden correspondiente y completa el informe.',
             'Inicio', 'home_area', ('create', 'resultados_procedimiento'), True),
    Question('¿Dónde veo las existencias de medicamentos?',
             'En Inicio, elige Farmacia en Área y pulsa Ver existencias. Busca el medicamento para revisar la cantidad disponible.',
             'Inicio', 'home_area', ('read', 'report:stock')),
    Question('¿Dónde busco una receta para entregarla?',
             'En Inicio, elige Farmacia y pulsa Recetas y entregas. Busca por paciente, expediente, receta o medicamento. '
             'Selecciona un renglón para ver la indicación. Si queda cantidad pendiente, pulsa Entregar medicamento y elige un lote. '
             'Si tu cuenta también tiene acceso a Cobros, puedes llevar ese medicamento a una factura del paciente.',
             'Inicio', 'home_area', ('read', 'report:pendientes')),
    Question('¿Dónde está la lista de médicos?',
             'Abre Administración y elige Directorio y catálogos. En el filtro de estado, elige Todos. '
             'Con la búsqueda en blanco, pulsa Buscar para ver el directorio completo.',
             'Administración', 'doctor_directory', ('read', 'medicos')),
    Question('¿Cómo creo una cuenta para el personal?',
             'En Administración, abre Usuarios y roles y pulsa Crear cuenta. Selecciona a la persona, '
             'completa usuario, correo y contraseña, y elige sus roles antes de guardar.',
             'Usuarios y roles', 'account_new', ('users', None), True),
)
