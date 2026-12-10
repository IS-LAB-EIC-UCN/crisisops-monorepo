"""Consulta de disponibilidad de una misión antes de reservar (HU-03).

Solo lee: pregunta a Grupo B y C qué hay libre y no reserva ni guarda nada. Usa el mismo
cálculo que la reserva de HU-04, así lo que responde coincide con lo que se podría reservar.
"""

from collections.abc import Callable
from datetime import datetime

from crisisops.modules.operations.exceptions import (
    AvailabilityUnavailable,
    MissingMissionWindow,
    MissionNotFound,
)
from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.repository.hu04_assignment import AssignmentsRepository
from crisisops.modules.operations.schemas.hu03_availability import (
    MissionAvailabilityResponse,
    PersonnelAvailability,
    ResourceAvailability,
)
from crisisops.modules.operations.service.hu04_reservation import (
    elegir_candidatos,
    unidades_faltantes,
)


def validar_consultable(mission_id: int, status: MissionStatus | None, has_window: bool) -> None:
    """Rechaza la consulta si la misión no existe o no tiene horario."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if not has_window:
        raise MissingMissionWindow(f"La misión {mission_id} no tiene hora de inicio y de término.")


def motivo_no_reservable(
    status: MissionStatus, faltantes: list[int], sin_disponibilidad: list[str]
) -> str | None:
    """Explica por qué la misión no puede reservarse; None si puede.

    `faltantes` trae las unidades que le faltan a cada requisito y `sin_disponibilidad`
    los requisitos para los que B o C no tienen suficiente.
    """
    if status != MissionStatus.PLANNED:
        return f"La misión está {status.value}; solo se reserva en PLANNED."
    if not faltantes:
        return "La misión no tiene requisitos."
    if sin_disponibilidad:
        return f"No hay disponibilidad suficiente para: {', '.join(sin_disponibilidad)}."
    if sum(faltantes) == 0:
        return "La misión ya tiene todos sus requisitos cubiertos."
    return None


class AvailabilityService:
    def __init__(
        self,
        repository: AssignmentsRepository,
        get_available_resources: Callable[[str], list[int]],
        get_eligible_responders: Callable[[list[str], datetime, datetime], list[int]],
    ) -> None:
        self.repository = repository
        self.get_available_resources = get_available_resources
        self.get_eligible_responders = get_eligible_responders

    def check(self, mission_id: int) -> MissionAvailabilityResponse:
        mission = self.repository.get_mission(mission_id)
        validar_consultable(
            mission_id,
            mission.status if mission else None,
            bool(mission and mission.planned_start_at and mission.planned_end_at),
        )
        start, end = mission.planned_start_at, mission.planned_end_at

        items: list[ResourceAvailability | PersonnelAvailability] = []
        faltantes: list[int] = []
        sin_disponibilidad: list[str] = []
        in_use = list(self.repository.resources_in_use())
        for requirement in mission.resource_requirements:
            active = len(self.repository.active_resource_assignments(requirement.id))
            missing = unidades_faltantes(requirement.quantity, active)
            libres = []
            if missing:
                available = self._consultar(
                    "B", self.get_available_resources, requirement.resource_type
                )
                libres = [item for item in available if item not in in_use]
                in_use += elegir_candidatos(available, in_use, missing)
            faltantes.append(missing)
            items.append(
                ResourceAvailability(
                    requirement_id=requirement.id,
                    resource_type=requirement.resource_type,
                    required_quantity=requirement.quantity,
                    available_quantity=active + len(libres),
                    is_available=len(libres) >= missing,
                )
            )
            if len(libres) < missing:
                sin_disponibilidad.append(
                    f"{requirement.resource_type} (requisito {requirement.id})"
                )

        busy = list(self.repository.responders_busy(start, end))
        for requirement in mission.personnel_requirements:
            active = len(self.repository.active_personnel_assignments(requirement.id))
            missing = unidades_faltantes(requirement.quantity, active)
            libres = []
            if missing:
                eligible = self._consultar(
                    "C", self.get_eligible_responders, [requirement.profile], start, end
                )
                libres = [item for item in eligible if item not in busy]
                busy += elegir_candidatos(eligible, busy, missing)
            faltantes.append(missing)
            items.append(
                PersonnelAvailability(
                    requirement_id=requirement.id,
                    profile=requirement.profile,
                    required_quantity=requirement.quantity,
                    available_quantity=active + len(libres),
                    is_available=len(libres) >= missing,
                )
            )
            if len(libres) < missing:
                sin_disponibilidad.append(f"{requirement.profile} (requisito {requirement.id})")

        reason = motivo_no_reservable(mission.status, faltantes, sin_disponibilidad)
        return MissionAvailabilityResponse(
            mission_id=mission.id,
            ready_to_reserve=reason is None,
            requirements=items,
            reason=reason,
        )

    def _consultar(self, grupo: str, consulta: Callable[..., list[int]], *args) -> list[int]:
        try:
            return consulta(*args)
        except (ConnectionError, TimeoutError) as error:
            raise AvailabilityUnavailable(
                f"Grupo {grupo} no respondió al consultar la disponibilidad."
            ) from error
