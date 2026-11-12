-- Extensión de planificación de altas, versión 1. Ejecutar explícitamente.
-- No registra fechas ni modifica altas efectivas, pacientes o asignaciones.
USE hospital_universitario;
SET @planificacion_altas_sql = (
  SELECT IF(COUNT(*) = 0,
    'ALTER TABLE hospitalizaciones ADD COLUMN fecha_prevista_alta DATETIME NULL AFTER fecha_alta',
    'SELECT ''La planificación de altas ya está habilitada'' AS resultado')
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'hospitalizaciones'
    AND COLUMN_NAME = 'fecha_prevista_alta'
);
PREPARE planificacion_altas_v1 FROM @planificacion_altas_sql;
EXECUTE planificacion_altas_v1;
DEALLOCATE PREPARE planificacion_altas_v1;
