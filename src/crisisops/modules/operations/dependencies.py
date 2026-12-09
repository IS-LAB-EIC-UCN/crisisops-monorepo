from functools import partial
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.modules.operations.integrations import (
    confirm_assignment_in_group_c,
    create_assignment_in_group_c,
    deploy_resource_in_group_b,
    get_available_resources_from_group_b,
    get_eligible_responders_from_group_c,
    get_emergency_status_from_group_a,
    get_personnel_profiles_from_group_c,
    get_resource_types_from_group_b,
    release_assignment_in_group_c,
    release_resource_in_group_b,
    reserve_resource_in_group_b,
    undo_confirm_assignment_in_group_c,
    undo_deploy_resource_in_group_b,
)
from crisisops.modules.operations.repository.assignment import AssignmentsRepository
from crisisops.modules.operations.repository.mission import MissionsRepository
from crisisops.modules.operations.repository.operation import OperationsRepository
from crisisops.modules.operations.service.availability import AvailabilityService
from crisisops.modules.operations.service.closure import MissionClosureService
from crisisops.modules.operations.service.dispatch import DispatchService
from crisisops.modules.operations.service.lifecycle import MissionLifecycleService
from crisisops.modules.operations.service.mission import MissionsService
from crisisops.modules.operations.service.operation import OperationsService
from crisisops.modules.operations.service.readjustment import MissionReadjustmentService
from crisisops.modules.operations.service.reservation import ReservationService

ACTOR_PATTERN = r"^[A-Za-z0-9_.-]{3,50}$"


def get_actor(
    x_actor: Annotated[
        str | None,
        Header(pattern=ACTOR_PATTERN, description="Usuario que hace la acción (bitácora)."),
    ] = None,
) -> str:
    """Quién hace la acción, para dejarlo en la bitácora; sin cabecera queda como system."""
    return x_actor or "system"


ActorDEP = Annotated[str, Depends(get_actor)]


def get_operations_service(
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> OperationsService:
    """Crea el caso de uso para cada petición usando el repositorio local."""
    repository = OperationsRepository(db, actor)
    return OperationsService(
        partial(get_emergency_status_from_group_a, db),
        repository,
        get_resource_types=get_resource_types_from_group_b,
        get_personnel_profiles=get_personnel_profiles_from_group_c,
    )


def get_missions_service(
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> MissionsService:
    """Igual que get_operations_service, pero con el service y repositorio de misiones."""
    repository = MissionsRepository(db, actor)
    return MissionsService(
        partial(get_emergency_status_from_group_a, db),
        repository,
        get_resource_types=get_resource_types_from_group_b,
        get_personnel_profiles=get_personnel_profiles_from_group_c,
    )


def get_reservation_service(
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> ReservationService:
    """Reserva de misiones (HU-04) con las integraciones de Grupo B y C."""
    return ReservationService(
        AssignmentsRepository(db, actor),
        get_available_resources=partial(get_available_resources_from_group_b, db),
        reserve_resource=reserve_resource_in_group_b,
        release_resource=release_resource_in_group_b,
        get_eligible_responders=partial(get_eligible_responders_from_group_c, db),
        create_assignment=create_assignment_in_group_c,
        release_assignment=release_assignment_in_group_c,
    )


def get_availability_service(
    db: Annotated[Session, Depends(get_db)],
) -> AvailabilityService:
    """Consulta de disponibilidad (HU-03) con las consultas reales de Grupo B y C."""
    return AvailabilityService(
        AssignmentsRepository(db),
        get_available_resources=partial(get_available_resources_from_group_b, db),
        get_eligible_responders=partial(get_eligible_responders_from_group_c, db),
    )


def get_lifecycle_service(
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> MissionLifecycleService:
    """Cambios de estado de una misión (HU-05)."""
    return MissionLifecycleService(AssignmentsRepository(db, actor))


def get_dispatch_service(
    db: Annotated[Session, Depends(get_db)], actor: ActorDEP
) -> DispatchService:
    return DispatchService(
        AssignmentsRepository(db, actor),
        partial(get_emergency_status_from_group_a, db),
        deploy_resource_in_group_b,
        undo_deploy_resource_in_group_b,
        confirm_assignment_in_group_c,
        undo_confirm_assignment_in_group_c,
    )


def get_closure_service(
    db: Annotated[Session, Depends(get_db)], actor: ActorDEP
) -> MissionClosureService:
    return MissionClosureService(
        AssignmentsRepository(db, actor),
        release_resource_in_group_b,
        release_assignment_in_group_c,
    )


def get_readjustment_service(
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> MissionReadjustmentService:
    """Reajuste de misiones (HU-10)."""
    return MissionReadjustmentService(
        AssignmentsRepository(db, actor),
        release_resource_in_group_b,
        release_assignment_in_group_c,
    )


ServiceDEP = Annotated[OperationsService, Depends(get_operations_service)]
MissionsServiceDEP = Annotated[MissionsService, Depends(get_missions_service)]
ReservationServiceDEP = Annotated[ReservationService, Depends(get_reservation_service)]
AvailabilityServiceDEP = Annotated[AvailabilityService, Depends(get_availability_service)]
LifecycleServiceDEP = Annotated[MissionLifecycleService, Depends(get_lifecycle_service)]
DispatchServiceDEP = Annotated[DispatchService, Depends(get_dispatch_service)]
ClosureServiceDEP = Annotated[MissionClosureService, Depends(get_closure_service)]
ReadjustmentServiceDEP = Annotated[MissionReadjustmentService, Depends(get_readjustment_service)]
