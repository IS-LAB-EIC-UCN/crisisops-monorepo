"""Contrato con el Grupo A (emergencias). Único punto de evacuación que lo importa.

Pendiente de acuerdo formal con el Grupo A (HU-10, T10.1):
- Existencia y estado de una emergencia: se consultan mediante su servicio.
- Zonas afectadas de una emergencia (HU-05, T5.2).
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
    "get_affected_zones_from_group_a",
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


def get_affected_zones_from_group_a(db: Session, emergency_id: str) -> set[str]:
    """Consulta las zonas afectadas de una emergencia en el módulo emergencies (Grupo A).

    Contrato acordado:
    - Entrada: `emergency_id` de la orden de evacuación.
    - Salida: conjunto de nombres/códigos de zonas afectadas registradas en Grupo A.
    - Si la emergencia no existe en Grupo A, retorna `set()`.
    - Si Grupo A aún no expone zonas afectadas o falla la conexión, lanza
      `ConnectionError` o `TimeoutError`.
    """
    try:
        parsed_emergency_id = int(emergency_id)
    except ValueError:
        return set()

    service = EmergenciesService(db)
    try:
        if hasattr(service, "get_affected_zones"):
            zones = service.get_affected_zones(parsed_emergency_id)
            return {str(zone).strip() for zone in zones if str(zone).strip()}

        emergency = service.get_or_raise(parsed_emergency_id)
    except EmergencyNotFound:
        return set()
    except SQLAlchemyTimeoutError as error:
        raise TimeoutError(
            "Se agotó el tiempo consultando las zonas afectadas de la emergencia "
            f"{emergency_id} en Grupo A."
        ) from error
    except SQLAlchemyError as error:
        raise ConnectionError(
            "No se pudieron consultar las zonas afectadas de la emergencia "
            f"{emergency_id} en Grupo A."
        ) from error

    raw_zones = getattr(emergency, "affected_zones", None)
    if raw_zones is None:
        raise ConnectionError(
            "El módulo de emergencias (Grupo A) aún no expone el catálogo de zonas afectadas."
        )

    result: set[str] = set()
    for zone in raw_zones:
        name = getattr(zone, "name", None) or getattr(zone, "zone_name", None) or str(zone)
        cleaned = str(name).strip()
        if cleaned:
            result.add(cleaned)
    return result


def obtener_emergencia_de_operacion(db: Session, operation_id: int) -> int | None:
    from crisisops.modules.operations.exceptions import OperationNotFound
    from crisisops.modules.operations.integrations import get_emergency_status_from_group_a
    from crisisops.modules.operations.repository.hu01_operation import OperationsRepository
    from crisisops.modules.operations.service.hu02_mission import MissionsService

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
    from crisisops.modules.operations.repository.hu02_mission import MissionsRepository
    from crisisops.modules.operations.schemas.hu02_mission import MissionCreate
    from crisisops.modules.operations.service.hu02_mission import MissionsService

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
