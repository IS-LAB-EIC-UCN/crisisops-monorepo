from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from crisisops.modules.evacuation.models import (
    EvacuationOrder,
    PeopleMovement,
    Shelter,
    ShelterAdmission,
    EvacueeRecord,
    FamilyGroup,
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


class EvacueeRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_evacuee_by_code(self, code: str) -> EvacueeRecord | None:
        stmt = select(EvacueeRecord).where(
            EvacueeRecord.evacuee_code == code
        )
        return self.db.scalars(stmt).first()

    def get_family_group(self, group_id: int) -> FamilyGroup | None:
        return self.db.get(FamilyGroup, group_id)

    def get_family_group_by_code(self, code: str) -> FamilyGroup | None:
        stmt = select(FamilyGroup).where(
            FamilyGroup.family_group_code == code
        )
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

    def update_evacuee(self, evacuee: EvacueeRecord) -> EvacueeRecord:
        self.db.add(evacuee)
        self.db.flush()
        return evacuee
    