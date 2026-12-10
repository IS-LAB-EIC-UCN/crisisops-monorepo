"""Despacho de una misión READY con compensación de confirmaciones externas (HU-06)."""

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
from crisisops.modules.operations.repository.hu04_assignment import AssignmentsRepository


def validar_despachable(mission_id: int, status: MissionStatus | None) -> None:
    """Rechaza el despacho si la misión no existe o no está READY."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status != MissionStatus.READY:
        raise InvalidMissionState(f"La misión {mission_id} no está READY.")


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
        validar_despachable(mission_id, mission.status if mission else None)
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
            self.repository.add_log(
                mission.operation_id,
                "MISSION_DISPATCHED",
                mission_id=mission.id,
                previous_status=MissionStatus.READY.value,
                new_status=MissionStatus.DISPATCHED.value,
            )
            self.repository.commit()
        except Exception:
            self._undo(confirmed)
            raise
        return mission

    def _undo(self, confirmed: list[tuple[int, Callable[[int], None]]]) -> None:
        """Compensación: descarta lo hecho en D y revierte afuera lo ya confirmado."""
        self.repository.rollback()
        for external_id, undo in reversed(confirmed):
            try:
                undo(external_id)
            except Exception:
                # Si revertir también falla, se informa el error original del despacho.
                continue
