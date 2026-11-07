# Guía rápida de la interfaz del hospital

Versión del **7 de noviembre de 2026**. Esta guía corresponde a las siete pestañas de la aplicación actual. El PDF, el Word y las capturas del tutorial anterior conservan el aspecto de una versión previa.

## Abrir tu hospital

Si esta computadora ya tiene un acceso directo del hospital en el Escritorio, puedes usarlo. La conexión a MySQL puede completarse automáticamente; después debes entrar con tu cuenta de la aplicación.

Si descargaste el proyecto del repositorio:

1. Comprueba que MySQL Server esté iniciado.
2. Abre `ABRIR_HOSPITAL.bat` desde la carpeta completa del proyecto.
3. Completa la conexión a tu MySQL y pulsa **Probar conexión**.
4. Si la base ya existe y es compatible, pulsa **Abrir hospital** y completa el inicio de sesión.

**Crear base con ejemplos** prepara una base nueva una sola vez. Los datos que ya guardaste siguen en tu servidor MySQL.

## Primera entrada y superusuario

La conexión a MySQL y la cuenta de la aplicación tienen contraseñas distintas.

En la primera entrada aparece **Crear el primer superusuario**:

1. Elige a la persona responsable del hospital de la lista.
2. Escribe su nombre de usuario; puedes conservar `superadmin`.
3. Elige una contraseña de entre 8 y 128 caracteres y repítela en Confirmar contraseña.
4. Pulsa **Crear superusuario**. Se configura esa cuenta y se abre el hospital.

En las siguientes entradas usa tu usuario y contraseña de la aplicación y pulsa **Entrar**. El rol **Superusuario** corresponde a `ADMINISTRACION` y permite administrar cuentas y todas las tareas. Las otras cuentas disponen de las acciones de sus roles. Las cuentas de ejemplo de versiones anteriores requieren que el superusuario les configure una contraseña antes de entrar.

## Registrar usuarios y asignar roles

1. Entra como superusuario y abre **Administración → Usuarios y roles**. El botón **Usuarios** de Administración también lleva allí.
2. Pulsa **Nuevo usuario** y elige a una persona activa del hospital que todavía no tenga cuenta. Si falta, regístrala primero en **Personal**.
3. Escribe un nombre de usuario único, la contraseña y su confirmación.
4. Marca uno o varios roles y conserva **Cuenta activa** para permitir el acceso.
5. Pulsa **Guardar cuenta**. La cuenta y sus roles se guardan juntos.

Selecciona una cuenta y pulsa **Gestionar cuenta** para cambiar sus roles, su estado o su contraseña. Deja los dos campos de contraseña vacíos para conservarla. Si actualizas la contraseña o los roles de tu propia cuenta, vuelve a iniciar sesión. El programa conserva un superusuario activo y evita que desactives tu cuenta o tu persona mientras la estás usando.

| Rol | Tareas de escritura principales |
| --- | --- |
| Superusuario (`ADMINISTRACION`) | Usuarios, roles, personal, catálogos y todas las tareas. |
| Médico | Atención médica, diagnósticos, recetas y acciones de citas. |
| Recepción | Pacientes, citas, hospitalización y cobros. |
| Farmacia | Medicamentos, lotes, inventario y entregas. |
| Laboratorio | Resultados de estudios. |
| Enfermería | Notas de enfermería y asignación de camillas. |

Los botones reflejan los permisos de la cuenta conectada y el servicio comprueba esos permisos al guardar.

## Ver todas las citas sin recordar nombres

1. En Inicio, pulsa **Ver todas las citas**. También puedes abrir la pestaña **Agenda**.
2. Deja **Todas las fechas**, **Todos los pacientes**, **Todos los médicos** y **Todos** en Estado.
3. Mira las citas de la tabla. Las filas muestran paciente, médico, fecha, motivo y estado.
4. Usa **Anterior** y **Siguiente** para recorrer las páginas. El resumen indica cuántas citas coinciden en total.

Los filtros son opcionales. Puedes elegir una persona de las listas, un estado, **Hoy**, **Últimos 7 días**, **Últimos 30 días** o un **Rango de fechas**. También puedes buscar una palabra del nombre, expediente o motivo. **Consultar agenda** aplica los filtros y **Ver todo** los quita.

Para consultar un día concreto, coloca esa fecha en **Desde** y **Hasta**, o utiliza **Hoy**, **Día anterior** y **Día siguiente**. Selecciona una cita para **Abrir expediente** o **Ver detalle**. **Agendar cita** abre el formulario; revisa paciente, médico y horario antes de guardar.

## Consultas médicas e informes

La pestaña **Consultas** tiene dos apartados:

