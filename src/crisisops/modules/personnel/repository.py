from datetime import datetime

from sqlalchemy import and_, exists, select, update

from crisisops.modules.personnel.models import (
    AssignmentStatus,
    Certification,
    MobilizationNotification,
    MobilizationStatus,
    PersonnelAssignment,
    Responder,
    ResponderSkill,
    ResponderUnavailability,
    Shift,
    Skill,
)
from crisisops.modules.personnel.schemas import RequisitosMisionTraducidos

_REQUISITOS_POR_MISION: dict[int, RequisitosMisionTraducidos] = {}


class PersonnelRepository:
    """Acceso a persistencia del módulo personnel."""

    def __init__(self, db):
        self.db = db

    # ---------- H01 ----------
    def get_overlapping_assignments(
        self, responder_id, start_time, end_time, exclude_assignment_id=None
    ):
        """Asignaciones activas del brigadista que se solapan con [start_time, end_time)."""
        stmt = select(PersonnelAssignment).where(
            PersonnelAssignment.responder_id == responder_id,
            PersonnelAssignment.status.not_in(
                [AssignmentStatus.COMPLETED, AssignmentStatus.CANCELLED]
            ),
        )
        return [
            a
            for a in self.db.scalars(stmt)
            if a.overlaps(start_time, end_time) and a.id != exclude_assignment_id
        ]

    def create_assignment(self, assignment: PersonnelAssignment) -> PersonnelAssignment:
        """Guarda una nueva asignación en la base de datos."""
        self.db.add(assignment)
        self.db.commit()
        self.db.refresh(assignment)
        return assignment

    def get_assignment(self, assignment_id: int) -> PersonnelAssignment | None:
        return self.db.get(PersonnelAssignment, assignment_id)

    def change_assignment_status(
        self, assignment_id: int, status: AssignmentStatus
    ) -> PersonnelAssignment | None:
        assignment = self.db.get(PersonnelAssignment, assignment_id)
        if assignment is None:
            return None
        assignment.status = status
        self.db.commit()
        self.db.refresh(assignment)
        return assignment

    # ---------- H02 (T2.3) ----------
    def get_active_responders(self):
        return list(self.db.scalars(select(Responder).where(Responder.is_active.is_(True))))
    
    # ------H06(T6.2)  -----------
    def find_active_responders_by_skills(
        self, skill_codes: list[str]
    ) -> list[Responder]:
        stmt = select(Responder).where(Responder.is_active.is_(True))

        for skill_code in dict.fromkeys(skill_codes):
            stmt = stmt.where(
                Responder.skills.any(ResponderSkill.skill_code == skill_code)
            )

        return list(self.db.scalars(stmt))

    def get_responder(self, responder_id: int) -> Responder | None:
        return self.db.scalars(select(Responder).where(Responder.id == responder_id)).first()

    def add_responder_skill(self, responder_skill: ResponderSkill) -> ResponderSkill:
        self.db.add(responder_skill)
        self.db.commit()
        self.db.refresh(responder_skill)
        return responder_skill

    def save_certification(self, certification: Certification) -> Certification:
        self.db.add(certification)
        self.db.commit()
        self.db.refresh(certification)
        return certification

    def get_active_responders_certifications(self) -> list[Certification]:
        stmt = (
            select(Certification)
            .join(Responder, Certification.responder_id == Responder.id)
            .where(Responder.is_active.is_(True))
        )
        return list(self.db.scalars(stmt).all())

    def get_responder_certifications(self, responder_id: int) -> list[Certification]:
        stmt = (
            select(Certification)
            .where(Certification.responder_id == responder_id)
            .order_by(Certification.expires_at)
        )
        return list(self.db.scalars(stmt).all())

    def get_skill(self, skill_code):
        """Competencia por código, o None."""
        return self.db.scalars(select(Skill).where(Skill.code == skill_code)).first()

    def responder_has_skill(self, responder_id, skill_code):
        """ResponderSkill si el brigadista tiene la competencia, o None."""
        stmt = select(ResponderSkill).where(
            ResponderSkill.responder_id == responder_id,
            ResponderSkill.skill_code == skill_code,
        )
        return self.db.scalars(stmt).first()

    def get_valid_certification(self, responder_id, skill_code, start_time, end_time):
        """Certificación vigente durante todo [start_time, end_time), o None."""
        stmt = select(Certification).where(
            Certification.responder_id == responder_id,
            Certification.skill_code == skill_code,
            Certification.issued_at <= start_time,
            Certification.expires_at >= end_time,
        )
        return self.db.scalars(stmt).first()

    def get_covering_shift(self, responder_id, start_time, end_time):
        """Turno que cubre completamente [start_time, end_time), o None."""
        stmt = select(Shift).where(
            Shift.responder_id == responder_id,
            Shift.start_time <= start_time,
            Shift.end_time >= end_time,
        )
        return self.db.scalars(stmt).first()

    def get_available_on_shift_responders(self, moment: datetime) -> list[Responder]:
        """Brigadistas con disponibilidad base activa, en turno vigente y sin asignación activa."""
        has_active_shift = exists(
            select(Shift.id).where(
                and_(
                    Shift.responder_id == Responder.id,
                    Shift.start_time <= moment,
                    Shift.end_time > moment,
                )
            )
        )

        has_active_assignment = exists(
            select(PersonnelAssignment.id).where(
                and_(
                    PersonnelAssignment.responder_id == Responder.id,
                    PersonnelAssignment.status.in_(
                        [AssignmentStatus.ACTIVE, AssignmentStatus.RESERVED]
                    ),
                    PersonnelAssignment.start_at <= moment,
                    PersonnelAssignment.end_at > moment,
                )
            )
        )

        stmt = select(Responder).where(
            Responder.is_active.is_(True),
            has_active_shift,
            ~has_active_assignment,
        )
        return list(self.db.scalars(stmt).all())

    def get_certification(
        self, responder_id: int, certification_id: int
    ) -> Certification | None:
        stmt = select(Certification).where(
            Certification.id == certification_id,
            Certification.responder_id == responder_id,
        )
        return self.db.scalars(stmt).first()

    def guardar_requisitos_mision(
        self, requisitos: RequisitosMisionTraducidos
    ) -> RequisitosMisionTraducidos:
        _REQUISITOS_POR_MISION[requisitos.mision_id] = requisitos
        return requisitos

    def obtener_requisitos_mision(
        self, mision_id: int
    ) -> RequisitosMisionTraducidos | None:
        return _REQUISITOS_POR_MISION.get(mision_id)

    @staticmethod
    def limpiar_requisitos_mision() -> None:
        _REQUISITOS_POR_MISION.clear()

    def save_unavailability(
        self, unavailability: ResponderUnavailability
    ) -> ResponderUnavailability:
        self.db.add(unavailability)
        self.db.commit()
        self.db.refresh(unavailability)
        return unavailability

    def get_responder_unavailabilities(self, responder_id: int) -> list[ResponderUnavailability]:
        stmt = (
            select(ResponderUnavailability)
            .where(ResponderUnavailability.responder_id == responder_id)
            .order_by(ResponderUnavailability.starts_at)
        )
        return list(self.db.scalars(stmt).all())

    def get_overlapping_unavailabilities(
        self, responder_id: int, start_time: datetime, end_time: datetime
    ) -> list[ResponderUnavailability]:
        stmt = (
            select(ResponderUnavailability)
            .where(
                ResponderUnavailability.responder_id == responder_id,
                ResponderUnavailability.starts_at < end_time,
                ResponderUnavailability.ends_at > start_time,
            )
            .order_by(ResponderUnavailability.starts_at)
        )
        return list(self.db.scalars(stmt).all())

    def get_unavailable_responder_ids(self, start_time: datetime, end_time: datetime) -> set[int]:
        stmt = select(ResponderUnavailability.responder_id).where(
            ResponderUnavailability.starts_at < end_time,
            ResponderUnavailability.ends_at > start_time,
        )
        return set(self.db.scalars(stmt).all())

    def create_mobilization_notification(
        self, notification: MobilizationNotification
    ) -> MobilizationNotification:

        self.db.add(notification)
        self.db.commit()
        self.db.refresh(notification)

        return notification

    def record_mobilization_response(
        self,
        responder_id: int,
        notification_id: int,
        token: str,
        response: MobilizationStatus,
        moment: datetime,
    ) -> MobilizationNotification | None:

        filters = (
            MobilizationNotification.id == notification_id,
            MobilizationNotification.responder_id == responder_id,
            MobilizationNotification.response_token == token,
        )

        stmt = (
            update(MobilizationNotification)
            .where(
                *filters,
                MobilizationNotification.status == MobilizationStatus.PENDING
            )
            .values(
                status=response,
                responded_at=moment
            )
        )

        self.db.execute(stmt)
        self.db.commit()

        return self.db.scalars(
            select(MobilizationNotification)
            .where(*filters)
            .execution_options(populate_existing=True)
        ).first()

    def get_mobilization_notifications(
        self, mission_id: int
    ) -> list[MobilizationNotification]:

        stmt = (
            select(MobilizationNotification)
            .where(MobilizationNotification.mission_id == mission_id)
            .order_by(MobilizationNotification.id)
        )

        return list(self.db.scalars(stmt))

    # tarea T10.1
    def get_responders_by_ids(self, responder_ids: list[int]) -> list[Responder]:
        """Obtiene los brigadistas correspondientes a una lista de IDs."""
        if not responder_ids:
            return []
        stmt = select(Responder).where(Responder.id.in_(responder_ids))
        return list(self.db.scalars(stmt))

    def get_existing_mission_notifications_for_responders(
        self, mission_id: int, responder_ids: list[int]
    ) -> list[MobilizationNotification]:
        """Busca notificaciones ya emitidas para esa misión y esos brigadistas."""
        if not responder_ids:
            return []
        stmt = select(MobilizationNotification).where(
            MobilizationNotification.mission_id == mission_id,
            MobilizationNotification.responder_id.in_(responder_ids),
        )
        return list(self.db.scalars(stmt))

    def create_mobilization_notifications_batch(
        self, notifications: list[MobilizationNotification]
    ) -> list[MobilizationNotification]:
        """Persiste en una única transacción todas las notificaciones de la brigada."""
        self.db.add_all(notifications)
        self.db.commit()
        for notification in notifications:
            self.db.refresh(notification)
        return notifications
