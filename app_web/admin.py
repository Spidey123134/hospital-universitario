"""Cobros y administración. Los servicios existentes validan cada operación."""

from dataclasses import replace
from datetime import datetime
import os
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile

from app_hospital import billing
from app_hospital.catalog import LABELS, REPORTS
from app_hospital.data_cleanup import apply_cleanup, preview_cleanup
from app_hospital.db import HospitalService, ServiceError, validate_database_name
from app_hospital.medical_access import patient_scope
from app_hospital.read_models import _identifier

from .common import GuardedRoute, allow, form_values, page, redirect, require_writable, svc


router = APIRouter(route_class=GuardedRoute)
ATS = ("EFECTIVO", "TARJETA", "TRANSFERENCIA", "ASEGURADORA")
BACKUP_LIMIT = 50 * 1024 * 1024


def _billing(service):
    for table in ("pacientes", "facturas", "factura_detalle", "pagos"):
        allow(service, "read", table)


def _offset(value):
    if not 0 <= value <= 1_000_000:
        raise HTTPException(422, "La página solicitada está fuera de rango.")
    return value


def _account_state(value):
    if value not in ("", "1", "0"):
        raise HTTPException(422, "Selecciona un estado de cuenta válido.")
    return int(value) if value else None


def _ref(service, table, column):
    return service.reference_options(table, column)


@router.get("/cobros")
def invoices(request: Request, q: str = "", paciente_id: int | None = None, offset: int = 0):
    service = svc(request)
    _billing(service)
    result = billing.invoice_page(service, q, paciente_id, _offset(offset))
    return page(request, "admin_billing.html", "Cobros", data=result, q=q, patient_id=paciente_id,
                offset=offset, limit=billing.PAGE_SIZE, can_create=service.can("create", "facturas"))


def _new_invoice_page(request, service, patient_id=None, error=None):
    patient = None
    if patient_id:
        identifier = _identifier(patient_id, "Paciente")
        scope, params = patient_scope(service, "p.paciente_id")
        with service._connection() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT p.paciente_id, p.expediente_clinico,"
                " CONCAT_WS(' ', p.nombre, p.apellido_paterno, p.apellido_materno) AS nombre"
                " FROM pacientes p WHERE p.paciente_id = %s AND p.activo = 1" + (" AND " + scope if scope else ""),
                (identifier, *params),
            )
            patient = cursor.fetchone()
        if patient is None and not error:
            raise HTTPException(404, "No hay un paciente activo con ese expediente.")
    return page(request, "admin_new_invoice.html", "Nueva factura", patient=patient, error=error)


@router.get("/cobros/nueva")
def new_invoice(request: Request, paciente_id: int | None = None):
    service = svc(request)
    _billing(service)
    allow(service, "create", "facturas")
    return _new_invoice_page(request, service, paciente_id)


@router.post("/cobros/nueva")
def save_invoice(request: Request):
    service = svc(request)
    _billing(service)
    allow(service, "create", "facturas")
    form = form_values(request)
    try:
        invoice_id = billing.create_invoice(service, form.get("paciente_id"))
    except ServiceError as error:
        return _new_invoice_page(request, service, error=str(error))
    return redirect(f"/cobros/{invoice_id}")


@router.get("/cobros/medicamentos")
def invoice_medicines(request: Request, q: str = ""):
    service = svc(request)
    _billing(service)
    allow(service, "create", "factura_detalle")
    return {"options": [{"id": key, "label": label} for key, label in billing.medicine_options(service, q)]}


def _invoice_page(request, service, invoice, error=None, values=None, opened=None):
    is_open = invoice["estado"] == "ABIERTA"
    actions = {
        "line": is_open and service.can("create", "factura_detalle"),
        "remove": is_open and service.can("delete", "factura_detalle"),
        "emit": is_open and bool(invoice["lines"]) and service.can("workflow", "emitir_factura"),
        "cancel": (invoice["estado"] in ("ABIERTA", "EMITIDA") and not invoice["payments"]
                   and service.can("workflow", "anular_factura")),
        "pay": (invoice["estado"] == "EMITIDA" and invoice["saldo"] > 0
                and service.can("workflow", "registrar_pago")),
    }
    return page(request, "admin_invoice.html", f"Factura {invoice['folio']}", invoice=invoice,
                actions=actions, methods=ATS, money=billing.money, opened=opened, values=values or {}, error=error)


