from collections.abc import Callable
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.modules.evacuation.exceptions import (
    AdmisionNoEncontrada,
    AlertaAllClearOrdenActiva,
    AlertaNoEncontrada,
    CapacidadInferiorOcupacion,
    EmergenciaNoCompatible,
    EvacueeAlreadyAdmitted,
    EvacueeAlreadyAssigned,
    EvacueeAlreadyExists,
    EvacueeNotFound,
    FamilyGroupAlreadyExists,
    FamilyGroupNotFound,
    GrupoANoDisponible,
    OcupacionInconsistente,
    OperacionDeOtraEmergencia,
    OperacionesNoDisponible,
    OperacionNoEncontrada,
    OrdenEvacuacionNoActiva,
    OrdenEvacuacionNoEditable,
    OrdenEvacuacionNoEncontrada,
    OrdenYaTieneMision,
    ReasignacionMismoRefugio,
    RefugioNoEncontrado,
    RefugioNoHabilitado,
    RefugioSinCupos,
    RolNoAutorizado,
    SalidaYaRegistrada,
    TransicionNoPermitida,
    ZonaNoAfectada,
)
from crisisops.modules.evacuation.integrations import (
    CurrentUser,
    crear_mision_evacuacion,
    get_affected_zones_from_group_a,
    get_current_user,
    obtener_emergencia_de_operacion,
    obtener_estado_emergencia,
)
from crisisops.modules.evacuation.models import EvacuationStatus
from crisisops.modules.evacuation.notifications import BandejaInterna, CanalNotificacion
from crisisops.modules.evacuation.repository import (
    AdmisionRepository,
    AlertRepository,
    AuditRepository,
    EstadoRefugioRepository,
    EvacuationZoneRepository,
    EvacueeRepository,
    InstruccionesRepository,
    OrdenEvacuacionRepository,
    ReasignacionRepository,
    SalidaRepository,
    ShelterRepository,
    SituacionRepository,
)
from crisisops.modules.evacuation.schemas import (
    AdmisionIn,
    AdmisionOut,
    AlertIn,
    AlertOut,
    AuditLogRead,
    EstadoRefugioIn,
    EstadoRefugioOut,
    EvacuationIn,
    EvacuationOrderDetailOut,
    EvacuationOut,
    EvacuationZonesIn,
    EvacueeCreate,
    EvacueeFamilyGroupAssign,
    EvacueeOut,
    FamilyGroupCreate,
    FamilyGroupOut,
    InstruccionIn,
    InstruccionOut,
    MisionEvacuacionIn,
    MisionEvacuacionOut,
    ReasignacionIn,
    ReasignacionOut,
    RefugioDisponibleOut,
    SalidaIn,
    SalidaOut,
    ShelterCapacityUpdateIn,
    ShelterCreateIn,
    ShelterOut,
    SituacionRefugioOut,
)
from crisisops.modules.evacuation.service import (
    AdmisionService,
    AlertService,
    AuditService,
    EstadoRefugioService,
    EvacuationZoneService,
    EvacueeService,
    InstruccionesService,
    MisionEvacuacionService,
    OrdenEvacuacionService,
    ReasignacionService,
    SalidaService,
    ShelterService,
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


def get_audit_service(db: Annotated[Session, Depends(get_db)]) -> AuditService:
    return AuditService(AuditRepository(db))


AuditServiceDEP = Annotated[AuditService, Depends(get_audit_service)]


def get_salida_service(
    db: Annotated[Session, Depends(get_db)],
    auditoria: AuditServiceDEP,
) -> SalidaService:
    return SalidaService(SalidaRepository(db), auditoria)


def get_admision_service(
    db: Annotated[Session, Depends(get_db)],
    auditoria: AuditServiceDEP,
) -> AdmisionService:
    return AdmisionService(AdmisionRepository(db), auditoria)


def get_estado_refugio_service(
    db: Annotated[Session, Depends(get_db)],
    auditoria: AuditServiceDEP,
) -> EstadoRefugioService:
    return EstadoRefugioService(EstadoRefugioRepository(db), auditoria)


def get_affected_zones_provider(
    db: Annotated[Session, Depends(get_db)],
) -> Callable[[str], set[str]]:
    return lambda emergency_id: get_affected_zones_from_group_a(db, emergency_id)


def get_evacuation_zone_service(
    db: Annotated[Session, Depends(get_db)],
    affected_zones_provider: Annotated[
        Callable[[str], set[str]], Depends(get_affected_zones_provider)
    ],
) -> EvacuationZoneService:
    return EvacuationZoneService(
        repository=EvacuationZoneRepository(db),
        get_affected_zones=affected_zones_provider,
    )


def get_alert_service(db: Annotated[Session, Depends(get_db)]) -> AlertService:
    return AlertService(AlertRepository(db))


@router.post(
    "/shelters/{refugio_id}/admissions",
    response_model=AdmisionOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "Refugio no encontrado o evacuado no registrado"},
        409: {
            "description": (
                "El evacuado ya tiene una admisión activa, o el refugio no está "
                "habilitado o no tiene cupos suficientes"
            )
        },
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
    except (RefugioNoEncontrado, EvacueeNotFound) as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (EvacueeAlreadyAdmitted, RefugioNoHabilitado, RefugioSinCupos) as error:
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


@router.post(
    "/evacuations/{orden_id}/zones",
    response_model=EvacuationOrderDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Asociar zonas evacuadas a una orden de evacuación (HU-05)",
    responses={
        404: {"description": "Orden de evacuación no encontrada"},
        409: {
            "description": (
                "La orden está cerrada (LIFTED/CANCELLED) o alguna zona no está entre las "
                "zonas afectadas de la emergencia según el Grupo A"
            )
        },
        503: {"description": "Servicio de zonas afectadas (Grupo A) no disponible"},
    },
)
def asociar_zonas_evacuacion(
    orden_id: Annotated[int, Path(gt=0, description="ID de la orden de evacuación")],
    datos: EvacuationZonesIn,
    service: Annotated[EvacuationZoneService, Depends(get_evacuation_zone_service)],
) -> EvacuationOrderDetailOut:
    try:
        return service.asociar_zonas(orden_id=orden_id, zonas=datos.zones)
    except OrdenEvacuacionNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (OrdenEvacuacionNoEditable, ZonaNoAfectada) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except GrupoANoDisponible as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error


@router.get(
    "/evacuations/{orden_id}",
    response_model=EvacuationOrderDetailOut,
    status_code=status.HTTP_200_OK,
    summary="Consultar una orden de evacuación y sus zonas asociadas (HU-05)",
    responses={404: {"description": "Orden de evacuación no encontrada"}},
)
def obtener_orden_evacuacion(
    orden_id: Annotated[int, Path(gt=0, description="ID de la orden de evacuación")],
    service: Annotated[EvacuationZoneService, Depends(get_evacuation_zone_service)],
) -> EvacuationOrderDetailOut:
    try:
        return service.obtener_orden(orden_id=orden_id)
    except OrdenEvacuacionNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error


@router.post(
    "/alerts",
    response_model=AlertOut,
    status_code=status.HTTP_201_CREATED,
    summary="Emitir una alerta simulada asociada a una orden de evacuación (HU-12)",
    responses={
        404: {"description": "Orden de evacuación no encontrada"},
        409: {"description": "No se puede emitir ALL_CLEAR mientras la orden siga ACTIVE"},
    },
)
def emitir_alerta_simulada(
    datos: AlertIn,
    service: Annotated[AlertService, Depends(get_alert_service)],
) -> AlertOut:
    try:
        return service.emitir_alerta(
            orden_id=datos.evacuation_order_id,
            tipo=datos.alert_type,
            audiencia=datos.audience,
            mensaje=datos.message,
        )
    except OrdenEvacuacionNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except AlertaAllClearOrdenActiva as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.get(
    "/alerts/{alerta_id}",
    response_model=AlertOut,
    status_code=status.HTTP_200_OK,
    summary="Consultar una alerta simulada por ID (HU-12)",
    responses={404: {"description": "Alerta no encontrada"}},
)
def obtener_alerta_simulada(
    alerta_id: Annotated[int, Path(gt=0, description="ID de la alerta")],
    service: Annotated[AlertService, Depends(get_alert_service)],
) -> AlertOut:
    try:
        return service.obtener_alerta(alerta_id=alerta_id)
    except AlertaNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error


def get_reasignacion_service(
    db: Annotated[Session, Depends(get_db)],
    auditoria: AuditServiceDEP,
) -> ReasignacionService:
    return ReasignacionService(ReasignacionRepository(db), auditoria)


@router.get(
    "/shelters/available",
    response_model=list[RefugioDisponibleOut],
    status_code=status.HTTP_200_OK,
    summary="Consultar refugios con cupos para una cantidad de personas",
)
def listar_refugios_disponibles(
    service: Annotated[ReasignacionService, Depends(get_reasignacion_service)],
    personas: Annotated[
        int, Query(ge=1, description="Cantidad de personas que se necesita ubicar")
    ] = 1,
) -> list[RefugioDisponibleOut]:
    return service.listar_disponibles(personas=personas)


@router.post(
    "/shelters/{refugio_id}/admissions/{admision_id}/reassign",
    response_model=ReasignacionOut,
    status_code=status.HTTP_200_OK,
    summary="Reasignar una admisión activa a otro refugio con cupos",
    responses={
        404: {"description": "Refugio o admisión no encontrados"},
        409: {"description": "El destino no admite ingresos, no tiene cupos o es el mismo refugio"},
    },
)
def reasignar_admision(
    refugio_id: Annotated[int, Path(gt=0, description="ID del refugio de origen")],
    admision_id: Annotated[int, Path(gt=0, description="ID de la admisión a reasignar")],
    datos: ReasignacionIn,
    service: Annotated[ReasignacionService, Depends(get_reasignacion_service)],
) -> ReasignacionOut:
    try:
        return service.reasignar(
            refugio_id=refugio_id, admision_id=admision_id, destino_id=datos.destino_id
        )
    except (RefugioNoEncontrado, AdmisionNoEncontrada) as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (
        SalidaYaRegistrada,
        OcupacionInconsistente,
        RefugioNoHabilitado,
        RefugioSinCupos,
        ReasignacionMismoRefugio,
    ) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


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


def get_orden_service(
    db: Annotated[Session, Depends(get_db)],
    auditoria: AuditServiceDEP,
) -> OrdenEvacuacionService:
    return OrdenEvacuacionService(
        OrdenEvacuacionRepository(db),
        lambda emergency_id: obtener_estado_emergencia(db, emergency_id),
        auditoria,
    )


OrdenServiceDEP = Annotated[OrdenEvacuacionService, Depends(get_orden_service)]
ActorDEP = Annotated[CurrentUser, Depends(get_current_user)]
OrdenIdPath = Annotated[int, Path(gt=0, description="ID de la orden de evacuación")]

RESPUESTAS_TRANSICION = {
    403: {"description": "Rol no autorizado"},
    404: {"description": "Orden de evacuación no encontrada"},
    409: {"description": "Transición de estado no permitida"},
}


@router.post(
    "/evacuations",
    response_model=EvacuationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una orden de evacuación en DRAFT (HU-10)",
    responses={
        403: {"description": "Rol no autorizado"},
        409: {"description": "Emergencia inexistente o en estado incompatible"},
    },
)
def crear_orden(datos: EvacuationIn, service: OrdenServiceDEP, actor: ActorDEP) -> EvacuationOut:
    try:
        orden = service.crear(datos.emergency_id, actor)
    except RolNoAutorizado as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    except EmergenciaNoCompatible as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return EvacuationOut.model_validate(orden)


def _cambiar_estado_orden(
    service: OrdenEvacuacionService,
    orden_id: int,
    destino: EvacuationStatus,
    actor: CurrentUser,
) -> EvacuationOut:
    try:
        orden = service.cambiar_estado(orden_id, destino, actor)
    except RolNoAutorizado as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    except OrdenEvacuacionNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except TransicionNoPermitida as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return EvacuationOut.model_validate(orden)


@router.post(
    "/evacuations/{orden_id}/issue",
    response_model=EvacuationOut,
    summary="Emitir una orden (DRAFT -> ISSUED)",
    responses=RESPUESTAS_TRANSICION,
)
def emitir_orden(
    orden_id: OrdenIdPath, service: OrdenServiceDEP, actor: ActorDEP
) -> EvacuationOut:
    return _cambiar_estado_orden(service, orden_id, EvacuationStatus.ISSUED, actor)


@router.post(
    "/evacuations/{orden_id}/activate",
    response_model=EvacuationOut,
    summary="Activar una orden emitida (ISSUED -> ACTIVE)",
    responses=RESPUESTAS_TRANSICION,
)
def activar_orden(
    orden_id: OrdenIdPath, service: OrdenServiceDEP, actor: ActorDEP
) -> EvacuationOut:
    return _cambiar_estado_orden(service, orden_id, EvacuationStatus.ACTIVE, actor)


@router.post(
    "/evacuations/{orden_id}/lift",
    response_model=EvacuationOut,
    summary="Levantar una orden activa (ACTIVE -> LIFTED)",
    responses=RESPUESTAS_TRANSICION,
)
def levantar_orden(
    orden_id: OrdenIdPath, service: OrdenServiceDEP, actor: ActorDEP
) -> EvacuationOut:
    return _cambiar_estado_orden(service, orden_id, EvacuationStatus.LIFTED, actor)


@router.post(
    "/evacuations/{orden_id}/cancel",
    response_model=EvacuationOut,
    summary="Cancelar una orden (DRAFT o ISSUED -> CANCELLED)",
    responses=RESPUESTAS_TRANSICION,
)
def cancelar_orden(
    orden_id: OrdenIdPath, service: OrdenServiceDEP, actor: ActorDEP
) -> EvacuationOut:
    return _cambiar_estado_orden(service, orden_id, EvacuationStatus.CANCELLED, actor)


def get_mision_evacuacion_service(
    db: Annotated[Session, Depends(get_db)],
) -> MisionEvacuacionService:
    return MisionEvacuacionService(
        OrdenEvacuacionRepository(db),
        partial(obtener_emergencia_de_operacion, db),
        partial(crear_mision_evacuacion, db),
    )


@router.post(
    "/evacuations/{orden_id}/mission",
    response_model=MisionEvacuacionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Solicitar una misión de evacuación al módulo de Operaciones (HU-08)",
    responses={
        403: {"description": "Rol no autorizado"},
        404: {"description": "Orden de evacuación u operación no encontrada"},
        409: {
            "description": (
                "La orden no está ACTIVE, ya tiene una misión o la operación "
                "pertenece a otra emergencia"
            )
        },
        503: {"description": "El módulo de Operaciones no está disponible"},
    },
)
def solicitar_mision_evacuacion(
    orden_id: OrdenIdPath,
    datos: MisionEvacuacionIn,
    service: Annotated[MisionEvacuacionService, Depends(get_mision_evacuacion_service)],
    actor: ActorDEP,
) -> MisionEvacuacionOut:
    try:
        return service.solicitar_mision(orden_id, datos.operation_id, datos.priority, actor)
    except RolNoAutorizado as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(error)) from error
    except (OrdenEvacuacionNoEncontrada, OperacionNoEncontrada) as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except (OrdenEvacuacionNoActiva, OrdenYaTieneMision, OperacionDeOtraEmergencia) as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except OperacionesNoDisponible as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
