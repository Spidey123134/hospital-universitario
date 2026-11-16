# Guía fácil de la aplicación del hospital

Versión del **11 de noviembre de 2026**. Empieza en **Inicio**, elige un área y después la tarea que necesitas. Los PDF, el Word y las capturas del tutorial anterior conservan el aspecto de versiones anteriores.

## Abrir, entrar y volver otro día

1. En la computadora preparada, abre **Hospital Universitario** desde el Escritorio. Si descargaste el proyecto, extrae la carpeta completa y abre **ABRIR_HOSPITAL.bat**.
2. Entra con tu usuario y contraseña de la aplicación.
3. Si es la primera entrada de esa base, elige a la persona responsable y configura el primer superusuario. La contraseña debe tener entre 8 y 128 caracteres y coincidir con su confirmación.
4. Para guardar datos, pulsa el botón de guardar y espera el aviso de confirmación. Después puedes cerrar con la **X**. Lo guardado permanece en MySQL.

En los siguientes días vuelve a abrir el mismo acceso e inicia sesión. En la computadora preparada, el archivo local del Escritorio **CUENTAS Y CONEXION - HOSPITAL.txt** documenta el superusuario y las cuentas de ejemplo; esas credenciales no forman parte del repositorio. Workbench y el chat pueden estar cerrados. Si una operación está en curso, espera a que termine antes de cerrar.

## Encontrar una tarea sin conocer las tablas

En **Inicio**, el selector **Área** muestra unas pocas tareas a la vez:

| Área | Algunas tareas |
| --- | --- |
| Pacientes | Ver pacientes, registrar paciente, agregar contacto o seguro. |
| Equipo médico | Ver equipo médico, registrar médico o personal, asignar especialidad. |
| Hospitalización | Ver internados, próximas salidas y camas, registrar un ingreso o confirmar un alta. |
| Atención | Ver todas las citas, agendar, consultar atenciones y registrar consultas o recetas. |
| Estudios y laboratorio | Ver y solicitar estudios, registrar resultados y consultar procedimientos. |
| Enfermería | Ver internados y camas, asignar o trasladar cama y registrar notas. |
| Farmacia | Ver existencias, registrar medicamentos y lotes, entradas o entregas. |
| Cobros | Ver saldos, crear facturas, agregar conceptos, emitir y registrar pagos. |
| Administración | Administrar cuentas y consultar departamentos o aseguradoras. |

Elige el área y pulsa la tarea. La descripción explica para qué sirve; si un botón está atenuado, indica el permiso que falta. **Otros registros y catálogos** abre los demás formularios. **Consulta avanzada** lleva a **Otros registros**, donde puedes buscar por tipo de registro.

## Pacientes: los anteriores y los nuevos

**Inicio → Pacientes → Ver pacientes** muestra los pacientes guardados. Busca una parte del nombre o del expediente; **Limpiar** quita la búsqueda y **Anterior/Siguiente** recorre sus páginas. Selecciona una persona y pulsa **Ver expediente** para consultar su historia.

Para agregar uno, usa **Inicio → Pacientes → Registrar paciente**. Completa los campos con asterisco, pulsa **Guardar** y espera **Registro guardado**. El nuevo paciente aparece primero y queda seleccionado; los anteriores se conservan. Si escribes correo, debe tener formato como nombre@dominio.com; puedes dejarlo vacío cuando sea opcional.

## Ver quién está próximo a salir

1. Abre **Hospitalización → Próximas salidas**. También puedes usar **Inicio → Hospitalización → Ver próximas salidas**.
2. Revisa el calendario del mes y la lista de pacientes. Los colores se acompañan de texto para distinguir salidas de hoy, próximas, posteriores o con fecha pasada que necesita revisión.
3. Pulsa un día del calendario para ver las personas previstas para ese día. **Hoy**, **Próximos 7 días**, **Este mes**, **Sin fecha** y **Todos** permiten cambiar el conjunto que estás revisando.
4. Para localizar una persona, busca parte de su nombre o expediente. **Ver todos** retira la búsqueda y el filtro.

Los pacientes **sin fecha prevista** aparecen en la lista y en el contador; no se colocan en un día inventado del calendario. El calendario resume las fechas de los registros que coinciden con los filtros; **Anterior/Siguiente** recorre las páginas de la lista.

Para anotar o corregir una salida, selecciona al paciente y pulsa **Programar / cambiar salida**. Elige su fecha prevista y pulsa **Guardar fecha**. **Sin fecha prevista** retira esa previsión. Esta acción mantiene al paciente internado y su cama ocupada.

**Fecha prevista** sirve para organizarse y puede cambiar. **Confirmar alta** se usa cuando el paciente ya salió: cierra la estancia y libera su cama. La aplicación no confirma el alta por llegar la fecha del calendario. Médico y superusuario pueden confirmar el alta; recepción también puede programar una fecha prevista.

## Internados, ingresos y camas

**Hospitalización → Pacientes internados** comienza con las estancias abiertas. Puedes buscar por nombre o expediente y consultar **Altas confirmadas** o **Todos**. Una fila permite abrir el expediente, programar salida, confirmar alta o asignar una cama según tus permisos.

Para un ingreso nuevo:

1. Pulsa **Ingresar paciente**.
2. Elige la consulta de ingreso por el nombre y el contexto que muestra la lista. El formulario toma de ella al paciente y al médico; no necesitas copiar sus identificadores.
3. Revisa fecha y hora de ingreso, completa el motivo y guarda.
4. Selecciona la estancia para **Asignar / trasladar cama**.

