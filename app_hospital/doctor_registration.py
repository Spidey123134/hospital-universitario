"""Alta completa de médicos y directorio con nombres, sin cambiar el esquema."""
from __future__ import annotations

from .db import ServiceError, quote
from .read_models import _pagination


DOCTOR_COLUMNS = (
    "medico_id", "nombre_completo", "cedula_profesional", "especialidades",
    "departamento", "numero_empleado", "telefono", "email", "activo",
)


def _insert(cursor, table, values):
    names = list(values)
    cursor.execute(
        "INSERT INTO " + quote(table) + " (" + ",".join(map(quote, names))
        + ") VALUES (" + ",".join(["%s"] * len(names)) + ")",
        [values[name] for name in names],
    )


def create_doctor(service, values):
    """Guarda personal, cédula y especialidad opcional en una transacción.

    La cuenta MySQL y los triggers conservan las comprobaciones originales.
    Los campos personales proceden de los metadatos editables de esta base.
    """
    if not isinstance(values, dict):
        raise ServiceError("Complete los datos del médico en el formulario.")
    staff_columns = {field["name"]: field for field in service.columns("personal")
                     if field.get("editable_create")}
    allowed = set(staff_columns) | {"cedula_profesional", "especialidad_id"}
    if set(values) - allowed:
        raise ServiceError("El alta de médico contiene campos no permitidos.")
    if values.get("puesto", "MEDICO") != "MEDICO":
        raise ServiceError("El alta de médico requiere el puesto MEDICO.")
    staff_values = {name: value for name, value in values.items() if name in staff_columns}
    staff_values["puesto"] = "MEDICO"
    staff_values.setdefault("activo", 1)
    staff = service._values("personal", staff_values, "create")
    if staff.get("activo", 1) != 1:
        raise ServiceError("El médico debe estar activo al registrarlo. Puede actualizar su estado después desde Personal.")
    doctor_fields = {field["name"]: field for field in service.columns("medicos")}
    license_number = service._coerce(values.get("cedula_profesional"), doctor_fields["cedula_profesional"])
    specialty = values.get("especialidad_id")
    if specialty is not None and str(specialty).strip():
        specialty_fields = {field["name"]: field for field in service.columns("medico_especialidad")}
        specialty = service._coerce(specialty, specialty_fields["especialidad_id"])
        if not 1 <= specialty <= 4294967295:
            raise ServiceError("Seleccione una especialidad válida.")
    else:
        specialty = None

    with service._connection(transaction=True) as connection, connection.cursor() as cursor:
        _insert(cursor, "personal", staff)
        doctor_id = cursor.lastrowid
        doctor = service._values("medicos", {"medico_id": doctor_id, "cedula_profesional": license_number}, "create")
        _insert(cursor, "medicos", doctor)
        if specialty is not None:
            link = service._values("medico_especialidad", {"medico_id": doctor_id, "especialidad_id": specialty}, "create")
            _insert(cursor, "medico_especialidad", link)
    return {"lastrowid": doctor_id, "medico_id": doctor_id, "affected": 1,
            "especialidad_asignada": specialty is not None}


_DIRECTORY_SOURCE = """FROM medicos m
    JOIN personal p ON p.personal_id=m.medico_id
    JOIN departamentos d ON d.departamento_id=p.departamento_id
    LEFT JOIN (
        SELECT me.medico_id,GROUP_CONCAT(e.nombre ORDER BY e.nombre SEPARATOR ', ') AS especialidades
        FROM medico_especialidad me JOIN especialidades e ON e.especialidad_id=me.especialidad_id
        GROUP BY me.medico_id
    ) e ON e.medico_id=m.medico_id"""
_DIRECTORY_SELECT = """SELECT m.medico_id,
    CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS nombre_completo,
    m.cedula_profesional,COALESCE(e.especialidades,'') AS especialidades,
    d.nombre AS departamento,p.numero_empleado,p.telefono,p.email,p.activo """


def doctor_directory(service, search="", active=None, limit=200, offset=0):
    """Lee todos los médicos con sus nombres, estado y especialidades."""
    service._require_permission('read', 'medicos')
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError("Use una búsqueda de hasta 200 caracteres.")
    if active is not None:
        if not isinstance(active, (bool, int)) or active not in (0, 1):
            raise ServiceError("El estado del médico debe ser activo, inactivo o todos.")
        active = int(active)
    limit, offset = _pagination(service, limit, offset)
    clauses, params = [], []
    if active is not None:
        clauses.append("p.activo=%s")
        params.append(active)
    if search.strip():
        clauses.append("LOCATE(%s,CONCAT_WS(' ',m.medico_id,p.numero_empleado,p.nombre,p.apellido_paterno,p.apellido_materno,m.cedula_profesional,d.nombre,e.especialidades,p.telefono,p.email))>0")
        params.append(search.strip())
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        try:
            cursor.execute("SELECT COUNT(*) AS total " + _DIRECTORY_SOURCE + where, tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(_DIRECTORY_SELECT + _DIRECTORY_SOURCE + where
                           + " ORDER BY p.nombre,p.apellido_paterno,p.apellido_materno,m.medico_id LIMIT %s OFFSET %s",
                           tuple(params) + (limit, offset))
            rows = list(cursor.fetchall())
        finally:
            connection.rollback()
    return {"columns": list(DOCTOR_COLUMNS), "rows": rows, "total": total,
            "limit": limit, "offset": offset}
