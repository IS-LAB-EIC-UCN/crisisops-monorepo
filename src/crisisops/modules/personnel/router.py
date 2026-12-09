from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import (
    AssignmentCreate,
    AssignmentResponse,
    AvailableRespondersResponse,
    BrigadeValidationRequest,
    BrigadeValidationResponse,
    CertificationCreate,
    CertificationResponse,
    CertificationUpdate,
    EligibilityQuery,
    MobilizationDispatchRequest,  # tarea T10.1
    MobilizationDispatchResponse,  # tarea T10.1
    MobilizationNotificationResponse,
    MobilizationResponseCreate,
    ResponderOut,
)
from crisisops.modules.personnel.service import (
    MobilizationResponseConflictError,
    PersonnelNotFoundError,
    PersonnelService,
)

router = APIRouter(prefix="/personnel", tags=["Grupo C - Personal y brigadas"])

def get_personnel_service(db: Session = Depends(get_db)) -> PersonnelService:  # noqa: B008
    repository = PersonnelRepository(db)
    return PersonnelService(repository)

@router.get("/health")
def module_health() -> dict[str, str]:
    """Endpoint mínimo para verificar que el módulo quedó integrado."""
    return {"status": "ok", "module": "personnel"}

@router.post(
    "/responders/{responder_id}/assignments", 
    response_model=AssignmentResponse, 
    status_code=status.HTTP_201_CREATED
)
def create_responder_assignment(
    responder_id: int,
    assignment_in: AssignmentCreate,
    service: PersonnelService = Depends(get_personnel_service)  # noqa: B008
):    
    """Crea una nueva asignación validando que no se solape con las existentes."""
    try:
        return service.create_assignment(responder_id, assignment_in)
    except DomainError as e:
        # Retorna error 422 si hay solapamiento, cumpliendo el criterio de aceptación
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e
    except ValueError as e:
        # Retorna error 422 si la fecha de inicio es mayor o igual a la de fin
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from e

@router.post(
    "/responders/eligible",
    response_model=list[ResponderOut],
    status_code=status.HTTP_200_OK,
    summary="Buscar personal elegible por disponibilidad y competencias"
)
def find_eligible_responders(
    query: EligibilityQuery,
    service: PersonnelService = Depends(get_personnel_service)  # noqa: B008
):
    """
    Retorna la lista de brigadistas que cumplen con las competencias requeridas,
    tienen un turno que cubre el período, poseen certificación vigente y no 
    tienen asignaciones solapadas.
    """
    if query.start_time >= query.end_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, 
            detail="La fecha de inicio debe ser anterior a la fecha de fin"
        )
    
    # Se asume la firma implementada por Gabriel en T2.4
    responders = service.get_eligible_responders(
        required_skills=query.required_skills,
        start_time=query.start_time,
        end_time=query.end_time
    )
    
    return responders

@router.get(
    "/responders/available",
    response_model=AvailableRespondersResponse,
    status_code=status.HTTP_200_OK,
    summary="Filtrar personal de turno y disponible",
    description=(
        "Retorna el conteo y listado de brigadistas que tienen disponibilidad "
        "activa y un turno vigente de forma simultánea."
    ),
)
def get_available_responders(
    moment: Annotated[
        datetime | None,
        Query(
            description=(
                "Fecha y hora de consulta en formato ISO 8601 (por defecto: hora actual UTC)"
            )
        ),
    ] = None,
    service: PersonnelService = Depends(get_personnel_service),  # noqa: B008
) -> AvailableRespondersResponse:
    responders = service.filter_available_on_shift(moment=moment)
    return AvailableRespondersResponse(
        count=len(responders),
        responders=[ResponderOut.model_validate(r) for r in responders],
    )


@router.post(
    "/brigades/validate",
    response_model=BrigadeValidationResponse,
    status_code=status.HTTP_200_OK,
    summary="Validar cobertura de competencias de una brigada"
)
def validate_brigade(
    request: BrigadeValidationRequest,
    service: PersonnelService = Depends(get_personnel_service) # noqa: B008
):
    # Llama a la lógica de verificación implementada por Gabriel (T3.2)
    missing_skills = service.validate_brigade_coverage(
        responder_ids=request.responder_ids,
        required_skills=request.required_skills
    )

    is_valid = len(missing_skills) == 0
    response_data = BrigadeValidationResponse(
        is_valid=is_valid,
        missing_skills=missing_skills
    )

    # Criterio: Dada una brigada incompleta, retorna HTTP 422 con el detalle
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=response_data.model_dump()
        )

    return response_data


@router.get(
    "/responders/{responder_id}/certifications",
    response_model=list[CertificationResponse],
    summary="Listar certificaciones de un brigadista"
)
def list_responder_certifications(
    responder_id: int,
    service: PersonnelService = Depends(get_personnel_service), # noqa: B008
):
    try:
        return service.list_certifications(responder_id)

    except PersonnelNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e

@router.post(
    "/responders/{responder_id}/certifications",
    response_model=CertificationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una certificación"
)
def create_responder_certification(
    responder_id: int,
    certification_in: CertificationCreate,
    service: PersonnelService = Depends(get_personnel_service),  # noqa: B008
):
    try:
        return service.create_certification(
            responder_id,
            certification_in
        )

    except PersonnelNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e

    except DomainError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        ) from e

@router.put(
    "/responders/{responder_id}/certifications/{certification_id}",
    response_model=CertificationResponse,
    summary="Actualizar la vigencia de una certificación"
)
def update_responder_certification(
    responder_id: int,
    certification_id: int,
    certification_in: CertificationUpdate,
    service: PersonnelService = Depends(get_personnel_service),  # noqa: B008
):
    try:
        return service.update_certification(
            responder_id,
            certification_id,
            certification_in
        )

    except PersonnelNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e


@router.patch(
    "/responders/{responder_id}/notifications/{notification_id}/response",
    response_model=MobilizationNotificationResponse,
    summary="Confirmar o rechazar una alerta de movilización",
)
def respond_to_mobilization(
    responder_id: int,
    notification_id: int,
    data: MobilizationResponseCreate,
    service: PersonnelService = Depends(get_personnel_service),  # noqa: B008
):
    try:
        return service.respond_to_mobilization(
            responder_id,
            notification_id,
            data
        )

    except PersonnelNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e

    except MobilizationResponseConflictError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e)
        ) from e

@router.get(
    "/missions/{mission_id}/notifications",
    response_model=list[MobilizationNotificationResponse],
    summary="Consultar las respuestas de movilización de una misión",
)
def list_mobilization_notifications(
    mission_id: int,
    service: PersonnelService = Depends(get_personnel_service),  # noqa: B008
):
    return service.list_mobilization_notifications(mission_id)

# tarea T10.1
@router.post(
    "/missions/{mission_id}/notifications",
    response_model=MobilizationDispatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar alertas simultáneas de movilización a los miembros de una brigada",
)
def dispatch_mobilization_notifications(
    mission_id: int,
    data: MobilizationDispatchRequest,
    service: PersonnelService = Depends(get_personnel_service),  # noqa: B008
):
    try:
        return service.dispatch_mobilization_notifications(mission_id, data)
    except PersonnelNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e
    except MobilizationResponseConflictError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from e
    except DomainError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        ) from e