from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.core.exceptions import DomainError
from crisisops.modules.resources.integrations import validar_certificacion_en_grupo_c
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import (
    ENTERO_MAXIMO_BD,
    CambioEstadoOut,
    ImplementoOut,
    LiberacionIn,
    RecursoIn,
    ReservaRecursoIn,
    ReservaRecursoOut,
    ResourceDetailOut,
    ResourceStatus,
    ResourceType,
    ValidacionCertificacionIn,
    ValidacionCertificacionOut,
    VehiculoOut,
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


def _error_http(error: DomainError) -> HTTPException:
    # Los DomainError genéricos de core no traen status_code; esos se responden con 400.
    codigo = getattr(error, "status_code", status.HTTP_400_BAD_REQUEST)
    return HTTPException(status_code=codigo, detail=str(error))


@router.get("/health")
def module_health() -> dict[str, str]:
    """Endpoint mínimo para verificar que el módulo quedó integrado."""
    return {"status": "ok", "module": "resources"}


# GET /resources
@router.get(
    "",
    response_model=list[ResourceDetailOut],
    status_code=status.HTTP_200_OK,
    summary="Listar recursos registrados, con filtro opcional por estado",
)
def get_recursos(
    service: ServiceDEP,
    estado: Annotated[
        ResourceStatus | None,
        Query(description="Filtrar por estado del recurso (ej. DEPLOYED, DISPONIBLE)"),
    ] = None,
) -> list[ResourceDetailOut]:
    return service.listar_recursos(estado=estado)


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


# GET /resources/tipos
@router.get(
    "/tipos",
    response_model=list[ResourceType],
    status_code=status.HTTP_200_OK,
    summary="Listar los tipos de recurso registrados en el sistema",
    description=(
        "Devuelve la lista sin repetidos de los tipos de recurso (`IMPLEMENTO`, `VEHICULO`) "
        "que tienen al menos un recurso registrado. Si no hay recursos, retorna una lista vacía."
    ),
)
def get_tipos_recursos(service: ServiceDEP) -> list[ResourceType]:
    return service.listar_tipos_registrados()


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
    id: Annotated[int, Path(ge=1, le=ENTERO_MAXIMO_BD)],
) -> ResourceDetailOut:
    try:
        return service.obtener_recurso_por_id(id_recurso=id)
    except DomainError as error:
        raise _error_http(error) from error


# POST /resources
@router.post(
    "",
    response_model=ImplementoOut | VehiculoOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"description": "Estado inicial no permitido para un recurso nuevo"},
        409: {"description": "Ya existe un vehículo con esa patente"},
    },
    summary="Registrar un nuevo recurso (implemento o vehículo) con su ficha",
)
def registrar_recurso(datos: RecursoIn, service: ServiceDEP) -> ImplementoOut | VehiculoOut:
    try:
        return service.registrar_recurso(datos)
    except DomainError as error:
        raise _error_http(error) from error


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
        raise _error_http(error) from error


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


# POST /resources/{id}/desplegar
@router.post(
    "/{id}/desplegar",
    response_model=CambioEstadoOut,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Recurso no encontrado"},
        409: {"description": "El recurso no está reservado"},
    },
    summary="Desplegar un recurso reservado",
)
def desplegar_recurso(
    service: ServiceDEP,
    id: Annotated[int, Path(ge=1, le=ENTERO_MAXIMO_BD)],
) -> CambioEstadoOut:
    try:
        return service.desplegar(id)
    except DomainError as error:
        raise _error_http(error) from error


# POST /resources/{id}/liberar
@router.post(
    "/{id}/liberar",
    response_model=CambioEstadoOut,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Recurso no encontrado"},
        409: {"description": "El recurso no está reservado ni desplegado"},
    },
    summary="Liberar un recurso reservado o desplegado",
)
def liberar_recurso(
    service: ServiceDEP,
    id: Annotated[int, Path(ge=1, le=ENTERO_MAXIMO_BD)],
    datos: LiberacionIn | None = None,
) -> CambioEstadoOut:
    requiere_mantenimiento = datos.requiereMantenimiento if datos else False
    try:
        return service.liberar(id, requiere_mantenimiento)
    except DomainError as error:
        raise _error_http(error) from error


# POST /resources/{id}/mantenimiento
@router.post(
    "/{id}/mantenimiento",
    response_model=CambioEstadoOut,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Recurso no encontrado"},
        409: {"description": "El recurso no está disponible"},
    },
    summary="Enviar un recurso a mantenimiento",
)
def enviar_a_mantenimiento(
    service: ServiceDEP,
    id: Annotated[int, Path(ge=1, le=ENTERO_MAXIMO_BD)],
) -> CambioEstadoOut:
    try:
        return service.enviar_a_mantenimiento(id)
    except DomainError as error:
        raise _error_http(error) from error


# POST /resources/{id}/retorno-servicio
@router.post(
    "/{id}/retorno-servicio",
    response_model=CambioEstadoOut,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Recurso no encontrado"},
        409: {"description": "El recurso no está en mantenimiento"},
    },
    summary="Retornar un recurso de mantenimiento a servicio",
)
def retornar_a_servicio(
    service: ServiceDEP,
    id: Annotated[int, Path(ge=1, le=ENTERO_MAXIMO_BD)],
) -> CambioEstadoOut:
    try:
        return service.retornar_a_servicio(id)
    except DomainError as error:
        raise _error_http(error) from error
