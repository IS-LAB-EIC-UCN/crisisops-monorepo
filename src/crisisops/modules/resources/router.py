from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.core.exceptions import DomainError
from crisisops.modules.resources.integrations import validar_certificacion_en_grupo_c
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import (
    ImplementoIn,
    ImplementoOut,
    ReservaRecursoIn,
    ReservaRecursoOut,
    ResourceDetailOut,
    ResourceType,
    ValidacionCertificacionIn,
    ValidacionCertificacionOut,
)
from crisisops.modules.resources.service import ResourcesService

router = APIRouter(prefix="/resources", tags=["Grupo B - Recursos y equipamiento"])


def obtener_servicio_recursos(db: Annotated[Session, Depends(get_db)]) -> ResourcesService:
    repository = ResourcesRepository(db)
    return ResourcesService(
        repository,
        validador_personal=partial(validar_certificacion_en_grupo_c, db),
    )


ServiceDEP = Annotated[ResourcesService, Depends(obtener_servicio_recursos)]


@router.get("/health")
def module_health() -> dict[str, str]:
    """Endpoint mínimo para verificar que el módulo quedó integrado."""
    return {"status": "ok", "module": "resources"}


# GET /resources/disponibles
@router.get(
    "/disponibles",
    response_model=list[ResourceDetailOut],
    status_code=status.HTTP_200_OK,
    summary="Listar todos los recursos disponibles en el momento",
)
def get_recursos_disponibles(
    service: ServiceDEP,
    tipo: Annotated[
        ResourceType | None,
        Query(description="Filtrar por tipo (VEHICULO, IMPLEMENTO)"),
    ] = None,
    capacidad: Annotated[
        int | None,
        Query(ge=1, description="Capacidad humana mínima"),
    ] = None,
) -> list[ResourceDetailOut]:
    return service.listar_recursos_disponibles(tipo=tipo, capacidad_min=capacidad)


# GET /resources/{id}
@router.get(
    "/{id}",
    response_model=ResourceDetailOut,
    status_code=status.HTTP_200_OK,
    responses={404: {"description": "Recurso no encontrado"}},
    summary="Listar toda la información de un recurso en específico",
)
def get_recurso_por_id(
    service: ServiceDEP,
    id: int,
) -> ResourceDetailOut:
    return service.obtener_recurso_por_id(id_recurso=id)


# POST /resources
@router.post(
    "",
    response_model=ImplementoOut,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"description": "Estado inicial inválido"}},
    summary="Registrar un nuevo recurso con su ficha",
)
def registrar_recurso(datos: ImplementoIn, service: ServiceDEP) -> ImplementoOut:
    try:
        return service.registrar_implemento(datos)
    except DomainError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
        ) from error


# POST /resources/validacion
@router.post(
    "/validacion",
    response_model=ValidacionCertificacionOut,
    status_code=status.HTTP_200_OK,
    responses={400: {"description": "Operador sin certificación válida"}},
    summary="Validar si un operador cuenta con certificación vigente para una habilidad",
)
def validar_certificacion(
    datos: ValidacionCertificacionIn,
    service: ServiceDEP,
) -> ValidacionCertificacionOut:
    try:
        return service.validar_certificacion_operador(datos)
    except DomainError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

# POST /resources/{id}/reservar
@router.post(
    "/{id}/reservar",
    response_model=ReservaRecursoOut,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Recurso no encontrado"},
        409: {"description": "El recurso no está disponible o ya fue reservado"},
    },
    summary="Reservar un recurso disponible de forma exclusiva",
)
def reservar_recurso(
    id: int,
    service: ServiceDEP,
    datos: ReservaRecursoIn | None = None,
) -> ReservaRecursoOut:
    return service.reservar_recurso(id_recurso=id)
