from crisisops.modules.operations.exceptions import (
    InvalidMissionState,
    MissionNotFound,
    MissionRequirementsNotCovered,
)
from crisisops.modules.operations.models import Mission, MissionStatus
from crisisops.modules.operations.repository.hu04_assignment import AssignmentsRepository
from crisisops.modules.operations.service.hu04_reservation import unidades_faltantes


def validar_preparacion(
    mission_id: int, status: MissionStatus | None, faltantes: list[tuple[str, int]]
) -> None:
    """Rechaza pasar a READY si la misión no existe, no está PLANNED, no tiene requisitos
    o le falta algo. `faltantes` trae (requisito, unidades que faltan) de cada requisito."""
    if status is None:
        raise MissionNotFound(f"La misión {mission_id} no existe.")
    if status != MissionStatus.PLANNED:
        raise InvalidMissionState(
            f"La misión {mission_id} está {status.value}; solo pasa a READY desde PLANNED."
        )
    if not faltantes:
        raise MissionRequirementsNotCovered(f"La misión {mission_id} no tiene requisitos.")
    pendientes = [f"{requisito} ({falta})" for requisito, falta in faltantes if falta > 0]
    if pendientes:
        raise MissionRequirementsNotCovered(
            f"A la misión {mission_id} le falta cubrir: {', '.join(pendientes)}."
        )


class MissionLifecycleService:
    """Cambios de estado de una misión: pasar a READY (HU-05)."""

    def __init__(self, repository: AssignmentsRepository) -> None:
        self.repository = repository

    def prepare(self, mission_id: int) -> Mission:
        mission = self.repository.get_mission(mission_id)
        faltantes = []
        if mission is not None:
            for requirement in mission.resource_requirements:
                active = len(self.repository.active_resource_assignments(requirement.id))
                faltantes.append(
                    (requirement.resource_type, unidades_faltantes(requirement.quantity, active))
                )
            for requirement in mission.personnel_requirements:
                active = len(self.repository.active_personnel_assignments(requirement.id))
                faltantes.append(
                    (requirement.profile, unidades_faltantes(requirement.quantity, active))
                )
        validar_preparacion(mission_id, mission.status if mission else None, faltantes)

        try:
            mission.status = MissionStatus.READY
            self.repository.add_log(
                mission.operation_id,
                "MISSION_READY",
                mission_id=mission.id,
                previous_status=MissionStatus.PLANNED.value,
                new_status=MissionStatus.READY.value,
            )
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise

        return mission
