from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from crisisops.modules.evacuation.models import (
    AdmissionStatus,
    Alert,
    AlertAudience,
    AlertStatus,
    AlertType,
    AuditLog,
    EvacuationOrder,
    EvacuationZone,
    EvacueeRecord,
    FamilyGroup,
    NotificationAttempt,
    PeopleMovement,
    Shelter,
    ShelterAdmission,
    ShelterStatus,
)


class SituacionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_evacuations_by_status(self, status: str) -> list[EvacuationOrder]:
        stmt = select(EvacuationOrder).where(EvacuationOrder.status == status)
        return list(self.db.scalars(stmt).all())

    def get_vigente(
        self, refugio_id: int, ventana_tiempo: datetime
    ) -> tuple[Shelter | None, list[EvacuationOrder], list[PeopleMovement]]:

        refugio = self.db.get(Shelter, refugio_id)

        stmt_evacuaciones = select(EvacuationOrder)
        evacuaciones = list(self.db.scalars(stmt_evacuaciones).all())

        stmt_movimientos = select(PeopleMovement).where(
            PeopleMovement.recorded_at >= ventana_tiempo
        )
        if refugio is not None:
            stmt_movimientos = stmt_movimientos.where(
                (PeopleMovement.shelter_id == refugio_id)
                | (PeopleMovement.location == refugio.location)
            )
        movimientos = list(self.db.scalars(stmt_movimientos).all())

        return refugio, evacuaciones, movimientos


class SalidaRepository:
    """Persistencia de la Historia 3: registrar salidas de un refugio."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_refugio_bloqueado(self, refugio_id: int) -> Shelter | None:

        stmt = select(Shelter).where(Shelter.id == refugio_id).with_for_update()
        return self.db.scalars(stmt).first()

    def get_admision_bloqueada(self, admision_id: int) -> ShelterAdmission | None:
        stmt = (
            select(ShelterAdmission)
            .where(ShelterAdmission.id == admision_id)
            .with_for_update()
        )
        return self.db.scalars(stmt).first()

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()



class AdmisionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_refugio_bloqueado(self, refugio_id: int) -> Shelter | None:
        stmt = select(Shelter).where(Shelter.id == refugio_id).with_for_update()
        return self.db.scalars(stmt).first()

    def get_evacuado(self, codigo_evacuado: str) -> EvacueeRecord | None:
        stmt = select(EvacueeRecord).where(EvacueeRecord.evacuee_code == codigo_evacuado)
        return self.db.scalars(stmt).first()

    def tiene_admision_activa(self, codigo_evacuado: str) -> bool:
        stmt = select(ShelterAdmission.id).where(
            ShelterAdmission.evacuee_code == codigo_evacuado,
            ShelterAdmission.status == AdmissionStatus.ACTIVE.value,
        )
        return self.db.scalars(stmt).first() is not None

    def guardar_admision(
        self,
        refugio_id: int,
        codigo_evacuado: str,
        personas: int,
    ) -> ShelterAdmission:
        admision = ShelterAdmission(
            shelter_id=refugio_id,
            evacuee_code=codigo_evacuado,
            people_count=personas,
        )
        self.db.add(admision)
        self.db.flush()
        return admision

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()



class EstadoRefugioRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_refugio_bloqueado(self, refugio_id: int) -> Shelter | None:
        stmt = select(Shelter).where(Shelter.id == refugio_id).with_for_update()
        return self.db.scalars(stmt).first()

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()



class EvacuationZoneRepository:
    """Persistencia para asociar y consultar zonas evacuadas de una orden (HU-05)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_orden_bloqueada(self, orden_id: int) -> EvacuationOrder | None:
        stmt = select(EvacuationOrder).where(EvacuationOrder.id == orden_id).with_for_update()
        return self.db.scalars(stmt).first()

    def get_orden_con_zonas(self, orden_id: int) -> EvacuationOrder | None:
        stmt = (
            select(EvacuationOrder)
            .options(selectinload(EvacuationOrder.zones))
            .where(EvacuationOrder.id == orden_id)
            .execution_options(populate_existing=True)
        )
        return self.db.scalars(stmt).first()

    def get_zonas_de_orden(self, orden_id: int) -> list[EvacuationZone]:
        stmt = (
            select(EvacuationZone)
            .where(EvacuationZone.evacuation_order_id == orden_id)
            .order_by(EvacuationZone.id)
        )
        return list(self.db.scalars(stmt).all())

    def agregar_zonas(self, orden_id: int, zonas: list[str]) -> list[EvacuationZone]:
        nuevas = [
            EvacuationZone(evacuation_order_id=orden_id, zone_name=zona) for zona in zonas
        ]
        self.db.add_all(nuevas)
        self.db.flush()
        return nuevas

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()


