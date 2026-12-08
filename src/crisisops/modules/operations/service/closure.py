"""Cancelación, inicio y término de misiones con liberación de reservas."""

from collections.abc import Callable
from datetime import UTC, datetime

from crisisops.modules.operations.exceptions import (
    CancellationReasonRequired,
    InvalidMissionState,
    MissionNotFound,
    ReleaseUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, Mission, MissionStatus
from crisisops.modules.operations.repository.assignment import AssignmentsRepository


class MissionClosureService:
    def __init__(
        self,
        repository: AssignmentsRepository,
        release_resource: Callable[[int], None],
        release_personnel: Callable[[int], None],
    ) -> None:
        self.repository = repository
        self.release_resource = release_resource
        self.release_personnel = release_personnel

    def _mission(self, mission_id: int) -> Mission:
        mission = self.repository.get_mission(mission_id)
        if mission is None:
            raise MissionNotFound(f"La misión {mission_id} no existe.")
        return mission

    def _release(self, mission: Mission) -> None:
        assignments = [
            ("B", a.resource_id, a, self.release_resource)
            for r in mission.resource_requirements
            for a in r.assignments
            if a.status != AssignmentStatus.RELEASED
        ] + [
            ("C", int(a.external_ref), a, self.release_personnel)
            for r in mission.personnel_requirements
            for a in r.assignments
            if a.status != AssignmentStatus.RELEASED
        ]
        for group, external_id, _assignment, release in assignments:
            try:
                release(external_id)
            except (ConnectionError, TimeoutError) as error:
                raise ReleaseUnavailable(
                    f"Grupo {group} no responde al liberar {external_id}."
                ) from error
        now = datetime.now(UTC)
        for _group, _external_id, assignment, _release in assignments:
            assignment.status = AssignmentStatus.RELEASED
            assignment.released_at = now

    def cancel(self, mission_id: int, reason: str | None = None) -> Mission:
        mission = self._mission(mission_id)
        if mission.status in (MissionStatus.COMPLETED, MissionStatus.CANCELLED):
            raise InvalidMissionState(f"La misión {mission_id} ya está terminada.")
        if mission.status in (MissionStatus.DISPATCHED, MissionStatus.IN_PROGRESS) and not (
            reason and reason.strip()
        ):
            raise CancellationReasonRequired("Se requiere motivo para cancelar esta misión.")
        try:
            self._release(mission)
            mission.status = MissionStatus.CANCELLED
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def start(self, mission_id: int) -> Mission:
        mission = self._mission(mission_id)
        if mission.status != MissionStatus.DISPATCHED:
            raise InvalidMissionState(f"La misión {mission_id} no está DISPATCHED.")
        try:
            mission.status = MissionStatus.IN_PROGRESS
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def complete(self, mission_id: int) -> Mission:
        mission = self._mission(mission_id)
        if mission.status != MissionStatus.IN_PROGRESS:
            raise InvalidMissionState(f"La misión {mission_id} no está IN_PROGRESS.")
        try:
            self._release(mission)
            mission.status = MissionStatus.COMPLETED
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission
