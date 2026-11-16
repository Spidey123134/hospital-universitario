"""Cuentas de la aplicación, con contraseñas protegidas y roles transaccionales."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time

from .db import ServiceError
from .read_models import _identifier, _pagination
from .validators import validate_email


PASSWORD_ITERATIONS = 600_000
USER_COLUMNS = ("usuario_id", "nombre_usuario", "nombre_personal", "email", "puesto", "roles", "activo")
_EMAIL_UNSET = object()
_ADMINISTRATORS_FOR_UPDATE = (
    "SELECT u.usuario_id,u.personal_id,u.activo,u.password_hash,p.activo AS personal_activo "
    "FROM usuarios u JOIN personal p ON p.personal_id=u.personal_id "
    "JOIN usuario_roles ur ON ur.usuario_id=u.usuario_id JOIN roles r ON r.rol_id=ur.rol_id "
    "WHERE r.nombre='ADMINISTRACION' ORDER BY u.usuario_id FOR UPDATE"
)


def validate_username(value):
    if not isinstance(value, str):
        raise ServiceError("Escribe un nombre de usuario válido de hasta 80 caracteres.")
    value = value.strip()
    if not value or len(value) > 80 or not value.isprintable():
        raise ServiceError("Escribe un nombre de usuario válido de hasta 80 caracteres.")
    return value


def _validate_password(password):
    if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
        raise ServiceError("La contraseña debe contener entre 8 y 128 caracteres.")
    return password


def _encode(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _password_parts(encoded):
    if not isinstance(encoded, str) or len(encoded) > 255:
        return None
    match = re.fullmatch(r"pbkdf2_sha256\$600000\$([A-Za-z0-9_-]{22})\$([A-Za-z0-9_-]{43})", encoded)
    if not match:
        return None
    try:
        salt = base64.b64decode(match[1] + "==", altchars=b"-_", validate=True)
        digest = base64.b64decode(match[2] + "=", altchars=b"-_", validate=True)
    except (ValueError, TypeError):
        return None
    if len(salt) != 16 or len(digest) != 32 or _encode(salt) != match[1] or _encode(digest) != match[2]:
        return None
    return salt, digest


def is_secure_hash(encoded):
    return _password_parts(encoded) is not None


is_secure_password_hash = is_secure_hash


def hash_password(password):
    password = _validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS, dklen=32)
    return "pbkdf2_sha256$600000$" + _encode(salt) + "$" + _encode(digest)


def verify_password(password, encoded):
    parts = _password_parts(encoded)
    if parts is None or not isinstance(password, str) or not 8 <= len(password) <= 128:
        return False
    salt, expected = parts
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS, dklen=32)
    return hmac.compare_digest(actual, expected)


def _active(value):
    if not isinstance(value, (int, bool)) or value not in (0, 1):
        raise ServiceError("Elige una cuenta activa o inactiva.")
    return int(value)


def _roles(values):
    if not isinstance(values, (list, tuple, set, frozenset)) or not 1 <= len(values) <= 100:
        raise ServiceError("Selecciona al menos un rol para la cuenta.")
    return sorted({_identifier(value, "rol") for value in values})


def _validated_roles(cursor, role_ids):
    cursor.execute("SELECT rol_id,nombre FROM roles WHERE rol_id IN (" + ",".join(["%s"] * len(role_ids))
                   + ") ORDER BY rol_id FOR SHARE", tuple(role_ids))
    rows = list(cursor.fetchall())
    if {row["rol_id"] for row in rows} != set(role_ids):
        raise ServiceError("Uno de los roles ya no existe. Actualiza las opciones y vuelve a elegirlo.")
    return {row["nombre"] for row in rows}


def _account_email(value):
    try:
        clean = validate_email(value)
    except ValueError as error:
        raise ServiceError(str(error)) from None
    if not clean:
        raise ServiceError("Escribe el correo electrónico de la persona, por ejemplo nombre@dominio.com.")
    if len(clean) > 150:
        raise ServiceError("El correo electrónico permite hasta 150 caracteres.")
    return clean


def create_user_account(service, values):
    service._require_permission("users")
    if not isinstance(values, dict) or set(values) - {"personal_id", "nombre_usuario", "username", "password", "roles", "activo", "email"}:
        raise ServiceError("Complete los datos de la cuenta en el formulario.")
    if "nombre_usuario" in values and "username" in values:
        raise ServiceError("Escribe un solo nombre de usuario.")
    fields = {field["name"]: field for field in service.columns("usuarios")}
    username = service._coerce(validate_username(values.get("nombre_usuario", values.get("username"))), fields["nombre_usuario"])
    personal_id = _identifier(values.get("personal_id"), "empleado")
    roles = _roles(values.get("roles"))
    active = _active(values.get("activo", 1))
    email = _account_email(values["email"]) if "email" in values else _EMAIL_UNSET
    password_hash = hash_password(values.get("password"))
    with service._connection(transaction=True) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT personal_id,email FROM personal WHERE personal_id=%s AND activo=1 FOR UPDATE", (personal_id,))
        person = cursor.fetchone()
        if person is None:
            raise ServiceError("Selecciona una persona activa del hospital.")
        if email is _EMAIL_UNSET:
            email = _account_email(person.get("email"))
        _validated_roles(cursor, roles)
        cursor.execute("INSERT INTO usuarios (personal_id,nombre_usuario,password_hash,activo) VALUES (%s,%s,%s,%s)",
                       (personal_id, username, password_hash, active))
        user_id = cursor.lastrowid
        for role_id in roles:
            cursor.execute("INSERT INTO usuario_roles (usuario_id,rol_id) VALUES (%s,%s)", (user_id, role_id))
        if email != person.get("email"):
            cursor.execute("UPDATE personal SET email=%s WHERE personal_id=%s", (email, personal_id))
    return {"usuario_id": user_id, "affected": 1, "roles_asignados": len(roles)}


def update_user_account(service, user_id, roles, active, password=None, *, email=_EMAIL_UNSET):
    service._require_permission("users")
    user_id, role_ids, active = _identifier(user_id, "usuario"), _roles(roles), _active(active)
    if service.session is not None and service.session.user_id == user_id and not active:
        raise ServiceError("Tu cuenta actual debe permanecer activa. Inicia sesión con otro superusuario para desactivarla.")
    password_hash = hash_password(password) if password is not None else None
    if email is not _EMAIL_UNSET:
        email = _account_email(email)
    with service._connection(transaction=True) as connection, connection.cursor() as cursor:
        # Bloquear todas las cuentas administrativas serializa cambios que
        # podrían retirar simultáneamente a los últimos superusuarios.
        cursor.execute(_ADMINISTRATORS_FOR_UPDATE)
        administrators = list(cursor.fetchall())
        cursor.execute("SELECT u.usuario_id,u.personal_id,p.activo AS personal_activo FROM usuarios u "
                       "JOIN personal p ON p.personal_id=u.personal_id WHERE u.usuario_id=%s FOR UPDATE", (user_id,))
        target = cursor.fetchone()
        if target is None:
            raise ServiceError("La cuenta seleccionada ya no existe. Actualiza la lista.")
        if active and not target["personal_activo"]:
            raise ServiceError("Activa primero el registro de la persona en Personal del hospital.")
        role_names = _validated_roles(cursor, role_ids)
        secure_active = {row["usuario_id"] for row in administrators
                         if row["activo"] and row["personal_activo"] and is_secure_hash(row["password_hash"])}
        if user_id in secure_active and (not active or "ADMINISTRACION" not in role_names) and not (secure_active - {user_id}):
            raise ServiceError("Debe permanecer al menos un superusuario activo con contraseña configurada.")
        if password_hash is None:
            cursor.execute("UPDATE usuarios SET activo=%s WHERE usuario_id=%s", (active, user_id))
        else:
            cursor.execute("UPDATE usuarios SET activo=%s,password_hash=%s WHERE usuario_id=%s", (active, password_hash, user_id))
        cursor.execute("DELETE FROM usuario_roles WHERE usuario_id=%s", (user_id,))
        for role_id in role_ids:
            cursor.execute("INSERT INTO usuario_roles (usuario_id,rol_id) VALUES (%s,%s)", (user_id, role_id))
        if email is not _EMAIL_UNSET:
            cursor.execute("UPDATE personal SET email=%s WHERE personal_id=%s", (email, target["personal_id"]))
    return {"usuario_id": user_id, "affected": 1, "roles_asignados": len(role_ids)}


def change_own_password(service, current_password, new_password):
    """Cambia únicamente la cuenta autenticada y exige volver a entrar."""
    from .authentication import Session, _ACCOUNT_QUERY, _session_from_rows
    new_password = _validate_password(new_password)
    with service._auth_lock:
        current = service.session
        if not isinstance(current, Session):
            raise ServiceError("Inicia sesión para cambiar tu contraseña.")
        attempts = getattr(service, "_password_change_attempts", None)
        if attempts is None:
            attempts = {}; service._password_change_attempts = attempts
        failures, until = attempts.get(current.user_id, (0, 0.0))
        if time.monotonic() < until:
            raise ServiceError("Demasiados intentos. Espera un minuto antes de volver a cambiar la contraseña.")
        if until:
            failures = 0
        service._require_permission("read")
        current = service.session
        if current is None:
            raise ServiceError("Inicia sesión para cambiar tu contraseña.")
        with service._connection(transaction=True) as connection, connection.cursor() as cursor:
            cursor.execute(_ACCOUNT_QUERY + "WHERE u.usuario_id=%s FOR UPDATE", (current.user_id,))
            rows = list(cursor.fetchall())
            renewed = _session_from_rows(rows)
            if (renewed is None or renewed.personal_id != current.personal_id or renewed.roles != current.roles
                    or not hmac.compare_digest(renewed.fingerprint, current.fingerprint)):
                service.session = None
                raise ServiceError("Tu sesión cambió. Vuelve a iniciar sesión antes de cambiar la contraseña.")
            if not verify_password(current_password, rows[0]["password_hash"]):
                failures += 1
                attempts[current.user_id] = (failures, time.monotonic() + 60 if failures >= 5 else 0.0)
                raise ServiceError("La contraseña actual no es correcta.")
            if hmac.compare_digest(current_password.encode('utf-8'), new_password.encode('utf-8')):
                raise ServiceError("Elige una contraseña nueva diferente de la actual.")
            encoded = hash_password(new_password)
            cursor.execute("UPDATE usuarios SET password_hash=%s WHERE usuario_id=%s AND password_hash=%s",
                           (encoded, current.user_id, rows[0]["password_hash"]))
            if cursor.rowcount != 1:
                service.session = None
                raise ServiceError("Tu sesión cambió. Vuelve a iniciar sesión antes de cambiar la contraseña.")
        attempts.pop(current.user_id, None)
        service.session = None
    return {"changed": True, "reauthenticate": True}


def guard_personnel_deactivation(service, cursor, personal_id):
    """Protege las mismas cuentas cuando se desactiva a la persona vinculada.

    El llamador conserva esta comprobación y UPDATE dentro de su transacción.
    Los bloqueos administrativos se toman antes del bloqueo del empleado.
    """
    if not service.require_login:
        return
    personal_id = _identifier(personal_id, "empleado")
    if service.session is not None and service.session.personal_id == personal_id:
        raise ServiceError("Tu registro personal actual debe permanecer activo. Inicia sesión con otro superusuario para desactivarlo.")
    cursor.execute(_ADMINISTRATORS_FOR_UPDATE)
    rows = list(cursor.fetchall())
    administrators = {row["usuario_id"] for row in rows
                      if row["activo"] and row["personal_activo"] and is_secure_hash(row["password_hash"])}
    target = {row["usuario_id"] for row in rows if row["personal_id"] == personal_id} & administrators
    if target and not administrators - target:
        raise ServiceError("Debe permanecer al menos un superusuario activo con su persona activa.")


def user_account_options(service, search=""):
    service._require_permission("users")
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError("Use una búsqueda de hasta 200 caracteres.")
    source = ("FROM personal p JOIN departamentos d ON d.departamento_id=p.departamento_id "
              "WHERE p.activo=1 AND NOT EXISTS (SELECT 1 FROM usuarios u WHERE u.personal_id=p.personal_id)")
    params = []
    if search.strip():
        source += " AND LOCATE(%s,CONCAT_WS(' ',p.numero_empleado,p.nombre,p.apellido_paterno,p.apellido_materno,p.puesto,d.nombre))>0"
        params.append(search.strip())
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT p.personal_id,p.email,CONCAT_WS(' | ',CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno),"
                       "p.numero_empleado,p.puesto,d.nombre) AS label " + source + " ORDER BY p.nombre,p.apellido_paterno LIMIT 1000", tuple(params))
        people = list(cursor.fetchall())
        staff = [(row["personal_id"], row["label"]) for row in people]
        emails = {row["personal_id"]: row.get("email") for row in people}
        cursor.execute("SELECT rol_id,nombre,descripcion FROM roles ORDER BY nombre")
        roles = [(row["rol_id"], row["nombre"], row["descripcion"]) for row in cursor.fetchall()]
    return {"personal": staff, "roles": roles, "emails": emails}


def user_directory(service, search="", active=None, limit=200, offset=0):
    service._require_permission("users")
    if not isinstance(search, str) or len(search) > 200:
        raise ServiceError("Use una búsqueda de hasta 200 caracteres.")
    active = _active(active) if active is not None else None
    limit, offset = _pagination(service, limit, offset)
    source = ("FROM usuarios u JOIN personal p ON p.personal_id=u.personal_id LEFT JOIN ("
              "SELECT ur.usuario_id,GROUP_CONCAT(r.nombre ORDER BY r.nombre SEPARATOR ', ') AS roles,"
              "GROUP_CONCAT(r.rol_id ORDER BY r.rol_id SEPARATOR ',') AS rol_ids "
              "FROM usuario_roles ur JOIN roles r ON r.rol_id=ur.rol_id GROUP BY ur.usuario_id"
              ") r ON r.usuario_id=u.usuario_id")
    clauses, params = [], []
    if active is not None:
        clauses.append("u.activo=%s")
        params.append(active)
    if search.strip():
        clauses.append("LOCATE(%s,CONCAT_WS(' ',u.nombre_usuario,p.nombre,p.apellido_paterno,p.apellido_materno,p.numero_empleado,p.email,p.puesto,r.roles))>0")
        params.append(search.strip())
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with service._connection() as connection, connection.cursor() as cursor:
        cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        try:
            cursor.execute("SELECT COUNT(*) AS total " + source + where, tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute("SELECT u.usuario_id,u.personal_id,u.nombre_usuario,"
                           "CONCAT_WS(' ',p.nombre,p.apellido_paterno,p.apellido_materno) AS nombre_personal,"
                           "p.email,p.puesto,u.activo,COALESCE(r.roles,'') AS roles,COALESCE(r.rol_ids,'') AS rol_ids "
                           + source + where + " ORDER BY u.nombre_usuario,u.usuario_id LIMIT %s OFFSET %s", tuple(params) + (limit, offset))
            rows = list(cursor.fetchall())
        finally:
            connection.rollback()
    return {"columns": list(USER_COLUMNS), "rows": rows, "total": total, "limit": limit, "offset": offset}
