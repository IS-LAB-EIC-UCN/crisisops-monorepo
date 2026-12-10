"""Pruebas unitarias de HU-05: pasar una misión a READY solo con sus requisitos cubiertos."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from crisisops.modules.operations.dependencies import get_lifecycle_service
from crisisops.modules.operations.exceptions import (
    InvalidMissionState,
    MissionRequirementsNotCovered,
)
from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.schemas.hu02_requirement import ResourceRequirementCreate
from crisisops.modules.operations.service.hu02_mission import MissionsService
from crisisops.modules.operations.service.hu05_lifecycle import (
    MissionLifecycleService,
    validar_preparacion,
)


def crear_repositorio(activas: int) -> tuple[Mock, SimpleNamespace]:
    """Misión PLANNED con 1 VEHICULO y 1 DRIVER; cada requisito tiene `activas` asignaciones."""
    mission = SimpleNamespace(
        id=7,
        operation_id=3,
        status=MissionStatus.PLANNED,
        resource_requirements=[SimpleNamespace(id=1, resource_type="VEHICULO", quantity=1)],
        personnel_requirements=[SimpleNamespace(id=2, profile="DRIVER", quantity=1)],
    )
    repository = Mock()
    repository.get_mission.return_value = mission
    repository.active_resource_assignments.return_value = ["asignación"] * activas
    repository.active_personnel_assignments.return_value = ["asignación"] * activas
    return repository, mission


@pytest.mark.parametrize(
    ("status", "faltantes", "expected_error"),
    [
        (MissionStatus.READY, [("VEHICULO", 0)], InvalidMissionState),
        (MissionStatus.PLANNED, [], MissionRequirementsNotCovered),
        (MissionStatus.PLANNED, [("VEHICULO", 0), ("DRIVER", 1)], MissionRequirementsNotCovered),
    ],
)
def test_validar_preparacion_rechaza_misiones_que_no_pueden_pasar_a_ready(
    status, faltantes, expected_error
) -> None:
    with pytest.raises(expected_error):
        validar_preparacion(7, status, faltantes)


def test_validar_preparacion_indica_lo_que_falta() -> None:
    faltantes = [("VEHICULO", 0), ("DRIVER", 1)]

    with pytest.raises(MissionRequirementsNotCovered, match=r"DRIVER \(1\)"):
        validar_preparacion(7, MissionStatus.PLANNED, faltantes)


def test_preparar_mision_cubierta_la_deja_ready_y_confirma() -> None:
    repository, mission = crear_repositorio(activas=1)
    service = MissionLifecycleService(repository)

    result = service.prepare(7)

    assert result.status == MissionStatus.READY
    repository.add_log.assert_called_once_with(
        3, "MISSION_READY", mission_id=7, previous_status="PLANNED", new_status="READY"
    )
    repository.commit.assert_called_once()


def test_preparar_mision_sin_cubrir_la_deja_planned_y_no_confirma() -> None:
    repository, mission = crear_repositorio(activas=0)
    service = MissionLifecycleService(repository)

    with pytest.raises(MissionRequirementsNotCovered):
        service.prepare(7)

    assert mission.status == MissionStatus.PLANNED
    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()


def test_agregar_requisito_a_mision_ready_es_rechazado_sin_guardar() -> None:
    repository = Mock()
    repository.get_mission.return_value = SimpleNamespace(id=7, status=MissionStatus.READY)
    service = MissionsService(
        Mock(),
        repository,
        get_resource_types=Mock(return_value={"VEHICULO"}),
        get_personnel_profiles=Mock(return_value={"DRIVER"}),
    )
    data = ResourceRequirementCreate(resource_type="VEHICULO", quantity=1)

    with pytest.raises(InvalidMissionState):
        service.add_requirement(7, data)

    repository.add_resource_requirement.assert_not_called()
    repository.add_log.assert_not_called()


@pytest.mark.parametrize(
    ("error", "codigo"),
    [
        (InvalidMissionState, 409),
        (MissionRequirementsNotCovered, 409),
    ],
)
def test_preparar_por_api_responde_el_codigo_de_cada_error(api_con_servicio, error, codigo) -> None:
    client, service = api_con_servicio(get_lifecycle_service)
    service.prepare.side_effect = error("No se pudo preparar.")

    response = client.post("/api/v1/operations/missions/7/prepare")

    assert response.status_code == codigo
    assert response.json() == {"detail": "No se pudo preparar."}
