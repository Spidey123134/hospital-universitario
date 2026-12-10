"""Pacientes y expediente. Los filtros y el alcance viven en el servicio original."""
from fastapi import APIRouter, Request

from app_hospital.patient_search import (
    APPOINTMENT_LABELS, PAYMENT_LABELS, SECTION_TABLES, STATUS_LABELS, search_patients,
)
from app_hospital.patient_views import SECTION_LABELS

from .common import GuardedRoute, allow, local_path, page, redirect, svc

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
