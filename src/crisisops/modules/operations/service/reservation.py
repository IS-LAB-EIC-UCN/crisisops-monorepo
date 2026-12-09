from collections.abc import Callable
from datetime import datetime

from crisisops.modules.operations.exceptions import (
    InvalidMissionState,
    MissingMissionWindow,
    MissionNotFound,
    NothingToReserve,
    ReservationRejected,
    ReservationServiceUnavailable,
)
from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.repository.assignment import AssignmentsRepository
from crisisops.modules.operations.schemas.assignment import AssignmentResponse


def unidades_faltantes(quantity: int, active: int) -> int:
    """Cuántas unidades le faltan a un requisito según sus asignaciones activas."""
    return max(quantity - active, 0)


def elegir_candidatos(available: list[int], in_use: list[int], missing: int) -> list[int]:
    """Elige los que faltan entre los disponibles, sin repetir los que D ya usa."""
    return [item for item in available if item not in in_use][:missing]


def validar_reservable(
    mission_id: int, status: MissionStatus | None, has_window: bool, missing: list[int]
) -> None:
    """Rechaza la reserva si la misión no existe, no está PLANNED, no tiene horario
    o no le falta nada. `missing` trae lo que falta de cada requisito."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status != MissionStatus.PLANNED:
        raise InvalidMissionState(
            f"La misión {mission_id} está {status.value}; solo se reserva en PLANNED."
        )
    if not has_window:
        raise MissingMissionWindow(f"La misión {mission_id} no tiene hora de inicio y de término.")
    if not missing:
        raise NothingToReserve(f"La misión {mission_id} no tiene requisitos.")
    if sum(missing) == 0:
        raise NothingToReserve(f"La misión {mission_id} ya tiene todos sus requisitos cubiertos.")


class ReservationService:
    """Reserva todo o nada de los recursos y el personal de una misión (HU-04).

    Primero reserva afuera (Grupo B y C) y después guarda en D. Si algo falla, libera lo
    reservado en este intento y no guarda nada.
    """

    def __init__(
        self,
        repository: AssignmentsRepository,
        get_available_resources: Callable[[str], list[int]],
        reserve_resource: Callable[[int], None],
        release_resource: Callable[[int], None],
        get_eligible_responders: Callable[[list[str], datetime, datetime], list[int]],
        create_assignment: Callable[[int, int, datetime, datetime], int],
        release_assignment: Callable[[int], None],
    ) -> None:
        self.repository = repository
        self._get_available_resources = get_available_resources
        self._reserve_resource = reserve_resource
        self._release_resource = release_resource
        self._get_eligible_responders = get_eligible_responders
        self._create_assignment = create_assignment
        self._release_assignment = release_assignment

    def reserve(self, mission_id: int) -> list[AssignmentResponse]:
        self.repository.bloquear_reservas()
        mission = self.repository.get_mission(mission_id)
        resources = mission.resource_requirements if mission else []
        personnel = mission.personnel_requirements if mission else []
        missing_resources = [
            unidades_faltantes(r.quantity, len(self.repository.active_resource_assignments(r.id)))
            for r in resources
        ]
        missing_personnel = [
            unidades_faltantes(p.quantity, len(self.repository.active_personnel_assignments(p.id)))
            for p in personnel
        ]
        validar_reservable(
            mission_id,
            mission.status if mission else None,
            bool(mission and mission.planned_start_at and mission.planned_end_at),
            missing_resources + missing_personnel,
        )

        # Cada reserva queda como (tipo, requisito, id del ítem, referencia en B o C).
        reserved: list[tuple[str, int, int, str]] = []
        try:
            in_use = list(self.repository.resources_in_use())
            for requirement, missing in zip(resources, missing_resources, strict=True):
                if missing == 0:
                    continue
                available = self._get_available_resources(requirement.resource_type)
                chosen = elegir_candidatos(available, in_use, missing)
                if len(chosen) < missing:
                    raise ReservationRejected(
                        f"Requisito {requirement.id}: Grupo B no tiene {missing} recurso(s) "
                        f"'{requirement.resource_type}' disponible(s)."
                    )
                for resource_id in chosen:
                    self._reserve_resource(resource_id)
                    reserved.append(("RESOURCE", requirement.id, resource_id, str(resource_id)))
                    in_use.append(resource_id)

            start, end = mission.planned_start_at, mission.planned_end_at
            busy = list(self.repository.responders_busy(start, end))
            for requirement, missing in zip(personnel, missing_personnel, strict=True):
                if missing == 0:
                    continue
                eligible = self._get_eligible_responders([requirement.profile], start, end)
                chosen = elegir_candidatos(eligible, busy, missing)
                if len(chosen) < missing:
                    raise ReservationRejected(
                        f"Requisito {requirement.id}: Grupo C no tiene {missing} persona(s) "
                        f"'{requirement.profile}' elegible(s) en ese horario."
                    )
                for responder_id in chosen:
                    assignment_id = self._create_assignment(responder_id, mission.id, start, end)
                    reserved.append(
                        ("PERSONNEL", requirement.id, responder_id, str(assignment_id))
                    )
                    busy.append(responder_id)

            saved = [self._save(*item) for item in reserved]
            self.repository.add_log(mission.operation_id, "MISSION_RESERVED", mission_id=mission.id)
            self.repository.commit()
        except (ConnectionError, TimeoutError) as error:
            self._undo(reserved)
            raise ReservationServiceUnavailable(
                "Grupo B o C no respondió; no se reservó nada."
            ) from error
        except Exception:
            self._undo(reserved)
            raise

        return saved

    def _save(
        self, kind: str, requirement_id: int, item_id: int, external_ref: str
    ) -> AssignmentResponse:
        if kind == "RESOURCE":
            assignment = self.repository.add_resource_assignment(
                requirement_id, item_id, external_ref
            )
        else:
            assignment = self.repository.add_personnel_assignment(
                requirement_id, item_id, external_ref
            )
        return AssignmentResponse(
            id=assignment.id,
            requirement_id=requirement_id,
            kind=kind,
            item_id=item_id,
            external_ref=external_ref,
            status=assignment.status,
        )

    def _undo(self, reserved: list[tuple[str, int, int, str]]) -> None:
        """Compensación: descarta lo guardado en D y libera afuera lo reservado."""
        self.repository.rollback()
        for kind, _requirement_id, item_id, external_ref in reserved:
            try:
                if kind == "RESOURCE":
                    self._release_resource(item_id)
                else:
                    self._release_assignment(int(external_ref))
            except Exception:
                # Si liberar también falla, se informa el error original de la reserva.
                continue
