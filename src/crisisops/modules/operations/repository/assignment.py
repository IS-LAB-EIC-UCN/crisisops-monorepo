from datetime import datetime

from sqlalchemy import func, select

from crisisops.modules.operations.models import (
    AssignmentStatus,
    Mission,
    MissionPersonnelAssignment,
    MissionPersonnelRequirement,
    MissionResourceAssignment,
)
from crisisops.modules.operations.repository.mission import MissionsRepository

ACTIVE_STATUSES = (AssignmentStatus.RESERVED, AssignmentStatus.CONFIRMED)
LLAVE_BLOQUEO_RESERVAS = 4004


class AssignmentsRepository(MissionsRepository):
    """Acceso a persistencia de asignaciones (HU-04). Hereda misiones, commit y rollback."""

    def bloquear_reservas(self) -> None:
        """Hace que otra reserva de D espere hasta que esta termine con commit o rollback.

        Así dos reservas al mismo tiempo no ven libre el mismo recurso o la misma persona.
        """
        if self.db.get_bind().dialect.name != "postgresql":
            return
        self.db.execute(select(func.pg_advisory_xact_lock(LLAVE_BLOQUEO_RESERVAS)))

    def active_resource_assignments(self, requirement_id: int) -> list[MissionResourceAssignment]:
        statement = select(MissionResourceAssignment).where(
            MissionResourceAssignment.requirement_id == requirement_id,
            MissionResourceAssignment.status.in_(ACTIVE_STATUSES),
        )
        return list(self.db.scalars(statement))

    def active_personnel_assignments(
        self, requirement_id: int
    ) -> list[MissionPersonnelAssignment]:
        statement = select(MissionPersonnelAssignment).where(
            MissionPersonnelAssignment.requirement_id == requirement_id,
            MissionPersonnelAssignment.status.in_(ACTIVE_STATUSES),
        )
        return list(self.db.scalars(statement))

    def resources_in_use(self) -> set[int]:
        """Recursos de B que D ya tiene asignados y activos en cualquier misión."""
        statement = select(MissionResourceAssignment.resource_id).where(
            MissionResourceAssignment.status.in_(ACTIVE_STATUSES)
        )
        return set(self.db.scalars(statement))

    def responders_busy(self, start: datetime, end: datetime) -> set[int]:
        """Personas de C que D ya asignó a misiones cuyo horario se cruza con [start, end)."""
        statement = (
            select(MissionPersonnelAssignment.responder_id)
            .join(MissionPersonnelAssignment.requirement)
            .join(MissionPersonnelRequirement.mission)
            .where(
                MissionPersonnelAssignment.status.in_(ACTIVE_STATUSES),
                Mission.planned_start_at < end,
                Mission.planned_end_at > start,
            )
        )
        return set(self.db.scalars(statement))

    def add_resource_assignment(
        self, requirement_id: int, resource_id: int, external_ref: str
    ) -> MissionResourceAssignment:
        assignment = MissionResourceAssignment(
            requirement_id=requirement_id,
            resource_id=resource_id,
            external_ref=external_ref,
            status=AssignmentStatus.RESERVED,
        )
        self.db.add(assignment)
        self.db.flush()
        self.db.refresh(assignment)
        return assignment

    def add_personnel_assignment(
        self, requirement_id: int, responder_id: int, external_ref: str
    ) -> MissionPersonnelAssignment:
        assignment = MissionPersonnelAssignment(
            requirement_id=requirement_id,
            responder_id=responder_id,
            external_ref=external_ref,
            status=AssignmentStatus.RESERVED,
        )
        self.db.add(assignment)
        self.db.flush()
        self.db.refresh(assignment)
        return assignment

    # HU-10: liberación suelta

    def get_resource_assignment(self, assignment_id: int) -> MissionResourceAssignment | None:
        return self.db.get(MissionResourceAssignment, assignment_id)

    def get_personnel_assignment(self, assignment_id: int) -> MissionPersonnelAssignment | None:
        return self.db.get(MissionPersonnelAssignment, assignment_id)
