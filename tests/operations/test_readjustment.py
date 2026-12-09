"""Pruebas unitarias de HU-10: reajustar asignaciones al cambiar la prioridad (#78)."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from crisisops.modules.operations.exceptions import (
    AssignmentAlreadyReleased,
    AssignmentNotFound,
    InvalidMissionState,
    MissionNotFound,
    ReleaseUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.service.readjustment import (
    MissionReadjustmentService,
    validar_cambio_prioridad,
    validar_liberacion,
)
from crisisops.shared.enums import Priority


def crear_servicio(status: MissionStatus, release_resource: Mock | None = None) -> tuple:
    """Misión 7 que necesita un vehículo y lo tiene asignado (recurso 11)."""
    asignacion = SimpleNamespace(
        resource_id=11,
        status=AssignmentStatus.RESERVED,
        released_at=None,
        requirement=SimpleNamespace(mission_id=7),
    )
    mission = SimpleNamespace(
        id=7,
        operation_id=3,
        priority=Priority.LOW,
        status=status,
        resource_requirements=[SimpleNamespace(id=1, quantity=1)],
        personnel_requirements=[],
    )
    repository = Mock()
    repository.get_mission.return_value = mission
    repository.get_resource_assignment.return_value = asignacion
    repository.active_resource_assignments.side_effect = lambda _: (
        [] if asignacion.status == AssignmentStatus.RELEASED else [asignacion]
    )
    service = MissionReadjustmentService(repository, release_resource or Mock(), Mock())
    return service, repository, mission, asignacion


def eventos(repository: Mock) -> list[tuple]:
    return [
        (c.args[1], c.kwargs["previous_status"], c.kwargs["new_status"])
        for c in repository.add_log.call_args_list
    ]


@pytest.mark.parametrize(
    ("status", "expected_error"),
    [
        (None, MissionNotFound),
        (MissionStatus.COMPLETED, InvalidMissionState),
        (MissionStatus.CANCELLED, InvalidMissionState),
    ],
)
def test_no_cambia_prioridad_de_mision_inexistente_o_terminada(status, expected_error) -> None:
    with pytest.raises(expected_error):
        validar_cambio_prioridad(7, status)


@pytest.mark.parametrize(
    "status",
    [
        MissionStatus.DISPATCHED,
        MissionStatus.IN_PROGRESS,
        MissionStatus.COMPLETED,
        MissionStatus.CANCELLED,
    ],
)
def test_no_libera_asignacion_fuera_de_planned_o_ready(status) -> None:
    with pytest.raises(InvalidMissionState):
        validar_liberacion(7, status)


def test_cambiar_prioridad_registra_la_anterior_la_nueva_y_el_motivo() -> None:
    service, repository, _, _ = crear_servicio(MissionStatus.IN_PROGRESS)

    result = service.change_priority(7, Priority.CRITICAL, "El fuego cruzó la ruta")

    assert result.priority == Priority.CRITICAL
    assert eventos(repository) == [("MISSION_PRIORITY_CHANGED", "LOW", "CRITICAL")]
    assert repository.add_log.call_args.kwargs["reason"] == "El fuego cruzó la ruta"
    repository.commit.assert_called_once()


def test_liberar_en_ready_devuelve_la_mision_a_planned() -> None:
    release_resource = Mock()
    service, repository, mission, asignacion = crear_servicio(MissionStatus.READY, release_resource)

    service.release_assignment(7, "resource", 5)

    assert mission.status == MissionStatus.PLANNED
    assert asignacion.status == AssignmentStatus.RELEASED
    release_resource.assert_called_once_with(11)
    assert eventos(repository) == [
        ("MISSION_RESOURCE_RELEASED", "RESERVED", "RELEASED"),
        ("MISSION_BACK_TO_PLANNED", "READY", "PLANNED"),
    ]
    repository.commit.assert_called_once()


def test_no_libera_asignacion_de_otra_mision() -> None:
    service, _, _, asignacion = crear_servicio(MissionStatus.READY)
    asignacion.requirement.mission_id = 99

    with pytest.raises(AssignmentNotFound):
        service.release_assignment(7, "resource", 5)


def test_no_libera_dos_veces() -> None:
    service, _, _, asignacion = crear_servicio(MissionStatus.PLANNED)
    asignacion.status = AssignmentStatus.RELEASED

    with pytest.raises(AssignmentAlreadyReleased):
        service.release_assignment(7, "resource", 5)


def test_grupo_b_sin_respuesta_no_cambia_nada() -> None:
    service, repository, mission, asignacion = crear_servicio(
        MissionStatus.READY, Mock(side_effect=ConnectionError("caído"))
    )

    with pytest.raises(ReleaseUnavailable):
        service.release_assignment(7, "resource", 5)

    assert mission.status == MissionStatus.READY
    assert asignacion.status == AssignmentStatus.RESERVED
    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()
    repository.rollback.assert_called_once()


def test_liberar_en_planned_deja_la_mision_en_planned() -> None:
    service, repository, mission, asignacion = crear_servicio(MissionStatus.PLANNED)

    service.release_assignment(7, "resource", 5)

    assert mission.status == MissionStatus.PLANNED
    assert asignacion.status == AssignmentStatus.RELEASED
    assert eventos(repository) == [("MISSION_RESOURCE_RELEASED", "RESERVED", "RELEASED")]


def test_liberar_personal_avisa_a_grupo_c_con_su_asignacion() -> None:
    service, repository, _, _ = crear_servicio(MissionStatus.PLANNED)
    conductor = SimpleNamespace(
        external_ref="33",
        status=AssignmentStatus.CONFIRMED,
        released_at=None,
        requirement=SimpleNamespace(mission_id=7),
    )
    repository.get_personnel_assignment.return_value = conductor

    service.release_assignment(7, "personnel", 8)

    service.release_personnel.assert_called_once_with(33)
    assert conductor.status == AssignmentStatus.RELEASED
    assert eventos(repository) == [("MISSION_PERSONNEL_RELEASED", "CONFIRMED", "RELEASED")]


def test_no_libera_asignacion_inexistente() -> None:
    service, repository, _, _ = crear_servicio(MissionStatus.READY)
    repository.get_resource_assignment.return_value = None

    with pytest.raises(AssignmentNotFound):
        service.release_assignment(7, "resource", 5)

    repository.add_log.assert_not_called()
