from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.modules.evacuation.exceptions import (
    AdmisionNoEncontrada,
    OcupacionInconsistente,
    OrdenEvacuacionNoActiva,
    OrdenEvacuacionNoEncontrada,
    RefugioNoEncontrado,
    RefugioNoHabilitado,
    RefugioSinCupos,
    SalidaYaRegistrada,
)
from crisisops.modules.evacuation.models import EvacuationStatus
from crisisops.modules.evacuation.notifications import BandejaInterna, CanalNotificacion
from crisisops.modules.evacuation.repository import (
    AdmisionRepository,
    EstadoRefugioRepository,
    InstruccionesRepository,
    SalidaRepository,
    SituacionRepository,
)
from crisisops.modules.evacuation.schemas import (
    AdmisionIn,
    AdmisionOut,
    EstadoRefugioIn,
    EstadoRefugioOut,
    EvacuationOut,
    InstruccionIn,
    InstruccionOut,
    SalidaIn,
    SalidaOut,
    SituacionRefugioOut,
)
from crisisops.modules.evacuation.service import (
    AdmisionService,
    EstadoRefugioService,
    InstruccionesService,
    SalidaService,
    SituacionService,
)

router = APIRouter(prefix="/evacuation", tags=["Grupo E - Evacuación, refugios y alertas"])


def get_situacion_service(
    db: Annotated[Session, Depends(get_db)],
) -> SituacionService:
    repository = SituacionRepository(db)
    return SituacionService(repository)


@router.get("/evacuations", response_model=list[EvacuationOut])
def consultar_evacuaciones_vigentes(
    service: Annotated[SituacionService, Depends(get_situacion_service)],
    status: Annotated[
        EvacuationStatus,
        Query(description="Estado de la evacuación a consultar (ej. ACTIVE)"),
    ] = EvacuationStatus.ACTIVE,
) -> list[EvacuationOut]:
    """
    Contrato principal del Ticket Clase 15:
    GET /evacuations?status=ACTIVE
    """
    ordenes = service.listar_evacuaciones_vigentes(filtro_status=status)
    return [EvacuationOut.model_validate(o) for o in ordenes]


@router.get(
    "/refugios/{refugio_id}/situacion",
    response_model=SituacionRefugioOut,
)
def obtener_situacion_refugio(
    refugio_id: Annotated[int, Path(gt=0, description="ID del refugio")],
    service: Annotated[SituacionService, Depends(get_situacion_service)],
) -> SituacionRefugioOut:
    """
    Endpoint del recorrido descrito en el diagrama de la Clase 15:
    GET /refugios/{refugio_id}/situacion
    """
    return service.obtener_vigente(refugio_id=refugio_id)

@router.get("/health", tags=["Health"])
def health_check() -> dict:
    return {"status": "ok"}


def get_salida_service(db: Annotated[Session, Depends(get_db)]) -> SalidaService:
    return SalidaService(SalidaRepository(db))


def get_admision_service(db: Annotated[Session, Depends(get_db)]) -> AdmisionService:
    return AdmisionService(AdmisionRepository(db))


def get_estado_refugio_service(db: Annotated[Session, Depends(get_db)]) -> EstadoRefugioService:
    return EstadoRefugioService(EstadoRefugioRepository(db))


@router.post(
    "/shelters/{refugio_id}/admissions",
    response_model=AdmisionOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "Refugio no encontrado"},
        409: {"description": "El refugio no está habilitado o no tiene cupos suficientes"},
    },
    summary="Registrar el ingreso de una persona o grupo",
)
def registrar_admision(
    refugio_id: Annotated[int, Path(gt=0, description="ID del refugio")],
    datos: AdmisionIn,
    service: Annotated[AdmisionService, Depends(get_admision_service)],
) -> AdmisionOut:
    try:
        return service.registrar_admision(
            refugio_id=refugio_id,
            codigo_evacuado=datos.evacuee_code,
            personas=datos.people_count,
        )
    except RefugioNoEncontrado as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (RefugioNoHabilitado, RefugioSinCupos) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post(
    "/shelters/{refugio_id}/departures",
    response_model=SalidaOut,
    status_code=status.HTTP_200_OK,
    summary="Registrar la salida de una persona o grupo (Historia 3)",
    responses={
        404: {"description": "Refugio o admisión no encontrados"},
        409: {"description": "La salida ya fue registrada o la ocupación es inconsistente"},
    },
)
def registrar_salida(
    refugio_id: Annotated[int, Path(gt=0, description="ID del refugio")],
    datos: SalidaIn,
    service: Annotated[SalidaService, Depends(get_salida_service)],
) -> SalidaOut:
    """
    POST /shelters/{id}/departures.
    Libera inmediatamente los cupos de la admisión indicada.
    """
    try:
        return service.registrar_salida(refugio_id=refugio_id, admision_id=datos.admission_id)
    except (RefugioNoEncontrado, AdmisionNoEncontrada) as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (SalidaYaRegistrada, OcupacionInconsistente) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.patch(
    "/shelters/{refugio_id}/status",
    response_model=EstadoRefugioOut,
    status_code=status.HTTP_200_OK,
    summary="Habilitar o deshabilitar las admisiones de un refugio (Historia 1)",
    responses={404: {"description": "Refugio no encontrado"}},
)
def cambiar_estado_refugio(
    refugio_id: Annotated[int, Path(gt=0, description="ID del refugio")],
    datos: EstadoRefugioIn,
    service: Annotated[EstadoRefugioService, Depends(get_estado_refugio_service)],
) -> EstadoRefugioOut:
    try:
        return service.cambiar_estado(refugio_id=refugio_id, nuevo_estado=datos.status)
    except RefugioNoEncontrado as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error


def get_canal_notificacion() -> CanalNotificacion:
    return BandejaInterna()


def get_instrucciones_service(
    db: Annotated[Session, Depends(get_db)],
    canal: Annotated[CanalNotificacion, Depends(get_canal_notificacion)],
) -> InstruccionesService:
    return InstruccionesService(InstruccionesRepository(db), canal)


@router.post(
    "/evacuations/{orden_id}/instructions",
    response_model=InstruccionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar instrucciones de evacuación para los civiles",
    responses={
        404: {"description": "Orden de evacuación no encontrada"},
        409: {"description": "La orden de evacuación no está ACTIVE"},
    },
)
def registrar_instrucciones(
    orden_id: Annotated[int, Path(gt=0, description="ID de la orden de evacuación")],
    datos: InstruccionIn,
    service: Annotated[InstruccionesService, Depends(get_instrucciones_service)],
) -> InstruccionOut:
    try:
        return service.registrar_instrucciones(orden_id=orden_id, mensaje=datos.mensaje)
    except OrdenEvacuacionNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except OrdenEvacuacionNoActiva as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.get(
    "/evacuations/{orden_id}/instructions",
    response_model=list[InstruccionOut],
    status_code=status.HTTP_200_OK,
    summary="Consultar las instrucciones de una orden de evacuación",
    responses={404: {"description": "Orden de evacuación no encontrada"}},
)
def consultar_instrucciones(
    orden_id: Annotated[int, Path(gt=0, description="ID de la orden de evacuación")],
    service: Annotated[InstruccionesService, Depends(get_instrucciones_service)],
) -> list[InstruccionOut]:
    try:
        return service.listar_instrucciones(orden_id=orden_id)
    except OrdenEvacuacionNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
