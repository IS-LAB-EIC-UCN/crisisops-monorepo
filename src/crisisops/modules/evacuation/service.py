from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from typing import Any

from fastapi import HTTPException, status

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
    ESTADOS_EMERGENCIA_COMPATIBLES,
    ROLES_GESTION_ORDENES,
    CurrentUser,
)
from crisisops.modules.evacuation.models import (
    AdmissionStatus,
    Alert,
    AlertAudience,
    AlertStatus,
    AlertType,
    AuditLog,
    EvacuationOrder,
    EvacuationStatus,
    EvacueeRecord,
    FamilyGroup,
    NotificationAttempt,
    ShelterStatus,
)
from crisisops.modules.evacuation.notifications import CanalNotificacion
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
    AdmisionOut,
    AlertOut,
    EstadoRefugioOut,
    EvacuationOrderDetailOut,
    EvacuationOut,
    InstruccionOut,
    MisionEvacuacionOut,
    MovimientoPersonasOut,
    ReasignacionOut,
    RefugioDisponibleOut,
    SalidaOut,
    ShelterCapacityUpdateIn,
    ShelterCreateIn,
    ShelterOut,
    SituacionRefugioOut,
)
from crisisops.shared.enums import Priority

ESTADOS_SIN_INGRESOS = (ShelterStatus.PLANNED.value, ShelterStatus.CLOSED.value)
ESTADOS_ORDEN_EDITABLE = (EvacuationStatus.DRAFT.value, EvacuationStatus.ISSUED.value)


def _json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return _json_value(value.value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"Unsupported audit value type: {type(value).__name__}")


class AuditService:
    def __init__(self, repository: AuditRepository) -> None:
        self.repository = repository

    def record_event(
        self,
        *,
        entity_type: str,
        entity_id: int | str,
        event_type: str,
        actor: str = "system",
        previous_value: Any = None,
        new_value: Any = None,
    ) -> AuditLog:
        entry = AuditLog(
            entity_type=entity_type,
            entity_id=str(entity_id),
            event_type=event_type,
            actor=actor,
            previous_value=_json_value(previous_value),
            new_value=_json_value(new_value),
        )
        return self.repository.add(entry)

    def get_history(self, entity_type: str, entity_id: str) -> list[AuditLog]:
        return self.repository.get_history(entity_type, entity_id)


def _auditar_estado_refugio(
    auditoria: AuditService,
    refugio_id: int,
    estado_anterior: str,
    estado_actual: str,
) -> None:
    if estado_anterior != estado_actual:
        auditoria.record_event(
            entity_type="shelter",
            entity_id=refugio_id,
            event_type="STATUS_CHANGED",
            previous_value=estado_anterior,
            new_value=estado_actual,
        )


class SituacionService:
    def __init__(self, repository: SituacionRepository) -> None:
        self.repository = repository

    def listar_evacuaciones_vigentes(
        self, filtro_status: EvacuationStatus
    ) -> list[EvacuationOrder]:
        """
        Regla de negocio:
        Al consultar la información de evacuaciones, el sistema debe filtrar y retornar
        únicamente aquellas órdenes vinculadas a emergencias que se encuentren en estado
        ACTIVE (Activa / Vigente). Las órdenes en estado LIFTED o CANCELLED no deben
        ser incluidas.
        """
        if filtro_status in (EvacuationStatus.LIFTED, EvacuationStatus.CANCELLED):
            return []

        if filtro_status != EvacuationStatus.ACTIVE:
            return []

        estados_excluidos = (
            EvacuationStatus.LIFTED.value,
            EvacuationStatus.CANCELLED.value,
        )
        ordenes = self.repository.get_evacuations_by_status(EvacuationStatus.ACTIVE.value)
        return [
            orden
            for orden in ordenes
            if orden.status == EvacuationStatus.ACTIVE.value
            and orden.status not in estados_excluidos
        ]

    def obtener_vigente(self, refugio_id: int) -> SituacionRefugioOut:
        """
        Aplica la regla de negocio del diagrama:
        - Verifica que el refugio exista.
        - Filtra solo lo vigente (evacuaciones/emergencias ACTIVE y movimientos últimos 15 min).
        - Calcula cupos_disponibles y alerta_sobrecupo.
        """
        hace_15_min = datetime.now(UTC) - timedelta(minutes=15)
        refugio, evacuaciones, movimientos = self.repository.get_vigente(
            refugio_id=refugio_id, ventana_tiempo=hace_15_min
        )

        if refugio is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Refugio con id {refugio_id} no encontrado.",
            )

        evacuaciones_vigentes = [
            ev
            for ev in evacuaciones
            if ev.status == EvacuationStatus.ACTIVE.value
        ]

        personas_en_movimiento = sum(m.people_count for m in movimientos)
        cupos_disponibles = max(0, refugio.capacity - refugio.current_occupancy)
        alerta_sobrecupo = (
            refugio.current_occupancy + personas_en_movimiento
        ) > refugio.capacity

        return SituacionRefugioOut(
            refugio_id=refugio.id,
            nombre=refugio.name,
            capacidad=refugio.capacity,
            ocupacion_actual=refugio.current_occupancy,
            personas_en_movimiento=personas_en_movimiento,
            cupos_disponibles=cupos_disponibles,
            alerta_sobrecupo=alerta_sobrecupo,
            evacuaciones_activas=[
                EvacuationOut.model_validate(ev) for ev in evacuaciones_vigentes
            ],
            movimientos_recientes=[
                MovimientoPersonasOut.model_validate(m) for m in movimientos
            ],
        )


