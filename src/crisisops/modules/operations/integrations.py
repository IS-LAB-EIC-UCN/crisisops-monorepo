"""Contratos de D con otros grupos. General: cada función indica su HU.

- Grupo A: estado de la emergencia (HU-01 y HU-06).
- Grupo B: tipos, recursos disponibles, reservar, desplegar y liberar (HU-02 a HU-07, HU-10).
- Grupo C: perfiles, personas elegibles y asignaciones (HU-02 a HU-07, HU-10).
- Grupo E: órdenes de evacuación activas (HU-09).

Las consultas usan la sesión de D. Los cambios en B y C se hacen con una sesión aparte,
porque esos grupos hacen commit en cada cambio. El detalle de cada contrato está en
`contratos/`.
"""

from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session

from crisisops.core.exceptions import DomainError
from crisisops.modules.emergencies.exceptions import (
    EmergencyNotFound as GroupAEmergencyNotFound,
)
from crisisops.modules.emergencies.service import EmergenciesService
from crisisops.modules.evacuation.models import EvacuationStatus
from crisisops.modules.evacuation.repository import SituacionRepository
from crisisops.modules.evacuation.service import SituacionService
from crisisops.modules.operations.exceptions import ReservationRejected
from crisisops.modules.personnel.models import AssignmentStatus as EstadoAsignacionC
from crisisops.modules.personnel.models import Skill
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import AssignmentCreate
from crisisops.modules.personnel.service import PersonnelNotFoundError, PersonnelService
from crisisops.modules.resources.exceptions import RecursoNoEncontrado, TransicionNoPermitida
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import ResourceStatus, ResourceType
from crisisops.modules.resources.service import ResourcesService

Resultado = TypeVar("Resultado")


def _consultar(grupo: str, consulta: Callable[[], list]) -> list:
    """General: ejecuta una consulta a otro grupo y traduce sus fallas de base de datos."""
    try:
        return consulta()
    except SQLAlchemyTimeoutError as error:
        raise TimeoutError(f"Se agotó el tiempo consultando a Grupo {grupo}.") from error
    except SQLAlchemyError as error:
        raise ConnectionError(f"No se pudo consultar a Grupo {grupo}.") from error


def _en_sesion_aparte(grupo: str, db: Session, cambio: Callable[[Session], Resultado]) -> Resultado:
    """General: hace un cambio en otro grupo con una sesión propia sobre la misma base.

    B y C hacen commit (o rollback) en cada cambio. Con la sesión de D confirmarían, o
    descartarían, lo que D lleva a medias y soltarían el bloqueo de reservas; con una
    sesión aparte solo afectan lo suyo.
    """
    with Session(db.get_bind()) as sesion:
        try:
            return cambio(sesion)
        except SQLAlchemyTimeoutError as error:
            raise TimeoutError(f"Se agotó el tiempo esperando a Grupo {grupo}.") from error
        except SQLAlchemyError as error:
            raise ConnectionError(f"No se pudo hacer el cambio en Grupo {grupo}.") from error


# Grupo A: emergencias


def get_emergency_status_from_group_a(db: Session, emergency_id: int) -> str | None:  # HU-01, HU-06
    """Consulta el estado de una emergencia usando el service de Grupo A."""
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


def get_resource_types_from_group_b() -> set[str]:  # HU-02
    """Tipos de recurso de Grupo B (`ResourceType`)."""
    return {tipo.value for tipo in ResourceType}


def get_available_resources_from_group_b(db: Session, tipo: str | None = None) -> list[int]:
    """HU-03 y HU-04: ids de los recursos DISPONIBLE del tipo pedido."""
    service = ResourcesService(ResourcesRepository(db))
    recursos = _consultar("B", lambda: service.listar_recursos_disponibles(tipo=tipo))
    return [recurso.id for recurso in recursos]


def _escribir_en_b(db: Session, cambio: Callable[[ResourcesService], Resultado]) -> Resultado:
    """General: hace un cambio en Grupo B con el service de B y una sesión aparte."""
    return _en_sesion_aparte(
        "B", db, lambda sesion: cambio(ResourcesService(ResourcesRepository(sesion)))
    )


def reserve_resource_in_group_b(db: Session, resource_id: int) -> None:  # HU-04
    """Grupo B reserva el recurso (DISPONIBLE -> RESERVED).

    El service de B no tiene `reservar`, así que se usa el cambio de estado de su
    repositorio: solo cambia si el recurso sigue DISPONIBLE, igual que su transición
    "reservar". Si otro lo tomó antes, la reserva se rechaza con 409.
    """

    def reservar(sesion: Session) -> None:
        reservado = ResourcesRepository(sesion).cambiar_estado(
            resource_id, ResourceStatus.DISPONIBLE.value, ResourceStatus.RESERVED.value
        )
        if not reservado:
            raise ReservationRejected(
                f"Grupo B no pudo reservar el recurso {resource_id}: ya no está disponible."
            )

    _en_sesion_aparte("B", db, reservar)


def deploy_resource_in_group_b(db: Session, resource_id: int) -> None:  # HU-06
    """Grupo B despliega el recurso al despachar (RESERVED -> DEPLOYED)."""
    _escribir_en_b(db, lambda service: service.desplegar(resource_id))


def undo_deploy_resource_in_group_b(db: Session, resource_id: int) -> None:  # HU-06
    """Grupo B revierte el despliegue si el despacho falla (DEPLOYED -> RESERVED)."""
    _escribir_en_b(db, lambda service: service.deshacer_despliegue(resource_id))


