"""Cancelación, inicio y término de misiones con liberación de reservas (HU-07)."""

from collections.abc import Callable
from datetime import UTC, datetime

from crisisops.modules.operations.exceptions import (
    CancellationReasonRequired,
    InvalidMissionState,
    MissionNotFound,
    ReleaseUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, Mission, MissionStatus
from crisisops.modules.operations.repository.hu04_assignment import AssignmentsRepository


def validar_cancelacion(mission_id: int, status: MissionStatus | None, reason: str | None) -> None:
    """Rechaza cancelar una misión inexistente o terminada, o una ya despachada sin motivo."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status in (MissionStatus.COMPLETED, MissionStatus.CANCELLED):
        raise InvalidMissionState(f"La misión {mission_id} ya está terminada.")
    if status in (MissionStatus.DISPATCHED, MissionStatus.IN_PROGRESS) and not (
        reason and reason.strip()
    ):
        raise CancellationReasonRequired("Se requiere motivo para cancelar esta misión.")


def validar_estado(mission_id: int, status: MissionStatus | None, esperado: MissionStatus) -> None:
    """Rechaza la acción si la misión no existe o no está en el estado esperado."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status != esperado:
        raise InvalidMissionState(f"La misión {mission_id} no está {esperado.value}.")


class MissionClosureService:
    def __init__(
        self,
        repository: AssignmentsRepository,
        release_resource: Callable[[int], None],
        release_personnel: Callable[[int], None],
        complete_personnel: Callable[[int], None],
    ) -> None:
        self.repository = repository
        self.release_resource = release_resource
        self.release_personnel = release_personnel
        self.complete_personnel = complete_personnel

    def _release(self, mission: Mission, release_personnel: Callable[[int], None]) -> None:
        """Suelta en B y C lo asignado a la misión; en C se cancela o se completa."""
        assignments = [
            ("B", a.resource_id, a, self.release_resource)
            for r in mission.resource_requirements
            for a in r.assignments
            if a.status != AssignmentStatus.RELEASED
        ] + [
            ("C", int(a.external_ref), a, release_personnel)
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
        mission = self.repository.get_mission(mission_id)
        validar_cancelacion(mission_id, mission.status if mission else None, reason)
        try:
            self._release(mission, self.release_personnel)
            self._cambiar_estado(
                mission, MissionStatus.CANCELLED, "MISSION_CANCELLED", reason or None
            )
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def start(self, mission_id: int) -> Mission:
        mission = self.repository.get_mission(mission_id)
        validar_estado(mission_id, mission.status if mission else None, MissionStatus.DISPATCHED)
        try:
            self._cambiar_estado(mission, MissionStatus.IN_PROGRESS, "MISSION_STARTED")
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def complete(self, mission_id: int) -> Mission:
        mission = self.repository.get_mission(mission_id)
        validar_estado(mission_id, mission.status if mission else None, MissionStatus.IN_PROGRESS)
        try:
            self._release(mission, self.complete_personnel)
            self._cambiar_estado(mission, MissionStatus.COMPLETED, "MISSION_COMPLETED")
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return mission

    def _cambiar_estado(
        self, mission: Mission, nuevo: MissionStatus, evento: str, reason: str | None = None
    ) -> None:
        """Cambia el estado de la misión y lo deja en la bitácora (HU-08)."""
        anterior = mission.status
        mission.status = nuevo
        self.repository.add_log(
            mission.operation_id,
            evento,
            mission_id=mission.id,
            previous_status=anterior.value,
            new_status=nuevo.value,
            reason=reason,
        )
