"""Pruebas unitarias de HU-09: estado de cada misión y sus asignaciones (#77)."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from crisisops.modules.operations.dependencies import get_missions_service
from crisisops.modules.operations.exceptions import OperationNotFound
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.schemas.requirement import (
    MissionPersonnelRequirementResponse,
    MissionResourceRequirementResponse,
)
from crisisops.modules.operations.service.mission import MissionsService

ASIGNADA = datetime(2026, 12, 10, 8)


def requisito_de_recurso(quantity: int, estados: list[AssignmentStatus]) -> SimpleNamespace:
    assignments = [
        SimpleNamespace(
            id=i, resource_id=700 + i, external_ref=str(700 + i), status=s, assigned_at=ASIGNADA
        )
        for i, s in enumerate(estados, start=1)
    ]
    return SimpleNamespace(
        id=1, mission_id=7, resource_type="VEHICULO", quantity=quantity, assignments=assignments
    )


def requisito_de_personal(quantity: int, estados: list[AssignmentStatus]) -> SimpleNamespace:
    assignments = [
        SimpleNamespace(
            id=i, responder_id=800 + i, external_ref=str(i), status=s, assigned_at=ASIGNADA
        )
        for i, s in enumerate(estados, start=1)
    ]
    return SimpleNamespace(
        id=2, mission_id=7, profile="DRIVER", quantity=quantity, assignments=assignments
    )


def crear_servicio(operation) -> tuple[MissionsService, Mock]:
    repository = Mock()
    repository.get_operation.return_value = operation
    repository.list_missions_for_operation.return_value = ["misión"]
    service = MissionsService(
        Mock(),
        repository,
        get_resource_types=Mock(return_value={"VEHICULO"}),
        get_personnel_profiles=Mock(return_value={"DRIVER"}),
    )
    return service, repository


@pytest.mark.parametrize(
    ("quantity", "estados", "activas", "covered"),
    [
        (2, [AssignmentStatus.RESERVED, AssignmentStatus.CONFIRMED], [701, 702], True),
        (2, [AssignmentStatus.RESERVED, AssignmentStatus.RELEASED], [701], False),
        (1, [AssignmentStatus.RELEASED, AssignmentStatus.CONFIRMED], [702], True),
        (1, [AssignmentStatus.RELEASED], [], False),
        (1, [], [], False),
    ],
)
def test_requisito_de_recurso_muestra_solo_activas_y_si_esta_cubierto(
    quantity, estados, activas, covered
) -> None:
    requisito = requisito_de_recurso(quantity, estados)

    response = MissionResourceRequirementResponse.model_validate(requisito)

    assert [a.resource_id for a in response.assignments] == activas
    assert response.covered is covered


@pytest.mark.parametrize(
    ("quantity", "estados", "activas", "covered"),
    [
        (2, [AssignmentStatus.RESERVED, AssignmentStatus.RELEASED], [801], False),
        (1, [AssignmentStatus.CONFIRMED], [801], True),
    ],
)
def test_requisito_de_personal_muestra_solo_activas_y_si_esta_cubierto(
    quantity, estados, activas, covered
) -> None:
    requisito = requisito_de_personal(quantity, estados)

    response = MissionPersonnelRequirementResponse.model_validate(requisito)

    assert [a.responder_id for a in response.assignments] == activas
    assert response.covered is covered


def test_requisito_cubierto_aparece_en_el_json() -> None:
    requisito = requisito_de_recurso(1, [AssignmentStatus.RESERVED])

    data = MissionResourceRequirementResponse.model_validate(requisito).model_dump(mode="json")

    assert data["covered"] is True
    assert data["assignments"][0]["status"] == "RESERVED"


@pytest.mark.parametrize("status", [None, MissionStatus.READY, MissionStatus.CANCELLED])
def test_listar_misiones_pide_al_repositorio_con_el_filtro(status) -> None:
    service, repository = crear_servicio(operation=SimpleNamespace(id=5))

    result = service.list_missions(5, status)

    assert result == ["misión"]
    repository.list_missions_for_operation.assert_called_once_with(5, status)


def test_listar_misiones_de_operacion_inexistente_es_rechazado() -> None:
    service, repository = crear_servicio(operation=None)

    with pytest.raises(OperationNotFound):
        service.list_missions(99999, MissionStatus.READY)

    repository.list_missions_for_operation.assert_not_called()


def test_listar_por_api_filtra_por_estado(api_con_servicio, mision) -> None:
    client, service = api_con_servicio(get_missions_service)
    mision.status = MissionStatus.READY
    service.list_missions.return_value = [mision]

    response = client.get("/api/v1/operations/3/missions", params={"status": "READY"})

    assert response.status_code == 200
    assert [(m["id"], m["status"], m["priority"]) for m in response.json()] == [
        (7, "READY", "HIGH")
    ]
    service.list_missions.assert_called_once_with(3, MissionStatus.READY)


@pytest.mark.parametrize(
    ("params", "error", "status_code"),
    [
        ({}, OperationNotFound("La operación 3 no existe."), 404),
        ({"status": "LISTA"}, None, 422),
    ],
)
def test_listar_por_api_rechaza_operacion_inexistente_y_estado_invalido(
    api_con_servicio, params, error, status_code
) -> None:
    client, service = api_con_servicio(get_missions_service)
    service.list_missions.side_effect = error

    response = client.get("/api/v1/operations/3/missions", params=params)

    assert response.status_code == status_code