class AdmisionService:
    def __init__(self, repository: AdmisionRepository, auditoria: AuditService) -> None:
        self.repository = repository
        self.auditoria = auditoria

    def registrar_admision(
        self,
        refugio_id: int,
        codigo_evacuado: str,
        personas: int,
    ) -> AdmisionOut:
        try:
            refugio = self.repository.get_refugio_bloqueado(refugio_id)
            if refugio is None:
                raise RefugioNoEncontrado(refugio_id)

            if self.repository.get_evacuado(codigo_evacuado) is None:
                raise EvacueeNotFound(codigo_evacuado)

            if self.repository.tiene_admision_activa(codigo_evacuado):
                raise EvacueeAlreadyAdmitted(codigo_evacuado)

            if refugio.status in ESTADOS_SIN_INGRESOS:
                raise RefugioNoHabilitado(refugio_id, refugio.status)

            cupos_disponibles = refugio.capacity - refugio.current_occupancy
            if personas > cupos_disponibles:
                raise RefugioSinCupos(refugio_id, max(0, cupos_disponibles), personas)

            estado_anterior = refugio.status
            admision = self.repository.guardar_admision(
                refugio_id=refugio.id,
                codigo_evacuado=codigo_evacuado,
                personas=personas,
            )
            refugio.current_occupancy += personas
            if refugio.current_occupancy == refugio.capacity:
                refugio.status = ShelterStatus.FULL.value

            self.auditoria.record_event(
                entity_type="shelter_admission",
                entity_id=admision.id,
                event_type="ADMISSION_REGISTERED",
                new_value={
                    "shelter_id": refugio.id,
                    "status": admision.status,
                    "people_count": admision.people_count,
                },
            )
            _auditar_estado_refugio(
                self.auditoria, refugio.id, estado_anterior, refugio.status
            )
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return AdmisionOut.model_validate(admision)