La consulta de ingreso debe existir y el paciente no puede tener otra estancia abierta. Si falta la consulta, regístrala primero en **Inicio → Atención → Registrar consulta médica**.

En **Hospitalización → Camas y camillas** puedes revisar disponibilidad, ocupación y mantenimiento. Los filtros y la búsqueda ayudan a encontrar una cama o habitación. Para asignar o trasladar, selecciona la estancia del paciente; la operación comprueba que la cama elegida esté operativa y libre. Confirmar el alta libera la cama y conserva el historial.

## Citas, consultas y otras operaciones

**Inicio → Atención → Ver todas las citas** abre la agenda completa. Puedes conservar todas las fechas y personas o aplicar filtros opcionales. **Ver todo** los retira. Selecciona una cita para abrir su expediente o detalle; **Agendar cita** abre el formulario.

La pestaña **Consultas** separa **Consultas médicas**, con las atenciones registradas, e **Informes del hospital**, con recetas, existencias, especialidades, saldos y otros resultados preparados. Elige un informe y busca si lo necesitas; **Ver todo** retira la búsqueda.

En **Operaciones**, deja **Todas las acciones** o elige Citas, Hospitalización, Farmacia o Cobros. Selecciona una acción y completa su formulario. **Elegir de lista** permite buscar relaciones por nombre o expediente. Guarda y espera la confirmación. Cambiar una lista o un filtro solo cambia lo que ves.

## Médicos, personal y cuentas

Para un médico nuevo, usa **Inicio → Equipo médico → Registrar médico**, o **Administración → Nuevo médico**. Completa sus datos, departamento y cédula; puedes elegir especialidad o dejarla pendiente. **Guardar médico** registra los datos juntos y lo deja disponible para agendar.

El superusuario registra cuentas en **Administración → Usuarios y roles → Nuevo usuario**. Elige a una persona activa sin cuenta, revisa su correo electrónico, escribe usuario y contraseña, repite la contraseña, marca sus roles y pulsa **Guardar cuenta**. El correo es obligatorio y debe tener un formato como **nombre@dominio.com**; si la persona ya tiene correo, aparece al seleccionarla. Puedes corregirlo antes de guardar. Si la persona falta, regístrala primero en **Personal**. **Gestionar cuenta** permite corregir correo, cambiar roles, estado o restablecer contraseña.

Para cambiar tu propia contraseña, pulsa **Mi contraseña** junto a **Cerrar sesión**, sin importar tu rol. Escribe la contraseña actual, la nueva y repítela. La nueva debe tener entre 8 y 128 caracteres y ser diferente de la actual. Pulsa **Guardar contraseña** y entra de nuevo con la nueva. Si hay un formulario abierto, guárdalo o ciérralo primero. El primer superusuario también requiere un correo válido al configurarse.

| Rol | Tareas de escritura principales |
| --- | --- |
| Superusuario (ADMINISTRACION) | Cuentas, personal, catálogos y todas las tareas. |
| Médico | Atención médica, citas, previsión de salida y confirmación de alta. |
| Recepción | Pacientes, citas, ingreso, previsión de salida, camas y cobros. |
| Farmacia | Medicamentos, lotes, inventario y entregas. |
| Laboratorio | Resultados de estudios. |
| Enfermería | Notas y asignación o traslado de camas. |

Los botones reflejan la cuenta conectada y el servicio vuelve a comprobar el permiso al guardar. Una conexión MySQL marcada **Solo consulta** no permite escrituras. Las cuentas de ejemplo antiguas necesitan que el superusuario les configure una contraseña antes de entrar.

## Cómo se conecta con SQL

La ventana está hecha con **Python y Tkinter**. **PyMySQL** conecta la aplicación con **MySQL Server**, que guarda las tablas y sus registros. En la computadora local preparada se usa servidor **127.0.0.1**, puerto **3306** y base **hospital_universitario**. Cada integrante utiliza la conexión de su propia computadora.

Workbench es otra herramienta para consultar esa misma base; la aplicación puede funcionar con Workbench cerrado. **Configurar conexión** muestra los datos del servidor. La clave de MySQL y la contraseña para entrar a la aplicación son distintas. Recordar conexión no guarda contraseñas; el acceso local preparado utiliza la conexión protegida de Windows.

La instalación nueva incluye la planificación de salidas. Una base anterior necesita la actualización explícita de planificación, con respaldo previo; abrirla o consultar sus datos no ejecuta esa actualización por sí solo.

## Respaldos y dónde está cada cosa

**Inicio → Crear respaldo completo** guarda todas las filas de las 36 tablas, incluidas las fechas previstas cuando están habilitadas. Espera **Respaldo guardado**. **Restaurar respaldo en base nueva** crea otra base y conserva la original. Los CSV solo exportan la página cargada.

| Pestaña | Uso principal |
| --- | --- |
| Inicio | Elegir área y tarea; resumen, respaldos y mantenimiento. |
| Otros registros | Búsqueda y formularios por tipo de registro. |
| Agenda | Todas las citas y sus filtros opcionales. |
| Hospitalización | Internados, calendario de próximas salidas y camas. |
| Operaciones | Acciones de citas, hospitalización, farmacia y cobros. |
| Consultas | Consultas médicas e informes del hospital. |
| Administración | Directorio médico y catálogos; usuarios y roles del superusuario. |
| Guía | Guía actual en texto y documentos anteriores del proyecto. |

Para instalación y ejercicios completos, consulta el [tutorial en texto](tutorial_interfaz/TUTORIAL.md). Su [PDF anterior](tutorial_interfaz/tutorial_interfaz_hospital.pdf), el Word y las capturas pueden mostrar botones de versiones anteriores.
