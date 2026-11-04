# Capturas utilizadas en el manual

El manual de la interfaz del 3 de noviembre de 2026 utiliza nueve capturas de las ventanas reales de `app_hospital/capturas/`. Las pruebas capturan únicamente la ventana de la propia aplicación por su identificador HWND con Pillow, incluso si otra aplicación está delante. No se captura ni se recorta el escritorio.

Se utiliza una base temporal UUID creada para las pruebas, independiente de la base del equipo. La contraseña de MySQL permanece enmascarada. El nombre de esa base y los valores de los formularios de ensayo no son datos de conexión para otras computadoras. Cada integrante debe escribir los datos de su propio servidor.

Las imágenes se copian completas al manual; no se cambian los datos ni los controles. Su tamaño en el PDF se ajusta proporcionalmente. El texto de la guía explica cada acción y no depende de leer números pequeños de una captura.

| Archivo | Qué muestra |
| --- | --- |
| `01_conexion.png` | Panel de conexión con contraseña enmascarada y botones para probar, crear o abrir |
| `02_inicio.png` | Tarjetas de resumen, accesos directos y herramientas de copias |
| `03_pacientes.png` | Vista breve de pacientes, búsqueda y acceso al expediente |
| `04_nuevo_paciente.png` | Formulario de paciente con grupos, campos obligatorios y calendario |
| `05_agendar_cita.png` | Operación para reservar un horario con paciente y médico |
| `06_consulta_recetas.png` | Consulta que reúne los nombres y medicamentos de las recetas |
| `07_agenda.png` | Agenda del 10 de octubre de 2026 con 15 citas de la carga del proyecto |
| `08_expediente.png` | Expediente de lectura de un paciente, alergias y secciones de su historia |
| `09_calendario.png` | Selector de día con enero de 2030 como fecha de ensayo |

La guía utiliza el 2 de noviembre de 2026 para su ejercicio de cita, pero permite cualquier intervalo libre que acuerde el equipo. Las fechas pasadas de la carga y las futuras de las capturas son válidas para esta práctica. El botón **Hoy** siempre toma la fecha de la computadora al usarlo.

La fecha y las huellas SHA-256 de la evidencia final están en [REVISION_TUTORIAL.json](../REVISION_TUTORIAL.json). El informe de interfaz del proyecto registra qué recorrido se ejecutó para producir las capturas.
