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
    Shift,
    Skill,
)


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

    # ---------- H02 (T2.3) ----------
    def get_active_responders(self):
        """Brigadistas activos."""
        return list(self.db.scalars(select(Responder).where(Responder.is_active.is_(True))))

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
    

    def get_responder(self, responder_id: int):
        return self.db.get(Responder, responder_id)

    def get_certifications(self, responder_id: int):
        stmt = select(Certification).where(
            Certification.responder_id == responder_id
        ).order_by(Certification.id)

        return list(self.db.scalars(stmt))

    def get_certification(self, responder_id: int, certification_id: int):
        stmt = select(Certification).where(
            Certification.id == certification_id,
            Certification.responder_id == responder_id
        )

        return self.db.scalars(stmt).first()

    def save_certification(self, certification: Certification):
        self.db.add(certification)
        self.db.commit()
        self.db.refresh(certification)

        return certification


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