from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status

from crisisops.modules.evacuation.exceptions import (
    AdmisionNoEncontrada,
    OcupacionInconsistente,
    RefugioNoEncontrado,
    RefugioNoHabilitado,
    RefugioSinCupos,
    SalidaYaRegistrada,
    EvacueeAlreadyAssigned,
    EvacueeAlreadyExists,
    FamilyGroupAlreadyExists,
    FamilyGroupNotFound,
)
from crisisops.modules.evacuation.models import (
    AdmissionStatus,
    EvacuationOrder,
    EvacuationStatus,
    ShelterStatus,
    FamilyGroup,
    EvacueeRecord,
)
from crisisops.modules.evacuation.repository import (
    AdmisionRepository,
    EstadoRefugioRepository,
    EvacueeRepository,
    SalidaRepository,
    SituacionRepository,
)
from crisisops.modules.evacuation.schemas import (
    AdmisionOut,
    EstadoRefugioOut,
    EvacuationOut,
    MovimientoPersonasOut,
    SalidaOut,
    SituacionRefugioOut,
)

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

    def registrar_evacuado(
        self,
        codigo: str,
        family_group_id: int | None = None,
    ) -> EvacueeRecord:
        try:
            if self.repository.get_evacuee_by_code(codigo):
                raise EvacueeAlreadyExists(codigo)

            if family_group_id is not None:
                grupo = self.repository.get_family_group(family_group_id)
                if grupo is None:
                    raise FamilyGroupNotFound(family_group_id)

            evacuado = EvacueeRecord(
                evacuee_code=codigo,
                family_group_id=family_group_id,
            )

            self.repository.save_evacuee(evacuado)
            self.repository.commit()
            return evacuado

        except Exception:
            self.repository.rollback()
            raise

    def asignar_evacuado_a_grupo(
        self,
        codigo: str,
        family_group_id: int,
    ) -> EvacueeRecord:
        try:
            evacuado = self.repository.get_evacuee_by_code(codigo)

            if evacuado is None:
                raise HTTPException(
                    status_code=404,
                    detail="El evacuado no existe.",
                )

            grupo = self.repository.get_family_group(family_group_id)

            if grupo is None:
                raise FamilyGroupNotFound(family_group_id)

            if evacuado.family_group_id is not None:
                if evacuado.family_group_id != family_group_id:
                    raise EvacueeAlreadyAssigned(codigo)

                return evacuado

            evacuado.family_group_id = family_group_id
            self.repository.update_evacuee(evacuado)
            self.repository.commit()

            return evacuado

        except Exception:
            self.repository.rollback()
            raise