def release_resource_in_group_b(db: Session, resource_id: int) -> None:  # HU-04, HU-07, HU-10
    """Grupo B libera el recurso (RESERVED o DEPLOYED -> DISPONIBLE).

    Si B responde que no está reservado ni desplegado, o que no existe, ya no queda nada que
    liberar: se toma como liberado, para poder reintentar un cierre que se cayó a medias.
    """

    def liberar(service: ResourcesService) -> None:
        with suppress(TransicionNoPermitida, RecursoNoEncontrado):
            service.liberar(resource_id)

    _escribir_en_b(db, liberar)


# Grupo C: personal


def get_personnel_profiles_from_group_c(db: Session) -> set[str]:  # HU-02
    """Códigos de las competencias (`skills`) registradas en Grupo C.

    C no tiene un método para listarlas, así que se leen con su modelo, sin modificarlo.
    """
    codigos = _consultar("C", lambda: list(db.scalars(select(Skill.code))))
    return set(codigos)


def get_eligible_responders_from_group_c(  # HU-03, HU-04
    db: Session, required_skills: list[str], start_time: datetime, end_time: datetime
) -> list[int]:
    """Ids de las personas elegibles según Grupo C."""
    service = PersonnelService(PersonnelRepository(db))
    responders = _consultar(
        "C",
        lambda: service.get_eligible_responders(
            required_skills=required_skills, start_time=start_time, end_time=end_time
        ),
    )
    return [responder.id for responder in responders]


def _escribir_en_c(db: Session, cambio: Callable[[PersonnelService], Resultado]) -> Resultado:
    """General: hace un cambio en Grupo C con el service de C y una sesión aparte."""
    return _en_sesion_aparte(
        "C", db, lambda sesion: cambio(PersonnelService(PersonnelRepository(sesion)))
    )


def _cambiar_estado_en_c(  # General: cambios en C
    db: Session, assignment_id: int, estado: EstadoAsignacionC, ignorar_inexistente: bool
) -> None:
    """Cambia el estado de una asignación en C.

    Al liberar o completar, si C ya no tiene la asignación no queda nada que soltar.
    """

    def cambiar(service: PersonnelService) -> None:
        try:
            service.change_assignment_status(assignment_id, estado)
        except PersonnelNotFoundError:
            if not ignorar_inexistente:
                raise

    _escribir_en_c(db, cambiar)


def create_assignment_in_group_c(  # HU-04
    db: Session, responder_id: int, mission_id: int, start_at: datetime, end_at: datetime
) -> int:
    """Grupo C crea la asignación, la deja RESERVED y devuelve su id.

    C crea las asignaciones como ACTIVE, así que se pasa a RESERVED enseguida. Si C rechaza
    a la persona (por ejemplo, porque ya tiene otra asignación en ese horario), la reserva
    se rechaza con 409.
    """

    def crear(service: PersonnelService) -> int:
        datos = AssignmentCreate(mission_id=mission_id, start_at=start_at, end_at=end_at)
        try:
            assignment_id = service.create_assignment(responder_id, datos).id
        except (DomainError, ValueError) as error:
            raise ReservationRejected(
                f"Grupo C no pudo asignar a la persona {responder_id}: {error}"
            ) from error
        try:
            service.change_assignment_status(assignment_id, EstadoAsignacionC.RESERVED)
        except Exception:
            # Para no dejar a la persona ocupada en C con una asignación que D no guardó.
            with suppress(Exception):
                service.change_assignment_status(assignment_id, EstadoAsignacionC.CANCELLED)
            raise
        return assignment_id

    return _escribir_en_c(db, crear)


def confirm_assignment_in_group_c(db: Session, assignment_id: int) -> None:  # HU-06
    """Grupo C confirma la asignación al despachar (RESERVED -> ACTIVE)."""
    _cambiar_estado_en_c(db, assignment_id, EstadoAsignacionC.ACTIVE, ignorar_inexistente=False)


def undo_confirm_assignment_in_group_c(db: Session, assignment_id: int) -> None:  # HU-06
    """Grupo C revierte la confirmación si el despacho falla (ACTIVE -> RESERVED)."""
    _cambiar_estado_en_c(db, assignment_id, EstadoAsignacionC.RESERVED, ignorar_inexistente=False)


def release_assignment_in_group_c(db: Session, assignment_id: int) -> None:  # HU-04, HU-07, HU-10
    """Grupo C libera la asignación al cancelar o reajustar (pasa a CANCELLED)."""
    _cambiar_estado_en_c(db, assignment_id, EstadoAsignacionC.CANCELLED, ignorar_inexistente=True)


def complete_assignment_in_group_c(db: Session, assignment_id: int) -> None:  # HU-07
    """Grupo C cierra la asignación cuando la misión termina (pasa a COMPLETED)."""
    _cambiar_estado_en_c(db, assignment_id, EstadoAsignacionC.COMPLETED, ignorar_inexistente=True)


# Grupo E: evacuación


def get_active_evacuation_orders_from_group_e(db: Session) -> list[int]:  # HU-09
    """Ids de las órdenes de evacuación ACTIVE según Grupo E."""
    service = SituacionService(SituacionRepository(db))
    ordenes = _consultar("E", lambda: service.listar_evacuaciones_vigentes(EvacuationStatus.ACTIVE))
    return [orden.id for orden in ordenes]
