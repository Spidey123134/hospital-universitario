# Hospital universitario

La entrega principal es una **base de datos MySQL con 36 tablas relacionadas y 789 registros ficticios**, incluidos 30 pacientes, 18 médicos, 15 medicamentos y 40 recetas. Está creada en un servidor local permanente y se incluye su respaldo exportado para instalar una copia en la computadora de cada integrante.

La revisión del **23 de octubre de 2026** corrige también el relleno que no usaba la palabra «ficticio»: notas repetidas, referencias vagas, dosis sin cantidad e informes sin resultados. Los textos se relacionan con su consulta, medicamento, estudio o factura. Se conservan **95 teléfonos de diez dígitos, 59 correos personalizados y los 15 médicos aportados por el compañero**. [Qué se corrigió y cómo actualizar una copia anterior](DATOS_DEL_PROYECTO.md).

El conjunto sigue siendo académico: las personas, contactos y operaciones no corresponden a un hospital real; las recetas no son indicaciones de tratamiento. La aclaración se mantiene aquí y en la documentación, en lugar de repetirse como relleno dentro de cada campo.

## La base para cada integrante

Con **MySQL Server 8.0.16 o posterior** iniciado, puedes instalar la base de dos maneras.

- **Desde la aplicación.** Abre [ABRIR_HOSPITAL.bat](ABRIR_HOSPITAL.bat), completa los datos de conexión y pulsa **Crear base con ejemplos**. Elige un nombre de base que aún no exista. El asistente carga el conjunto académico y habilita la planificación de altas.
- **Desde SQL.** En MySQL Workbench, abre y ejecuta [hospital_demostracion.sql](hospital_demostracion.sql) en un servidor donde todavía no exista `hospital_universitario`. Si vas a usar el calendario de salidas con esa instalación, ejecuta después [08_planificacion_altas.sql](08_planificacion_altas.sql). El [respaldo académico de entrega](entrega_base/hospital_universitario_respaldo.sql) sigue disponible para revisar la estructura y los datos.

La primera vez que abras una base de demostración desde la interfaz, configura tu cuenta de **Superusuario**. Cada integrante usa las credenciales de su instalación local.

**[Explicación clara y pasos para el equipo](BASE_DE_DATOS.md)** · [Informe de la base creada y respaldo](entrega_base/INFORME_BASE_CREADA.json).

GitHub comparte los archivos del proyecto y el respaldo; **no hospeda un servidor MySQL**. Descargar el repositorio no instala una base automáticamente. Cada copia del equipo es independiente: sus cambios se guardan en su propio servidor.

MySQL 8.0.16 o posterior; servidor local y respaldo verificados en MySQL 8.0.45. Se incluyen seis vistas, seis procedimientos y 23 triggers. El respaldo se restauró como otra base y se compararon todas las filas.

## Documentación

- [PDF completo de tablas y relaciones](output/pdf/relaciones_y_tablas_hospital.pdf): 51 páginas, ocho diagramas por área, las 36 fichas con sus 205 campos y el catálogo de las 48 claves foráneas. Incluye índice con enlaces.
- [Cómo tener la base en cada computadora](BASE_DE_DATOS.md)
- [Datos completados y actualización de una copia anterior](DATOS_DEL_PROYECTO.md)
- [Respaldo exportado de la base](entrega_base/hospital_universitario_respaldo.sql)
- [Reporte del proyecto](reporte_hospital.pdf)
- [Modelo y relaciones](MODELO.md)
- [Diccionario de datos](DICCIONARIO.md)
- [Diagramas](diagramas/)
- [Guía completa del proyecto](GUIA_PROYECTO.md)
- [Cómo se integró el aporte del equipo](aporte_equipo/README.md)

Para el trabajo con MySQL se conservan el [tutorial de Workbench](tutorial/README.md), los [scripts del diseño y ejemplos](DATOS_DEMOSTRACION.md) y [hospital_practica.sql](tutorial/hospital_practica.sql).