@router.get("/cobros/{invoice_id:int}")
def invoice_page(request: Request, invoice_id: int):
    service = svc(request)
    _billing(service)
    invoice = billing.invoice_detail(service, invoice_id)
    return _invoice_page(request, service, invoice)


@router.post("/cobros/{invoice_id:int}/{action}")
def invoice_action(request: Request, invoice_id: int, action: str):
    operations = {
        "line": ("create", "factura_detalle"),
        "remove": ("delete", "factura_detalle"),
        "emit": ("workflow", "emitir_factura"),
        "cancel": ("workflow", "anular_factura"),
        "pay": ("workflow", "registrar_pago"),
    }
    if action not in operations:
        raise HTTPException(404)
    service = svc(request)
    _billing(service)
    allow(service, *operations[action])
    invoice = billing.invoice_detail(service, invoice_id)
    form = form_values(request)
    try:
        if action in ("remove", "cancel") and form.get("confirmar") != "1":
            raise ServiceError("Confirma la acción para continuar.")
        if action == "line":
            billing.add_invoice_line(service, invoice_id, form.get("cantidad"), form.get("precio_unitario"),
                                     form.get("descripcion", ""), form.get("medicamento_id") or None)
        elif action == "remove":
            service.delete("factura_detalle", {"factura_id": invoice_id, "renglon": form.get("renglon")})
        elif action == "pay":
            amount = billing.payment_amount(form.get("monto"))
            service.run_workflow("registrar_pago", {"factura_id": invoice_id, "fecha": datetime.now().replace(microsecond=0),
                                                    "monto": amount, "metodo": form.get("metodo"),
                                                    "referencia": form.get("referencia", "").strip() or None})
        else:
            service.run_workflow(operations[action][1], {"factura_id": invoice_id})
    except ServiceError as error:
        return _invoice_page(request, service, invoice, str(error), form, opened=action)
    return redirect(f"/cobros/{invoice_id}")


@router.get("/cobros/{invoice_id:int}/imprimir")
def print_invoice(request: Request, invoice_id: int, pago: int | None = None):
    service = svc(request)
    _billing(service)
    invoice = billing.invoice_detail(service, invoice_id)
    payment = None
    if pago is not None:
        payment = next((row for row in invoice["payments"] if row["pago_id"] == pago), None)
        if payment is None:
            raise HTTPException(404, "El pago no corresponde a esta factura.")
    return HTMLResponse(billing.printable(invoice, payment), headers={"Cache-Control": "no-store"})


@router.get("/administracion")
def administration(request: Request):
    service = svc(request)
    allow(service, "admin")
    tables = service.tables()
    reports = [(name, details[0]) for name, details in REPORTS.items() if service.can("read", "report:" + name)]
    return page(request, "admin_home.html", "Administración", groups=list(dict.fromkeys(row["module"] for row in tables)),
                tables=tables, reports=reports)


@router.get("/administracion/medicos")
def doctors(request: Request, q: str = "", activo: str = "", offset: int = 0):
    service = svc(request)
    allow(service, "read", "medicos")
    result = service.doctor_directory(q, _account_state(activo), 50, _offset(offset))
    return page(request, "admin_doctors.html", "Médicos", data=result, q=q, active=activo,
                can_create=service.can("doctor"), can_administer=service.can("admin"))


def _doctor_form(request, service, values=None, error=None):
    return page(request, "admin_doctor_form.html", "Registrar médico",
                departments=_ref(service, "departamentos", "departamento_id"),
                specialties=_ref(service, "especialidades", "especialidad_id"), values=values or {}, error=error)


@router.get("/administracion/medicos/nuevo")
def new_doctor(request: Request):
    service = svc(request)
    allow(service, "doctor")
    return _doctor_form(request, service)


@router.post("/administracion/medicos/nuevo")
def save_doctor(request: Request):
    service = svc(request)
    allow(service, "doctor")
    form = form_values(request)
    fields = ("numero_empleado", "departamento_id", "nombre", "apellido_paterno", "apellido_materno",
              "telefono", "email", "cedula_profesional", "especialidad_id")
    try:
        service.create_doctor({key: form.get(key, "") for key in fields})
    except ServiceError as error:
        return _doctor_form(request, service, form, str(error))
    return redirect("/administracion/medicos")


@router.get("/administracion/usuarios")
def accounts(request: Request, q: str = "", activo: str = "", offset: int = 0):
    service = svc(request)
    allow(service, "users")
    result = service.user_directory(q, _account_state(activo), 50, _offset(offset))
    return page(request, "admin_accounts.html", "Usuarios y roles", data=result, q=q, active=activo)


