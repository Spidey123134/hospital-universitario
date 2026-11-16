# Aplicación de escritorio del hospital

La interfaz está programada en Python con Tkinter. MySQL conserva la información; PyMySQL conecta las ventanas con el servidor. No se necesita Workbench para utilizar el programa ni hay una caja para ejecutar SQL.

La versión del **11 de noviembre de 2026** organiza Inicio por áreas y tareas y agrega **Hospitalización** con internados, calendario de salidas previstas y camas. Separa la previsión de salida del alta real; conserva sesión con roles, médicos y cuentas guiadas, agenda completa, correos válidos y pacientes nuevos visibles. La instalación nueva habilita la extensión de planificación sobre las mismas 36 tablas y 789 registros iniciales. Consulta la **[guía fácil actual](../GUIA_INTERFAZ_ACTUAL.md)**.

## Uso en Windows

Extrae toda la carpeta y abre **ABRIR_HOSPITAL.bat** desde la carpeta principal. Requiere Python 3.10 o posterior con Tkinter y MySQL Server 8.0.16 o posterior iniciado. El iniciador crea `.venv_app` e instala `requirements.txt`; la primera vez necesita Internet. No instala ni configura el servidor MySQL.

La [guía rápida actual](../GUIA_INTERFAZ_ACTUAL.md) explica los controles y el [tutorial en texto](../tutorial_interfaz/TUTORIAL.md) conserva instalación y ejercicios. El [PDF ilustrado](../tutorial_interfaz/tutorial_interfaz_hospital.pdf) y sus imágenes muestran una versión anterior. Servidor, puerto, usuario y contraseña son los de tu servidor MySQL. La contraseña no se guarda al recordar la conexión.

En la computadora local preparada para esta aplicación se utiliza **127.0.0.1:3306** y la base **hospital_universitario**. El acceso directo local completa la conexión protegida de Windows. Cada integrante utiliza el servidor y las credenciales de su propia instalación; las cuentas de la aplicación y la cuenta MySQL son distintas.

## Primera conexión

1. Inicia tu MySQL Server y abre `ABRIR_HOSPITAL.bat`.
2. Completa servidor, puerto, usuario, contraseña y base `hospital_universitario`.
3. Pulsa **Probar conexión**. La comprobación distingue servidor accesible con base compatible, base todavía inexistente y base con estructura incompatible. No crea ni carga datos.
4. Si la base del proyecto ya existe y es compatible, pulsa **Abrir hospital**.
5. Si no existe, pulsa **Crear base con ejemplos**, confirma y espera. Después abre el hospital.
6. En la primera entrada, elige a la persona responsable y configura usuario y contraseña del Superusuario. En las siguientes entradas, inicia sesión con tu cuenta de la aplicación.

Tras iniciar sesión se abre la base y se oculta el panel de conexión. **Configurar conexión** vuelve a mostrarlo. La clave MySQL y la contraseña de la aplicación son distintas; recordar la conexión no guarda contraseñas. Los accesos directos locales preparados pueden completar la conexión MySQL y mostrar directamente el inicio de sesión de la aplicación.

El rol `ADMINISTRACION` se presenta como **Superusuario**. Desde **Administración → Usuarios y roles** puede registrar cuentas para personal activo, asignar roles y configurar contraseñas. Las cuentas de muestra anteriores deben recibir una contraseña segura mediante este formulario para poder iniciar sesión. Roles y permisos se vuelven a comprobar en el servicio al leer o escribir.

La creación carga 789 registros repartidos en las 36 tablas. Incluye la revisión del 23 de octubre de 2026: notas relacionadas con cada caso, cantidades en las dosis propias del proyecto, resultados de estudios y descripciones de los servicios facturados. Conserva 95 teléfonos de diez dígitos, 59 correos personalizados y los aportes del equipo. Una base existente no se sustituye ni recibe esta carga otra vez. El archivo 07 se conserva como antecedente histórico de la primera actualización de contactos.

Para revisar una copia anterior, entra a **Inicio → Completar datos del proyecto**. La aplicación busca valores reconocidos y marcadores de relleno en las 36 tablas. Si hay cambios automáticos, pide dónde guardar el respaldo y lo crea antes de actualizar. Conserva los campos que el equipo ya personalizó, los identificadores, las relaciones, las fechas y las cantidades. Si no hay cambios reconocidos, muestra igualmente el resultado de la revisión; puede indicar valores distintos o marcadores que necesitan revisión manual. Ese resultado no certifica que los expedientes estén completos. Los detalles están en [Datos del proyecto](../DATOS_DEL_PROYECTO.md).

