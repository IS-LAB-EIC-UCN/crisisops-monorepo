"""Contratos explícitos del módulo evacuation (Grupo E) con otros grupos.

T5.2 — Integración con Grupo A (emergencies):
Consultar las zonas afectadas declaradas para una emergencia sin acoplarse
al repository o modelos internos del otro módulo.
"""

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session

from crisisops.modules.emergencies.exceptions import (
    EmergencyNotFound as GroupAEmergencyNotFound,
)
from crisisops.modules.emergencies.service import EmergenciesService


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
    except GroupAEmergencyNotFound:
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
"""Contrato con el Grupo A (emergencias). Único punto de evacuación que lo importa.

Pendiente de acuerdo formal con el Grupo A (HU-10, T10.1):
- Existencia y estado de una emergencia: se consultan mediante su servicio.
- Usuario y rol: cabeceras `X-Actor` y `X-Actor-Role`, sin autenticación.
"""

from sqlalchemy.orm import Session

from crisisops.modules.emergencies.actor import CurrentUser, get_current_user
from crisisops.modules.emergencies.enums import EmergencyStatus, Role
from crisisops.modules.emergencies.exceptions import EmergencyNotFound
from crisisops.modules.emergencies.service import EmergenciesService

__all__ = [
    "ESTADOS_EMERGENCIA_COMPATIBLES",
    "ROLES_GESTION_ORDENES",
    "CurrentUser",
    "get_current_user",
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