class SalidaService:
    """Historia 3: registrar la salida de una persona o grupo y liberar sus cupos."""

    def __init__(self, repository: SalidaRepository, auditoria: AuditService) -> None:
        self.repository = repository
        self.auditoria = auditoria

    def registrar_salida(self, refugio_id: int, admision_id: int) -> SalidaOut:
        """
        Reglas de negocio:
        - El refugio debe existir.
        - La admisión debe existir y pertenecer a ese refugio.
        - Solo una admisión ACTIVE puede salir (no se liberan cupos dos veces).
        - La ocupación baja exactamente en las personas de la admisión y nunca queda negativa.
        - Si el refugio estaba FULL y queda con cupos, vuelve a OPEN.
        Todo ocurre en una sola transacción: o se aplica completo o no se aplica nada.
        """
        try:
            refugio = self.repository.get_refugio_bloqueado(refugio_id)
            if refugio is None:
                raise RefugioNoEncontrado(refugio_id)

            admision = self.repository.get_admision_bloqueada(admision_id)
            if admision is None or admision.shelter_id != refugio.id:
                raise AdmisionNoEncontrada(admision_id, refugio_id)

            if admision.status != AdmissionStatus.ACTIVE.value:
                raise SalidaYaRegistrada(admision_id)

            if refugio.current_occupancy < admision.people_count:
                raise OcupacionInconsistente(
                    refugio_id, refugio.current_occupancy, admision.people_count
                )

            estado_anterior = refugio.status
            admision.status = AdmissionStatus.DEPARTED.value
            admision.departed_at = datetime.now(UTC)
            refugio.current_occupancy -= admision.people_count

            if (
                refugio.status == ShelterStatus.FULL.value
                and refugio.current_occupancy < refugio.capacity
            ):
                refugio.status = ShelterStatus.OPEN.value

            self.auditoria.record_event(
                entity_type="shelter_admission",
                entity_id=admision.id,
                event_type="ADMISSION_DEPARTED",
                previous_value={
                    "shelter_id": refugio.id,
                    "status": AdmissionStatus.ACTIVE.value,
                },
                new_value={
                    "shelter_id": refugio.id,
                    "status": admision.status,
                    "departed_at": admision.departed_at,
                },
            )
            _auditar_estado_refugio(
                self.auditoria, refugio.id, estado_anterior, refugio.status
            )
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return SalidaOut(
            admision_id=admision.id,
            refugio_id=refugio.id,
            codigo_evacuado=admision.evacuee_code,
            cupos_liberados=admision.people_count,
            ocupacion_actual=refugio.current_occupancy,
            capacidad=refugio.capacity,
            cupos_disponibles=max(0, refugio.capacity - refugio.current_occupancy),
            estado_refugio=ShelterStatus(refugio.status),
            fecha_salida=admision.departed_at,
        )


class EstadoRefugioService:
    def __init__(self, repository: EstadoRefugioRepository, auditoria: AuditService) -> None:
        self.repository = repository
        self.auditoria = auditoria

    def cambiar_estado(self, refugio_id: int, nuevo_estado: ShelterStatus) -> EstadoRefugioOut:
        try:
            refugio = self.repository.get_refugio_bloqueado(refugio_id)
            if refugio is None:
                raise RefugioNoEncontrado(refugio_id)

            estado_anterior = ShelterStatus(refugio.status)

            if nuevo_estado == ShelterStatus.CLOSED:
                estado_final = ShelterStatus.CLOSED
            elif refugio.current_occupancy >= refugio.capacity:
                estado_final = ShelterStatus.FULL
            else:
                estado_final = ShelterStatus.OPEN

            if estado_final != estado_anterior:
                refugio.status = estado_final.value
                _auditar_estado_refugio(
                    self.auditoria,
                    refugio.id,
                    estado_anterior.value,
                    estado_final.value,
                )
                self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return EstadoRefugioOut(
            refugio_id=refugio.id,
            nombre=refugio.name,
            estado_anterior=estado_anterior,
            estado_actual=estado_final,
            admite_ingresos=estado_final == ShelterStatus.OPEN,
            ocupacion_actual=refugio.current_occupancy,
            capacidad=refugio.capacity,
            cupos_disponibles=max(0, refugio.capacity - refugio.current_occupancy),
        )


class EvacuationZoneService:
    """HU-05: asociar y consultar zonas evacuadas de una orden."""

    def __init__(
        self,
        repository: EvacuationZoneRepository,
        get_affected_zones: Callable[[str], set[str]] | None = None,
    ) -> None:
        self.repository = repository
        self.get_affected_zones = get_affected_zones

    def asociar_zonas(self, orden_id: int, zonas: list[str]) -> EvacuationOrderDetailOut:
        """Asocia zonas evacuadas a una orden en estado DRAFT o ISSUED.

        Todas las zonas deben pertenecer a las zonas afectadas de la emergencia según
        Grupo A; si alguna no pertenece o la orden está cerrada, revierte y responde error.
        """
        try:
            orden = self.repository.get_orden_bloqueada(orden_id)
            if orden is None:
                raise OrdenEvacuacionNoEncontrada(orden_id)

            if orden.status not in ESTADOS_ORDEN_EDITABLE:
                raise OrdenEvacuacionNoEditable(orden_id, orden.status)

            if self.get_affected_zones is None:
                raise GrupoANoDisponible(
                    "No hay proveedor configurado para consultar zonas afectadas en Grupo A."
                )

            try:
                zonas_afectadas = self.get_affected_zones(orden.emergency_id)
            except (ConnectionError, TimeoutError) as error:
                raise GrupoANoDisponible(str(error)) from error

            zonas_no_afectadas = [zona for zona in zonas if zona not in zonas_afectadas]
            if zonas_no_afectadas:
                raise ZonaNoAfectada(orden.emergency_id, zonas_no_afectadas)

            existentes = {z.zone_name for z in self.repository.get_zonas_de_orden(orden_id)}
            nuevas = [zona for zona in zonas if zona not in existentes]
            if nuevas:
                self.repository.agregar_zonas(orden_id, nuevas)

            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        orden_actualizada = self.repository.get_orden_con_zonas(orden_id)
        if orden_actualizada is None:
            raise OrdenEvacuacionNoEncontrada(orden_id)
        return EvacuationOrderDetailOut.model_validate(orden_actualizada)

    def obtener_orden(self, orden_id: int) -> EvacuationOrderDetailOut:
        """Consulta una orden de evacuación con su fase actual y sus zonas asociadas."""
        orden = self.repository.get_orden_con_zonas(orden_id)
        if orden is None:
            raise OrdenEvacuacionNoEncontrada(orden_id)
        return EvacuationOrderDetailOut.model_validate(orden)