## Funciones

- **Inicio:** elige un área y después una de sus tareas. Pacientes, Equipo médico, Hospitalización, Atención, Estudios y laboratorio, Enfermería, Farmacia, Cobros y Administración presentan pocas acciones con su explicación. Los botones deshabilitados indican el permiso que falta. Conserva resumen, respaldos y mantenimiento.
- **Otros registros:** consulta por tipo de registro, con búsqueda, detalle, formularios y páginas. Es el acceso avanzado; las tareas habituales se abren desde Inicio. Pacientes muestra una vista breve, expediente y acceso a citas.
- **Agenda:** todas las fechas y personas inicialmente, con filtros opcionales y **Ver todo**.
- **Hospitalización:** **Pacientes internados**, **Próximas salidas** con calendario y lista por fechas, y **Camas y camillas**. El ingreso guiado deriva paciente y médico de una consulta; la previsión de salida no confirma el alta ni libera cama.
- **Operaciones:** acciones por Citas, Hospitalización, Farmacia y Cobros. Confirmar el alta efectiva cierra la estancia y libera su cama.
- **Consultas:** atenciones clínicas con filtros e Informes del hospital con búsqueda y páginas.
- **Administración:** directorio, alta completa de médicos y catálogos. **Usuarios y roles** permite al superusuario registrar y gestionar cuentas.
- **Guía:** texto actual, PDF anterior, documentos de relaciones y carpeta del proyecto.

Los formularios muestran relaciones por nombre y campos **Sí/No**. **Elegir de lista** abre un selector donde puedes buscar parte del nombre o expediente y elegir la relación. El formulario de pacientes se divide en Identificación, Datos personales, Contacto y Registro; al guardar uno nuevo queda seleccionado y aparece primero. Se conserva el resto de pacientes. El correo debe tener formato como `nombre@dominio.com` o quedar vacío si es opcional. **Calendario** permite elegir fechas; la persona debe revisar la hora antes de guardar. Identificadores y campos calculados se protegen.

El expediente es una lectura de contactos, alergias, pólizas, citas, consultas, medicamentos recetados, estudios, hospitalizaciones y facturas del paciente. Muestra hasta 50 filas por sección y avisa si hay más. Sus tarjetas de saldo incluyen solo facturas **EMITIDA**; no suman ABIERTA ni ANULADA. Para refrescar los datos hay que cerrar y volver a abrir el expediente. **Agendar cita para este paciente** prepara un formulario para un paciente activo y requiere permisos de escritura.

Si quieres una práctica aparte, crea otra base con un nombre nuevo. Cada computadora del equipo mantiene su propia copia; los cambios hechos en una no aparecen automáticamente en las otras.

El historial tiene restricciones: pagos, movimientos y entregas se consultan desde Otros registros con **Ver detalle** y se agregan mediante Operaciones. Las consultas y notas existentes se conservan. Los conceptos de facturas se modifican mientras la factura está ABIERTA. No se ofrece eliminación de registros. Las tablas de acceso se consultan desde Otros registros y se administran mediante el formulario específico de Usuarios y roles.

Si la cuenta MySQL tiene permisos de consulta, la aplicación permite abrir la base, buscar y leer sus registros, y deshabilita las acciones de escritura. Para registrar o modificar datos se necesita una cuenta MySQL con los permisos correspondientes.

## Planificación de salidas

La extensión añade únicamente **fecha_prevista_alta**, nullable, a hospitalizaciones. Su habilitación es explícita, idempotente y administrativa; abrir una base anterior no la modifica. La instalación nueva la habilita y la restauración reconoce respaldos anteriores y respaldos con la columna. [08_planificacion_altas.sql](../08_planificacion_altas.sql) documenta la extensión para responsables de la base.

En **Hospitalización → Próximas salidas**, el calendario y la tabla permiten ver el conjunto sin revisar personas una a una. Los filtros incluyen Hoy, Próximos 7 días, Este mes, Sin fecha y Todos. El color se acompaña de texto; una previsión vencida indica que debe revisarse, sin dar de alta automáticamente. Las personas sin previsión se mantienen visibles en la lista.

