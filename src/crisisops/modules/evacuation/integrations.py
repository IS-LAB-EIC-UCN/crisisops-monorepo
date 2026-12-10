"""Contrato con el Grupo A (emergencias). Único punto de evacuación que lo importa.

Pendiente de acuerdo formal con el Grupo A (HU-10, T10.1):
- Existencia y estado de una emergencia: se consultan mediante su servicio.
- Usuario y rol: cabeceras `X-Actor` y `X-Actor-Role`, sin autenticación.
"""

from functools import partial

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session

from crisisops.modules.emergencies.actor import CurrentUser, get_current_user
from crisisops.modules.emergencies.enums import EmergencyStatus, Role
from crisisops.modules.emergencies.exceptions import EmergencyNotFound
from crisisops.modules.emergencies.service import EmergenciesService

__all__ = [
    "ESTADOS_EMERGENCIA_COMPATIBLES",
    "ROLES_GESTION_ORDENES",
    "CurrentUser",
    "crear_mision_evacuacion",
    "get_current_user",
    "obtener_emergencia_de_operacion",
    "obtener_estado_emergencia",
]

ESTADOS_EMERGENCIA_COMPATIBLES = frozenset(
    {EmergencyStatus.VALIDATED.value, EmergencyStatus.ACTIVE.value}
)
ROLES_GESTION_ORDENES = frozenset({Role.COORDINATOR})


def obtener_estado_emergencia(db: Session, emergency_id: int) -> str | None:
    """Estado actual de la emergencia, o None si no existe."""
    try:
        return EmergenciesService(db).get_or_raise(emergency_id).status.value
    except EmergencyNotFound:
        return None


def obtener_emergencia_de_operacion(db: Session, operation_id: int) -> int | None:
    from crisisops.modules.operations.exceptions import OperationNotFound
    from crisisops.modules.operations.integrations import get_emergency_status_from_group_a
    from crisisops.modules.operations.repository.operation import OperationsRepository
    from crisisops.modules.operations.service.mission import MissionsService

    service = MissionsService(
        partial(get_emergency_status_from_group_a, db), OperationsRepository(db)
    )
    try:
        return service.get_operation(operation_id).emergency_id
    except OperationNotFound:
        return None
    except SQLAlchemyTimeoutError as error:
        raise TimeoutError(
            f"Se agotó el tiempo consultando la operación {operation_id} en Grupo D."
        ) from error
    except SQLAlchemyError as error:
        raise ConnectionError(
            f"No se pudo consultar la operación {operation_id} en Grupo D."
        ) from error


def crear_mision_evacuacion(
    db: Session, operation_id: int, nombre: str, prioridad: str, actor: str
) -> int:
    from crisisops.modules.operations.integrations import get_emergency_status_from_group_a
    from crisisops.modules.operations.repository.mission import MissionsRepository
    from crisisops.modules.operations.schemas.mission import MissionCreate
    from crisisops.modules.operations.service.mission import MissionsService

    service = MissionsService(
        partial(get_emergency_status_from_group_a, db), MissionsRepository(db, actor)
    )
    try:
        mission = service.create_mission(
            operation_id, MissionCreate(name=nombre, priority=prioridad)
        )
    except SQLAlchemyTimeoutError as error:
        raise TimeoutError(
            f"Se agotó el tiempo creando la misión en la operación {operation_id} de Grupo D."
        ) from error
    except SQLAlchemyError as error:
        raise ConnectionError(
            f"No se pudo crear la misión en la operación {operation_id} de Grupo D."
        ) from error
    return mission.id