class InstruccionesService:
    def __init__(self, repository: InstruccionesRepository, canal: CanalNotificacion) -> None:
        self.repository = repository
        self.canal = canal

    def registrar_instrucciones(self, orden_id: int, mensaje: str) -> InstruccionOut:
        try:
            orden = self.repository.get_orden(orden_id)
            if orden is None:
                raise OrdenEvacuacionNoEncontrada(orden_id)

            if orden.status != EvacuationStatus.ACTIVE.value:
                raise OrdenEvacuacionNoActiva(orden_id, orden.status)

            intento = self.repository.guardar_intento(
                NotificationAttempt(evacuation_order_id=orden.id, message=mensaje)
            )
            self.canal.entregar(intento)
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return self._a_instruccion(intento)

    def listar_instrucciones(self, orden_id: int) -> list[InstruccionOut]:
        if self.repository.get_orden(orden_id) is None:
            raise OrdenEvacuacionNoEncontrada(orden_id)

        return [
            self._a_instruccion(intento)
            for intento in self.repository.listar_intentos(orden_id)
        ]

    @staticmethod
    def _a_instruccion(intento: NotificationAttempt) -> InstruccionOut:
        return InstruccionOut(
            id=intento.id,
            orden_id=intento.evacuation_order_id,
            mensaje=intento.message,
            canal=intento.channel,
            estado=intento.status,
            fecha=intento.created_at,
        )


class SimulatedAlertDispatcher:
    """Mecanismo de envío simulado separado de la entidad Alert.

    No utiliza servicios reales de mensajería; solo registra el envío en la
    bandeja interna.
    """

    channel: str = "INTERNAL_INBOX"

    def dispatch(self, alert: Alert) -> AlertStatus:
        return AlertStatus.SIMULATED


class AlertService:
    """HU-12: emitir y consultar alertas simuladas en bandeja interna."""

    def __init__(
        self,
        repository: AlertRepository,
        dispatcher: SimulatedAlertDispatcher | None = None,
    ) -> None:
        self.repository = repository
        self.dispatcher = dispatcher or SimulatedAlertDispatcher()

    def emitir_alerta(
        self,
        orden_id: int,
        tipo: AlertType,
        audiencia: AlertAudience,
        mensaje: str | None = None,
    ) -> AlertOut:
        """Registra una alerta simulada para una orden válida.

        Regla de negocio: si la orden sigue ACTIVE, no permite emitir ALL_CLEAR (409).
        """
        try:
            orden = self.repository.get_orden(orden_id)
            if orden is None:
                raise OrdenEvacuacionNoEncontrada(orden_id)

            if tipo == AlertType.ALL_CLEAR and orden.status == EvacuationStatus.ACTIVE.value:
                raise AlertaAllClearOrdenActiva(orden_id)

            alerta = self.repository.crear_alerta(
                orden_id=orden_id,
                tipo=tipo,
                audiencia=audiencia,
                estado=AlertStatus.SIMULATED,
                channel=self.dispatcher.channel,
                mensaje=mensaje,
            )
            alerta.status = self.dispatcher.dispatch(alerta).value
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return AlertOut.model_validate(alerta)

    def obtener_alerta(self, alerta_id: int) -> AlertOut:
        """Consulta una alerta simulada por su id."""
        alerta = self.repository.get_alerta(alerta_id)
        if alerta is None:
            raise AlertaNoEncontrada(alerta_id)
        return AlertOut.model_validate(alerta)


