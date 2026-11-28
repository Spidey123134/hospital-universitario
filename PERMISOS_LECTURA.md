# Lectura de información por perfil

La aplicación limita las lecturas en el servicio y en la navegación. Las cuentas
con varios roles reúnen los permisos de esos roles; `ADMINISTRACION` conserva
acceso al catálogo completo. Un nombre de tabla o informe desconocido no permite
ejecutar SQL. La cuenta técnica de MySQL mantiene sus propios privilegios.

Una sesión con el rol Médico y sin acceso de Superusuario consulta pacientes vinculados por una cita no cancelada, consulta u hospitalización. Su Agenda muestra las citas del médico que inició sesión.

| Perfil | Tablas de lectura | Informes disponibles |
| --- | --- | --- |
| Médico | 24: organización básica y directorio, pacientes y contactos, citas y atención clínica, hospitalización, prescripciones y entregas, estudios | Consultas del expediente, médicos, recetas, camas y pendientes de dispensación |
| Recepción | 16: organización básica y directorio, pacientes, contactos, pólizas, aseguradoras, citas, estancias y camas, facturas, conceptos y pagos | Médicos, camas y saldos |
| Farmacia | 8: medicamentos, proveedores, lotes, recetas, renglones, dispensaciones, entregas y movimientos | Existencias, lotes y pendientes de dispensación |
| Laboratorio | 3: procedimientos, órdenes y resultados | Ninguno de los ocho informes generales actuales |
| Enfermería | 23: organización básica y directorio, pacientes, contactos, atención clínica, hospitalización, prescripciones y entregas, estudios | Consultas del expediente, médicos, recetas y camas |
| Superusuario | Las 36 tablas del hospital y las funciones administrativas explícitas | Todos los informes del catálogo |

## Operaciones por perfil

| Perfil | Operaciones de su área |
| --- | --- |
| Médico | Agenda de citas, consultas, diagnósticos, recetas, órdenes de estudios, ingreso y alta hospitalaria. |
| Recepción | Pacientes, contactos, cobertura, citas, ingresos, previsión de salida, camas y cobros. |
| Farmacia | Medicamentos, proveedores, lotes, movimientos de inventario y dispensación. |
| Laboratorio | Catálogo, órdenes y resultados. Puede agregar estudios de tipo Laboratorio, crear órdenes y actualizar su fecha programada e indicaciones. Registra el resultado de una orden sin informe con personal activo de Laboratorio. MySQL marca la orden como realizada y conserva el informe sin edición posterior. |
| Enfermería | Estancias, notas de enfermería, asignación y traslado de camas. |
| Superusuario | Gestión de cuentas, perfiles y catálogos y las operaciones disponibles de cada área. Se aplican las reglas de integridad y de conservación del historial. |

La lista exacta y verificable está en `READ_TABLES` y `READ_REPORTS` de
`app_hospital/authentication.py`. Las cuentas, hashes y asignaciones de roles no
forman parte del catálogo de lectura de los demás perfiles.

El expediente también aplica los permisos: recepción consulta contactos, pólizas,
citas, estancias y facturas, sin diagnósticos, notas de consultas, alergias, recetas
ni resultados de estudios. Médico y enfermería consultan las secciones
asistenciales, sin pólizas ni cobros. Farmacia y laboratorio no abren el expediente
general. Las secciones denegadas y sus consultas de resumen se omiten por completo:
ocultar una tabla visual no basta si se siguen devolviendo sus conteos o saldos.

Las referencias de formularios son un permiso independiente. Por ejemplo,
recepción puede elegir una consulta para registrar un ingreso por su identificador,
fecha, paciente y médico sin leer sus notas ni su motivo clínico. Farmacia conserva
las etiquetas de receta y lote necesarias para dispensar, y laboratorio puede
elegir una consulta para la orden y el autor activo para el resultado. Las listas de
órdenes y resultados muestran el nombre del estudio, paciente y expediente.
Estos selectores aceptan identificadores
aprobados y etiquetas fijas; no aceptan pedir `password_hash`, `email` o `notas`
como valor, ni filtrar por campos clínicos arbitrarios para inferir información.

Las tablas, conteos, reportes y búsquedas del servicio se filtran antes de consultar
datos. Las tarjetas del inicio muestran «Sin acceso» cuando un dominio está
restringido; el total cuenta solamente registros visibles. Las pestañas y tareas
no disponibles quedan deshabilitadas. Esto acompaña al control del servicio, sin
sustituirlo.

El alcance es por rol y área de trabajo, no por paciente asignado a cada médico.
Recepción mantiene la lectura de las estancias operativas (incluidos los campos
que pertenecen a `hospitalizaciones`), pero no obtiene por ello permiso general
para leer `consultas`, diagnósticos o resultados. Una política más detallada por
campo o por episodio requiere definir y probar un alcance adicional.

Las pruebas directas de privacidad se encuentran en
`app_hospital/tests/test_read_permissions.py`: verifican denegaciones antes de
consultar datos, ausencia de agregados de dominios denegados, referencias seguras,
unión de roles y concordancia de navegación. Los resultados de ejecución se
registran por separado; la existencia del archivo de pruebas no acredita por sí
sola que se hayan ejecutado.