class AlertRepository:
    """Persistencia de alertas simuladas en bandeja interna (HU-12)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_orden(self, orden_id: int) -> EvacuationOrder | None:
        return self.db.get(EvacuationOrder, orden_id)

    def get_alerta(self, alerta_id: int) -> Alert | None:
        return self.db.get(Alert, alerta_id)

    def crear_alerta(
        self,
        orden_id: int,
        tipo: AlertType,
        audiencia: AlertAudience,
        estado: AlertStatus,
        channel: str,
        mensaje: str | None,
    ) -> Alert:
        alerta = Alert(
            evacuation_order_id=orden_id,
            alert_type=tipo.value,
            audience=audiencia.value,
            status=estado.value,
            channel=channel,
            message=mensaje,
        )
        self.db.add(alerta)
        self.db.flush()
        return alerta

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()



class ReasignacionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_refugios_bloqueados(self, ids: Iterable[int]) -> dict[int, Shelter]:
        stmt = (
            select(Shelter)
            .where(Shelter.id.in_(sorted(set(ids))))
            .order_by(Shelter.id)
            .with_for_update()
        )
        return {refugio.id: refugio for refugio in self.db.scalars(stmt).all()}

    def get_admision_bloqueada(self, admision_id: int) -> ShelterAdmission | None:
        stmt = (
            select(ShelterAdmission)
            .where(ShelterAdmission.id == admision_id)
            .with_for_update()
        )
        return self.db.scalars(stmt).first()

    def guardar_admision(
        self,
        refugio_id: int,
        codigo_evacuado: str,
        personas: int,
    ) -> ShelterAdmission:
        admision = ShelterAdmission(
            shelter_id=refugio_id,
            evacuee_code=codigo_evacuado,
            people_count=personas,
        )
        self.db.add(admision)
        self.db.flush()
        return admision

    def listar_disponibles(self, personas: int) -> list[Shelter]:
        cupos = Shelter.capacity - Shelter.current_occupancy
        stmt = (
            select(Shelter)
            .where(Shelter.status == ShelterStatus.OPEN.value, cupos >= personas)
            .order_by(cupos.desc(), Shelter.id)
        )
        return list(self.db.scalars(stmt).all())

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()


class InstruccionesRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_orden(self, orden_id: int) -> EvacuationOrder | None:
        return self.db.get(EvacuationOrder, orden_id)

    def guardar_intento(self, intento: NotificationAttempt) -> NotificationAttempt:
        self.db.add(intento)
        self.db.flush()
        return intento

    def listar_intentos(self, orden_id: int) -> list[NotificationAttempt]:
        stmt = (
            select(NotificationAttempt)
            .where(NotificationAttempt.evacuation_order_id == orden_id)
            .order_by(NotificationAttempt.created_at.desc(), NotificationAttempt.id.desc())
        )
        return list(self.db.scalars(stmt).all())

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()
class OrdenEvacuacionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_orden_para_actualizar(self, orden_id: int) -> EvacuationOrder | None:
        stmt = select(EvacuationOrder).where(EvacuationOrder.id == orden_id).with_for_update()
        return self.db.scalars(stmt).first()

    def agregar(self, orden: EvacuationOrder) -> EvacuationOrder:
        self.db.add(orden)
        self.db.flush()
        return orden

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()


class AuditRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, entry: AuditLog) -> AuditLog:
        self.db.add(entry)
        self.db.flush()
        return entry

    def get_history(self, entity_type: str, entity_id: str) -> list[AuditLog]:
        statement = (
            select(AuditLog)
            .where(
                AuditLog.entity_type == entity_type,
                AuditLog.entity_id == entity_id,
            )
            .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
        )
        return list(self.db.scalars(statement).all())


class ShelterRepository:
    """Persistencia para el registro y administración de refugios (HU-09)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def crear_refugio(
        self,
        nombre: str,
        ubicacion: str,
        capacidad: int,
    ) -> Shelter:
        refugio = Shelter(
            name=nombre,
            location=ubicacion,
            capacity=capacidad,
            current_occupancy=0,
            status=ShelterStatus.PLANNED.value,
        )
        self.db.add(refugio)
        self.db.flush()
        return refugio

    def get_refugio_bloqueado(self, refugio_id: int) -> Shelter | None:
        stmt = (
            select(Shelter)
            .where(Shelter.id == refugio_id)
            .with_for_update()
        )
        return self.db.scalars(stmt).first()

    def confirmar(self) -> None:
        self.db.commit()

    def deshacer(self) -> None:
        self.db.rollback()


class EvacueeRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_evacuee_by_code(self, code: str) -> EvacueeRecord | None:
        stmt = select(EvacueeRecord).where(EvacueeRecord.evacuee_code == code)
        return self.db.scalars(stmt).first()

    def get_family_group(self, group_id: int) -> FamilyGroup | None:
        return self.db.get(FamilyGroup, group_id)

    def get_family_group_by_code(self, code: str) -> FamilyGroup | None:
        stmt = select(FamilyGroup).where(FamilyGroup.family_group_code == code)
        return self.db.scalars(stmt).first()

    def save_evacuee(self, evacuee: EvacueeRecord) -> EvacueeRecord:
        self.db.add(evacuee)
        self.db.flush()
        return evacuee

    def save_family_group(self, group: FamilyGroup) -> FamilyGroup:
        self.db.add(group)
        self.db.flush()
        return group

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