class ReasignacionService:
    def __init__(self, repository: ReasignacionRepository, auditoria: AuditService) -> None:
        self.repository = repository
        self.auditoria = auditoria

    def listar_disponibles(self, personas: int) -> list[RefugioDisponibleOut]:
        return [
            RefugioDisponibleOut(
                refugio_id=refugio.id,
                nombre=refugio.name,
                ubicacion=refugio.location,
                capacidad=refugio.capacity,
                ocupacion_actual=refugio.current_occupancy,
                cupos_disponibles=refugio.capacity - refugio.current_occupancy,
            )
            for refugio in self.repository.listar_disponibles(personas)
        ]

    def reasignar(self, refugio_id: int, admision_id: int, destino_id: int) -> ReasignacionOut:
        try:
            if destino_id == refugio_id:
                raise ReasignacionMismoRefugio(refugio_id)

            refugios = self.repository.get_refugios_bloqueados([refugio_id, destino_id])
            origen = refugios.get(refugio_id)
            if origen is None:
                raise RefugioNoEncontrado(refugio_id)
            destino = refugios.get(destino_id)
            if destino is None:
                raise RefugioNoEncontrado(destino_id)

            estado_origen_anterior = origen.status
            estado_destino_anterior = destino.status
            admision = self.repository.get_admision_bloqueada(admision_id)
            if admision is None or admision.shelter_id != origen.id:
                raise AdmisionNoEncontrada(admision_id, refugio_id)
            if admision.status != AdmissionStatus.ACTIVE.value:
                raise SalidaYaRegistrada(admision_id)
            if origen.current_occupancy < admision.people_count:
                raise OcupacionInconsistente(
                    refugio_id, origen.current_occupancy, admision.people_count
                )

            if destino.status in ESTADOS_SIN_INGRESOS:
                raise RefugioNoHabilitado(destino_id, destino.status)
            cupos_destino = destino.capacity - destino.current_occupancy
            if cupos_destino < admision.people_count:
                raise RefugioSinCupos(destino_id, max(0, cupos_destino), admision.people_count)

            admision.status = AdmissionStatus.DEPARTED.value
            admision.departed_at = datetime.now(UTC)
            origen.current_occupancy -= admision.people_count
            if (
                origen.status == ShelterStatus.FULL.value
                and origen.current_occupancy < origen.capacity
            ):
                origen.status = ShelterStatus.OPEN.value

            nueva_admision = self.repository.guardar_admision(
                refugio_id=destino.id,
                codigo_evacuado=admision.evacuee_code,
                personas=admision.people_count,
            )
            destino.current_occupancy += admision.people_count
            if destino.current_occupancy >= destino.capacity:
                destino.status = ShelterStatus.FULL.value

            self.auditoria.record_event(
                entity_type="shelter_admission",
                entity_id=admision.id,
                event_type="ADMISSION_DEPARTED",
                previous_value={
                    "shelter_id": origen.id,
                    "status": AdmissionStatus.ACTIVE.value,
                },
                new_value={
                    "shelter_id": origen.id,
                    "status": AdmissionStatus.DEPARTED.value,
                    "destination_shelter_id": destino.id,
                },
            )
            self.auditoria.record_event(
                entity_type="shelter_admission",
                entity_id=nueva_admision.id,
                event_type="ADMISSION_REGISTERED",
                new_value={
                    "shelter_id": destino.id,
                    "status": nueva_admision.status,
                    "people_count": nueva_admision.people_count,
                    "source_shelter_id": origen.id,
                },
            )
            _auditar_estado_refugio(
                self.auditoria, origen.id, estado_origen_anterior, origen.status
            )
            _auditar_estado_refugio(
                self.auditoria, destino.id, estado_destino_anterior, destino.status
            )
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return ReasignacionOut(
            admision_origen_id=admision.id,
            admision_destino_id=nueva_admision.id,
            codigo_evacuado=admision.evacuee_code,
            personas=admision.people_count,
            refugio_origen_id=origen.id,
            refugio_destino_id=destino.id,
            ocupacion_origen=origen.current_occupancy,
            ocupacion_destino=destino.current_occupancy,
            estado_origen=ShelterStatus(origen.status),
            estado_destino=ShelterStatus(destino.status),
        )


