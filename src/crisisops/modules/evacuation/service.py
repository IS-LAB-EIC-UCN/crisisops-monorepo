from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status

from crisisops.modules.evacuation.exceptions import (
    AdmisionNoEncontrada,
    EmergenciaNoCompatible,
    OcupacionInconsistente,
    OperacionDeOtraEmergencia,
    OperacionesNoDisponible,
    OperacionNoEncontrada,
    OrdenEvacuacionNoActiva,
    OrdenEvacuacionNoEncontrada,
    OrdenYaTieneMision,
    ReasignacionMismoRefugio,
    RefugioNoEncontrado,
    RefugioNoHabilitado,
    RefugioSinCupos,
    RolNoAutorizado,
    SalidaYaRegistrada,
    TransicionNoPermitida,
)
from crisisops.modules.evacuation.integrations import (
    ESTADOS_EMERGENCIA_COMPATIBLES,
    ROLES_GESTION_ORDENES,
    CurrentUser,
)
from crisisops.modules.evacuation.models import (
    AdmissionStatus,
    EvacuationOrder,
    EvacuationStatus,
    NotificationAttempt,
    ShelterStatus,
)
from crisisops.modules.evacuation.notifications import CanalNotificacion
from crisisops.modules.evacuation.repository import (
    AdmisionRepository,
    EstadoRefugioRepository,
    InstruccionesRepository,
    OrdenEvacuacionRepository,
    ReasignacionRepository,
    SalidaRepository,
    SituacionRepository,
)
from crisisops.modules.evacuation.schemas import (
    AdmisionOut,
    EstadoRefugioOut,
    EvacuationOut,
    InstruccionOut,
    MisionEvacuacionOut,
    MovimientoPersonasOut,
    ReasignacionOut,
    RefugioDisponibleOut,
    SalidaOut,
    SituacionRefugioOut,
)
from crisisops.shared.enums import Priority

ESTADOS_SIN_INGRESOS = (ShelterStatus.PLANNED.value, ShelterStatus.CLOSED.value)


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
    def __init__(self, repository: AdmisionRepository) -> None:
        self.repository = repository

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

            if refugio.status in ESTADOS_SIN_INGRESOS:
                raise RefugioNoHabilitado(refugio_id, refugio.status)

            cupos_disponibles = refugio.capacity - refugio.current_occupancy
            if personas > cupos_disponibles:
                raise RefugioSinCupos(refugio_id, max(0, cupos_disponibles), personas)

            admision = self.repository.guardar_admision(
                refugio_id=refugio.id,
                codigo_evacuado=codigo_evacuado,
                personas=personas,
            )
            refugio.current_occupancy += personas
            if refugio.current_occupancy == refugio.capacity:
                refugio.status = ShelterStatus.FULL.value

            self.repository.confirmar()
        except Exception:
            self.repository.deshacer()
            raise

        return AdmisionOut.model_validate(admision)


class SalidaService:
    """Historia 3: registrar la salida de una persona o grupo y liberar sus cupos."""

    def __init__(self, repository: SalidaRepository) -> None:
        self.repository = repository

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

            admision.status = AdmissionStatus.DEPARTED.value
            admision.departed_at = datetime.now(UTC)
            refugio.current_occupancy -= admision.people_count

            if (
                refugio.status == ShelterStatus.FULL.value
                and refugio.current_occupancy < refugio.capacity
            ):
                refugio.status = ShelterStatus.OPEN.value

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
    def __init__(self, repository: EstadoRefugioRepository) -> None:
        self.repository = repository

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


class ReasignacionService:
    def __init__(self, repository: ReasignacionRepository) -> None:
        self.repository = repository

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
    ) -> None:
        self.repository = repository
        self.obtener_estado_emergencia = obtener_estado_emergencia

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

        orden = self.repository.get_orden_para_actualizar(orden_id)
        if orden is None:
            raise OrdenEvacuacionNoEncontrada(orden_id)
        if orden.status not in ORIGENES_PERMITIDOS[destino]:
            raise TransicionNoPermitida(orden_id, orden.status, destino.value)

        orden.status = destino.value
        self.repository.confirmar()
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
