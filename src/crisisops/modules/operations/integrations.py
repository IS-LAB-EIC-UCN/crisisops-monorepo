"""Contratos de D con otros grupos.

- Grupo A: estado de la emergencia (real).
- Grupo B: tipos y recursos disponibles (real); reservar, desplegar y liberar (simulado).
- Grupo C: personas elegibles (real); perfiles, asignar, confirmar y liberar (simulado).
- Grupo E: órdenes de evacuación activas (real).

Las funciones simuladas devuelven directamente lo que devolvería el otro grupo. Cuando ese
grupo lo implemente, se cambia el interior de la función para llamar a su service; el
nombre, los parámetros y lo que devuelve no cambian.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import count

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session

from crisisops.modules.emergencies.exceptions import (
    EmergencyNotFound as GroupAEmergencyNotFound,
)
from crisisops.modules.emergencies.service import EmergenciesService
from crisisops.modules.evacuation.models import EvacuationStatus
from crisisops.modules.evacuation.repository import SituacionRepository
from crisisops.modules.evacuation.service import SituacionService
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.service import PersonnelService
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import ResourceType
from crisisops.modules.resources.service import ResourcesService


def _consultar(grupo: str, consulta: Callable[[], list]) -> list:
    """Ejecuta una consulta real a otro grupo y traduce sus fallas de base de datos."""
    try:
        return consulta()
    except SQLAlchemyTimeoutError as error:
        raise TimeoutError(f"Se agotó el tiempo consultando a Grupo {grupo}.") from error
    except SQLAlchemyError as error:
        raise ConnectionError(f"No se pudo consultar a Grupo {grupo}.") from error


# Grupo A: emergencias (real)


def get_emergency_status_from_group_a(db: Session, emergency_id: int) -> str | None:
    """Consulta el estado de una emergencia usando el servicio real de Grupo A."""
    try:
        emergency = EmergenciesService(db).get_or_raise(emergency_id)
    except GroupAEmergencyNotFound:
        return None
    except SQLAlchemyTimeoutError as error:
        raise TimeoutError(
            f"Se agotó el tiempo consultando la emergencia {emergency_id} en Grupo A."
        ) from error
    except SQLAlchemyError as error:
        raise ConnectionError(
            f"No se pudo consultar la emergencia {emergency_id} en Grupo A."
        ) from error

    return emergency.status.value


# Grupo B: recursos


@dataclass
class SimulatedConfirmation:
    """Fallas configurables para probar el contrato simulado de B o C."""

    rejected_ids: set[int] = field(default_factory=set)
    unavailable_ids: set[int] = field(default_factory=set)
    confirmed_ids: set[int] = field(default_factory=set)

    def confirm(self, item_id: int) -> None:
        if item_id in self.unavailable_ids:
            raise ConnectionError(f"Reserva {item_id} no disponible")
        if item_id in self.rejected_ids:
            raise ValueError(f"Reserva {item_id} rechazada")
        self.confirmed_ids.add(item_id)

    def undo(self, item_id: int) -> None:
        self.confirmed_ids.discard(item_id)


resource_confirmation = SimulatedConfirmation()
personnel_confirmation = SimulatedConfirmation()


def get_resource_types_from_group_b() -> set[str]:
    """Real: tipos de recurso de Grupo B (`ResourceType`)."""
    return {tipo.value for tipo in ResourceType}


def get_available_resources_from_group_b(db: Session, tipo: str | None = None) -> list[int]:
    """Real: ids de los recursos DISPONIBLE del tipo pedido."""
    service = ResourcesService(ResourcesRepository(db))
    recursos = _consultar("B", lambda: service.listar_recursos_disponibles(tipo=tipo))
    return [recurso.id for recurso in recursos]


def reserve_resource_in_group_b(resource_id: int) -> None:
    """Simulado: Grupo B acepta la reserva (DISPONIBLE -> RESERVED)."""
    return None


def deploy_resource_in_group_b(resource_id: int) -> None:
    """Simulado: Grupo B acepta el despliegue (RESERVED -> DEPLOYED)."""
    resource_confirmation.confirm(resource_id)


def undo_deploy_resource_in_group_b(resource_id: int) -> None:
    """Simulado: revierte DEPLOYED a RESERVED si el despacho falla."""
    resource_confirmation.undo(resource_id)


def release_resource_in_group_b(resource_id: int) -> None:
    """Simulado: Grupo B libera el recurso (vuelve a DISPONIBLE)."""
    return None


# Grupo C: personal


def get_personnel_profiles_from_group_c() -> set[str]:
    """Simulado: C no permite listar sus `skills`; son los perfiles acordados con C."""
    return {"PARAMEDIC", "DRIVER", "FIREFIGHTER"}


def get_eligible_responders_from_group_c(
    db: Session, required_skills: list[str], start_time: datetime, end_time: datetime
) -> list[int]:
    """Real: ids de las personas elegibles según Grupo C."""
    service = PersonnelService(PersonnelRepository(db))
    responders = _consultar(
        "C",
        lambda: service.get_eligible_responders(
            required_skills=required_skills, start_time=start_time, end_time=end_time
        ),
    )
    return [responder.id for responder in responders]


_assignment_ids = count(1)


def create_assignment_in_group_c(
    responder_id: int, mission_id: int, start_at: datetime, end_at: datetime
) -> int:
    """Simulado: Grupo C crea la asignación en RESERVED y devuelve su id.

    C ya tiene `create_assignment`, pero la guarda como ACTIVE y no tiene cómo cancelarla,
    así que D no podría deshacer una reserva fallida. Se usa cuando C agregue la liberación.
    """
    return next(_assignment_ids)


def confirm_assignment_in_group_c(assignment_id: int) -> None:
    """Simulado: Grupo C confirma la asignación (RESERVED -> ACTIVE)."""
    personnel_confirmation.confirm(assignment_id)


def undo_confirm_assignment_in_group_c(assignment_id: int) -> None:
    """Simulado: revierte ACTIVE a RESERVED si el despacho falla."""
    personnel_confirmation.undo(assignment_id)


def release_assignment_in_group_c(assignment_id: int) -> None:
    """Simulado: Grupo C libera la asignación (pasa a CANCELLED)."""
    return None


# Grupo E: evacuación (real)


def get_active_evacuation_orders_from_group_e(db: Session) -> list[int]:
    """Real: ids de las órdenes de evacuación ACTIVE según Grupo E."""
    service = SituacionService(SituacionRepository(db))
    ordenes = _consultar(
        "E", lambda: service.listar_evacuaciones_vigentes(EvacuationStatus.ACTIVE)
    )
    return [orden.id for orden in ordenes]
