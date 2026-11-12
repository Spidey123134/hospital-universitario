# Tutorial de la aplicación del hospital

Para los controles actuales, empieza por la **[guía rápida del 11 de noviembre de 2026](../GUIA_INTERFAZ_ACTUAL.md)**. Esta carpeta conserva la instalación, los ejercicios y las ilustraciones de la versión anterior.

El texto se revisó el **11 de noviembre de 2026** para explicar inicio de sesión, configuración inicial del superusuario, cuentas y roles, ocho pestañas, Inicio por tareas, Hospitalización, próximas salidas con calendario, camas, agenda completa y Consultas médicas. El PDF y sus capturas mantienen el aspecto de la versión anterior; no se regeneraron en esta actualización.

- [Tutorial en PDF](tutorial_interfaz_hospital.pdf): ilustraciones de la versión anterior.
- [Tutorial en texto](TUTORIAL.md).
- [Generador del PDF](generar_pdf.py): usa el texto y las capturas del manual.
- [Generador del Word anterior](generar_tutorial.py): conserva el proceso de la versión editable histórica.

El archivo `tutorial_interfaz_hospital.docx` también se conserva como **versión anterior**. Para seguir los botones de la aplicación actual utiliza la guía rápida y el texto revisado. Las versiones PDF y Word necesitan regeneración y revisión visual antes de publicarse como actualizadas.

Empieza por extraer **toda** la carpeta del proyecto y abrir `ABRIR_HOSPITAL.bat`, situado en la carpeta principal. La primera puesta en marcha requiere Python, MySQL Server e internet para descargar la dependencia de conexión.

Si la base del proyecto ya está instalada, primero prueba la conexión y después pulsa **Abrir hospital** e inicia sesión. La primera entrada configura el superusuario; después este puede registrar cuentas desde **Administración → Usuarios y roles**. La clave de la aplicación es distinta de MySQL. El botón **Crear base con ejemplos** se usa únicamente cuando el nombre elegido todavía no existe. La comprobación de conexión no carga ni cambia registros.

Para revisar una copia anterior, entra a **Inicio → Completar datos del proyecto**. La aplicación guarda un respaldo antes de actualizar los valores reconocidos y conserva los campos que el equipo ya editó. También informa los marcadores o valores distintos que requieren revisión manual, aunque no haya cambios automáticos pendientes. Las copias nuevas incluyen la revisión del 23 de octubre de 2026, que corrige notas repetidas, dosis vagas y descripciones sin contenido del registro.

Cada integrante trabaja con su propio MySQL. La conexión local preparada actualmente usa **127.0.0.1:3306** y base **hospital_universitario**; otras computadoras utilizan su propia configuración. El tutorial explica cómo trasladar los datos mediante un respaldo completo.

El tutorial de la carpeta `tutorial/` explica el uso técnico de MySQL Workbench. Se conserva como material para desarrolladores; para la demostración de la aplicación utiliza esta guía.

Para comenzar, abre la base, entra con tu cuenta y en **Inicio** elige un **Área** y una tarea. **Atención → Ver todas las citas** abre la agenda; **Equipo médico → Registrar médico** abre el formulario guiado y **Pacientes → Ver pacientes → Ver expediente** reúne una historia. **Hospitalización → Ver próximas salidas** muestra calendario y lista; programar una fecha conserva al paciente internado y confirmar el alta cierra su estancia. **Otros registros y catálogos** conserva los demás formularios.

Los CSV incluyen las filas cargadas y todas sus columnas originales, aunque algunas estén ocultas. Para conservar o compartir las 36 tablas completas utiliza el respaldo `.hospital.json` de Inicio. GitHub comparte código y documentos; cada computadora sigue teniendo sus propios datos en MySQL.

La [revisión histórica del PDF](REVISION_TUTORIAL.json) registra las páginas, recursos gráficos y huellas de aquella entrega. No certifica las modificaciones de este texto ni las nuevas pantallas. Las pruebas de la aplicación registran por separado qué ejercicios de MySQL y ventanas se comprobaron y con qué versión.

Para mantener el manual, edita primero `TUTORIAL.md`. `generar_pdf.py` requiere ReportLab y genera el PDF desde ese texto y las nueve capturas de `imagenes/`; después hay que renderizar y revisar todas sus páginas. Usa solo imágenes de las ventanas de la propia aplicación y oculta los datos privados de conexión. El Word y su generador conservados son históricos; no se regeneraron con esta interfaz. Estas herramientas son para editar la documentación y no se necesitan para utilizar el hospital.