**Programar / cambiar salida** conserva la estancia abierta y la cama ocupada. Médico, recepción y superusuario pueden programar; médico y superusuario pueden confirmar el alta efectiva. Enfermería puede consultar y gestionar asignaciones de camas de acuerdo con sus permisos.

## Respaldos

**Crear respaldo completo** genera un archivo `.hospital.json` con todas las filas y columnas originales de las 36 tablas; los campos calculados se reconstruyen. La lectura usa una instantánea consistente. No incluye la conexión ni su contraseña. Si hay hashes de cuentas en los datos, se conservan para poder restaurarlos: protege el archivo como proteges tu base.

**Restaurar respaldo en base nueva** pide el nombre de una base nueva en un diálogo; no hace falta cambiar el campo superior de conexión ni sobrescribir el original. Lee solo el formato JSON del proyecto. Crea el esquema, carga las filas con parámetros y restablece sus vistas, procedimientos y triggers. El destino debe ser inexistente; no ejecuta instrucciones SQL recibidas desde el JSON. Límite académico: 50 MB y 100 000 filas. Si se interrumpe una instalación o restauración, la base nueva puede quedar incompleta; el programa explica ese estado y no la borra automáticamente.

Los botones de CSV guardan las **filas cargadas con todas sus columnas originales**, incluidas las ocultas en la pantalla y en el orden elegido: hasta 200 por página en Otros registros, Administración, Agenda, Consultas médicas e Informes del hospital, y 50 por sección del expediente. La vista breve de pacientes reúne el nombre en pantalla, pero el CSV conserva nombre y apellidos por separado. No exporta páginas pendientes ni sirve como respaldo completo. Los textos que podrían interpretarse como fórmulas de hoja de cálculo se exportan como texto.

## Para quienes programan el proyecto

```text
python -m venv .venv_app
.venv_app\Scripts\python.exe -m pip install -r requirements.txt
.venv_app\Scripts\python.exe -m app_hospital.main
```

En otros sistemas, usa el ejecutable Python del entorno correspondiente. La interfaz se probó en Windows con Python 3.12.14, Tk 8.6, PyMySQL 1.2.3 y MySQL 8.0.45. La instalación de Tkinter en Linux puede requerir el paquete de tu distribución.

| Archivo | Responsabilidad |
| --- | --- |
| `main.py` | Ventanas, formularios, acciones y exportación de CSV |
| `patient_views.py` | Agenda y expediente de lectura del paciente |
| `task_navigation.py` | Inicio por áreas y tareas, con explicación de permisos |
| `hospitalization_views.py` | Internados, calendario de próximas salidas y camas |
| `hospitalization_forms.py` | Ingreso guiado a partir de una consulta |
| `discharge_planning.py` | Extensión de planificación, lecturas y previsión de altas |
| `activity_views.py` | Listas de citas y consultas médicas con filtros opcionales |
| `admin_views.py` | Directorio médico, alta guiada y selector de otros registros |
| `doctor_registration.py` | Alta médica transaccional y lectura del directorio con nombres |
| `authentication.py` | Inicio de sesión, configuración inicial y permisos por rol revalidados en MySQL |
| `user_accounts.py` | Contraseñas protegidas y transacciones de cuentas y roles |
| `login_views.py` | Inicio de sesión y formulario inicial de superusuario |
| `ui_widgets.py` | Calendario no bloqueante, etiquetas de relaciones y ordenación por valores |
| `read_models.py` | Consultas de agenda y expediente con nombres y resúmenes |
| `db.py` | Conexión, valores parametrizados, validación, carga y respaldo |
| `data_cleanup.py` | Actualización reconocida de textos anteriores con respaldo y conservación de las reglas |
| `catalog.py` | Tablas permitidas, etiquetas, restricciones, operaciones y reportes |
| `tests/integration_mysql.py` | Pruebas reales del servicio, incluido el ejercicio del tutorial |
| `tests/gui_smoke.py` | Recorrido de las ventanas reales y capturas de la propia aplicación |
| `tests/audit_data.py` | Revisión de todos los campos de texto de las 36 tablas; detecta marcadores y frases genéricas conocidas y oculta valores sensibles |
| `tests/test_forms.py` | Pruebas de validación de formularios con Tkinter, sin conexión a MySQL |
| `tests/test_widgets.py` | Fechas, navegación del calendario, etiquetas y ordenación, sin MySQL |
| `tests/test_patient_views.py` | Navegación de Agenda y expediente, sin modificar MySQL |
| `tests/integration_read_models.py` | Lecturas reales de Agenda y expediente con filtros, conteos y una cuenta de solo consulta |
| `tests/test_ui_navigation.py` | Accesos entre pantallas, permisos y recuperación de errores de formulario |
| `tests/test_admin_views.py` | Alta guiada, directorio, tamaño mínimo y permisos de consulta con servicio simulado |
| `tests/test_doctor_registration.py` | Alta médica atómica, rollback y directorio parametrizado sin servidor |
| `tests/test_user_accounts.py` | Hashes, cuentas, último superusuario y desactivación de personal |
| `tests/test_login_views.py` | Sesión, configuración inicial y gestión de cuentas con servicio simulado |
| `account_views.py` | Cambio de contraseña propia con comprobación de la contraseña actual y nuevo inicio de sesión |
| `tests/test_account_security.py` | Correo obligatorio, transacciones y cambio propio con sesión vigente |
| `tests/test_account_views.py` | Registro con correo y cambio de contraseña con controles visibles y secretos ocultos |

