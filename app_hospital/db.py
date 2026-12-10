"""Servicio MySQL de la interfaz: parámetros, catálogo cerrado y reglas de negocio.

La contraseña solo vive en Settings durante la sesión. Las rutinas del proyecto
administran sus propias transacciones; las demás escrituras usan una transacción
por acción. Las eliminaciones se limitan a tablas y perfiles autorizados.
"""
from __future__ import annotations

import json
import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from .catalog import (ACCESS_READONLY, CREATE_READONLY, DELETE_MODES, HISTORY_READONLY, LABELS,
                      NOTES, OPTION_LABELS, REFERENCE_COLUMNS, REFERENCE_FILTERS, REFERENCE_QUERIES, REPORTS, ROUTINE_ONLY, TABLE_GROUPS,
                      TABLES, UPDATE_READONLY, WORKFLOWS)
from .medical_access import (append_scope, patient_scope, record_scope, require_doctor_identity,
                             require_patient_scope, require_record_scope, require_write_scope, scoped_doctor)

try:
    import pymysql
except ImportError:
    pymysql = None

PROJECT = Path(__file__).resolve().parent.parent
IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
SYSTEM_DATABASES = {"mysql", "sys", "information_schema", "performance_schema"}
BACKUP_FORMAT = "hospital-universitario-json-v1"
_ACCOUNT_EMAIL_UNSET = object()
_STUDY_RECORDS = {
    'ordenes_procedimiento': '''SELECT t.*, pr.nombre AS estudio, p.expediente_clinico,
        CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente
        FROM ordenes_procedimiento t JOIN consultas c ON c.consulta_id=t.consulta_id
        JOIN pacientes p ON p.paciente_id=c.paciente_id
        JOIN procedimientos pr ON pr.procedimiento_id=t.procedimiento_id''',
    'resultados_procedimiento': '''SELECT t.*, pr.nombre AS estudio, p.expediente_clinico,
        CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS paciente
        FROM resultados_procedimiento t JOIN ordenes_procedimiento o ON o.orden_id=t.orden_id
        JOIN consultas c ON c.consulta_id=o.consulta_id JOIN pacientes p ON p.paciente_id=c.paciente_id
        JOIN procedimientos pr ON pr.procedimiento_id=o.procedimiento_id''',
}


class ServiceError(Exception):
    """Mensaje apto para mostrar, sin SQL ni credenciales de conexión."""


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = field(default="", repr=False)
    database: str = "hospital_universitario"

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ServiceError("Escriba el servidor de MySQL; normalmente es 127.0.0.1.")
        if not isinstance(self.user, str) or not self.user.strip():
            raise ServiceError("Escriba el usuario de MySQL.")
        try:
            value = int(self.port)
        except (TypeError, ValueError):
            raise ServiceError("El puerto debe ser un número entre 1 y 65535.") from None
        if not 1 <= value <= 65535:
            raise ServiceError("El puerto debe estar entre 1 y 65535.")
        object.__setattr__(self, "port", value)
        validate_database_name(self.database)


def validate_database_name(name):
    if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name.lower() in SYSTEM_DATABASES:
        raise ServiceError("El nombre de la base debe empezar con una letra y contener solo letras sin acentos, números o guion bajo (máximo 64). No use un nombre de sistema.")
    return name


def quote(name):
    if not isinstance(name, str) or not IDENTIFIER.fullmatch(name):
        raise ServiceError("Nombre de tabla o campo no permitido.")
    return "`" + name + "`"


def split_sql_script(source):
    """Lee nuestros instaladores con DELIMITER sin activar multi-statements.

    Respeta comillas, identificadores, comentarios y cuerpos de triggers. No se
    usa con texto del operador, únicamente con los archivos SQL del proyecto.
    """
    delimiter, buffer, i, state, line_start = ";", [], 0, None, True
    while i < len(source):
        if state is None and line_start:
            end = source.find("\n", i)
            end = len(source) if end < 0 else end
            match = re.fullmatch(r"\s*DELIMITER\s+(\S+)\s*", source[i:end], re.I)
            if match:
                if "".join(buffer).strip():
                    raise ServiceError("El archivo de instalación tiene un DELIMITER fuera de lugar.")
                delimiter = match.group(1)
                i = end + 1
                line_start = True
                continue
        char = source[i]
        if state == "line":
            if char == "\n":
                state = None
                buffer.append("\n")
                line_start = True
            i += 1
            continue
        if state == "block":
            if source.startswith("*/", i):
                state = None
                buffer.append(" ")
                i += 2
            else:
                line_start = char == "\n"
                i += 1
            continue
        if state in ("'", '"', "`"):
            buffer.append(char)
            if char == "\\" and i + 1 < len(source):
                buffer.append(source[i + 1])
                i += 2
                continue
            if char == state:
                if i + 1 < len(source) and source[i + 1] == state:
                    buffer.append(source[i + 1])
                    i += 2
                    continue
                state = None
            line_start = char == "\n"
            i += 1
            continue
        if source.startswith("--", i) and (i + 2 == len(source) or source[i + 2].isspace()):
            state = "line"
            i += 2
            continue
        if char == "#":
            state = "line"
            i += 1
            continue
        if source.startswith("/*", i):
            state = "block"
            i += 2
            continue
        if source.startswith(delimiter, i):
            statement = "".join(buffer).strip()
            if statement:
                yield statement
            buffer = []
            i += len(delimiter)
            line_start = False
            continue
        if char in ("'", '"', "`"):
            state = char
        buffer.append(char)
        line_start = char == "\n"
        i += 1
    if state in ("'", '"', "`", "block"):
        raise ServiceError("El archivo de instalación contiene texto incompleto.")
    remaining = "".join(buffer).strip()
    if remaining:
        yield remaining


def display_value(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value)


@lru_cache(maxsize=1)
def expected_structure():
    """Lee el contrato de nuestros SQL, nunca nombres recibidos del operador."""
    try:
        schema = (PROJECT / "01_esquema.sql").read_text(encoding="utf-8-sig")
        rules = (PROJECT / "02_reglas.sql").read_text(encoding="utf-8-sig")
    except OSError:
        raise ServiceError("Faltan archivos del proyecto. Extraiga la carpeta completa, incluidos 01_esquema.sql y 02_reglas.sql.") from None
    columns = {name: set(re.findall(r"(?m)^  ([a-z][a-z0-9_]*)\s", body))
               for name, body in re.findall(r"(?ms)^CREATE TABLE ([a-z_]+) \(\r?\n(.*?)^\) ENGINE=", schema)}
    objects = {kind: set(re.findall(r"(?m)^CREATE " + kind + r" ([a-z_]+)\b", rules))
               for kind in ("VIEW", "PROCEDURE", "TRIGGER")}
    if set(columns) != set(TABLES) or any(not names for names in columns.values()) or any(not names for names in objects.values()):
        raise ServiceError("Los archivos de estructura no corresponden al catálogo de esta versión. Descargue el proyecto completo.")
    return columns, objects


