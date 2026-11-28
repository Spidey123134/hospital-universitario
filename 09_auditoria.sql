-- Extension tecnica opcional. No se ejecuta al abrir una base existente.
-- Aplicar mediante HospitalService.enable_audit_log para instalar y verificar
-- tambien los 108 triggers generados desde las columnas reales de las 36 tablas.
-- Este archivo crea solo el almacen; por si solo NO activa la auditoria.
-- No reconstruye cambios anteriores a su activacion.
CREATE TABLE IF NOT EXISTS bitacora_auditoria (
  auditoria_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  fecha_utc DATETIME(6) NOT NULL,
  actor_usuario_id INT UNSIGNED NULL,
  actor_nombre VARCHAR(80) NULL,
  origen ENUM('APLICACION','SERVICIO','MYSQL') NOT NULL,
  cuenta_mysql VARCHAR(288) NOT NULL,
  entidad VARCHAR(64) NOT NULL,
  operacion ENUM('INSERT','UPDATE','DELETE') NOT NULL,
  clave_json JSON NOT NULL,
  antes JSON NULL,
  despues JSON NULL,
  KEY ix_auditoria_fecha (fecha_utc, auditoria_id),
  KEY ix_auditoria_entidad (entidad, auditoria_id),
  KEY ix_auditoria_actor (actor_usuario_id, auditoria_id)
) ENGINE=InnoDB;
