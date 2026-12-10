from crisisops.modules.operations.exceptions import (
    CatalogUnavailable,
    InvalidCatalogItem,
    InvalidMissionState,
    MissionNotFound,
)
from crisisops.modules.operations.models import (
    Mission,
    MissionPersonnelRequirement,
    MissionResourceRequirement,
    MissionStatus,
)
from crisisops.modules.operations.schemas.hu02_mission import MissionCreate
from crisisops.modules.operations.schemas.hu02_requirement import (
    PersonnelRequirementCreate,
    RequirementCreate,
    ResourceRequirementCreate,
)
from crisisops.modules.operations.service.hu01_operation import OperationsService


def validar_mision_editable(mission_id: int, status: MissionStatus) -> None:
    """Después de PLANNED no se agregan requisitos (regla propia del equipo)."""
    if status != MissionStatus.PLANNED:
        raise InvalidMissionState(
            f"La misión {mission_id} está {status.value}; solo se agregan requisitos en PLANNED."
        )


class MissionsService(OperationsService):
    """Casos de uso de misiones y requisitos (HU-02). Hereda constructor y get_operation."""

    def create_mission(self, operation_id: int, data: MissionCreate) -> Mission:
        """Crea una misión en estado PLANNED si existe la operación."""
        try:
            self.get_operation(operation_id)
            mission = self.repository.create_mission(
                operation_id=operation_id,
                name=data.name,
                priority=data.priority,
                status=MissionStatus.PLANNED,
                planned_start_at=data.planned_start_at,
                planned_end_at=data.planned_end_at,
            )
            self.repository.add_log(
                operation_id,
                "MISSION_CREATED",
                mission_id=mission.id,
                new_status=MissionStatus.PLANNED.value,
            )
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise

        return mission

    def get_mission(self, mission_id: int) -> Mission:  # HU-02, HU-09
        """Consulta una misión por ID con sus requisitos asociados."""
        mission = self.repository.get_mission(mission_id)
        if mission is None:
            raise MissionNotFound(f"La misión {mission_id} no existe.")
        return mission

    def list_missions(  # HU-09
        self,
        operation_id: int,
        status: MissionStatus | None = None,
    ) -> list[Mission]:
        """Lista las misiones de una operación, filtrando opcionalmente por estado."""
        self.get_operation(operation_id)
        return self.repository.list_missions_for_operation(operation_id, status)

    def add_requirement(
        self,
        mission_id: int,
        data: RequirementCreate,
    ) -> MissionResourceRequirement | MissionPersonnelRequirement:
        """Agrega un requisito de recurso o personal validando los catálogos."""
        mission = self.get_mission(mission_id)
        validar_mision_editable(mission_id, mission.status)

        try:
            if isinstance(data, ResourceRequirementCreate):
                try:
                    valid_resource_types = self._get_resource_types()
                except (ConnectionError, TimeoutError) as error:
                    raise CatalogUnavailable(
                        "No se pudo consultar el catálogo de Grupo B."
                    ) from error

                if data.resource_type not in valid_resource_types:
                    raise InvalidCatalogItem(
                        f"El tipo de recurso '{data.resource_type}' "
                        "no existe en el catálogo de Grupo B."
                    )

                requirement = self.repository.add_resource_requirement(
                    mission_id=mission_id,
                    resource_type=data.resource_type,
                    quantity=data.quantity,
                )
            elif isinstance(data, PersonnelRequirementCreate):
                try:
                    valid_personnel_profiles = self._get_personnel_profiles()
                except (ConnectionError, TimeoutError) as error:
                    raise CatalogUnavailable(
                        "No se pudo consultar el catálogo de Grupo C."
                    ) from error

                if data.profile not in valid_personnel_profiles:
                    raise InvalidCatalogItem(
                        f"El perfil de personal '{data.profile}' "
                        "no existe en el catálogo de Grupo C."
                    )

                requirement = self.repository.add_personnel_requirement(
                    mission_id=mission_id,
                    profile=data.profile,
                    quantity=data.quantity,
                )
            else:
                raise InvalidCatalogItem("Tipo de requisito no soportado.")

            self.repository.add_log(
                mission.operation_id, "MISSION_REQUIREMENT_ADDED", mission_id=mission_id
            )
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise

        return requirement