# Estados desde los que se puede llegar a cada estado destino.
ORIGENES_PERMITIDOS = {
    EvacuationStatus.ISSUED: {EvacuationStatus.DRAFT},
    EvacuationStatus.ACTIVE: {EvacuationStatus.ISSUED},
    EvacuationStatus.LIFTED: {EvacuationStatus.ACTIVE},
    EvacuationStatus.CANCELLED: {EvacuationStatus.DRAFT, EvacuationStatus.ISSUED},
}


class OrdenEvacuacionService:
    def __init__(
        self,
        repository: OrdenEvacuacionRepository,
        obtener_estado_emergencia: Callable[[int], str | None],
        auditoria: AuditService,
    ) -> None:
        self.repository = repository
        self.obtener_estado_emergencia = obtener_estado_emergencia
        self.auditoria = auditoria

    def crear(self, emergency_id: int, actor: CurrentUser) -> EvacuationOrder:
        self._exigir_rol(actor)

        estado = self.obtener_estado_emergencia(emergency_id)
        if estado not in ESTADOS_EMERGENCIA_COMPATIBLES:
            raise EmergenciaNoCompatible(emergency_id, estado)

        orden = self.repository.agregar(
            EvacuationOrder(
                emergency_id=str(emergency_id), status=EvacuationStatus.DRAFT.value
            )
        )
        self.repository.confirmar()
        return orden

    def cambiar_estado(
        self, orden_id: int, destino: EvacuationStatus, actor: CurrentUser
    ) -> EvacuationOrder:
        self._exigir_rol(actor)

        try:
            orden = self.repository.get_orden_para_actualizar(orden_id)
            if orden is None:
                raise OrdenEvacuacionNoEncontrada(orden_id)
            if orden.status not in ORIGENES_PERMITIDOS[destino]:
                raise TransicionNoPermitida(orden_id, orden.status, destino.value)

            estado_anterior = orden.status
            orden.status = destino.value
            self.auditoria.record_event(
                entity_type="evacuation_order",
                entity_id=orden.id,
                event_type="STATUS_CHANGED",
                actor=actor.username,
                previous_value=estado_anterior,
                new_value=orden.status,
            )
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise
        return orden

    @staticmethod
    def _exigir_rol(actor: CurrentUser) -> None:
        if actor.role not in ROLES_GESTION_ORDENES:
            raise RolNoAutorizado(actor.role.value)


class MisionEvacuacionService:
    def __init__(
        self,
        repository: OrdenEvacuacionRepository,
        obtener_emergencia_de_operacion: Callable[[int], int | None],
        crear_mision: Callable[[int, str, str, str], int],
    ) -> None:
        self.repository = repository
        self.obtener_emergencia_de_operacion = obtener_emergencia_de_operacion
        self.crear_mision = crear_mision

    def solicitar_mision(
        self, orden_id: int, operation_id: int, prioridad: Priority, actor: CurrentUser
    ) -> MisionEvacuacionOut:
        try:
            if actor.role not in ROLES_GESTION_ORDENES:
                raise RolNoAutorizado(actor.role.value)

            orden = self._orden_vinculable(orden_id)

            emergencia_operacion = self.obtener_emergencia_de_operacion(operation_id)
            if emergencia_operacion is None:
                raise OperacionNoEncontrada(operation_id)
            if not _misma_emergencia(emergencia_operacion, orden.emergency_id):
                raise OperacionDeOtraEmergencia(
                    operation_id, emergencia_operacion, orden.emergency_id
                )

            mission_id = self.crear_mision(
                operation_id, f"Evacuación orden {orden_id}", prioridad.value, actor.username
            )

            orden = self._orden_vinculable(orden_id)
            orden.mission_id = mission_id
            self.repository.confirmar()
        except (ConnectionError, TimeoutError) as error:
            self.repository.deshacer()
            raise OperacionesNoDisponible(operation_id) from error
        except Exception:
            self.repository.deshacer()
            raise

        return MisionEvacuacionOut(
            orden_id=orden_id, mission_id=mission_id, operation_id=operation_id
        )

    def _orden_vinculable(self, orden_id: int) -> EvacuationOrder:
        orden = self.repository.get_orden_para_actualizar(orden_id)
        if orden is None:
            raise OrdenEvacuacionNoEncontrada(orden_id)
        if orden.status != EvacuationStatus.ACTIVE.value:
            raise OrdenEvacuacionNoActiva(orden_id, orden.status)
        if orden.mission_id is not None:
            raise OrdenYaTieneMision(orden_id, orden.mission_id)
        return orden


