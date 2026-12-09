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
