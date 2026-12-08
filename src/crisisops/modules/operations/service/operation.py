from collections.abc import Callable

from crisisops.modules.operations.exceptions import (
    EmergencyNotActive,
    EmergencyNotFound,
    EmergencyUnavailable,
    OperationNotFound,
)
from crisisops.modules.operations.integrations import (
    get_personnel_profiles_from_group_c,
    get_resource_types_from_group_b,
)
from crisisops.modules.operations.models import Operation, OperationLog
from crisisops.modules.operations.repository.operation import OperationsRepository
from crisisops.modules.operations.repository.operation_log import OperationLogsRepository
from crisisops.modules.operations.schemas.operation import OperationCreate


class OperationsService:
    """Casos de uso y reglas de negocio del módulo operations."""

    def __init__(
        self,
        get_emergency_status: Callable[[int], str | None],
        repository: OperationsRepository,
        get_resource_types: Callable[[], set[str]] = get_resource_types_from_group_b,
        get_personnel_profiles: Callable[[], set[str]] = get_personnel_profiles_from_group_c,
    ) -> None:
        self._get_emergency_status = get_emergency_status
        self._get_resource_types = get_resource_types
        self._get_personnel_profiles = get_personnel_profiles
        self.repository = repository
        self.operation_logs = (
            OperationLogsRepository(repository.db) if hasattr(repository, "db") else None
        )

    def _record_log(
        self,
        operation_id: int,
        event_type: str,
        mission_id: int | None = None,
        previous_status: str | None = None,
        new_status: str | None = None,
    ) -> OperationLog:
        """Registra el evento en la transacción actual."""
        if self.operation_logs is None:
            raise RuntimeError("La bitácora requiere un repositorio con sesión de base de datos.")
        return self.operation_logs.create_log(
            operation_id=operation_id,
            mission_id=mission_id,
            event_type=event_type,
            actor="system",
            previous_status=previous_status,
            new_status=new_status,
        )

    def validate_emergency(self, emergency_id: int) -> None:
        try:
            status = self._get_emergency_status(emergency_id)
        except (ConnectionError, TimeoutError) as error:
            raise EmergencyUnavailable(
                f"No se pudo consultar la emergencia {emergency_id}."
            ) from error

        if status is None:
            raise EmergencyNotFound(f"La emergencia {emergency_id} no existe.")
        if status != "ACTIVE":
            raise EmergencyNotActive(
                f"La emergencia {emergency_id} no está activa (estado: {status})."
            )

    def create_operation(self, data: OperationCreate) -> Operation:
        try:
            self.validate_emergency(data.emergency_id)
            operation = self.repository.create_operation(
                emergency_id=data.emergency_id, name=data.name, priority=data.priority
            )
            self._record_log(operation_id=operation.id, event_type="OPERATION_CREATED")
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise
        return operation

    def get_operation(self, operation_id: int) -> Operation:
        operation = self.repository.get_operation(operation_id)
        if operation is None:
            raise OperationNotFound(f"La operación {operation_id} no existe.")
        return operation

    def get_operation_log(self, operation_id: int) -> list[OperationLog]:
        self.get_operation(operation_id)
        return self.operation_logs.list_for_operation(operation_id)