Se puede consultar y agregar información en los módulos del hospital. Algunas relaciones dependen de más de un campo: una consulta vinculada a una cita debe usar el mismo paciente y médico; un lote debe coincidir con el medicamento de la receta. Las listas ayudan a elegir y la base valida esas relaciones al guardar. No se afirma que la aplicación cubra todos los procesos de un hospital real.

## Repetir las pruebas

Usa una instancia de pruebas con una cuenta que pueda crear y eliminar bases. Estos programas generan nombres UUID propios y no aceptan una base existente como objetivo de borrado. La contraseña se obtiene de `MYSQL_PWD`; no debe aparecer en los comandos ni en la evidencia.

```text
.venv_app\Scripts\python.exe app_hospital/tests/integration_mysql.py --user root --port 33087
.venv_app\Scripts\python.exe -m app_hospital.tests.gui_smoke --user root --port 33087
.venv_app\Scripts\python.exe -m unittest app_hospital.tests.test_forms
```

El segundo recorrido necesita escritorio Windows y Pillow 11.2.1 o posterior para capturar exclusivamente la ventana propia por su identificador HWND, incluso si otra aplicación está delante; no recorta el escritorio. Esta opción está documentada en [Pillow](https://pillow.readthedocs.io/en/stable/reference/ImageGrab.html). Pillow es una dependencia opcional de las pruebas, no de la aplicación. Las pruebas de formularios también necesitan una pantalla con Tkinter y no usan MySQL. Los reportes están en [VALIDACION_APP.json](../VALIDACION_APP.json), [VALIDACION_INTERFAZ.json](../VALIDACION_INTERFAZ.json), [VALIDACION_FORMULARIOS.json](../VALIDACION_FORMULARIOS.json), [VALIDACION_LECTURAS.json](../VALIDACION_LECTURAS.json) y [VALIDACION_NAVEGACION.json](../VALIDACION_NAVEGACION.json). Cambiar código o datos requiere volver a verificar la evidencia correspondiente.

La guía de controles actuales es [GUIA_INTERFAZ_ACTUAL.md](../GUIA_INTERFAZ_ACTUAL.md). El texto de `tutorial_interfaz/` conserva instalación y ejercicios. Su PDF, Word y capturas corresponden a versiones anteriores y no se presentan como imágenes de esta actualización.

Las contraseñas de aplicación usan PBKDF2-HMAC-SHA256, 600 000 iteraciones y salt aleatorio de 16 bytes. El listado y su CSV omiten hashes; el respaldo completo sí los conserva para restaurar cuentas. Referencias: [OWASP, almacenamiento de contraseñas](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#pbkdf2) y [Python, pbkdf2_hmac](https://docs.python.org/3/library/hashlib.html#hashlib.pbkdf2_hmac).

Referencias de programación: [Tkinter](https://docs.python.org/3/library/tkinter.html), [PyMySQL y su extra de autenticación](https://pypi.org/project/PyMySQL/), [instalación de MySQL en Windows](https://dev.mysql.com/doc/refman/8.0/en/windows-installation.html).
