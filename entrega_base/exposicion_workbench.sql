-- Hospital Universitario | Demostración en Workbench (8 a 10 minutos)
-- En el editor ejecuta cada bloque por separado, con Ctrl+Enter sobre cada instrucción.
-- Para usar la copia de GitHub, cambia hospital_universitario por hospital_universitario_exposicion.
USE hospital_universitario;

-- 1. Estructura y relación (2 min)
-- SHOW TABLES lista las tablas. DESCRIBE muestra los campos de una tabla.
SHOW TABLES;
DESCRIBE recetas;
-- DDL significa lenguaje de definición de datos. CREATE TABLE define una tabla.
-- SHOW CREATE TABLE muestra esa definición. PRIMARY KEY identifica una fila;
-- FOREIGN KEY obliga a que la fila relacionada exista.
SHOW CREATE TABLE recetas;
SHOW CREATE TABLE consultas;

-- 2. Pregunta básica (2 min): ¿qué observaciones tienen las recetas del médico 13?
-- SELECT elige las columnas; INNER JOIN une filas por sus números; WHERE filtra.
-- El vínculo es receta -> consulta -> médico. En personal está guardado el nombre.
SELECT personal.nombre AS medico,
       recetas.receta_id,
       recetas.observaciones
FROM recetas
INNER JOIN consultas ON recetas.consulta_id = consultas.consulta_id
INNER JOIN personal ON consultas.medico_id = personal.personal_id
WHERE consultas.medico_id = 13
ORDER BY recetas.receta_id;

-- 3. Pregunta de resumen (1 min): ¿cuántas recetas emitió cada médico?
-- GROUP BY junta las filas por médico. COUNT cuenta sus recetas.
SELECT consultas.medico_id, COUNT(*) AS total_recetas
FROM recetas
INNER JOIN consultas ON recetas.consulta_id = consultas.consulta_id
GROUP BY consultas.medico_id
ORDER BY total_recetas DESC, consultas.medico_id;

-- 4. Una vista (1 min): lista de existencias lista para consultar.
-- Una vista es una consulta guardada con nombre. LIMIT muestra pocas filas.
SELECT * FROM v_stock_medicamentos LIMIT 5;

-- 5. Captura y modificación (2 min). Ejecuta este bloque completo.
-- DML significa lenguaje de manipulación de datos. INSERT agrega y UPDATE cambia.
-- START TRANSACTION agrupa los cambios. ROLLBACK cancela el grupo.
-- Lo hacemos con un diagnóstico de práctica y un código nuevo en cada ejecución.
START TRANSACTION;
SET @codigo_exposicion = CONCAT('EXPO-', LEFT(REPLACE(UUID(), '-', ''), 12));

INSERT INTO diagnosticos (codigo, descripcion)
VALUES (@codigo_exposicion, 'Observación académica');

UPDATE diagnosticos
SET descripcion = 'Observación académica revisada'
WHERE codigo = @codigo_exposicion;

SELECT codigo, descripcion
FROM diagnosticos
WHERE codigo = @codigo_exposicion;

ROLLBACK;

SELECT codigo, descripcion
FROM diagnosticos
WHERE codigo = @codigo_exposicion;

-- 6. Administración y reglas (1 a 2 min)
-- En la interfaz, abre Mis permisos. La cuenta del médico ve los pacientes asignados.
-- En SQL, roles enumera los perfiles. No incluye las claves de acceso.
SELECT * FROM roles ORDER BY rol_id;
-- Un trigger es una regla automática. La regla de resultados marca la orden realizada.
SHOW TRIGGERS WHERE `Table` = 'resultados_procedimiento';