class HospitalService:
    def __init__(self, settings: Settings, require_login=False):
        self.settings = settings
        self._metadata = {}
        self.require_login = bool(require_login)
        self.session = None
        self._auth_lock = threading.RLock()
        self._login_failures = 0
        self._login_locked_until = 0.0

    def can(self, action, target=None):
        from .authentication import can
        return can(self, action, target)

    def _authorize(self, action, target=None):
        from .authentication import require_permission
        return require_permission(self, action, target)

    def _require_permission(self, action, target=None):
        return self._authorize(action, target)

    def login(self, username, password):
        from .authentication import login
        return login(self, username, password)

    def logout(self):
        from .authentication import logout
        return logout(self)

    def bootstrap_required(self):
        from .authentication import bootstrap_required
        return bootstrap_required(self)

    def bootstrap_options(self, search=""):
        from .authentication import bootstrap_options
        return bootstrap_options(self, search)

    def bootstrap_superuser(self, values, username=None, password=None):
        from .authentication import bootstrap_superuser
        return bootstrap_superuser(self, values, username, password)

    def _friendly_error(self, exc):
        if isinstance(exc, ServiceError):
            return exc
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
        if code in (1044, 1045, 1698):
            return ServiceError("MySQL rechazó el acceso. Revise usuario, contraseña y permisos de esa cuenta.")
        if code in (2002, 2003, 2005, 2006, 2013):
            return ServiceError("No se pudo mantener la conexión con MySQL. Revise que el servidor esté encendido, la dirección y el puerto.")
        if code == 1049:
            return ServiceError("La base indicada todavía no existe. Puede crear la demostración o escribir el nombre de una base instalada.")
        if code == 1062:
            return ServiceError("Ya existe un registro con esa clave o dato único. Cambie el dato duplicado; no vuelva a insertar la misma fila.")
        if code == 1451:
            return ServiceError("El registro tiene datos relacionados y la base impide quitarlo.")
        if code == 1452:
            return ServiceError("El registro relacionado no existe o está en uso. Elija una opción de los desplegables y compruebe que corresponde al mismo paciente o medicamento.")
        if code == 1142:
            return ServiceError("La cuenta de conexión de MySQL requiere permiso para completar esta operación.")
        if code == 1644:
            message = str(exc.args[1]) if len(exc.args) > 1 else "La regla del hospital rechazó esta operación."
            return ServiceError(message)
        if code in (3819, 4025):
            return ServiceError("Los valores no cumplen una regla de la tabla. Revise cantidades positivas, fechas, intervalos y descuentos.")
        if code in (1054, 1146, 1305):
            return ServiceError("La base no tiene la estructura completa de este proyecto. Seleccione la base correcta o cree una demostración con otro nombre.")
        if code in (1048, 1364, 1265, 1292, 1406, 1264):
            return ServiceError("Revise los campos obligatorios, su longitud y el formato de números o fechas.")
        if code in (1205, 1213):
            return ServiceError("Otra operación está usando estos registros. Espere un momento y vuelva a intentarlo.")
        return ServiceError("MySQL no pudo completar la operación" + (f" (código {code})." if code else ".") + " Revise la conexión y los datos indicados.")

    @contextmanager
    def _connection(self, database=True, transaction=False, *, read_committed=False):
        if pymysql is None:
            raise ServiceError("Falta PyMySQL. Ejecute ABRIR_HOSPITAL.bat o instale las dependencias de requirements.txt.")
        conn = None
        try:
            kwargs = dict(host=self.settings.host, port=self.settings.port, user=self.settings.user,
                          password=self.settings.password, charset="utf8mb4", autocommit=True,
                          connect_timeout=8, read_timeout=60, write_timeout=60,
                          cursorclass=pymysql.cursors.DictCursor)
            if database:
                kwargs["database"] = self.settings.database
            conn = pymysql.connect(**kwargs)
            # Contexto por conexion para la extension opcional de auditoria.
            # No crea tablas ni habilita migraciones, y no incluye credenciales.
            current = self.session
            with conn.cursor() as context_cursor:
                context_cursor.execute('SET @hospital_actor_id=%s,@hospital_actor_nombre=%s,@hospital_origen=%s',
                                       (current.user_id if current else None,
                                        getattr(current, 'username', None) if current else None, 'SERVICIO'))
                if transaction and read_committed:
                    context_cursor.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            if transaction:
                conn.begin()
            yield conn
            if transaction:
                conn.commit()
        except Exception as exc:
            if conn is not None and transaction:
                conn.rollback()
            if isinstance(exc, (OSError, ValueError, TypeError)) and not (pymysql and isinstance(exc, pymysql.MySQLError)):
                if isinstance(exc, ServiceError):
                    raise
            raise self._friendly_error(exc) from None
        finally:
            if conn is not None:
                conn.close()

    def test_connection(self):
        with self._connection(database=False) as conn, conn.cursor() as cur:
            cur.execute("SELECT VERSION() AS version")
            result = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS n FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s", (self.settings.database,))
            result["database_exists"] = bool(cur.fetchone()["n"])
            cur.execute("SELECT TABLE_NAME AS name FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE'", (self.settings.database,))
            present = {r["name"] for r in cur.fetchall()}
            result["table_count"] = len(present)
            result["compatible"] = set(TABLES).issubset(present)
            result["missing_tables"] = sorted(set(TABLES) - present)
            return result

    connect = test_connection

    def validate_schema(self):
        result = self.test_connection()
        if not result["database_exists"]:
            raise ServiceError("Esta base todavía no existe. Cree la demostración o revise su nombre.")
        if not result["compatible"]:
            raise ServiceError("La base no contiene las 36 tablas del hospital. No se modificó. Cree una demostración con otro nombre.")
        expected_columns, expected_objects = expected_structure()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT TABLE_NAME AS table_name,COLUMN_NAME AS column_name FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s", (self.settings.database,))
            columns = {}
            for row in cur.fetchall():
                columns.setdefault(row["table_name"], set()).add(row["column_name"])
            cur.execute("SELECT TABLE_NAME AS name FROM information_schema.VIEWS WHERE TABLE_SCHEMA=%s", (self.settings.database,))
            views = {r["name"] for r in cur.fetchall()}
            cur.execute("SELECT ROUTINE_NAME AS name FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA=%s AND ROUTINE_TYPE='PROCEDURE'", (self.settings.database,))
            procedures = {r["name"] for r in cur.fetchall()}
            cur.execute("SELECT TRIGGER_NAME AS name FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=%s", (self.settings.database,))
            triggers = {r["name"] for r in cur.fetchall()}
            # MySQL oculta ciertos metadatos a cuentas que solo tienen SELECT.
            # No se les exige TRIGGER ni EXECUTE únicamente para poder consultar.
            cur.execute("SHOW GRANTS")
            grants = [str(next(iter(row.values()))) for row in cur.fetchall()]
        allowed_read = {"USAGE", "SELECT", "SHOW VIEW", "SHOW_ROUTINE"}
        privilege_lists = [re.match(r"GRANT (.+?) ON ", grant, re.I) for grant in grants]
        read_only = bool(privilege_lists) and all(match and
            set(part.strip().upper() for part in match[1].split(",")).issubset(allowed_read)
            for match in privilege_lists)
        missing_columns = {table: sorted(names - columns.get(table, set()))
                           for table, names in expected_columns.items() if names - columns.get(table, set())}
        missing_views = sorted(expected_objects["VIEW"] - views)
        missing_procedures = sorted(expected_objects["PROCEDURE"] - procedures)
        missing_triggers = sorted(expected_objects["TRIGGER"] - triggers)
        result.update(missing_columns=missing_columns, missing_views=missing_views,
                      missing_procedures=missing_procedures, missing_triggers=missing_triggers,
                      read_only=read_only,
                      rules_verified=not missing_procedures and not missing_triggers,
                      column_count=sum(len(columns.get(t, ())) for t in TABLES),
                      view_count=len(views), procedure_count=len(procedures), trigger_count=len(triggers))
        if missing_columns or missing_views or ((missing_procedures or missing_triggers) and not read_only):
            missing = []
            if missing_columns:
                missing.append("campos en " + ", ".join(missing_columns))
            if missing_views:
                missing.append("vistas: " + ", ".join(missing_views))
            if missing_procedures:
                missing.append("procedimientos: " + ", ".join(missing_procedures))
            if missing_triggers:
                missing.append("reglas: " + ", ".join(missing_triggers))
            raise ServiceError("No se pudo comprobar la estructura completa del hospital. Faltan o no son visibles " + "; ".join(missing) + ". Revise la base y los permisos de la cuenta. No se modificó ningún dato.")
        return result

    def tables(self):
        self._authorize('read')
        return [{"name": table, "label": LABELS.get(table, table.replace("_", " ").capitalize()),
                 "module": module, "can_create": table not in ROUTINE_ONLY | ACCESS_READONLY and self.can('create', table),
                 "can_update": table not in ROUTINE_ONLY | ACCESS_READONLY | HISTORY_READONLY and self.can('update', table),
                 "can_delete": self.can('delete', table), "delete_mode": DELETE_MODES.get(table),
                 "note": NOTES.get(table, "Puede agregar y modificar registros. Los identificadores y campos calculados no se editan.")}
                for module, names in TABLE_GROUPS.items() for table in names if self.can('read', table)]

    def _table(self, table):
        if table not in TABLES:
            raise ServiceError("Seleccione una tabla del catálogo del hospital.")
        return quote(table)

    def columns(self, table):
        self._authorize('read')
        self._table(table)
        if table not in self._metadata:
            with self._connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT COLUMN_NAME AS name, DATA_TYPE AS data_type, COLUMN_TYPE AS column_type, IS_NULLABLE AS is_nullable, COLUMN_DEFAULT AS default_value, COLUMN_KEY AS column_key, EXTRA AS extra, CHARACTER_MAXIMUM_LENGTH AS max_length, GENERATION_EXPRESSION AS generation_expression FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s ORDER BY ORDINAL_POSITION", (self.settings.database, table))
                rows = cur.fetchall()
                if not rows:
                    raise ServiceError("No se encontró la tabla en esta base. Revise que sea la base del hospital.")
                cur.execute("SELECT CONSTRAINT_NAME AS constraint_name, COLUMN_NAME AS col, REFERENCED_TABLE_NAME AS ref_table, REFERENCED_COLUMN_NAME AS ref_col FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY ORDINAL_POSITION", (self.settings.database, table))
                candidates = list(cur.fetchall())
                # Prefer a direct FK over one component of a composite FK. For
                # example consultas.paciente_id should offer pacientes, not a
                # repeated list of patient IDs extracted from appointments.
                sizes = {r["constraint_name"]: sum(c["constraint_name"] == r["constraint_name"] for c in candidates) for r in candidates}
                refs = {r["col"]: {"table": r["ref_table"], "column": r["ref_col"]} for r in sorted(candidates, key=lambda r: sizes[r["constraint_name"]], reverse=True)}
            metadata = []
            for r in rows:
                quote(r["name"])
                generated = bool(r["generation_expression"])  # DEFAULT_GENERATED is not a generated column.
                auto = "auto_increment" in r["extra"].lower()
                primary = r["column_key"] == "PRI"
                enum = re.findall(r"'((?:[^'\\]|\\.|'')*)'", r["column_type"]) if r["data_type"] == "enum" else []
                c = {"name": r["name"], "label": r["name"].replace("_", " ").capitalize(),
                     "data_type": r["data_type"], "column_type": r["column_type"],
                     "nullable": r["is_nullable"] == "YES", "default": r["default_value"],
                     "primary": primary, "generated": generated, "auto_increment": auto,
                     "max_length": r["max_length"], "enum_values": enum,
                     "reference": refs.get(r["name"]),
                     "editable_create": table not in ROUTINE_ONLY | ACCESS_READONLY and not generated and not auto and r["name"] not in CREATE_READONLY.get(table, set()) and not (table == "hospitalizaciones" and r["name"] == "fecha_prevista_alta"),
                     "editable_update": table not in ROUTINE_ONLY | ACCESS_READONLY | HISTORY_READONLY and not generated and not primary and r["name"] not in UPDATE_READONLY.get(table, set())}
                if r["name"] == "password_hash":
                    c["editable_create"] = c["editable_update"] = False
                    c["sensitive"] = True
                metadata.append(c)
            self._metadata[table] = metadata
        fields = [dict(c) for c in self._metadata[table]]
        if table == 'procedimientos' and self.can('create', table) and not self.can('admin'):
            for field in fields:
                if field['name'] == 'tipo':
                    field['enum_values'] = ['LABORATORIO']
        return fields

    def counts(self):
        self._authorize('read')
        with self._connection() as conn, conn.cursor() as cur:
            result = {}
            for table in TABLES:
                if not self.can('read', table):
                    continue
                scope, params = record_scope(self, table, 'count_row', own=table == 'citas')
                cur.execute("SELECT COUNT(*) AS n FROM " + self._table(table) + ' count_row'
                            + (' WHERE ' + scope if scope else ''), params)
                result[table] = cur.fetchone()["n"]
            return result

    def patient_record(self, paciente_id, limit=50):
        """Lee el expediente relacionado del paciente sin modificar registros."""
        self._authorize('read')
        from .read_models import patient_record
        return patient_record(self, paciente_id, limit)

    def appointments_for_day(self, fecha, estado=None, medico_id=None, search="", limit=200, offset=0):
        """Lee citas que se superponen al día, con filtros y paginación."""
        self._authorize('read')
        from .read_models import appointments_for_day
        return appointments_for_day(self, fecha, estado, medico_id, search, limit, offset)

    def clinical_activity(self, kind, desde=None, hasta=None, estado=None, tipo=None,
                          paciente_id=None, medico_id=None, search="", limit=200, offset=0):
        """Lee citas o consultas generales; cualquier filtro puede quedar vacío."""
        self._authorize('read')
        from .read_models import clinical_activity
        return clinical_activity(self, kind, desde, hasta, estado, tipo, paciente_id,
                                 medico_id, search, limit, offset)

    def create_doctor(self, values):
        """Registra personal y cédula en una sola transacción."""
        self._authorize('doctor')
        from .doctor_registration import create_doctor
        return create_doctor(self, values)

    def doctor_directory(self, search="", active=None, limit=200, offset=0):
        """Directorio de médicos con nombres, departamento y especialidades."""
        self._authorize('read')
        from .doctor_registration import doctor_directory
        return doctor_directory(self, search, active, limit, offset)

    def discharge_planning_status(self):
        from .discharge_planning import discharge_planning_status
        return discharge_planning_status(self)

    def enable_discharge_planning(self):
        from .discharge_planning import enable_discharge_planning
        return enable_discharge_planning(self)

    def hospitalization_overview(self, search="", status="internados", date_from=None, date_to=None, limit=200, offset=0):
        from .discharge_planning import hospitalization_overview
        return hospitalization_overview(self, search, status, date_from, date_to, limit, offset)

    def plan_discharge(self, hospitalizacion_id, fecha_prevista):
        from .discharge_planning import plan_discharge
        return plan_discharge(self, hospitalizacion_id, fecha_prevista)

    def bed_overview(self, search="", status="todas", limit=200, offset=0):
        from .discharge_planning import bed_overview
        return bed_overview(self, search, status, limit, offset)

    def hospitalization_admission_options(self, search="", limit=500):
        from .discharge_planning import hospitalization_admission_options
        return hospitalization_admission_options(self, search, limit)

    def create_user_account(self, values):
        from .user_accounts import create_user_account
        return create_user_account(self, values)

    def user_directory(self, search="", active=None, limit=200, offset=0):
        from .user_accounts import user_directory
        return user_directory(self, search, active, limit, offset)

    def user_account_options(self, search=""):
        from .user_accounts import user_account_options
        return user_account_options(self, search)

    def update_user_account(self, user_id, roles, active, password=None, *, email=_ACCOUNT_EMAIL_UNSET):
        from .user_accounts import update_user_account
        if email is _ACCOUNT_EMAIL_UNSET:
            return update_user_account(self, user_id, roles, active, password)
        return update_user_account(self, user_id, roles, active, password, email=email)

    def change_own_password(self, current_password, new_password):
        from .user_accounts import change_own_password
        return change_own_password(self, current_password, new_password)

    def audit_log_status(self):
        """Consulta administrativa; abrir una base no activa la extension."""
        from .audit_log import status
        return status(self)

    def enable_audit_log(self):
        """Activacion explicita, aditiva y sin reconstruir hechos anteriores."""
        from .audit_log import enable
        return enable(self)

    def read_audit_log(self, entity=None, limit=100, offset=0):
        from .audit_log import read
        return read(self, entity, limit, offset)

    @staticmethod
    def _page(limit, offset=0):
        try:
            limit, offset = int(limit), int(offset)
        except (TypeError, ValueError):
            raise ServiceError("La paginación debe usar números enteros.") from None
        if not 1 <= limit <= 1000 or offset < 0:
            raise ServiceError("Cada página permite de 1 a 1000 filas y un desplazamiento positivo.")
        return limit, offset

    def browse(self, table, search="", limit=200, offset=0, *, patient_active=None):
        self._authorize('read', table)
        identifier = self._table(table)
        if patient_active is not None and (table != 'pacientes' or not isinstance(patient_active, bool)):
            raise ServiceError("Elige un estado válido para la lista de pacientes.")
        if table == 'medicos':
            return self.doctor_directory(search=search, limit=limit, offset=offset)
        metadata = self.columns(table)
        limit, offset = self._page(limit, offset)
        if table in _STUDY_RECORDS:
            identifier = '(' + _STUDY_RECORDS[table] + ')'
            metadata = [{'name': name, 'primary': False} for name in ('estudio', 'expediente_clinico', 'paciente')] + metadata
        visible = [c["name"] for c in metadata]
        terms, params = [], []
        if search:
            if len(str(search)) > 200:
                raise ServiceError("Use una búsqueda de hasta 200 caracteres.")
            # LOCATE treats % and _ as literal search text.
            search_columns=["CAST("+quote(c["name"])+" AS CHAR)" for c in metadata if not c.get("sensitive")]
            terms=["LOCATE(%s,CONCAT_WS(' ',"+','.join(search_columns)+"))>0"] if search_columns else []
            params=[str(search)] if terms else []
        if patient_active is not None:
            terms.append("activo=%s")
            params.append(int(patient_active))
        append_scope(terms, params, record_scope(self, table, 'browse_row', own=table == 'citas'))
        identifier += ' browse_row'
        where = " WHERE " + " AND ".join(terms) if terms else ""
        order = ([quote('fecha_registro') + ' DESC', quote('paciente_id') + ' DESC']
                 if table == 'pacientes' else [quote(c["name"]) for c in metadata if c["primary"]])
        selected = ["'[OCULTO]' AS " + quote(c["name"]) if c.get("sensitive") else quote(c["name"]) for c in metadata]
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM " + identifier + where, params)
            total = cur.fetchone()["n"]
            cur.execute("SELECT " + ",".join(selected) + " FROM " + identifier + where + (" ORDER BY " + ",".join(order) if order else "") + " LIMIT %s OFFSET %s", params + [limit, offset])
            return {"columns": visible, "rows": list(cur.fetchall()), "total": total, "limit": limit, "offset": offset}

    def reference_options(self, table, column, search="", limit=500, filters=None, *, own=False):
        self._authorize('reference', str(table) + '.' + str(column))
        self._table(table)
        if column not in REFERENCE_COLUMNS.get(table, ()):
            raise ServiceError('El campo no está habilitado como selector relacionado.')
        if filters is not None and (not isinstance(filters, dict) or set(filters) - REFERENCE_FILTERS.get(table, frozenset())):
            raise ServiceError('Filtro relacionado no permitido.')
        metadata = self.columns(table)
        cols = {c["name"] for c in metadata}
        if column not in cols:
            raise ServiceError("El campo relacionado no pertenece al catálogo.")
        limit, _ = self._page(limit)
        if table == "medicos" and column == "medico_id" and not filters:
            return self._doctor_options(search, limit, own=own)
        if table in REFERENCE_QUERIES and column == REFERENCE_QUERIES[table][0]:
            return self._related_options(table, column, cols, search, limit, filters, own=own)
        labels = OPTION_LABELS.get(table, tuple(c["name"] for c in metadata if c["name"] != column and c["data_type"] in ("varchar", "date", "datetime"))[:3])
        labels = tuple(c for c in labels if c in cols)
        where, params = [], []
        for name, value in (filters or {}).items():
            if name not in cols:
                raise ServiceError("Filtro relacionado no permitido.")
            where.append(quote(name) + (" IS NULL" if value is None else "=%s"))
            if value is not None:
                params.append(value)
        if search:
            if len(str(search)) > 200:
                raise ServiceError("La búsqueda es demasiado larga.")
            search_columns=["CAST("+quote(c)+" AS CHAR)" for c in (column,) + labels]
            where.append("LOCATE(%s,CONCAT_WS(' ',"+','.join(search_columns)+"))>0")
            params.append(str(search))
        append_scope(where, params, record_scope(self, table, 't', own=own))
        select = ",".join(quote(c) for c in dict.fromkeys((column,) + labels))
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT " + select + " FROM " + quote(table) + " t" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY " + quote(column) + " LIMIT %s", params + [limit])
            rows = cur.fetchall()
        return [(r[column], " | ".join([str(r[column])] + [display_value(r[c]) for c in labels])) for r in rows]

    def _related_options(self, table, column, columns, search, limit, filters, pending_result=False, *, own=False):
        self._authorize('reference', str(table) + '.' + str(column))
        if column not in REFERENCE_COLUMNS.get(table, ()) or (filters and set(filters) - REFERENCE_FILTERS.get(table, frozenset())):
            raise ServiceError('Selector relacionado no permitido.')
        query = REFERENCE_QUERIES[table][1]
        clauses, params = [], []
        for name, value in (filters or {}).items():
            if name not in columns:
                raise ServiceError("Filtro relacionado no permitido.")
            field = "t." + quote(name)
            if value is None:
                clauses.append(field + " IS NULL")
            elif isinstance(value, (tuple, list)) and value:
                clauses.append(field + " IN (" + ",".join(["%s"] * len(value)) + ")")
                params.extend(value)
            else:
                clauses.append(field + "=%s")
                params.append(value)
        if table == "camillas" and filters:
            clauses.append("NOT EXISTS (SELECT 1 FROM asignaciones_camilla a WHERE a.camilla_id=t.camilla_id AND a.fin IS NULL)")
        if table == 'ordenes_procedimiento' and pending_result:
            clauses.append("t.estado<>'CANCELADA' AND NOT EXISTS (SELECT 1 FROM resultados_procedimiento r WHERE r.orden_id=t.orden_id)")
        append_scope(clauses, params, record_scope(self, table, 't', own=own))
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        wrapped = "SELECT value,label FROM (" + query + ") opciones"
        if search:
            if len(str(search)) > 200:
                raise ServiceError("La búsqueda es demasiado larga.")
            wrapped += " WHERE LOCATE(%s,CONCAT_WS(' ',value,label))>0"
            params.append(str(search))
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(wrapped + " ORDER BY value LIMIT %s", params + [limit])
            return [(row["value"], row["label"]) for row in cur.fetchall()]

    def _doctor_options(self, search="", limit=500, active_only=False, *, own=False):
        self._authorize('reference', 'medicos.medico_id')
        if len(str(search)) > 200:
            raise ServiceError("La búsqueda es demasiado larga.")
        clauses, params = [], []
        if active_only:
            clauses.append("p.activo=1")
        doctor_id = scoped_doctor(self) if own else None
        if doctor_id is not None:
            clauses.append("m.medico_id=%s")
            params.append(doctor_id)
        if search:
            clauses.append("LOCATE(%s,CONCAT_WS(' ',m.medico_id,m.cedula_profesional,p.nombre,p.apellido_paterno,p.apellido_materno))>0")
            params.append(str(search))
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT m.medico_id,m.cedula_profesional,p.nombre,p.apellido_paterno,p.apellido_materno FROM medicos m JOIN personal p ON p.personal_id=m.medico_id" + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY m.medico_id LIMIT %s", params + [limit])
            return [(r["medico_id"], " | ".join([str(r["medico_id"]), " ".join(str(r[n]) for n in ("nombre", "apellido_paterno", "apellido_materno") if r[n]), r["cedula_profesional"]])) for r in cur.fetchall()]

    def fk_options(self, table, column, search="", limit=500):
        self._authorize('create', table)
        fields = {c["name"]: c for c in self.columns(table)}
        if column not in fields or not fields[column]["reference"]:
            raise ServiceError("Este campo no es una relación de la tabla.")
        ref = fields[column]["reference"]
        filters = None
        if table == "medicos" and column == "medico_id":
            # La cédula se asocia a personal MEDICO que todavía no tenga ficha
            # médica. El directorio y los filtros históricos sí incluyen a todos.
            if not isinstance(search, str) or len(search) > 200:
                raise ServiceError("Use una búsqueda de hasta 200 caracteres.")
            from .read_models import _pagination
            limit, _ = _pagination(self, limit)
            source = ("FROM personal p JOIN departamentos d ON d.departamento_id=p.departamento_id "
                      "WHERE p.puesto='MEDICO' AND p.activo=1 AND NOT EXISTS "
                      "(SELECT 1 FROM medicos m WHERE m.medico_id=p.personal_id)")
            params = []
            if search:
                source += " AND LOCATE(%s,CONCAT_WS(' ',p.personal_id,p.numero_empleado,p.nombre,p.apellido_paterno,p.apellido_materno,d.nombre))>0"
                params.append(search)
            with self._connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT p.personal_id AS value,CONCAT_WS(' | ',p.numero_empleado,"
                            "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno),d.nombre) AS label "
                            + source + ' ORDER BY p.apellido_paterno,p.nombre,p.personal_id LIMIT %s', params + [limit])
                return [(row['value'], row['label']) for row in cur.fetchall()]
        elif table == "notas_enfermeria" and column == "personal_id":
            filters = {"puesto": "ENFERMERIA", "activo": 1}
        elif table == 'resultados_procedimiento' and column == 'personal_id':
            filters = {'puesto': 'LABORATORIO', 'activo': 1}
        elif table == 'resultados_procedimiento' and column == 'orden_id':
            limit, _ = self._page(limit)
            return self._related_options('ordenes_procedimiento', 'orden_id', (), search, limit, None, pending_result=True)
        own = ((table, column) in {
            ('consultas', 'medico_id'), ('consultas', 'cita_id'),
            ('hospitalizaciones', 'medico_responsable_id'), ('hospitalizaciones', 'consulta_ingreso_id'),
        } or table in ('consulta_diagnosticos', 'recetas', 'receta_detalle', 'ordenes_procedimiento')
                  and ref['table'] in ('consultas', 'recetas'))
        return self.reference_options(ref["table"], ref["column"], search, limit, filters, own=own)

    @staticmethod
    def _coerce(value, column):
        name, kind = column["name"], column["data_type"]
        if value is None or (isinstance(value, str) and not value.strip()):
            if column.get("nullable"):
                return None
            raise ServiceError("Complete el campo " + column.get("label", name) + ".")
        text = str(value).strip()
        if name == 'email':
            from .validators import validate_email
            try:
                text = validate_email(text)
            except ValueError as error:
                raise ServiceError(str(error)) from None
        try:
            if kind in ("tinyint", "smallint", "mediumint", "int", "bigint", "integer"):
                if not re.fullmatch(r"[+-]?\d+", text):
                    raise ValueError()
                result = int(text)
                if "unsigned" in column.get("column_type", "") and result < 0:
                    raise ValueError()
                return result
            if kind in ("decimal", "numeric", "float", "double"):
                result = Decimal(text)
                if not result.is_finite():
                    raise ValueError()
                return result
            if kind == "date":
                return date.fromisoformat(text)
            if kind in ("datetime", "timestamp"):
                result = datetime.fromisoformat(text)
                if result.tzinfo:
                    raise ValueError()
                return result
            if kind == "time":
                return time.fromisoformat(text)
            if kind == "enum" and text not in column.get("enum_values", []):
                raise ValueError()
            if column.get("max_length") and len(text) > column["max_length"]:
                raise ServiceError(f"{column.get('label', name)} permite hasta {column['max_length']} caracteres.")
            return text
        except (ValueError, TypeError, InvalidOperation):
            raise ServiceError("Formato inválido en " + column.get("label", name) + ". Fechas: AAAA-MM-DD. Fecha y hora: AAAA-MM-DD HH:MM. Decimales: use punto.") from None

    def _values(self, table, values, mode):
        if not isinstance(values, dict):
            raise ServiceError("Los valores deben corresponder al formulario.")
        columns = {c["name"]: c for c in self.columns(table)}
        clean = {}
        for name, value in values.items():
            if name not in columns or not columns[name]["editable_" + mode]:
                raise ServiceError("El campo no se puede editar desde este formulario: " + str(name))
            c = columns[name]
            if mode == "create" and isinstance(value, str) and not value.strip() and c["default"] is not None:
                continue
            clean[name] = self._coerce(value, c)
        if mode == "create":
            for c in columns.values():
                if c["editable_create"] and not c["nullable"] and c["default"] is None and c["name"] not in clean:
                    raise ServiceError("Complete el campo " + c["label"] + ".")
        if not clean:
            raise ServiceError("Complete al menos un campo editable.")
        return clean

    def _keys(self, table, keys):
        columns = [c for c in self.columns(table) if c["primary"]]
        if not columns or not isinstance(keys, dict) or set(keys) != {c["name"] for c in columns}:
            raise ServiceError("Seleccione exactamente un registro con su identificador completo.")
        return {c["name"]: self._coerce(keys[c["name"]], c) for c in columns}

    def create(self, table, values):
        self._authorize('create', table)
        self._table(table)
        if table in ROUTINE_ONLY | ACCESS_READONLY:
            raise ServiceError(NOTES[table])
        clean = self._values(table, values, "create")
        with self._connection(transaction=True) as conn, conn.cursor() as cur:
            return self._insert_record(cur, table, clean)

    def _insert_record(self, cur, table, clean):
        require_write_scope(self, cur, table, clean)
        self._validate_create(cur, table, clean)
        names = list(clean)
        cur.execute("INSERT INTO " + quote(table) + " (" + ",".join(map(quote, names)) + ") VALUES (" + ",".join(["%s"] * len(names)) + ")", [clean[n] for n in names])
        result = {"lastrowid": cur.lastrowid, "affected": cur.rowcount}
        if table == "consultas" and clean.get("cita_id"):
            cur.execute("UPDATE citas SET estado='ATENDIDA' WHERE cita_id=%s", (clean["cita_id"],))
        return result

    def prescribe(self, prescription, medicine):
        """Guarda la receta y su primer medicamento en la misma transacción."""
        self._authorize('create', 'recetas')
        self._authorize('create', 'receta_detalle')
        recipe = self._values('recetas', prescription, 'create')
        with self._connection(transaction=True) as conn, conn.cursor() as cur:
            recipe_id = self._insert_record(cur, 'recetas', recipe)['lastrowid']
            line = self._values('receta_detalle', {**medicine, 'receta_id': recipe_id, 'renglon': 1}, 'create')
            self._insert_record(cur, 'receta_detalle', line)
        return recipe_id

    def prescribe_another(self, recipe_id, medicine):
        self._authorize('create', 'receta_detalle')
        recipe_id = self._keys('recetas', {'receta_id': recipe_id})['receta_id']
        with self._connection(transaction=True) as conn, conn.cursor() as cur:
            cur.execute('SELECT receta_id FROM recetas WHERE receta_id=%s FOR UPDATE', (recipe_id,))
            if cur.fetchone() is None:
                raise ServiceError('No se encontró la receta.')
            require_record_scope(self, cur, 'recetas', 'receta_id', recipe_id, own=True)
            cur.execute('SELECT COALESCE(MAX(renglon),0)+1 AS next_line FROM receta_detalle WHERE receta_id=%s', (recipe_id,))
            line = self._values('receta_detalle', {**medicine, 'receta_id': recipe_id,
                                                 'renglon': cur.fetchone()['next_line']}, 'create')
            self._insert_record(cur, 'receta_detalle', line)

    def _validate_create(self, cur, table, values):
        if table == "consultas" and values.get("cita_id"):
            cur.execute("SELECT * FROM citas WHERE cita_id=%s FOR UPDATE", (values["cita_id"],))
            row = cur.fetchone()
            if not row or row["estado"] not in ("PROGRAMADA", "CONFIRMADA") or row["paciente_id"] != values["paciente_id"] or row["medico_id"] != values["medico_id"]:
                raise ServiceError("Seleccione una cita pendiente del mismo paciente y médico.")
            if values.get("fecha", datetime.now()) < row["inicio"]:
                raise ServiceError("La consulta no puede registrarse antes del inicio de su cita.")
        if table == "consultas" and values.get("tipo") == "PROGRAMADA" and not values.get("cita_id"):
            raise ServiceError("Una consulta PROGRAMADA requiere una cita del mismo paciente y médico.")
        if table == "hospitalizaciones":
            cur.execute("SELECT fecha,paciente_id FROM consultas WHERE consulta_id=%s FOR UPDATE", (values["consulta_ingreso_id"],))
            row = cur.fetchone()
            if not row or row["paciente_id"] != values["paciente_id"] or values["fecha_ingreso"] < row["fecha"]:
                raise ServiceError("El ingreso debe corresponder a una consulta del paciente y ser posterior a ella.")
        if table == "recetas":
            cur.execute("SELECT fecha FROM consultas WHERE consulta_id=%s FOR UPDATE", (values["consulta_id"],))
            row = cur.fetchone()
            if not row or values.get("fecha_prescripcion", datetime.now()) < row["fecha"]:
                raise ServiceError("La receta debe ser posterior a su consulta.")
        if table == "ordenes_procedimiento" and values.get("estado", "SOLICITADA") not in ("SOLICITADA", "PROGRAMADA"):
            raise ServiceError("Cree la orden SOLICITADA o PROGRAMADA. Un resultado la marcará REALIZADA.")
        if table == 'resultados_procedimiento':
            cur.execute("SELECT 1 AS found FROM personal WHERE personal_id=%s AND puesto='LABORATORIO' AND activo=1 FOR SHARE",
                        (values['personal_id'],))
            if not cur.fetchone():
                raise ServiceError('Selecciona a una persona activa de Laboratorio para registrar el resultado.')
        if table == "factura_detalle":
            self._lock_open_invoice(cur, values["factura_id"])

    def _lock_open_invoice(self, cur, factura):
        cur.execute("SELECT estado FROM facturas WHERE factura_id=%s FOR UPDATE", (factura,))
        row = cur.fetchone()
        if not row or row["estado"] != "ABIERTA":
            raise ServiceError("Solo se pueden modificar conceptos de una factura ABIERTA.")

    def update(self, table, keys, values):
        self._authorize('update', table)
        self._table(table)
        if table in ROUTINE_ONLY | ACCESS_READONLY | HISTORY_READONLY:
            raise ServiceError(NOTES.get(table, "Este historial es de solo lectura."))
        clean, identity = self._values(table, values, "update"), self._keys(table, keys)
        where = " AND ".join(quote(k) + "=%s" for k in identity)
        with self._connection(transaction=True) as conn, conn.cursor() as cur:
            scope, scope_params = record_scope(self, table, 'edited_row', own=True)
            if scope:
                cur.execute(f"SELECT 1 FROM {quote(table)} edited_row WHERE {where} AND {scope} FOR UPDATE",
                            tuple(identity.values()) + scope_params)
                if not cur.fetchone():
                    raise ServiceError("El registro no está disponible para tu perfil.")
            require_write_scope(self, cur, table, clean)
            if self.require_login and table == 'personal' and clean.get('activo') == 0:
                from .user_accounts import guard_personnel_deactivation
                guard_personnel_deactivation(self, cur, identity['personal_id'])
            if table == "factura_detalle":
                self._lock_open_invoice(cur, identity["factura_id"])
            if table == "facturas":
                self._lock_open_invoice(cur, identity["factura_id"])
            if table == "receta_detalle":
                cur.execute("SELECT receta_id FROM recetas WHERE receta_id=%s FOR UPDATE", (identity["receta_id"],))
                cur.execute("SELECT COUNT(*) AS n FROM dispensacion_detalle WHERE receta_id=%s AND renglon=%s", (identity["receta_id"], identity["renglon"]))
                if cur.fetchone()["n"]:
                    raise ServiceError("No puede modificar una línea de receta ya entregada.")
            cur.execute("SELECT 1 AS found FROM " + quote(table) + " WHERE " + where + " FOR UPDATE", list(identity.values()))
            if not cur.fetchone():
                raise ServiceError("El registro seleccionado ya no existe. Actualice la lista.")
            cur.execute("UPDATE " + quote(table) + " SET " + ",".join(quote(k) + "=%s" for k in clean) + " WHERE " + where, list(clean.values()) + list(identity.values()))
            return {"affected": cur.rowcount}

    def delete(self, table, keys):
        self._authorize('delete', table)
        identifier = self._table(table)
        mode = DELETE_MODES.get(table)
        if mode is None:
            raise ServiceError("Esta tabla conserva sus registros y no admite eliminaciones.")
        if mode == 'deactivate':
            return self.update(table, keys, {'activo': 0})

        identity = self._keys(table, keys)
        keys_where = " AND ".join(quote(key) + "=%s" for key in identity)
        params = tuple(identity.values())
        scope, scope_params = record_scope(self, table, 'deleted_row')
        where = keys_where + (' AND ' + scope if scope else '')
        laboratory_scope = table == 'procedimientos' and self.require_login and not self.can('admin')
        with self._connection(transaction=True) as conn, conn.cursor() as cur:
            if table == 'factura_detalle':
                require_record_scope(self, cur, 'facturas', 'factura_id', identity['factura_id'])
                self._lock_open_invoice(cur, identity['factura_id'])
            selection = 'tipo' if laboratory_scope else '1 AS found'
            cur.execute(f"SELECT {selection} FROM {identifier} deleted_row WHERE {where} FOR UPDATE",
                        params + scope_params)
            record = cur.fetchone()
            if not record:
                raise ServiceError("El registro seleccionado ya no existe. Actualice la lista.")
            if laboratory_scope and record['tipo'] != 'LABORATORIO':
                raise ServiceError("El perfil de Laboratorio solo puede eliminar estudios de tipo Laboratorio.")

            # The locking read holds a metadata lock through commit.
            cur.execute("""SELECT @@SESSION.foreign_key_checks AS checks_active,
                EXISTS (SELECT 1 FROM information_schema.REFERENTIAL_CONSTRAINTS
                         WHERE UNIQUE_CONSTRAINT_SCHEMA=%s AND REFERENCED_TABLE_NAME=%s
                           AND DELETE_RULE NOT IN ('RESTRICT', 'NO ACTION')) AS changes_related""",
                        (self.settings.database, table))
            guards = cur.fetchone()
            if not guards['checks_active'] or guards['changes_related']:
                raise ServiceError("La configuración de relaciones de la base impide eliminar este registro de forma segura.")
            cur.execute(f"DELETE FROM {identifier} WHERE {keys_where}", params)
            if cur.rowcount != 1:
                raise ServiceError("La eliminación requiere un único registro con ese identificador.")
            return {'affected': cur.rowcount}

    def list_reports(self):
        self._authorize('read')
        return [{"name": n, "label": v[0], "description": v[1]} for n, v in REPORTS.items() if self.can('read', 'report:' + n)]

    def report(self, name, limit=500, search="", offset=0):
        if not isinstance(name, str) or name not in REPORTS:
            raise ServiceError("Seleccione un reporte del catálogo.")
        self._authorize('read', 'report:' + name)
        if not isinstance(search, str) or len(search) > 200:
            raise ServiceError("Use una búsqueda de hasta 200 caracteres.")
        from .read_models import _pagination
        limit, offset = _pagination(self, limit, offset)
        order = {
            'expedientes': 'fecha DESC,consulta_id DESC',
            'medicos': 'medico_id', 'recetas': 'receta_id,renglon',
            'camillas': 'camilla_id', 'stock': 'medicamento_id',
            'lotes': 'lote_id', 'pendientes': 'receta_id,renglon',
            'saldos': 'factura_id',
        }[name]
        source = ' FROM (' + REPORTS[name][2] + ') informe'
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
            try:
                cur.execute('SELECT *' + source + ' LIMIT 0')
                columns = [c[0] for c in cur.description]
                terms = ['CAST(informe.' + quote(column) + ' AS CHAR)'
                         for column in columns] if search.strip() else []
                clauses = ["LOCATE(%s,CONCAT_WS(' '," + ','.join(terms) + '))>0'] if terms else []
                params = [search.strip()] if terms else []
                if name in ('expedientes', 'recetas', 'saldos'):
                    append_scope(clauses, params, patient_scope(self, 'informe.paciente_id'))
                elif name == 'pendientes':
                    append_scope(clauses, params, record_scope(self, 'receta_detalle', 'informe'))
                elif name == 'camillas':
                    scope, scope_params = record_scope(self, 'asignaciones_camilla', 'informe')
                    if scope:
                        clauses.append(f'(informe.hospitalizacion_id IS NULL OR {scope})')
                        params.extend(scope_params)
                where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
                params = tuple(params)
                cur.execute('SELECT COUNT(*) AS total' + source + where, params)
                total = int(cur.fetchone()['total'])
                cur.execute('SELECT *' + source + where + ' ORDER BY ' + order
                            + ' LIMIT %s OFFSET %s', params + (limit, offset))
                return {'columns': columns, 'rows': list(cur.fetchall()),
                        'total': total, 'limit': limit, 'offset': offset}
            finally:
                conn.rollback()

    run_report = report

    def workflows(self):
        self._authorize('read')
        return [{"name": n, "label": w["label"], "description": w["description"], "fields": [dict(f) for f in w["fields"]]} for n, w in WORKFLOWS.items() if self.can('workflow', n)]

    def workflow_options(self, name, field_name, search="", limit=500):
        self._authorize('workflow', name)
        if name not in WORKFLOWS:
            raise ServiceError("Operación no permitida.")
        f = next((f for f in WORKFLOWS[name]["fields"] if f["name"] == field_name), None)
        if not f or "reference" not in f:
            raise ServiceError("Este campo no usa una relación.")
        filters = None
        if field_name == "medico_id":
            limit, _ = self._page(limit)
            return self._doctor_options(search, limit, active_only=True, own=True)
        if field_name == "personal_id":
            filters = {"activo": 1, "puesto": "FARMACIA"}
        elif name == "agendar_cita" and field_name == "paciente_id":
            filters = {"activo": 1}
        elif field_name == "hospitalizacion_id":
            filters = {"fecha_alta": None}
        elif field_name == "camilla_id":
            filters = {"estado_operativo": "OPERATIVA"}
        elif field_name == "factura_id" and name == "emitir_factura":
            filters = {"estado": "ABIERTA"}
        elif field_name == "factura_id" and name == "registrar_pago":
            filters = {"estado": "EMITIDA"}
        elif field_name == "cita_id" and name == "confirmar_cita":
            filters = {"estado": "PROGRAMADA"}
        elif field_name == "cita_id" and name in ("cancelar_cita", "reprogramar_cita"):
            filters = {"estado": ("PROGRAMADA", "CONFIRMADA")}
        own = field_name in ('cita_id', 'hospitalizacion_id')
        return self.reference_options(f["reference"]["table"], f["reference"]["column"], search, limit, filters, own=own)

    def run_workflow(self, name, values):
        self._authorize('workflow', name)
        if name not in WORKFLOWS or not isinstance(values, dict):
            raise ServiceError("Seleccione una operación del hospital.")
        w = WORKFLOWS[name]
        fields = {f["name"]: f for f in w["fields"]}
        if set(values) - set(fields):
            raise ServiceError("La operación contiene campos no permitidos.")
        clean = {n: self._coerce(values.get(n), f) for n, f in fields.items()}
        if name == 'reprogramar_cita':
            return self._reschedule_appointment(clean)
        if name == 'alta_hospitalaria' and clean['fecha'] > datetime.now():
            raise ServiceError('Para una salida futura usa Programar salida. Confirma el alta cuando el paciente haya salido.')
        if "procedure" in w:
            params = list(clean.values())
            with self._connection() as conn, conn.cursor() as cur:
                if name == 'agendar_cita':
                    require_doctor_identity(self, clean['medico_id'])
                    require_patient_scope(self, cur, clean['paciente_id'])
                elif name in ('alta_hospitalaria', 'asignar_camilla'):
                    require_record_scope(self, cur, 'hospitalizaciones', 'hospitalizacion_id',
                                         clean['hospitalizacion_id'], own=name == 'alta_hospitalaria')
                elif name == 'registrar_pago':
                    require_record_scope(self, cur, 'facturas', 'factura_id', clean['factura_id'])
                elif name == 'dispensar':
                    require_record_scope(self, cur, 'recetas', 'receta_id', clean['receta_id'])
                placeholders = ["%s"] * len(params) + (["@hospital_resultado"] if w["out"] else [])
                if w["out"]:
                    cur.execute("SET @hospital_resultado=NULL")
                cur.execute("CALL " + quote(w["procedure"]) + "(" + ",".join(placeholders) + ")", params)
                while cur.nextset():
                    pass
                result = {"success": True, "message": "Operación registrada."}
                if w["out"]:
                    cur.execute("SELECT @hospital_resultado AS id")
                    result["id"] = cur.fetchone()["id"]
                return result
        with self._connection(transaction=True) as conn, conn.cursor() as cur:
            if name in ("emitir_factura", "anular_factura"):
                require_record_scope(self, cur, 'facturas', 'factura_id', clean['factura_id'])
                cur.execute("SELECT estado FROM facturas WHERE factura_id=%s FOR UPDATE", (clean["factura_id"],))
                row = cur.fetchone()
                if not row or row["estado"] == "ANULADA":
                    raise ServiceError("La factura no existe o ya está anulada.")
                if name == "emitir_factura" and row["estado"] != "ABIERTA":
                    raise ServiceError("Solo se puede emitir una factura ABIERTA.")
                state = "EMITIDA" if name == "emitir_factura" else "ANULADA"
                cur.execute("UPDATE facturas SET estado=%s WHERE factura_id=%s", (state, clean["factura_id"]))
            elif name in ("confirmar_cita", "cancelar_cita"):
                require_record_scope(self, cur, 'citas', 'cita_id', clean['cita_id'], own=True)
                cur.execute("SELECT estado FROM citas WHERE cita_id=%s FOR UPDATE", (clean["cita_id"],))
                row = cur.fetchone()
                permitted = ("PROGRAMADA",) if name == "confirmar_cita" else ("PROGRAMADA", "CONFIRMADA")
                if not row or row["estado"] not in permitted:
                    raise ServiceError("Esta cita ya no está pendiente para esa operación.")
                cur.execute("SELECT COUNT(*) AS n FROM consultas WHERE cita_id=%s", (clean["cita_id"],))
                if cur.fetchone()["n"]:
                    raise ServiceError("La cita ya tiene una consulta registrada; conserve su historial.")
                cur.execute("UPDATE citas SET estado=%s WHERE cita_id=%s", ("CONFIRMADA" if name == "confirmar_cita" else "CANCELADA", clean["cita_id"]))
            return {"success": True, "message": "Operación registrada."}

    def _reschedule_appointment(self, values):
        appointment_id, start, end = values['cita_id'], values['inicio'], values['fin']
        if start.microsecond or end.microsecond:
            raise ServiceError("Indica las horas con precisión de segundos.")
        if end <= start:
            raise ServiceError("La hora de fin debe ser posterior al inicio de la cita.")

        with self._connection(transaction=True, read_committed=True) as conn, conn.cursor() as cur:
            owner = scoped_doctor(self)
            cur.execute("SELECT medico_id,paciente_id FROM citas WHERE cita_id=%s"
                        + (" AND medico_id=%s" if owner is not None else ""),
                        (appointment_id, owner) if owner is not None else (appointment_id,))
            people = cur.fetchone()
            if not people:
                raise ServiceError("La cita ya no está disponible. Actualiza la agenda.")
            doctor_id, patient_id = people['medico_id'], people['paciente_id']

            # Match sp_agendar_cita's lock order so appointments sharing either person see each other's writes.
            cur.execute("SELECT pe.activo FROM medicos m JOIN personal pe ON pe.personal_id=m.medico_id "
                        "WHERE m.medico_id=%s FOR UPDATE", (doctor_id,))
            doctor = cur.fetchone()
            if not doctor or doctor['activo'] != 1:
                raise ServiceError("El médico de la cita está inactivo o no está disponible.")
            cur.execute("SELECT activo FROM pacientes WHERE paciente_id=%s FOR UPDATE", (patient_id,))
            patient = cur.fetchone()
            if not patient or patient['activo'] != 1:
                raise ServiceError("El paciente de la cita está inactivo o no está disponible.")
            cur.execute("SELECT estado,medico_id,paciente_id FROM citas WHERE cita_id=%s FOR UPDATE",
                        (appointment_id,))
            appointment = cur.fetchone()
            if (not appointment or appointment['estado'] not in ('PROGRAMADA', 'CONFIRMADA')
                    or appointment['medico_id'] != doctor_id or appointment['paciente_id'] != patient_id):
                raise ServiceError("La cita ya no está pendiente para reprogramar. Actualiza la agenda.")
            cur.execute("SELECT 1 FROM consultas WHERE cita_id=%s LIMIT 1", (appointment_id,))
            if cur.fetchone():
                raise ServiceError("La cita ya tiene una consulta registrada. Conserva su horario original.")
            cur.execute("SELECT 1 FROM citas WHERE cita_id<>%s AND estado<>'CANCELADA' "
                        "AND (medico_id=%s OR paciente_id=%s) AND inicio<%s AND fin>%s LIMIT 1",
                        (appointment_id, doctor_id, patient_id, end, start))
            if cur.fetchone():
                raise ServiceError("El horario coincide con otra cita del médico o del paciente. Elige otro intervalo.")
            cur.execute("UPDATE citas SET inicio=%s,fin=%s WHERE cita_id=%s", (start, end, appointment_id))
            return {"success": True, "id": appointment_id, "message": "Cita reprogramada."}

    def _script(self, filename):
        source = (PROJECT / filename).read_text(encoding="utf-8-sig")
        schema = quote(self.settings.database)
        source = re.sub(r"(?m)^(CREATE DATABASE|USE) hospital_universitario(?=[ ;])", lambda m: m[1] + " " + schema, source)
        return list(split_sql_script(source))

    def install_demo(self, personalized=True):
        self._authorize('admin')
        statements = self._script("hospital_demostracion.sql")
        if personalized:
            statements += self._script("07_contactos_y_catalogos.sql")
        created, step = False, 0
        try:
            with self._connection(database=False) as conn, conn.cursor() as cur:
                self._require_absent(cur)
                for step, statement in enumerate(statements, 1):
                    cur.execute(statement)
                    while cur.nextset():
                        pass
                    if statement.upper().startswith("CREATE DATABASE"):
                        created = True
            self._metadata.clear()
            self.enable_discharge_planning()
            counts = self.counts()
            return {"success": True, "database": self.settings.database, "counts": counts, "total_rows": sum(counts.values()), "table_count": len(counts)}
        except ServiceError as exc:
            if created:
                raise ServiceError(f"La instalación se interrumpió en el paso {step}. La base nueva puede haber quedado incompleta; no se borró nada. Use otro nombre para reintentar o pida al responsable revisar esa base. Detalle: {exc}") from None
            raise

    def _require_absent(self, cur):
        validate_database_name(self.settings.database)
        cur.execute("SELECT COUNT(*) AS n FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s", (self.settings.database,))
        if cur.fetchone()["n"]:
            raise ServiceError("Esa base ya existe. No se sobrescribió. Use Abrir hospital para verla o elija otro nombre para una instalación nueva.")

    @staticmethod
    def _json_value(value):
        if isinstance(value, datetime):
            return value.isoformat(sep=" ", timespec="seconds")
        if isinstance(value, (date, time)):
            return value.isoformat()
        if isinstance(value, (Decimal, timedelta)):
            return str(value)
        return value

    def export_backup(self, path):
        """Respaldo completo local. Incluye hashes de usuarios, nunca settings."""
        self._authorize('admin')
        metadata = {t: [c for c in self.columns(t) if not c["generated"]] for t in TABLES}
        payload = {"format": BACKUP_FORMAT, "created_at": datetime.now().isoformat(timespec="seconds"), "tables": {}}
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            try:
                for table in TABLES:
                    names = [c["name"] for c in metadata[table]]
                    cur.execute("SELECT " + ",".join(map(quote, names)) + " FROM " + quote(table))
                    payload["tables"][table] = {"columns": names, "rows": [[self._json_value(r[n]) for n in names] for r in cur.fetchall()]}
                from .audit_log import backup as audit_backup
                audit = audit_backup(cur, self)
                if audit is not None:
                    payload['extensions'] = {'audit_log': audit}
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        destination = Path(path)
        try:
            # Exclusive creation avoids silently replacing an earlier backup.
            with destination.open("x", encoding="utf-8", newline="\n") as output:
                json.dump(payload, output, ensure_ascii=False, indent=2)
        except FileExistsError:
            raise ServiceError("Ya existe un archivo con ese nombre. Guarde el respaldo con un nombre nuevo.") from None
        except OSError:
            raise ServiceError("No se pudo escribir el respaldo en esa carpeta.") from None
        return {"path": str(destination.resolve()), "tables": len(TABLES),
                "rows": sum(len(v["rows"]) for v in payload["tables"].values()),
                "audit_rows": len(payload.get('extensions', {}).get('audit_log', {}).get('rows', []))}

    def restore_backup(self, path):
        """Restaura solo JSON propio en una base inexistente; nunca ejecuta SQL del JSON."""
        self._authorize('admin')
        try:
            source = Path(path)
            if source.stat().st_size > 50 * 1024 * 1024:
                raise ServiceError("El respaldo supera el límite académico de 50 MB.")
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ServiceError("No se pudo leer el respaldo JSON del hospital.") from None
        if not isinstance(payload, dict) or payload.get("format") != BACKUP_FORMAT or not isinstance(payload.get("tables"), dict) or set(payload["tables"]) != set(TABLES):
            raise ServiceError("El archivo no es un respaldo completo compatible del hospital.")
        extensions = payload.get('extensions', {})
        if not isinstance(extensions, dict) or set(extensions) - {'audit_log'}:
            raise ServiceError('El respaldo contiene una extensión no compatible.')
        audit = extensions.get('audit_log')
        from .audit_log import validate_backup as validate_audit_backup
        audit_total = validate_audit_backup(audit) if audit is not None else 0
        total = 0
        for table, section in payload["tables"].items():
            if not isinstance(section, dict) or set(section) != {"columns", "rows"} or not isinstance(section["columns"], list) or not isinstance(section["rows"], list):
                raise ServiceError("El respaldo contiene una tabla con formato inválido.")
            if not all(isinstance(n, str) and IDENTIFIER.fullmatch(n) for n in section["columns"]) or len(set(section["columns"])) != len(section["columns"]):
                raise ServiceError("El respaldo contiene nombres de campos inválidos.")
            for row in section["rows"]:
                if not isinstance(row, list) or len(row) != len(section["columns"]) or any(v is not None and not isinstance(v, (str, int, float, bool)) for v in row):
                    raise ServiceError("El respaldo contiene un registro inválido.")
            total += len(section["rows"])
        if total + audit_total > 100000:
            raise ServiceError("El respaldo supera el límite académico de 100000 registros.")
        created = False
        try:
            with self._connection(database=False) as conn, conn.cursor() as cur:
                self._require_absent(cur)
                for statement in self._script("01_esquema.sql"):
                    cur.execute(statement)
                    if statement.upper().startswith("CREATE DATABASE"):
                        created = True
            self._metadata.clear()
            # Reconocer únicamente la extensión v1 conocida antes de validar
            # las listas exactas. Los respaldos anteriores sin ella siguen válidos.
            if 'fecha_prevista_alta' in payload['tables']['hospitalizaciones']['columns']:
                self.enable_discharge_planning()
            # Validate column sets before any INSERT; generated values are rebuilt.
            for table in TABLES:
                names = [c["name"] for c in self.columns(table) if not c["generated"]]
                if payload["tables"][table]["columns"] != names:
                    raise ServiceError("Los campos del respaldo no coinciden con la versión del proyecto.")
            with self._connection(transaction=True) as conn, conn.cursor() as cur:
                for table in TABLES:
                    section = payload["tables"][table]
                    if section["rows"]:
                        names = section["columns"]
                        statement = "INSERT INTO " + quote(table) + " (" + ",".join(map(quote, names)) + ") VALUES (" + ",".join(["%s"] * len(names)) + ")"
                        cur.executemany(statement, section["rows"])
            with self._connection() as conn, conn.cursor() as cur:
                for statement in self._script("02_reglas.sql"):
                    cur.execute(statement)
                    while cur.nextset():
                        pass
            self.enable_discharge_planning()
            if audit is not None:
                from .audit_log import restore as restore_audit
                restore_audit(self, audit)
            return {"success": True, "database": self.settings.database, "tables": len(TABLES),
                    "rows": total, "audit_rows": audit_total, "counts": self.counts()}
        except ServiceError as exc:
            if created:
                raise ServiceError("La restauración se interrumpió. La base nueva puede haber quedado incompleta; no se eliminó nada. Reintente con otro nombre y revise que el archivo sea un respaldo original. Detalle: " + str(exc)) from None
            raise
