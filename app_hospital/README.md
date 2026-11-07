# Aplicación de escritorio del hospital

La interfaz está programada en Python con Tkinter. MySQL conserva la información; PyMySQL conecta las ventanas con el servidor. No se necesita Workbench para utilizar el programa ni hay una caja para ejecutar SQL.

La versión del **7 de noviembre de 2026** agrega inicio de sesión con roles y superusuario, agenda completa y consultas médicas con filtros opcionales, informes con páginas y Administración con altas guiadas de médicos y usuarios. Valida el formato de correos y coloca primero al paciente recién guardado. Conserva las mismas dependencias, estructura MySQL y carga inicial de 36 tablas con 789 registros. Consulta la **[guía rápida actual](../GUIA_INTERFAZ_ACTUAL.md)**.

## Uso en Windows

Extrae toda la carpeta y abre **ABRIR_HOSPITAL.bat** desde la carpeta principal. Requiere Python 3.10 o posterior con Tkinter y MySQL Server 8.0.16 o posterior iniciado. El iniciador crea `.venv_app` e instala `requirements.txt`; la primera vez necesita Internet. No instala ni configura el servidor MySQL.

La [guía rápida actual](../GUIA_INTERFAZ_ACTUAL.md) explica los controles y el [tutorial en texto](../tutorial_interfaz/TUTORIAL.md) conserva instalación y ejercicios. El [PDF ilustrado](../tutorial_interfaz/tutorial_interfaz_hospital.pdf) y sus imágenes muestran una versión anterior. Servidor, puerto, usuario y contraseña son los de tu servidor MySQL. La contraseña no se guarda al recordar la conexión.

En la laptop donde se preparó la base local del proyecto, el servidor se inicia con `F:\Base de Datos\mysql_local\INICIAR_BASE_LOCAL.bat`, escucha en `127.0.0.1:3307` y sus datos privados están en `F:\Base de Datos\mysql_local\CONEXION_PRIVADA.txt`. Esos archivos pertenecen a esa laptop y no se distribuyen en GitHub. En las computadoras del equipo se utiliza el servidor y la contraseña elegidos por cada integrante; el puerto habitual es `3306`.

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

- **Inicio:** resumen y accesos **Nuevo paciente**, **Nuevo médico**, **Agregar otro registro**, **Ver todas las citas**, **Consultas médicas** y **Administrar hospital**, además de las tareas anteriores. Mantiene respaldo completo, restauración en una base nueva y revisión de datos del proyecto.
- **Administración:** directorio médico, alta completa de médico y catálogos. **Usuarios y roles** permite al superusuario registrar cuentas y gestionar estado, contraseña y roles de forma transaccional. El acceso y las acciones respetan la sesión de la aplicación y los permisos de MySQL.
- **Registros:** filtrar las 36 tablas por área, buscar, abrir **Ver detalle**, agregar y editar donde corresponde. Pacientes comienza con una vista breve de expediente, nombre completo, nacimiento, teléfono y estado; **Todas las columnas** muestra los demás campos. **Ver expediente** reúne nueve secciones del paciente y **Cita para paciente** prepara su cita. **Limpiar** retira la búsqueda. Las cabeceras ordenan la página cargada; no ordenan todas las páginas del servidor.
- **Agenda:** comienza con todas las fechas, pacientes y médicos. Permite filtrar por período, límites de fecha, listas de pacientes y médicos, estado o texto. **Ver todo** retira los filtros. Conserva expediente, detalle, alta de cita y exportación de página.
- **Operaciones:** lista completa de acciones con categorías Citas, Hospitalización, Farmacia y Cobros, más búsqueda opcional de acciones. Al elegir una se abre su formulario. Las seis operaciones principales usan los procedimientos transaccionales de la base.
- **Consultas:** **Consultas médicas** muestra todos los registros clínicos con filtros opcionales y **Informes del hospital** reúne ocho reportes con búsqueda y paginación.
- **Guía:** ayuda con desplazamiento y botones **Guía actual (texto)**, **Tutorial PDF anterior**, **Tablas y relaciones PDF** y **Carpeta del proyecto**.

Los formularios muestran relaciones por nombre y campos **Sí/No**. **Elegir de lista** abre un selector donde puedes buscar parte del nombre o expediente y elegir la relación. El formulario de pacientes se divide en Identificación, Datos personales, Contacto y Registro; al guardar uno nuevo queda seleccionado y aparece primero. Se conserva el resto de pacientes. El correo debe tener formato como `nombre@dominio.com` o quedar vacío si es opcional. **Calendario** permite elegir fechas; la persona debe revisar la hora antes de guardar. Identificadores y campos calculados se protegen.

El expediente es una lectura de contactos, alergias, pólizas, citas, consultas, medicamentos recetados, estudios, hospitalizaciones y facturas del paciente. Muestra hasta 50 filas por sección y avisa si hay más. Sus tarjetas de saldo incluyen solo facturas **EMITIDA**; no suman ABIERTA ni ANULADA. Para refrescar los datos hay que cerrar y volver a abrir el expediente. **Agendar cita para este paciente** prepara un formulario para un paciente activo y requiere permisos de escritura.