- **Consultas médicas:** muestra las consultas registradas con pacientes y médicos. Al entrar abarca todas las fechas y personas. Puedes filtrar por listas, período, tipo de consulta o texto; **Ver todo** recupera la lista completa. Una fila permite abrir el expediente o leer su detalle.
- **Informes del hospital:** elige un informe, como **Médicos y especialidades**, **Recetas con nombres y medicamentos**, **Existencias de medicamentos** o **Facturas y saldos**. Sin texto de búsqueda muestra todos sus resultados, por páginas. **Buscar** filtra el informe y **Ver todo** retira la búsqueda.

## Elegir una operación

1. Abre **Operaciones**.
2. Deja **Todas las acciones** o elige **Citas**, **Hospitalización**, **Farmacia** o **Cobros**.
3. Elige una acción de la lista. **Buscar acción** es opcional; puedes dejarlo vacío y pulsar **Ver todas**.
4. Completa su formulario usando las listas de pacientes, médicos, citas, recetas o facturas. **Elegir de lista** abre un selector donde puedes buscar parte del nombre o expediente y elegir el registro por su contexto.
5. Pulsa **Guardar operación**, confirma y espera **Operación guardada**.

Consultar la lista de acciones y cambiar sus filtros solo cambia la pantalla. Cada operación se registra al guardar y confirmar su formulario. Si falta una persona o un catálogo en una lista, registra primero ese dato desde Administración o Registros.

## Agregar un médico en un formulario

1. En Inicio, pulsa **Nuevo médico**, o entra a **Administración → Nuevo médico**.
2. Completa número de empleado, nombre, apellidos, departamento y cédula profesional. Los campos con `*` son obligatorios.
3. Agrega teléfono y correo si los conoces. El correo debe tener formato como `nombre@dominio.com`; si es opcional, puedes dejarlo vacío. Puedes elegir una especialidad o dejarla pendiente.
4. Pulsa **Guardar médico** y espera **Médico guardado**.

El médico queda activo y disponible al agendar citas. Su registro personal, cédula y especialidad elegida se guardan juntos. El directorio de Administración permite encontrarlo por nombre, cédula, especialidad o departamento y consultar activos, inactivos o todos.

Para agregar otra especialidad, usa **Administración → Asignar especialidad**. **Personal** permite actualizar los datos de contacto y el estado del empleado; **Departamentos** y **Especialidades** abren sus catálogos.

## Agregar otros registros

Pulsa **Inicio → Agregar otro registro** o **Administración → Otros registros**. Busca el tipo de registro o filtra por área; después pulsa **Abrir formulario**. Puedes agregar pacientes, medicamentos, proveedores, contactos, habitaciones y los demás tipos habilitados.

En **Registros**, el botón de alta cambia según la tabla elegida: **Agregar paciente**, **Agregar personal**, **Asignar especialidad** u **Agregar registro**. **Ver detalle** abre el detalle y **Editar seleccionado** permite corregir las tablas habilitadas. Los avisos explican qué se puede hacer en cada una.

Al guardar un paciente nuevo, aparece primero y queda seleccionado. Los pacientes anteriores permanecen disponibles. **Limpiar** quita una búsqueda y **Anterior/Siguiente** recorre las páginas.

Las tablas **Roles**, **Usuarios** y **Roles de usuarios** se consultan desde Registros. Para registrar o modificar cuentas usa **Administración → Usuarios y roles**, con sesión de superusuario. Una conexión MySQL marcada **Solo consulta** mantiene deshabilitadas las escrituras.

## Guardar, cerrar y volver

En formularios, pulsa **Guardar** y espera **Registro guardado**; para médicos y operaciones, espera sus respectivos avisos. Cancelar un formulario cierra lo escrito sin guardarlo.

Cuando termine la operación, cierra la ventana con **X**. Si aparece **Operación en curso**, espera a que termine. Los registros guardados permanecen en MySQL. Cerrar Workbench permite seguir usando el hospital mientras MySQL Server esté iniciado.

Los botones de exportación guardan las filas de la página cargada. Para conservar las 36 tablas completas utiliza **Inicio → Crear respaldo completo** y espera **Respaldo guardado**.

## Dónde está cada cosa

| Pestaña | Uso principal |
| --- | --- |
| Inicio | Accesos directos, resumen y respaldos. |
| Administración | Directorio médico y catálogos; Usuarios y roles para el superusuario. |
| Registros | Buscar, agregar y editar los tipos de registros habilitados. |
| Agenda | Todas las citas y sus filtros opcionales. |
| Operaciones | Citas, hospitalización, farmacia y cobros. |
| Consultas | Consultas médicas e informes del hospital. |
| Guía | **Guía actual (texto)**, **Tutorial PDF anterior** y documentos del proyecto. |

Para instalación y ejercicios completos, consulta el [tutorial en texto](tutorial_interfaz/TUTORIAL.md). Sus imágenes y el [PDF anterior](tutorial_interfaz/tutorial_interfaz_hospital.pdf) pueden mostrar botones de la versión previa; esta guía describe los controles actuales.
