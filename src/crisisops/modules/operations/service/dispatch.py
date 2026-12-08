"""Despacho de una misión READY con compensación de confirmaciones externas."""

from collections.abc import Callable

from crisisops.modules.operations.exceptions import (
    ConfirmationRejected,
    ConfirmationUnavailable,
    EmergencyNotActive,
    EmergencyUnavailable,
    InvalidMissionState,
    MissionNotFound,
)
from crisisops.modules.operations.models import AssignmentStatus, Mission, MissionStatus
from crisisops.modules.operations.repository.assignment import AssignmentsRepository


class DispatchService:
    def __init__(
        self,
        repository: AssignmentsRepository,
        get_emergency_status: Callable[[int], str | None],
        confirm_resource: Callable[[int], None],
        undo_resource: Callable[[int], None],
        confirm_personnel: Callable[[int], None],
        undo_personnel: Callable[[int], None],
    ) -> None:
        self.repository = repository
        self.get_emergency_status = get_emergency_status
        self.confirm_resource = confirm_resource
        self.undo_resource = undo_resource
        self.confirm_personnel = confirm_personnel
        self.undo_personnel = undo_personnel

    def dispatch(self, mission_id: int) -> Mission:
        mission = self.repository.get_mission(mission_id)
        if mission is None:
            raise MissionNotFound(f"La misión {mission_id} no existe.")
        if mission.status != MissionStatus.READY:
            raise InvalidMissionState(f"La misión {mission_id} no está READY.")
        try:
            emergency_status = self.get_emergency_status(mission.operation.emergency_id)
        except (ConnectionError, TimeoutError) as error:
            raise EmergencyUnavailable("Grupo A no responde.") from error
        if emergency_status != "ACTIVE":
            raise EmergencyNotActive("La emergencia ya no está ACTIVE.")

        assignments = [
            ("B", a.resource_id, a, self.confirm_resource, self.undo_resource)
            for r in mission.resource_requirements
            for a in r.assignments
            if a.status == AssignmentStatus.RESERVED
        ] + [
            ("C", int(a.external_ref), a, self.confirm_personnel, self.undo_personnel)
            for r in mission.personnel_requirements
            for a in r.assignments
            if a.status == AssignmentStatus.RESERVED
        ]
        confirmed = []
        try:
            for group, external_id, assignment, confirm, undo in assignments:
                try:
                    confirm(external_id)
                except (ConnectionError, TimeoutError) as error:
                    raise ConfirmationUnavailable(
                        f"Grupo {group} no responde al confirmar {external_id}."
                    ) from error
                except Exception as error:
                    raise ConfirmationRejected(
                        f"Falló confirmación de Grupo {group}, reserva {external_id}."
                    ) from error
                confirmed.append((external_id, undo))
                assignment.status = AssignmentStatus.CONFIRMED
            mission.status = MissionStatus.DISPATCHED
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            for external_id, undo in reversed(confirmed):
                undo(external_id)
            raise
        return mission
