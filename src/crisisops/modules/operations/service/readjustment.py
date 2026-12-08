"""Reajuste de una misión: cambio de prioridad y liberación de una asignación (HU-10)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from crisisops.modules.operations.exceptions import (
    AssignmentAlreadyReleased,
    AssignmentNotFound,
    InvalidMissionState,
    MissionNotFound,
    ReleaseUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, Mission, MissionStatus
from crisisops.modules.operations.repository.assignment import AssignmentsRepository
from crisisops.modules.operations.repository.operation_log import OperationLogsRepository
from crisisops.shared.enums import Priority

AssignmentKind = Literal["resource", "personnel"]


def validar_cambio_prioridad(mission_id: int, status: MissionStatus | None) -> None:
    """Rechaza cambiar la prioridad de una misión inexistente o terminada."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status in (MissionStatus.COMPLETED, MissionStatus.CANCELLED):
        raise InvalidMissionState(f"La misión {mission_id} ya está terminada.")


def validar_liberacion(mission_id: int, status: MissionStatus | None) -> None:
    """Solo se libera una asignación suelta en PLANNED o READY."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status not in (MissionStatus.PLANNED, MissionStatus.READY):
        raise InvalidMissionState(
            f"La misión {mission_id} está {status.value}; "
            "solo se libera una asignación en PLANNED o READY."
        )


class MissionReadjustmentService:
    def __init__(
        self,
        repository: AssignmentsRepository,
        release_resource: Callable[[int], None],
        release_personnel: Callable[[int], None],
    ) -> None:
        self.repository = repository
        self.release_resource = release_resource
        self.release_personnel = release_personnel
        self.logs = OperationLogsRepository(repository.db)

    def _log(self, mission: Mission, event_type: str, previous: str, new: str) -> None:
        self.logs.create_log(
            operation_id=mission.operation_id,
            mission_id=mission.id,
            event_type=event_type,
            actor="system",
            previous_status=previous,
            new_status=new,
        )

    def change_priority(self, mission_id: int, priority: Priority) -> Mission:
        mission = self.repository.get_mission(mission_id)
        validar_cambio_prioridad(mission_id, mission.status if mission else None)
        try:
            previous = mission.priority
            mission.priority = priority
            self._log(mission, "PRIORITY_CHANGED", previous.value, priority.value)
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def release_assignment(
        self, mission_id: int, kind: AssignmentKind, assignment_id: int
    ) -> Mission:
        mission = self.repository.get_mission(mission_id)
        validar_liberacion(mission_id, mission.status if mission else None)

        if kind == "resource":
            assignment = self.repository.get_resource_assignment(assignment_id)
        else:
            assignment = self.repository.get_personnel_assignment(assignment_id)
        if assignment is None or assignment.requirement.mission_id != mission_id:
            raise AssignmentNotFound(
                f"La asignación {assignment_id} no existe en la misión {mission_id}."
            )
        if assignment.status == AssignmentStatus.RELEASED:
            raise AssignmentAlreadyReleased(f"La asignación {assignment_id} ya fue liberada.")

        try:
            self._release_in_group(kind, assignment)
            previous = assignment.status
            assignment.status = AssignmentStatus.RELEASED
            assignment.released_at = datetime.now(UTC)
            self._log(
                mission,
                f"{kind.upper()}_ASSIGNMENT_RELEASED",
                previous.value,
                AssignmentStatus.RELEASED.value,
            )
            # La sesión no hace autoflush: sin esto la cobertura contaría la liberada.
            self.repository.db.flush()
            if mission.status == MissionStatus.READY and not self._covered(mission):
                mission.status = MissionStatus.PLANNED
                self._log(
                    mission,
                    "MISSION_STATUS_CHANGED",
                    MissionStatus.READY.value,
                    MissionStatus.PLANNED.value,
                )
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def _release_in_group(self, kind: AssignmentKind, assignment) -> None:
        # B identifica por recurso; C, por el id de su asignación (igual que en HU-07).
        if kind == "resource":
            group, item_id, release = "B", assignment.resource_id, self.release_resource
        else:
            group, release = "C", self.release_personnel
            item_id = int(assignment.external_ref)
        try:
            release(item_id)
        except (ConnectionError, TimeoutError) as error:
            raise ReleaseUnavailable(f"Grupo {group} no responde al liberar {item_id}.") from error

    def _covered(self, mission: Mission) -> bool:
        return all(
            len(self.repository.active_resource_assignments(r.id)) >= r.quantity
            for r in mission.resource_requirements
        ) and all(
            len(self.repository.active_personnel_assignments(r.id)) >= r.quantity
            for r in mission.personnel_requirements
        )
