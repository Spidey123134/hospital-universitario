# Hospital Universitario en la web

## Abrir en Windows

1. Instala Python 3.10 o posterior y arranca MySQL Server.
2. Haz doble clic en **ABRIR_HOSPITAL_WEB.bat**. En el primer arranque descarga las dependencias de Python. Las fuentes, los estilos y los scripts de la interfaz se sirven localmente.
3. En el equipo que ya tiene la conexión protegida de escritorio, el iniciador la usa automáticamente y abre `http://127.0.0.1:8765`. Inicia sesión con tu cuenta del hospital. En un equipo sin ese archivo, la consola solicita los datos de MySQL. Usa `ABRIR_HOSPITAL_WEB.bat --configurar` para abrir otra base manualmente.

Para usar la copia académica distribuida, importa [el SQL de exposición](entrega_base/hospital_universitario_exposicion.sql) en un **esquema nuevo**, indica `hospital_universitario_exposicion` al iniciar y crea su primera cuenta desde el enlace de acceso. Con la conexión protegida, el servidor queda en segundo plano y el acceso directo reutiliza la instancia que ya esté activa. En el arranque manual puedes cerrar el servidor con Ctrl+C. El acceso queda en esta computadora por defecto. La versión de escritorio sigue disponible en **ABRIR_HOSPITAL.bat**.

## Qué cambió en el flujo

La navegación principal contiene solo las áreas autorizadas. Desde Inicio puedes elegir un paciente y abrir su expediente. Las áreas abren con sus registros visibles y los filtros se despliegan cuando hacen falta. En los formularios con referencias, **Ver opciones** abre la lista y escribir permite acotarla. Las acciones de cita, consulta, cobro y entrega están junto al registro.

| Tarea | Recorrido de escritorio observado en controles y código | Recorrido web |
|---|---|---|
| Expediente | Pacientes → elegir fila → botón Ver expediente | Pacientes → nombre del paciente |
| Reprogramar | Agenda → elegir fila → Reprogramar cita | Citas → Reprogramar en su fila |
| Consulta de una cita | Ir a la acción de consulta y seleccionar sus datos | Citas → Registrar consulta prellena la cita, el paciente y el médico |
| Receta | Elegir el tipo de registro y luego la consulta | Desde la consulta → Emitir receta → elegir el medicamento y guardar la receta completa. En Farmacia, el perfil autorizado también puede partir del medicamento |
| Cobro | Elegir factura → buscar la acción o la pestaña del pago | Cobros → folio → agregar concepto, emitir, pagar o abrir comprobante según estado |
| Entrega | Operaciones → elegir entrega → buscar receta y renglón | Farmacia → Pendientes → Entregar en la receta correspondiente |
| Salida prevista | Hospitalización → Próximas salidas → seleccionar paciente | Hospitalización → Salidas previstas → Programar salida junto al paciente |
| Resultado | Buscar el registro y abrir un formulario de resultado | Estudios → órdenes pendientes → Registrar resultado en la orden |

La comparación indica pantallas, enlaces y selecciones visibles. Las pruebas no cronometraron usuarios ni equivalen a una evaluación humana. El **recorrido de exposición** sigue disponible en el encabezado o con F1. Las tareas normales se realizan desde sus secciones.

## Cobertura y estado de verificación

| Área | Implementación web | Verificación realizada |
|---|---|---|
| Acceso | Inicio y cierre de sesión, primera cuenta, perfil, cambio de contraseña, permisos por sesión | Inicio real en navegador con superusuario y médico. Rechazo por rol y por expediente fuera de alcance |
| Pacientes | Búsqueda simple y combinada, datos, expediente, contactos, seguros, alergias, alta y edición | Alta, búsqueda y apertura del expediente en Edge. Lectura filtrada por permisos |
| Citas | Búsqueda, calendario con fechas marcadas, agendar, confirmar, reprogramar, cancelar | Agendar en Edge. Reprogramación conservó duración en prueba HTTP con MySQL |
| Atención | Consulta desde la cita, diagnósticos, recetas con medicamentos, historial y órdenes | Alta de consulta y receta con medicamento en Edge. Diagnósticos y solicitudes tienen rutas de formulario con las reglas del servicio |
| Hospitalización y enfermería | Ingresos, internados, camas, traslados, salida prevista, alta, notas | Ingreso, fecha prevista y nota guardados en copia temporal. Vista de camas comprobada |
| Farmacia | Existencias, lotes, proveedores, pendientes, entrega y movimientos | Entrega real en copia temporal redujo la existencia y el pendiente. Consultas en navegador |
| Estudios | Órdenes, pendientes, resultados y catálogo | Registro de resultado real en copia temporal. La orden cambió a realizada |
| Cobros | Facturas, conceptos, medicamentos, emisión, anulación, pagos, saldos, impresión de factura y ticket | Alta, concepto, emisión, pago parcial, saldo y ticket con MySQL temporal |
| Administración | Directorio, alta de médicos, usuarios y roles, catálogos, informes CSV, auditoría, restauración y mantenimiento | Alta de cuenta, inicio de sesión con rol, baja, activación de auditoría, restauración y creación de una demostración separada. Rechazo de destinos existentes |
| Ayuda | Preguntas frecuentes y recorrido web opcional | Avance, teclado y salida en Edge. Prueba separada con datos sintéticos recorrió los 16 pasos |

### Integración, decisiones y pendientes

- FastAPI entrega páginas HTML de Jinja2. CSS y JavaScript locales mantienen la paleta del escritorio. Se eligió CSS propio para evitar otra dependencia visual. El servidor llama los servicios de Python existentes mediante PyMySQL. Las reglas de citas, entregas, pagos y relaciones siguen en sus servicios y procedimientos.
- La aplicación web conserva sesiones separadas por navegador. El inicio rota el identificador, los formularios comprueban su origen y su token, y los reenvíos repetidos se rechazan. El control por rol y paciente se aplica antes de devolver datos. Las plantillas escapan el texto y la búsqueda utiliza parámetros del servicio.
- El esquema y los datos actuales se conservan. La configuración de la conexión se hace desde el iniciador. El respaldo se restaura únicamente hacia un esquema nuevo.
- En Administración → Mantenimiento se puede crear una demostración separada, revisar el plan académico y habilitar la fecha de salida en una base antigua. Las dos operaciones sobre la base activa piden confirmación explícita y el nombre del esquema. Se comprobó la revisión sin escritura y el alta de una demostración separada. La aplicación del plan académico y la activación de salidas en una base antigua no se ejecutaron en las pruebas web. Algunas operaciones menos frecuentes siguen usando formularios de Catálogos u Operaciones avanzadas.
- Pendiente verificar individualmente las combinaciones de campos opcionales, todas las variantes de edición, la confirmación de citas, el alta definitiva y cada combinación de roles en navegador. Las pruebas de navegador y HTTP se hicieron con datos académicos, con cambios únicamente en esquemas temporales. Falta una prueba con usuarios del hospital o compañeros del equipo.

### Evidencia y repetición

Las [capturas](output/web/capturas/) provienen de Edge. Las vistas principales usan una restauración temporal del conjunto académico en MySQL. Las capturas del recorrido, expediente y ventana estrecha usan respuestas de prueba con nombres de muestra.

Para repetir el recorrido funcional en Edge, instala Playwright en el entorno de desarrollo y ejecuta `python -m app_web.tests.integration_web --capturas output/web/capturas`. La prueba pide acceso a MySQL con permisos para crear esquemas temporales, utiliza sus propias cuentas de prueba y borra únicamente el esquema aleatorio que creó.

Para ejecutar la suite de escritorio, usa `python -m unittest discover -s app_hospital/tests -p "test_*.py"` desde la carpeta del proyecto.