## Aplicación de Python

La base y la aplicación son entregas separadas. La interfaz de escritorio de [app_hospital](app_hospital/README.md) permite trabajar con la base mediante botones y formularios: pacientes, citas, consultas, recetas, farmacia, hospitalización y cobros. Se conecta a MySQL; los registros siguen guardados en el servidor de cada integrante.

**Pacientes** reúne el buscador por diagnóstico, edad, citas y pagos con accesos al expediente, Agenda y Cobros. **Agenda** permite reprogramar o cancelar citas pendientes según el perfil. **Cobros** reúne facturas, conceptos, medicamentos, pagos y tickets imprimibles. El perfil Médico trabaja con los pacientes vinculados a su cuenta. [Guía de la interfaz y sus permisos](GUIA_INTERFAZ_ACTUAL.md)

1. Extrae **todo** el proyecto y comprueba que MySQL Server esté iniciado.
2. Abre **ABRIR_HOSPITAL.bat**. Requiere Python 3.10 o posterior con Tkinter; la primera vez descarga las dependencias de requirements.txt.
3. Completa tu conexión MySQL y pulsa **Probar conexión**. La comprobación no instala ni modifica la base.
4. Si la base ya existe, pulsa **Abrir hospital** e inicia sesión. La primera entrada permite configurar al superusuario. **Crear base con ejemplos** prepara una base independiente cuando el nombre todavía no existe.
5. En **Inicio**, elige **Área** y después una tarea: Pacientes, Equipo médico, Hospitalización, Atención, Estudios y laboratorio, Enfermería, Farmacia, Cobros o Administración.

**Inicio → Hospitalización → Ver próximas salidas** abre el calendario y la lista de pacientes. Selecciona a una persona para programar su fecha y confirma el alta cuando haya salido. **Camas y camillas** muestra disponibilidad y ocupación. **Buscar en tablas** abre los demás tipos de registro.

La aplicación está hecha con Python y Tkinter. **PyMySQL** la conecta con MySQL Server mediante servidor, puerto, usuario y contraseña. La conexión local preparada utiliza **127.0.0.1:3306** y la base **hospital_universitario**; cada integrante usa los datos de su propia instalación. Workbench consulta la misma base y puede permanecer cerrado al usar la aplicación. GitHub comparte archivos, no sincroniza los datos guardados en las computadoras.

El superusuario registra cuentas desde **Administración → Usuarios y roles**. ADMINISTRACION es su rol. Las contraseñas para entrar a la aplicación son independientes de la conexión MySQL. Las cuentas y contraseñas preparadas localmente para una demostración no se distribuyen en el repositorio.

La base original conserva sus **36 tablas y 205 campos**. La extensión explícita de [planificación de altas](08_planificacion_altas.sql) añade una fecha prevista opcional sin modificar el alta efectiva. La instalación nueva de la aplicación la habilita; una copia anterior debe actualizarse con respaldo previo. Abrir la base no la migra automáticamente. Se admiten respaldos anteriores y respaldos con planificación.

Pulsa **?** o **F1** para abrir la ayuda de la pestaña actual, buscar una pregunta frecuente o seguir **Ejemplo guiado**. **Mis permisos** muestra las tareas disponibles para tu cuenta. El superusuario puede configurar el [historial opcional de cambios](AUDITORIA.md). Los CSV guardan la página cargada y **Inicio → Crear respaldo completo** guarda los datos de la base.

Informes disponibles: [modelo de datos](VALIDACION.json), [tutorial SQL](tutorial/VALIDACION_TUTORIAL.json), [datos ampliados](VALIDACION_DATOS_AMPLIADOS.json), [servicio de la aplicación](VALIDACION_APP.json), [ventanas de Python](VALIDACION_INTERFAZ.json) y [validación de formularios](VALIDACION_FORMULARIOS.json). Cada informe registra sus comprobaciones y la versión de los archivos revisados.

Proyecto académico de Sistemas.