@router.get(
    "/audit/{entity_type}/{entity_id}",
    response_model=list[AuditLogRead],
    summary="Consultar el historial de auditoría de una entidad",
)
def consultar_historial_auditoria(
    entity_type: Annotated[str, Path(min_length=1, max_length=50, pattern=r"^[a-z][a-z0-9_]*$")],
    entity_id: Annotated[str, Path(min_length=1, max_length=100)],
    service: AuditServiceDEP,
) -> list[AuditLogRead]:
    return [
        AuditLogRead.model_validate(entry) for entry in service.get_history(entity_type, entity_id)
    ]

def get_shelter_service(
    db: Annotated[Session, Depends(get_db)],
    auditoria: AuditServiceDEP,
) -> ShelterService:
    return ShelterService(ShelterRepository(db), auditoria)

@router.post(
    "/shelters",
    response_model=ShelterOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un nuevo refugio",
    responses={
        201: {"description": "Refugio registrado correctamente"},
        422: {"description": "Datos de registro inválidos"},
    },
)
def registrar_refugio(
    datos: ShelterCreateIn,
    service: Annotated[ShelterService, Depends(get_shelter_service)],
) -> ShelterOut:
    return service.registrar_refugio(datos)

@router.patch(
    "/shelters/{refugio_id}/capacity",
    response_model=ShelterOut,
    status_code=status.HTTP_200_OK,
    summary="Actualizar la capacidad autorizada de un refugio",
    responses={
        404: {"description": "Refugio no encontrado"},
        409: {"description": "La capacidad no puede ser inferior a la ocupación actual"},
    },
)
def actualizar_capacidad_refugio(
    refugio_id: Annotated[int, Path(gt=0, description="ID del refugio")],
    datos: ShelterCapacityUpdateIn,
    service: Annotated[ShelterService, Depends(get_shelter_service)],
) -> ShelterOut:
    try:
        return service.actualizar_capacidad(refugio_id, datos)
    except RefugioNoEncontrado as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except CapacidadInferiorOcupacion as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error