Si quieres una práctica aparte, crea otra base con un nombre nuevo. Cada computadora del equipo mantiene su propia copia; los cambios hechos en una no aparecen automáticamente en las otras.

El historial tiene restricciones: pagos, movimientos y entregas se consultan desde Registros con **Ver detalle** y se agregan mediante Operaciones. Las consultas y notas existentes se conservan. Los conceptos de facturas se modifican mientras la factura está ABIERTA. No se ofrece eliminación de registros. Las tablas de acceso se consultan desde Registros y se administran mediante el formulario específico de Usuarios y roles.

Si la cuenta MySQL tiene permisos de consulta, la aplicación permite abrir la base, buscar y leer sus registros, y deshabilita las acciones de escritura. Para registrar o modificar datos se necesita una cuenta MySQL con los permisos correspondientes.

## Respaldos

**Crear respaldo completo** genera un archivo `.hospital.json` con todas las filas y columnas originales de las 36 tablas; los campos calculados se reconstruyen. La lectura usa una instantánea consistente. No incluye la conexión ni su contraseña. Si hay hashes de cuentas en los datos, se conservan para poder restaurarlos: protege el archivo como proteges tu base.

**Restaurar respaldo en base nueva** pide el nombre de una base nueva en un diálogo; no hace falta cambiar el campo superior de conexión ni sobrescribir el original. Lee solo el formato JSON del proyecto. Crea el esquema, carga las filas con parámetros y restablece sus vistas, procedimientos y triggers. El destino debe ser inexistente; no ejecuta instrucciones SQL recibidas desde el JSON. Límite académico: 50 MB y 100 000 filas. Si se interrumpe una instalación o restauración, la base nueva puede quedar incompleta; el programa explica ese estado y no la borra automáticamente.

Los botones de CSV guardan las **filas cargadas con todas sus columnas originales**, incluidas las ocultas en la pantalla y en el orden elegido: hasta 200 por página en Registros, Administración, Agenda, Consultas médicas e Informes del hospital, y 50 por sección del expediente. La vista breve de pacientes reúne el nombre en pantalla, pero el CSV conserva nombre y apellidos por separado. No exporta páginas pendientes ni sirve como respaldo completo. Los textos que podrían interpretarse como fórmulas de hoja de cálculo se exportan como texto.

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

Se puede consultar y agregar información en los módulos del hospital. Algunas relaciones dependen de más de un campo: una consulta vinculada a una cita debe usar el mismo paciente y médico; un lote debe coincidir con el medicamento de la receta. Las listas ayudan a elegir y la base valida esas relaciones al guardar. No se afirma que la aplicación cubra todos los procesos de un hospital real.

## Repetir las pruebas

Usa una instancia de pruebas con una cuenta que pueda crear y eliminar bases. Estos programas generan nombres UUID propios y no aceptan una base existente como objetivo de borrado. La contraseña se obtiene de `MYSQL_PWD`; no debe aparecer en los comandos ni en la evidencia.

```text
.venv_app\Scripts\python.exe app_hospital/tests/integration_mysql.py --user root --port 3306
.venv_app\Scripts\python.exe -m app_hospital.tests.gui_smoke --user root --port 3306
.venv_app\Scripts\python.exe -m unittest app_hospital.tests.test_forms
```

El segundo recorrido necesita escritorio Windows y Pillow 11.2.1 o posterior para capturar exclusivamente la ventana propia por su identificador HWND, incluso si otra aplicación está delante; no recorta el escritorio. Esta opción está documentada en [Pillow](https://pillow.readthedocs.io/en/stable/reference/ImageGrab.html). Pillow es una dependencia opcional de las pruebas, no de la aplicación. Las pruebas de formularios también necesitan una pantalla con Tkinter y no usan MySQL. Los reportes están en [VALIDACION_APP.json](../VALIDACION_APP.json), [VALIDACION_INTERFAZ.json](../VALIDACION_INTERFAZ.json), [VALIDACION_FORMULARIOS.json](../VALIDACION_FORMULARIOS.json), [VALIDACION_LECTURAS.json](../VALIDACION_LECTURAS.json) y [VALIDACION_NAVEGACION.json](../VALIDACION_NAVEGACION.json). Cambiar código o datos requiere volver a verificar la evidencia correspondiente.

La guía de controles actuales es [GUIA_INTERFAZ_ACTUAL.md](../GUIA_INTERFAZ_ACTUAL.md). El texto de `tutorial_interfaz/` conserva instalación y ejercicios. Su PDF, Word y capturas corresponden a versiones anteriores y no se presentan como imágenes de esta actualización.

Las contraseñas de aplicación usan PBKDF2-HMAC-SHA256, 600 000 iteraciones y salt aleatorio de 16 bytes. El listado y su CSV omiten hashes; el respaldo completo sí los conserva para restaurar cuentas. Referencias: [OWASP, almacenamiento de contraseñas](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#pbkdf2) y [Python, pbkdf2_hmac](https://docs.python.org/3/library/hashlib.html#hashlib.pbkdf2_hmac).

Referencias de programación: [Tkinter](https://docs.python.org/3/library/tkinter.html), [PyMySQL y su extra de autenticación](https://pypi.org/project/PyMySQL/), [instalación de MySQL en Windows](https://dev.mysql.com/doc/refman/8.0/en/windows-installation.html).
