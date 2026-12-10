"""Endpoints de misiones (HU-02 a HU-07, HU-09 y HU-10). Cada uno indica su HU."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from crisisops.core.exceptions import DomainError
from crisisops.modules.operations.dependencies import (
    AvailabilityServiceDEP,
    ClosureServiceDEP,
    DispatchServiceDEP,
    LifecycleServiceDEP,
    MissionsServiceDEP,
    ReadjustmentServiceDEP,
    ReservationServiceDEP,
)
from crisisops.modules.operations.models import MissionResourceRequirement, MissionStatus
from crisisops.modules.operations.schemas.hu02_mission import (
    MissionCancel,
    MissionCreate,
    MissionPriorityUpdate,
    MissionResponse,
    MissionSummaryResponse,
)
from crisisops.modules.operations.schemas.hu02_requirement import (
    PersonnelRequirementResponse,
    RequirementCreate,
    RequirementResponse,
    ResourceRequirementResponse,
)
from crisisops.modules.operations.schemas.hu03_availability import MissionAvailabilityResponse
from crisisops.modules.operations.schemas.hu04_assignment import AssignmentResponse
from crisisops.modules.operations.service.hu10_readjustment import AssignmentKind

router = APIRouter(prefix="/operations", tags=["Grupo D - Operaciones y despacho"])


# HU-02
@router.post(
    "/{operation_id}/missions",
    response_model=MissionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"description": "Operación no encontrada."}},
    summary="Crear una misión asociada a una operación existente",
)
def create_mission(
    operation_id: int,
    payload: MissionCreate,
    service: MissionsServiceDEP,
) -> MissionResponse:
    """Crea una misión en estado inicial PLANNED."""
    try:
        mission = service.create_mission(operation_id, payload)
    except DomainError as error:
        raise HTTPException(
            status_code=getattr(error, "status_code", status.HTTP_400_BAD_REQUEST),
            detail=str(error),
        ) from error

    return MissionResponse.model_validate(mission)


# HU-09
@router.get(
    "/{operation_id}/missions",
    response_model=list[MissionSummaryResponse],
    status_code=status.HTTP_200_OK,
    responses={404: {"description": "Operación no encontrada."}},
    summary="Listar las misiones de una operación con filtro opcional por estado",
)
def list_operation_missions(
    operation_id: int,
    service: MissionsServiceDEP,
    status_filter: Annotated[MissionStatus | None, Query(alias="status")] = None,
) -> list[MissionSummaryResponse]:
    """Devuelve las misiones de la operación; filtra por ?status=... si se indica."""
    try:
        missions = service.list_missions(operation_id, status_filter)
    except DomainError as error:
        raise HTTPException(
            status_code=getattr(error, "status_code", status.HTTP_400_BAD_REQUEST),
            detail=str(error),
        ) from error

    return [MissionSummaryResponse.model_validate(mission) for mission in missions]


# HU-02
@router.post(
    "/missions/{mission_id}/requirements",
    response_model=RequirementResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "Misión no encontrada."},
        422: {"description": "Requisito inválido."},
        503: {"description": "Catálogo no disponible."},
    },
    summary="Agregar un requisito de recurso o personal a una misión",
)
def add_mission_requirement(
    mission_id: int,
    payload: RequirementCreate,
    service: MissionsServiceDEP,
) -> ResourceRequirementResponse | PersonnelRequirementResponse:
    """Agrega un requisito validando cantidad y catálogo."""
    try:
        requirement = service.add_requirement(mission_id, payload)
    except DomainError as error:
        raise HTTPException(
            status_code=getattr(error, "status_code", status.HTTP_400_BAD_REQUEST),
            detail=str(error),
        ) from error

    if isinstance(requirement, MissionResourceRequirement):
        return ResourceRequirementResponse.model_validate(requirement)

    return PersonnelRequirementResponse.model_validate(requirement)


# HU-02, HU-09
@router.get(
    "/missions/{mission_id}",
    response_model=MissionResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"description": "Misión no encontrada."}},
    summary="Consultar una misión por ID con sus requisitos",
)
def get_mission_by_id(
    mission_id: int,
    service: MissionsServiceDEP,
) -> MissionResponse:
    """Devuelve la misión y los requisitos de recursos y personal."""
    try:
        mission = service.get_mission(mission_id)
    except DomainError as error:
        raise HTTPException(
            status_code=getattr(error, "status_code", status.HTTP_400_BAD_REQUEST),
            detail=str(error),
        ) from error

    return MissionResponse.model_validate(mission)


# HU-03
@router.get(
    "/missions/{mission_id}/availability",
    response_model=MissionAvailabilityResponse,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "La misión no tiene hora de inicio y de término."},
        503: {"description": "Grupo B o C no respondió."},
    },
    summary="Consultar si una misión puede reservarse, sin reservar nada",
)
def get_mission_availability(
    mission_id: int,
    service: AvailabilityServiceDEP,
) -> MissionAvailabilityResponse:
    """Pregunta a Grupo B y C qué hay libre para cada requisito; no reserva ni guarda."""
    try:
        return service.check(mission_id)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error


# HU-04
@router.post(
    "/missions/{mission_id}/reserve",
    response_model=list[AssignmentResponse],
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "No se pudo reservar todo; no se reservó nada."},
        503: {"description": "Grupo B o C no respondió; no se reservó nada."},
    },
    summary="Reservar todo o nada lo que le falta a una misión",
)
def reserve_mission(
    mission_id: int,
    service: ReservationServiceDEP,
) -> list[AssignmentResponse]:
    """Reserva en Grupo B y C lo que falta; si algo falla, libera lo reservado."""
    try:
        return service.reserve(mission_id)
    except DomainError as error:
        raise HTTPException(
            status_code=getattr(error, "status_code", status.HTTP_400_BAD_REQUEST),
            detail=str(error),
        ) from error


# HU-05
@router.post(
    "/missions/{mission_id}/prepare",
    response_model=MissionResponse,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "La misión no está PLANNED o le faltan requisitos por cubrir."},
    },
    summary="Pasar una misión a READY si tiene todos sus requisitos cubiertos",
)
def prepare_mission(
    mission_id: int,
    service: LifecycleServiceDEP,
) -> MissionResponse:
    """Pasa la misión de PLANNED a READY; si falta algo, indica qué."""
    try:
        mission = service.prepare(mission_id)
    except DomainError as error:
        raise HTTPException(
            status_code=getattr(error, "status_code", status.HTTP_400_BAD_REQUEST),
            detail=str(error),
        ) from error

    return MissionResponse.model_validate(mission)


# HU-06
@router.post(
    "/missions/{mission_id}/dispatch",
    response_model=MissionResponse,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {
            "description": "La misión no está READY, la emergencia ya no está ACTIVE o Grupo B "
            "o C rechazó una confirmación; no queda nada confirmado."
        },
        503: {"description": "Grupo A, B o C no responde; la misión sigue READY."},
    },
    summary="Despachar una misión READY confirmando sus reservas en Grupo B y C",
)
def dispatch_mission(mission_id: int, service: DispatchServiceDEP) -> MissionResponse:
    """Confirma en Grupo B y C lo reservado y deja la misión DISPATCHED; si algo falla, deshace."""
    try:
        mission = service.dispatch(mission_id)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return MissionResponse.model_validate(mission)


# HU-07
@router.post(
    "/missions/{mission_id}/cancel",
    response_model=MissionResponse,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "La misión ya está terminada."},
        422: {"description": "Falta el motivo para cancelar una misión DISPATCHED o IN_PROGRESS."},
        503: {"description": "Grupo B o C no responde al liberar; la misión queda como estaba."},
    },
    summary="Cancelar una misión y liberar sus asignaciones en Grupo B y C",
)
def cancel_mission(
    mission_id: int, service: ClosureServiceDEP, payload: MissionCancel | None = None
) -> MissionResponse:
    """Libera lo asignado y deja la misión CANCELLED; si ya salió a terreno, exige motivo."""
    try:
        mission = service.cancel(mission_id, payload.reason if payload else None)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return MissionResponse.model_validate(mission)


# HU-07
@router.post(
    "/missions/{mission_id}/start",
    response_model=MissionResponse,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "La misión no está DISPATCHED."},
    },
    summary="Iniciar una misión DISPATCHED",
)
def start_mission(mission_id: int, service: ClosureServiceDEP) -> MissionResponse:
    """Pasa la misión de DISPATCHED a IN_PROGRESS."""
    try:
        mission = service.start(mission_id)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return MissionResponse.model_validate(mission)


# HU-07
@router.post(
    "/missions/{mission_id}/complete",
    response_model=MissionResponse,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "La misión no está IN_PROGRESS."},
        503: {"description": "Grupo B o C no responde al liberar; la misión sigue IN_PROGRESS."},
    },
    summary="Completar una misión IN_PROGRESS y liberar sus asignaciones",
)
def complete_mission(mission_id: int, service: ClosureServiceDEP) -> MissionResponse:
    """Libera lo asignado en Grupo B y C y deja la misión COMPLETED."""
    try:
        mission = service.complete(mission_id)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return MissionResponse.model_validate(mission)


# HU-10
@router.patch(
    "/missions/{mission_id}/priority",
    response_model=MissionResponse,
    responses={
        404: {"description": "Misión no encontrada."},
        409: {"description": "La misión ya está terminada."},
    },
    summary="Cambiar la prioridad de una misión indicando el motivo",
)
def change_mission_priority(
    mission_id: int, payload: MissionPriorityUpdate, service: ReadjustmentServiceDEP
) -> MissionResponse:
    try:
        mission = service.change_priority(mission_id, payload.priority, payload.reason)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return MissionResponse.model_validate(mission)


# HU-10
@router.post(
    "/missions/{mission_id}/assignments/{kind}/{assignment_id}/release",
    response_model=MissionResponse,
    responses={
        404: {"description": "Misión o asignación no encontrada."},
        409: {"description": "El estado no permite liberar la asignación."},
        503: {"description": "Grupo B o C no responde."},
    },
    summary="Liberar una asignación de una misión PLANNED o READY",
)
def release_mission_assignment(
    mission_id: int, kind: AssignmentKind, assignment_id: int, service: ReadjustmentServiceDEP
) -> MissionResponse:
    try:
        mission = service.release_assignment(mission_id, kind, assignment_id)
    except DomainError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    return MissionResponse.model_validate(mission)