def get_evacuee_service(db: Annotated[Session, Depends(get_db)]) -> EvacueeService:
    return EvacueeService(EvacueeRepository(db))


@router.post(
    "/family-groups",
    response_model=FamilyGroupOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "El código del grupo familiar ya existe"}},
    summary="Registrar un grupo familiar",
)
def registrar_grupo_familiar(
    datos: FamilyGroupCreate,
    service: Annotated[EvacueeService, Depends(get_evacuee_service)],
) -> FamilyGroupOut:
    try:
        grupo = service.registrar_grupo(datos.family_group_code)
    except FamilyGroupAlreadyExists as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return FamilyGroupOut.model_validate(grupo)


@router.post(
    "/evacuees",
    response_model=EvacueeOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "Grupo familiar no encontrado"},
        409: {"description": "El código del evacuado ya existe"},
    },
    summary="Registrar una persona evacuada",
)
def registrar_evacuado(
    datos: EvacueeCreate,
    service: Annotated[EvacueeService, Depends(get_evacuee_service)],
) -> EvacueeOut:
    try:
        evacuado = service.registrar_evacuado(
            codigo=datos.evacuee_code, family_group_id=datos.family_group_id
        )
    except FamilyGroupNotFound as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except EvacueeAlreadyExists as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return EvacueeOut.model_validate(evacuado)


@router.patch(
    "/evacuees/{evacuee_code}/family-group",
    response_model=EvacueeOut,
    responses={
        404: {"description": "Evacuado o grupo familiar no encontrado"},
        409: {"description": "El evacuado ya pertenece a otro grupo familiar"},
    },
    summary="Asignar un evacuado a un grupo familiar",
)
def asignar_evacuado_a_grupo(
    evacuee_code: Annotated[str, Path(min_length=1, max_length=50)],
    datos: EvacueeFamilyGroupAssign,
    service: Annotated[EvacueeService, Depends(get_evacuee_service)],
) -> EvacueeOut:
    try:
        evacuado = service.asignar_evacuado_a_grupo(
            codigo=evacuee_code, family_group_id=datos.family_group_id
        )
    except (EvacueeNotFound, FamilyGroupNotFound) as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except EvacueeAlreadyAssigned as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return EvacueeOut.model_validate(evacuado)