def _find_account(service, user_id):
    # La pantalla solo necesita una fila y las opciones de gestión. Nunca lee hashes.
    service._authorize("users")
    with service._connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT u.usuario_id, u.personal_id, u.nombre_usuario, u.activo, p.email,"
            " CONCAT_WS(' ', p.nombre, p.apellido_paterno, p.apellido_materno) AS nombre_personal,"
            " COALESCE(GROUP_CONCAT(ur.rol_id ORDER BY ur.rol_id), '') AS rol_ids"
            " FROM usuarios u JOIN personal p ON p.personal_id = u.personal_id"
            " LEFT JOIN usuario_roles ur ON ur.usuario_id = u.usuario_id"
            " WHERE u.usuario_id = %s GROUP BY u.usuario_id, u.personal_id, u.nombre_usuario, u.activo,"
            " p.email, p.nombre, p.apellido_paterno, p.apellido_materno", (user_id,))
        row = cursor.fetchone()
    if row is None:
        raise HTTPException(404, "La cuenta ya no está disponible.")
    return row


def _account_form(request, service, user_id=None, values=None, selected=None, error=None, q=""):
    account = _find_account(service, user_id) if user_id is not None else None
    options = service.user_account_options(q if account is None else "")
    if selected is None:
        selected = account["rol_ids"].split(",") if account else []
    shown = values if values is not None else account or {}
    person_id = str(shown.get("personal_id", ""))
    person_label = next((label for person, label in options["personal"] if str(person) == person_id), "")
    return page(request, "admin_account_form.html", "Editar cuenta" if account else "Crear cuenta",
                account=account, options=options, values=shown, selected=selected, person_label=person_label, q=q,
                error=error)


@router.get("/administracion/usuarios/nuevo")
def new_account(request: Request, q: str = ""):
    service = svc(request)
    allow(service, "users")
    require_writable(request)
    return _account_form(request, service, q=q)


@router.get("/administracion/usuarios/personal")
def available_staff(request: Request, q: str = ""):
    service = svc(request)
    allow(service, "users")
    require_writable(request)
    options = service.user_account_options(q)
    return {"options": [{"id": person, "label": label, "email": options["emails"][person]}
                        for person, label in options["personal"][:30]]}


@router.get("/administracion/usuarios/{user_id:int}")
def account_page(request: Request, user_id: int):
    service = svc(request)
    allow(service, "users")
    return _account_form(request, service, user_id)


@router.post("/administracion/usuarios/nuevo")
@router.post("/administracion/usuarios/{user_id:int}")
def save_account(request: Request, user_id: int | None = None):
    service = svc(request)
    allow(service, "users")
    form = form_values(request)
    roles = form.getlist("roles")
    password = form.get("password", "")
    email, active = form.get("email", ""), form.get("activo", "0")
    safe_values = {key: form.get(key) for key in ("personal_id", "nombre_usuario", "email", "activo")}
    try:
        if active not in ("1", "0"):
            raise ServiceError("Selecciona un estado de cuenta válido.")
        active = int(active)
        if password != form.get("confirmation", ""):
            raise ServiceError("Las contraseñas deben ser iguales.")
        if user_id is None:
            service.create_user_account({"personal_id": form.get("personal_id"), "nombre_usuario": form.get("nombre_usuario"),
                                         "email": email, "activo": active, "roles": roles, "password": password})
        else:
            service.update_user_account(user_id, roles, active, password or None, email=email)
    except ServiceError as error:
        return _account_form(request, service, user_id, safe_values, roles, str(error))
    return redirect("/administracion/usuarios")


@router.get("/administracion/auditoria")
def audit_page(request: Request, entidad: str = "", offset: int = 0):
    service = svc(request)
    allow(service, "admin")
    result = service.audit_log_status()
    limit = 50
    entries = service.read_audit_log(entidad or None, limit, _offset(offset)) if result["table_exists"] else []
    return page(request, "admin_audit.html", "Historial de cambios", entries=entries, state=result,
                tables=service.tables(), selected=entidad, offset=offset, limit=limit, labels=LABELS)


@router.post("/administracion/auditoria/activar")
def enable_audit(request: Request):
    service = svc(request)
    allow(service, "admin")
    if form_values(request).get("confirmar") != "1":
        raise HTTPException(422, "Confirma la activación del historial.")
    service.enable_audit_log()
    return redirect("/administracion/auditoria")


