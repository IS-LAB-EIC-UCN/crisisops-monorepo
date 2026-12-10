from functools import partial
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.modules.operations.integrations import (
    complete_assignment_in_group_c,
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
from crisisops.modules.operations.repository.hu01_operation import OperationsRepository
from crisisops.modules.operations.repository.hu02_mission import MissionsRepository
from crisisops.modules.operations.repository.hu04_assignment import AssignmentsRepository
from crisisops.modules.operations.service.hu01_operation import OperationsService
from crisisops.modules.operations.service.hu02_mission import MissionsService
from crisisops.modules.operations.service.hu03_availability import AvailabilityService
from crisisops.modules.operations.service.hu04_reservation import ReservationService
from crisisops.modules.operations.service.hu05_lifecycle import MissionLifecycleService
from crisisops.modules.operations.service.hu06_dispatch import DispatchService
from crisisops.modules.operations.service.hu07_closure import MissionClosureService
from crisisops.modules.operations.service.hu10_readjustment import MissionReadjustmentService

ACTOR_PATTERN = r"^[A-Za-z0-9_.-]{3,50}$"  # General: actor de la bitácora (HU-08)


def get_actor(  # General: actor de la bitácora (HU-08)
    x_actor: Annotated[
        str | None,
        Header(pattern=ACTOR_PATTERN, description="Usuario que hace la acción (bitácora)."),
    ] = None,
) -> str:
    """Quién hace la acción, para dejarlo en la bitácora; sin cabecera queda como system."""
    return x_actor or "system"


ActorDEP = Annotated[str, Depends(get_actor)]


def get_operations_service(  # HU-01, HU-08
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> OperationsService:
    """Crea el caso de uso para cada petición usando el repositorio local."""
    repository = OperationsRepository(db, actor)
    return OperationsService(
        partial(get_emergency_status_from_group_a, db),
        repository,
        get_resource_types=get_resource_types_from_group_b,
        get_personnel_profiles=partial(get_personnel_profiles_from_group_c, db),
    )


def get_missions_service(  # HU-02, HU-09
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> MissionsService:
    """Igual que get_operations_service, pero con el service y repositorio de misiones."""
    repository = MissionsRepository(db, actor)
    return MissionsService(
        partial(get_emergency_status_from_group_a, db),
        repository,
        get_resource_types=get_resource_types_from_group_b,
        get_personnel_profiles=partial(get_personnel_profiles_from_group_c, db),
    )


def get_reservation_service(  # HU-04
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> ReservationService:
    """Reserva de misiones (HU-04) con las integraciones de Grupo B y C."""
    return ReservationService(
        AssignmentsRepository(db, actor),
        get_available_resources=partial(get_available_resources_from_group_b, db),
        reserve_resource=partial(reserve_resource_in_group_b, db),
        release_resource=partial(release_resource_in_group_b, db),
        get_eligible_responders=partial(get_eligible_responders_from_group_c, db),
        create_assignment=partial(create_assignment_in_group_c, db),
        release_assignment=partial(release_assignment_in_group_c, db),
    )


def get_availability_service(  # HU-03
    db: Annotated[Session, Depends(get_db)],
) -> AvailabilityService:
    """Consulta de disponibilidad (HU-03) consultando a Grupo B y C."""
    return AvailabilityService(
        AssignmentsRepository(db),
        get_available_resources=partial(get_available_resources_from_group_b, db),
        get_eligible_responders=partial(get_eligible_responders_from_group_c, db),
    )


def get_lifecycle_service(  # HU-05
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> MissionLifecycleService:
    """Cambios de estado de una misión (HU-05)."""
    return MissionLifecycleService(AssignmentsRepository(db, actor))


def get_dispatch_service(  # HU-06
    db: Annotated[Session, Depends(get_db)], actor: ActorDEP
) -> DispatchService:
    return DispatchService(
        AssignmentsRepository(db, actor),
        partial(get_emergency_status_from_group_a, db),
        partial(deploy_resource_in_group_b, db),
        partial(undo_deploy_resource_in_group_b, db),
        partial(confirm_assignment_in_group_c, db),
        partial(undo_confirm_assignment_in_group_c, db),
    )


def get_closure_service(  # HU-07
    db: Annotated[Session, Depends(get_db)], actor: ActorDEP
) -> MissionClosureService:
    return MissionClosureService(
        AssignmentsRepository(db, actor),
        partial(release_resource_in_group_b, db),
        partial(release_assignment_in_group_c, db),
        partial(complete_assignment_in_group_c, db),
    )


def get_readjustment_service(  # HU-10
    db: Annotated[Session, Depends(get_db)],
    actor: ActorDEP,
) -> MissionReadjustmentService:
    """Reajuste de misiones (HU-10)."""
    return MissionReadjustmentService(
        AssignmentsRepository(db, actor),
        partial(release_resource_in_group_b, db),
        partial(release_assignment_in_group_c, db),
    )


ServiceDEP = Annotated[OperationsService, Depends(get_operations_service)]
MissionsServiceDEP = Annotated[MissionsService, Depends(get_missions_service)]
ReservationServiceDEP = Annotated[ReservationService, Depends(get_reservation_service)]
AvailabilityServiceDEP = Annotated[AvailabilityService, Depends(get_availability_service)]
LifecycleServiceDEP = Annotated[MissionLifecycleService, Depends(get_lifecycle_service)]
DispatchServiceDEP = Annotated[DispatchService, Depends(get_dispatch_service)]
ClosureServiceDEP = Annotated[MissionClosureService, Depends(get_closure_service)]
ReadjustmentServiceDEP = Annotated[MissionReadjustmentService, Depends(get_readjustment_service)]
