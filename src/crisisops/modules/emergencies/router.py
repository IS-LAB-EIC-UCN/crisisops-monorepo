from collections.abc import Callable, Coroutine
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.modules.emergencies.actor import CurrentUser, get_current_user
from crisisops.modules.emergencies.enums import AuditAction
from crisisops.modules.emergencies.exceptions import DomainError, EmergencyValidationError
from crisisops.modules.emergencies.schemas import (
    AffectedZoneCreate,
    AffectedZoneRead,
    AuditLogRead,
    EmergencyCreate,
    EmergencyOverview,
    EmergencyRead,
    EmergencyUpdate,
    HistoryEntry,
    ValidationDecision,
)
from crisisops.modules.emergencies.service import EmergenciesService


class DomainErrorRoute(APIRoute):
    """Convierte los errores de dominio del módulo en respuestas HTTP controladas."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_handler = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original_handler(request)
            except DomainError as error:
                content: dict[str, Any] = {"error": error.code, "message": error.message}
                if isinstance(error, EmergencyValidationError):
                    content["errors"] = error.errors
                return JSONResponse(status_code=error.http_status, content=content)

        return handler


router = APIRouter(
    prefix="/emergencies",
    tags=["Grupo A - Emergencias y evaluación"],
    route_class=DomainErrorRoute,
)

@router.get("/panel", response_class=FileResponse, include_in_schema=False)
def emergency_panel() -> FileResponse:
    """entrega el HTML del panel para abrirlo desde la API
    asi la pantalla puede consultar las emergencias usando la misma dirección
    del servidor sin necesitar permisos adicionales de conexión
    """
    return FileResponse(Path(__file__).with_name("frontend(temporal)"), media_type="text/html")

@router.get("/health")
def module_health() -> dict[str, str]:
    """Endpoint mínimo para verificar que el módulo quedó integrado."""
    return {"status": "ok", "module": "emergencies"}


@router.get(
    "/{emergency_id}/fields",
    status_code=status.HTTP_200_OK,
    summary = "Consultar si una emergencia esta completa para su posterior validación",
    description = (
        "Revisa los campos obligatorios de una emergencia"
        "e informa cuáles están incompletos o inválidos."
        "No modifica el estado de la emergencia."
    ),

)

def check_emergency_completeness_validation(
    emergency_id: int,
    db: Annotated[Session, Depends(get_db)]
) -> dict:
    return EmergenciesService(db).check_emergency_completeness(emergency_id)

@router.post(
    "/{emergency_id}/validate",
    response_model = EmergencyRead,
    status_code = status.HTTP_200_OK,
    summary = "Validar o rechazar una emergencia",
    description= ("approved=True valida el reporte (reported -> validated)"
                  "approved=False lo rechaza (reported -> rejected) y exige un motivo  reason"
                  "requiere un rol correcto para realizar operación"),
)

def validate_emergency(
    emergency_id: int,
    payload: ValidationDecision, 
    #ValidationDecision contiene la decisión si se aprueba o rechaza la validación y el motivo. 
    db: Annotated[Session, Depends(get_db)], #Llamamos a la función db en database.py, 
    #depends toma lo que se le pase y lo inyecta como parámetro
    #Acá puede ir otro parámetro como User que use depends y se le pasa una función que verifique 
    #si el usuario actual pertenece a los roles en _OPERATOR_UP
    user: Annotated[CurrentUser, Depends(get_current_user)],
    #user sale de las cabeceras X-Actor y X-Actor-Role
) -> EmergencyRead: 
    #Esto indica que se devuelve una  clase EmergencyRead en schemas.py 
    #que hereda de BaseModel de pydantic
    emergency = EmergenciesService(db).validate_emergency(emergency_id, payload, user) 
    return EmergencyRead.model_validate(emergency) #se valida


@router.patch(
    "/{emergency_id}",
    response_model=EmergencyRead,
    status_code=status.HTTP_200_OK,
    summary="Actualizar un reporte de emergencia",
    description=(
        "Permite modificar los campos de una emergencia "
        "que se encuentre en estado REPORTED."
    ),
)
def update_emergency(
    emergency_id: int,
    payload: EmergencyUpdate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> EmergencyRead:
    service = EmergenciesService(db)

    emergency = service.update_emergency(
        emergency_id,
        payload,
        user,
    )

    return EmergencyRead.model_validate(emergency)

@router.post(
    "",
    response_model = EmergencyRead,
    status_code = status.HTTP_201_CREATED,
    summary="Crear una emegencia",
    description="Se crea una emergencia, se envía la información y "
                "se valida a travez de EmergencyCreate con pydance"
)

def create_emegency(
    payload : EmergencyCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> EmergencyRead:

    emergency = EmergenciesService(db).create_emergency(payload, user)

    return EmergencyRead.model_validate(emergency)


@router.get(
    "/{emergency_id}",
    response_model=EmergencyRead,
    status_code=status.HTTP_200_OK,
    summary="Consultar una emergencia (estado y nivel de severidad)",
    description = (
        "Devuelve los datos vigentes de la emergencia "
        ", incluidos su estado (status) y su nivel de "
        "severidad (severity, nulo si aun no se ha asignado)"       
    ),
)

def get_emergency(
    emergency_id : int,
    db: Annotated[Session, Depends(get_db)]
) -> EmergencyRead:
    emergency = EmergenciesService(db).get_or_raise(emergency_id)
    return EmergencyRead.model_validate(emergency)

@router.get(
    "/{emergency_id}/audit",
    response_model=list[AuditLogRead],
    status_code=status.HTTP_200_OK,
    summary="Consultar la trazabilidad de una emergencia",
    description=(
        "Lista, en orden cronológico, quién realizó cada modificación (actor y rol), "
        "cuando"
        "(occurred_at) y qué la información cambió"
    ),
)
def get_emergency_audit(
    emergency_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> list[AuditLogRead]:
    logs = EmergenciesService(db).get_audit_trail(emergency_id, user)
    return [AuditLogRead.model_validate(log) for log in logs]

@router.get(
    "/{emergency_id}/history",
    response_model=list[HistoryEntry],
    status_code=status.HTTP_200_OK,
    summary="Consultar el historial de evolución de una emergencia",
    description=(
        "Devuelve en orden cronológico la secuencia de eventos de la emergencia, "
        "con su estado y severidad tras cada evento. Permite filtrar por tipo de "
        "evento (action) y por rango de fechas (date_from, date_to). "
    ),
)

def get_emergency_history(
    emergency_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
    action: AuditAction | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> list[HistoryEntry]:
    return EmergenciesService(db).get_history(emergency_id, user, action, date_from,
    date_to)


@router.get(
    "/{emergency_id}/overview",
    response_model=EmergencyOverview,
    status_code=status.HTTP_200_OK,
    summary="Consultar antecedentes actuales e históricos de una emergencia",
    description=(
        "Devuelve en una sola consulta los datos actuales de la emergencia, "
        "la comparación entre sus valores iniciales y vigentes, y el historial "
        "cronológico sin perder registros previos. Permite filtrar el historial "
        "por tipo de evento (action) y rango de fechas (date_from, date_to)."
    ),
)
def get_emergency_overview(
    emergency_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
    action: AuditAction | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> EmergencyOverview:
    return EmergenciesService(db).get_overview(
        emergency_id,
        user,
        action,
        date_from,
        date_to,
    )


@router.post(
    "/{emergency_id}/zones",
    response_model=AffectedZoneRead,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una zona afectada en una emergencia",
    description=(
        "Asocia una zona afectada a una emergencia activa o en evaluación, "
        "evita duplicados por nombre en la misma emergencia y registra auditoría."
    ),
)
def add_affected_zone(
    emergency_id: int,
    payload: AffectedZoneCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AffectedZoneRead:
    zone = EmergenciesService(db).add_affected_zone(emergency_id, payload, user)
    return AffectedZoneRead.model_validate(zone)


@router.get(
    "/{emergency_id}/zones",
    response_model=list[AffectedZoneRead],
    status_code=status.HTTP_200_OK,
    summary="Consultar las zonas afectadas de una emergencia",
    description="Lista en orden cronológico todas las zonas afectadas registradas.",
)
def list_affected_zones(
    emergency_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> list[AffectedZoneRead]:
    zones = EmergenciesService(db).list_affected_zones(emergency_id)
    return [AffectedZoneRead.model_validate(zone) for zone in zones]