@router.get("/administracion/respaldos")
def backup_page(request: Request, creada: str = ""):
    service = svc(request)
    allow(service, "admin")
    return page(request, "admin_backup.html", "Respaldos", database=service.settings.database, created=creada)


@router.post("/administracion/respaldos/descargar")
def download_backup(request: Request):
    service = svc(request)
    allow(service, "admin")
    directory = TemporaryDirectory(prefix="hu-backup-")
    path = Path(directory.name) / "respaldo.hospital.json"
    try:
        service.export_backup(path)
        filename = f"{service.settings.database}_{datetime.now():%Y-%m-%d_%H%M}.hospital.json"
        return FileResponse(path, filename=filename, media_type="application/json",
                            headers={"Cache-Control": "no-store"}, background=BackgroundTask(directory.cleanup))
    except Exception:
        directory.cleanup()
        raise


@router.post("/administracion/respaldos/restaurar")
def restore_backup(request: Request):
    service = svc(request)
    allow(service, "admin")
    form = form_values(request)
    database = form.get("base", "").strip()
    upload = form.get("respaldo")
    try:
        if form.get("confirmar") != "1" or not isinstance(upload, UploadFile):
            raise ServiceError("Selecciona un respaldo y confirma la creación de una copia nueva.")
        validate_database_name(database)
        if database.casefold() == service.settings.database.casefold():
            raise ServiceError("Elige otro nombre para la copia; esa es la base que estás usando.")
        if upload.size is not None and upload.size > BACKUP_LIMIT:
            raise ServiceError("El respaldo supera el límite de 50 MB.")
        # El nombre original del archivo nunca se utiliza como ruta del servidor.
        with TemporaryDirectory(prefix="hu-restore-") as directory:
            path = Path(directory) / "respaldo.hospital.json"
            upload.file.seek(0)
            with path.open("xb") as output:
                for block in iter(lambda: upload.file.read(65536), b""):
                    if output.tell() + len(block) > BACKUP_LIMIT:
                        raise ServiceError("El respaldo supera el límite de 50 MB.")
                    output.write(block)
            HospitalService(replace(service.settings, database=database)).restore_backup(path)
    except (ServiceError, ValueError) as error:
        return page(request, "admin_backup.html", "Respaldos", database=service.settings.database,
                    requested=database, error=str(error))
    finally:
        if isinstance(upload, UploadFile):
            upload.file.close()
    return redirect("/administracion/respaldos?" + urlencode({"creada": database}))


@router.get('/administracion/mantenimiento')
def maintenance(request: Request, revisar: bool = False):
    service = svc(request)
    allow(service, 'admin')
    return page(request, 'admin_maintenance.html', 'Mantenimiento', database=service.settings.database,
                planning=service.discharge_planning_status(),
                review=preview_cleanup(service.settings) if revisar else None)


@router.post('/administracion/mantenimiento/{action}')
def maintenance_action(request: Request, action: str):
    service = svc(request)
    allow(service, 'admin')
    form = form_values(request)
    active_db = service.settings.database
    if action not in ('demostracion', 'planificacion', 'datos-academicos'):
        raise HTTPException(404, 'No se encontró esa opción de mantenimiento.')
    if form.get('confirmar') != '1':
        raise HTTPException(422, 'Confirma la operación para continuar.')
    if action == 'demostracion':
        database = validate_database_name(form.get('base', '').strip())
        if database.casefold() == active_db.casefold():
            raise ServiceError('Escribe un nombre nuevo para la base académica.')
        HospitalService(replace(service.settings, database=database)).install_demo()
        message = f'Base {database} creada. Para usarla, vuelve a abrir el iniciador con ese nombre.'
    else:
        if form.get('base') != active_db:
            raise HTTPException(422, 'Escribe el nombre de la base que deseas actualizar.')
        if action == 'planificacion':
            service.enable_discharge_planning()
            message = 'Planificación de salidas disponible.'
        else:
            root = Path(os.environ['LOCALAPPDATA']) if 'LOCALAPPDATA' in os.environ else Path.home()
            directory = root / 'HospitalUniversitario' / 'Respaldos'
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f'antes-de-completar-{datetime.now():%Y%m%d-%H%M%S}-{token_hex(4)}.hospital.json'
            result = apply_cleanup(service.settings, path)
            message = (f"Se completaron {result['cells']} campos académicos. Respaldo: {path}"
                       if result['data_committed'] else 'No quedan datos académicos pendientes de completar.')
    request.state.web.message = message
    return redirect('/administracion/mantenimiento')