def _misma_emergencia(emergency_id_operacion: int, emergency_id_orden: str) -> bool:
    try:
        return int(emergency_id_orden) == emergency_id_operacion
    except ValueError:
        return False

class ShelterService:
    """Reglas de negocio para el registro y administración de refugios (HU-09)."""

    def __init__(self, repository: ShelterRepository, auditoria: AuditService) -> None:
        self.repository = repository
        self.auditoria = auditoria

    def registrar_refugio(self, datos: ShelterCreateIn) -> ShelterOut:
        try:
            refugio = self.repository.crear_refugio(
                nombre=datos.name,
                ubicacion=datos.location,
                capacidad=datos.capacity,
            )
            self.auditoria.record_event(
                entity_type="shelter",
                entity_id=refugio.id,
                event_type="SHELTER_CREATED",
                new_value={
                    "capacity": refugio.capacity,
                    "status": refugio.status,
                },
            )
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return ShelterOut.model_validate(refugio)

    def actualizar_capacidad(
        self, refugio_id: int, datos: ShelterCapacityUpdateIn
    ) -> ShelterOut:
        try:
            refugio = self.repository.get_refugio_bloqueado(refugio_id)

            if refugio is None:
                raise RefugioNoEncontrado(refugio_id)

            if datos.capacity < refugio.current_occupancy:
                raise CapacidadInferiorOcupacion(
                    refugio_id=refugio_id,
                    capacidad=datos.capacity,
                    ocupacion=refugio.current_occupancy,
                )

            capacidad_anterior = refugio.capacity
            estado_anterior = refugio.status
            refugio.capacity = datos.capacity

            if refugio.current_occupancy >= refugio.capacity:
                refugio.status = ShelterStatus.FULL.value
            elif refugio.status == ShelterStatus.FULL.value:
                refugio.status = ShelterStatus.OPEN.value

            if capacidad_anterior != refugio.capacity:
                self.auditoria.record_event(
                    entity_type="shelter",
                    entity_id=refugio.id,
                    event_type="CAPACITY_CHANGED",
                    previous_value=capacidad_anterior,
                    new_value=refugio.capacity,
                )
            _auditar_estado_refugio(self.auditoria, refugio.id, estado_anterior, refugio.status)
            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return ShelterOut.model_validate(refugio)


class EvacueeService:
    def __init__(self, repository: EvacueeRepository) -> None:
        self.repository = repository

    def registrar_grupo(self, codigo: str) -> FamilyGroup:
        try:
            if self.repository.get_family_group_by_code(codigo):
                raise FamilyGroupAlreadyExists(codigo)

            grupo = FamilyGroup(family_group_code=codigo)
            self.repository.save_family_group(grupo)
            self.repository.commit()
            return grupo
        except Exception:
            self.repository.rollback()
            raise

    def registrar_evacuado(self, codigo: str, family_group_id: int | None = None) -> EvacueeRecord:
        try:
            if self.repository.get_evacuee_by_code(codigo):
                raise EvacueeAlreadyExists(codigo)

            if family_group_id is not None:
                if self.repository.get_family_group(family_group_id) is None:
                    raise FamilyGroupNotFound(family_group_id)

            evacuado = EvacueeRecord(evacuee_code=codigo, family_group_id=family_group_id)
            self.repository.save_evacuee(evacuado)
            self.repository.commit()
            return evacuado
        except Exception:
            self.repository.rollback()
            raise

    def asignar_evacuado_a_grupo(self, codigo: str, family_group_id: int) -> EvacueeRecord:
        try:
            evacuado = self.repository.get_evacuee_by_code(codigo)
            if evacuado is None:
                raise EvacueeNotFound(codigo)

            if self.repository.get_family_group(family_group_id) is None:
                raise FamilyGroupNotFound(family_group_id)

            if evacuado.family_group_id is not None:
                if evacuado.family_group_id != family_group_id:
                    raise EvacueeAlreadyAssigned(codigo)
                return evacuado

            evacuado.family_group_id = family_group_id
            self.repository.save_evacuee(evacuado)
            self.repository.commit()
            return evacuado
        except Exception:
            self.repository.rollback()
            raise
