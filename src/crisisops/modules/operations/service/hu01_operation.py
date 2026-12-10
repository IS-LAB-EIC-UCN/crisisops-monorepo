from collections.abc import Callable

from crisisops.modules.operations.exceptions import (
    EmergencyNotActive,
    EmergencyNotFound,
    EmergencyUnavailable,
    OperationNotFound,
)
from crisisops.modules.operations.integrations import get_resource_types_from_group_b
from crisisops.modules.operations.models import Operation, OperationLog
from crisisops.modules.operations.repository.hu01_operation import OperationsRepository
from crisisops.modules.operations.schemas.hu01_operation import OperationCreate


def sin_catalogo_de_personal() -> set[str]:
    """Valor por defecto: el catálogo de C se lee de la base, así que hay que entregarlo.

    `dependencies.py` lo entrega con `partial(get_personnel_profiles_from_group_c, db)`.
    Quien arma el service sin él (por ejemplo, Grupo E al crear misiones) no agrega requisitos.
    """
    raise ConnectionError("No se entregó la consulta del catálogo de Grupo C.")


class OperationsService:
    """Casos de uso y reglas de negocio del módulo operations."""

    def __init__(
        self,
        get_emergency_status: Callable[[int], str | None],
        repository: OperationsRepository,
        get_resource_types: Callable[[], set[str]] = get_resource_types_from_group_b,
        get_personnel_profiles: Callable[[], set[str]] = sin_catalogo_de_personal,
    ) -> None:
        self._get_emergency_status = get_emergency_status
        self._get_resource_types = get_resource_types
        self._get_personnel_profiles = get_personnel_profiles
        self.repository = repository

    def validate_emergency(self, emergency_id: int) -> None:  # HU-01, HU-06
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
            self.repository.add_log(operation.id, "OPERATION_CREATED")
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

    def get_operation_log(self, operation_id: int) -> list[OperationLog]:  # HU-08
        """Bitácora de la operación en el orden en que ocurrieron los eventos (HU-08)."""
        self.get_operation(operation_id)
        return self.repository.list_logs(operation_id)
