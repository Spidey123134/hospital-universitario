"""Pacientes y expediente. Los filtros y el alcance viven en el servicio original."""
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request

from app_hospital.patient_search import (
    APPOINTMENT_LABELS, PAYMENT_LABELS, SECTION_TABLES, STATUS_LABELS, search_patients,
)
from app_hospital.patient_views import SECTION_LABELS

from .common import GuardedRoute, allow, csv_download, local_path, page, redirect, svc

router = APIRouter(route_class=GuardedRoute)


@router.get('/pacientes')
def patients(request: Request, q: str = '', diagnosis: str = '', min_age: str = '', max_age: str = '',
             status: str = '', payment: str = '', appointment: str = '', offset: int = 0):
    service = svc(request)
    allow(service, 'read', 'pacientes')
    filters = dict(search=q, diagnosis=diagnosis, min_age=min_age, max_age=max_age,
                   status=status, payment=payment, appointment=appointment, offset=offset)
    result = search_patients(service, **filters, limit=25)
    diagnosis_access = all(service.can('read', t) for t in SECTION_TABLES['consultas'])
    diagnoses = service.browse('diagnosticos', limit=1000)['rows'] if diagnosis_access else []
    return page(request, 'patients.html', 'Pacientes', result=result, filters=filters,
                status_options=STATUS_LABELS, payment_options=PAYMENT_LABELS, appointment_options=APPOINTMENT_LABELS,
                diagnosis_access=diagnosis_access, diagnoses=diagnoses,
                payment_access=all(service.can('read', t) for t in SECTION_TABLES['facturas']),
                appointment_access=service.can('read', 'citas'), can_create=service.can('create', 'pacientes'))


@router.get('/pacientes/elegir')
def open_patient(request: Request, paciente_id: int):
    allow(svc(request), 'read', 'patient_record')
    return redirect(f'/pacientes/{paciente_id}')


@router.get('/pacientes/{patient_id}')
def patient(request: Request, patient_id: int):
    service = svc(request)
    allow(service, 'read', 'patient_record')
    data = service.patient_record(patient_id)
    return page(request, 'patient.html', data['patient']['nombre_completo'], data=data, section_labels=SECTION_LABELS,
                can=service.can, back=local_path(request.query_params.get('volver'), '/pacientes'))


@router.get('/pacientes/{patient_id}/exportar/{section}')
def export_patient_section(request: Request, patient_id: int, section: str):
    service = svc(request)
    allow(service, 'read', 'patient_record')
    part = service.patient_record(patient_id)['sections'].get(section)
    if part is None:
        raise HTTPException(404, 'No se encontró esa sección del expediente.')
    columns = [col for col in part['columns'] if not col.endswith('_id')]
    return csv_download(columns, part['rows'], f'expediente-{patient_id}-{section}')


@router.api_route('/pacientes/{patient_id}/estado/{action}', methods=['GET', 'POST'])
def patient_status(request: Request, patient_id: int, action: str, volver: str = ''):
    if action not in ('baja', 'reactivar'):
        raise HTTPException(404, 'No se encontró esa acción.')
    service = svc(request)
    allow(service, 'read', 'patient_record')
    allow(service, 'update', 'pacientes')
    active = action == 'reactivar'
    if not active:
        allow(service, 'delete', 'pacientes')

    person = service.patient_record(patient_id)['patient']
    back = f'/pacientes/{patient_id}'
    if volver:
        back += '?' + urlencode({'volver': local_path(volver, '/pacientes')})
    if bool(person['activo']) == active:
        return redirect(back)
    if request.method == 'POST':
        keys = {'paciente_id': patient_id}
        if active:
            service.update('pacientes', keys, {'activo': 1})
        else:
            service.delete('pacientes', keys)
        request.state.web.message = 'Paciente reactivado.' if active else 'Paciente dado de baja.'
        return redirect(back)
    return page(request, 'patient_status.html', 'Reactivar' if active else 'Dar de baja',
                person=person, active=active, back=back)
