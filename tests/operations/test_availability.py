"""Pruebas unitarias de HU-03: consultar la disponibilidad de una misión antes de reservar (#31)."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from crisisops.modules.operations.dependencies import get_availability_service
from crisisops.modules.operations.exceptions import (
    AvailabilityUnavailable,
    MissingMissionWindow,
    MissionNotFound,
)
from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.schemas.availability import MissionAvailabilityResponse
from crisisops.modules.operations.service.availability import (
    AvailabilityService,
    motivo_no_reservable,
    validar_consultable,
)

START = datetime(2026, 12, 10, 8)
END = datetime(2026, 12, 10, 12)


def crear_servicio(
    vehiculos: list[int],
    conductores: list[int],
    status: MissionStatus = MissionStatus.PLANNED,
    resource_requirements: list | None = None,
    personnel_requirements: list | None = None,
) -> tuple:
    """Misión 7 que pide un vehículo y un conductor; B y C ofrecen los ids indicados."""
    mission = SimpleNamespace(
        id=7,
        status=status,
        planned_start_at=START,
        planned_end_at=END,
        resource_requirements=(
            [SimpleNamespace(id=1, resource_type="VEHICULO", quantity=1)]
            if resource_requirements is None
            else resource_requirements
        ),
        personnel_requirements=(
            [SimpleNamespace(id=2, profile="DRIVER", quantity=1)]
            if personnel_requirements is None
            else personnel_requirements
        ),
    )
    repository = Mock()
    repository.get_mission.return_value = mission
    repository.active_resource_assignments.return_value = []
    repository.active_personnel_assignments.return_value = []
    repository.resources_in_use.return_value = set()
    repository.responders_busy.return_value = set()
    get_available_resources = Mock(return_value=vehiculos)
    get_eligible_responders = Mock(return_value=conductores)
    service = AvailabilityService(repository, get_available_resources, get_eligible_responders)
    return service, repository, get_available_resources, get_eligible_responders


@pytest.mark.parametrize(
    ("status", "has_window", "expected_error"),
    [
        (None, True, MissionNotFound),
        (MissionStatus.PLANNED, False, MissingMissionWindow),
    ],
)
def test_no_consulta_mision_inexistente_o_sin_horario(status, has_window, expected_error) -> None:
    with pytest.raises(expected_error):
        validar_consultable(7, status, has_window)


@pytest.mark.parametrize(
    ("status", "faltantes", "sin_disponibilidad", "expected"),
    [
        (MissionStatus.PLANNED, [1, 1], [], None),
        (MissionStatus.PLANNED, [], [], "La misión no tiene requisitos."),
        (
            MissionStatus.PLANNED,
            [1, 1],
            ["VEHICULO (requisito 1)"],
            "No hay disponibilidad suficiente para: VEHICULO (requisito 1).",
        ),
        (
            MissionStatus.PLANNED,
            [0, 0],
            [],
            "La misión ya tiene todos sus requisitos cubiertos.",
        ),
        (MissionStatus.READY, [0], [], "La misión está READY; solo se reserva en PLANNED."),
    ],
)
def test_motivo_explica_por_que_no_se_puede_reservar(
    status, faltantes, sin_disponibilidad, expected
) -> None:
    result = motivo_no_reservable(status, faltantes, sin_disponibilidad)

    assert result == expected


def test_mision_con_todo_disponible_puede_reservarse() -> None:
    service, _, get_available_resources, get_eligible_responders = crear_servicio([11, 12], [33])

    result = service.check(7)

    assert result.ready_to_reserve is True
    assert result.reason is None
    assert [
        (r.requirement_id, r.required_quantity, r.available_quantity, r.is_available)
        for r in result.requirements
    ] == [(1, 1, 2, True), (2, 1, 1, True)]
    get_available_resources.assert_called_once_with("VEHICULO")
    get_eligible_responders.assert_called_once_with(["DRIVER"], START, END)


def test_requisito_sin_disponibilidad_indica_cual_falla() -> None:
    service, _, _, _ = crear_servicio([], [33])

    result = service.check(7)

    assert result.ready_to_reserve is False
    assert [r.is_available for r in result.requirements] == [False, True]
    assert result.reason == "No hay disponibilidad suficiente para: VEHICULO (requisito 1)."


def test_consultar_no_reserva_ni_guarda_nada() -> None:
    service, repository, _, _ = crear_servicio([11], [33])

    service.check(7)

    repository.add_resource_assignment.assert_not_called()
    repository.add_personnel_assignment.assert_not_called()
    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()


def test_mision_sin_requisitos_no_puede_reservarse() -> None:
    service, _, get_available_resources, get_eligible_responders = crear_servicio(
        [11], [33], resource_requirements=[], personnel_requirements=[]
    )

    result = service.check(7)

    assert result.ready_to_reserve is False
    assert result.requirements == []
    assert result.reason == "La misión no tiene requisitos."
    get_available_resources.assert_not_called()
    get_eligible_responders.assert_not_called()


def test_mision_sin_horario_se_rechaza() -> None:
    service, repository, _, _ = crear_servicio([11], [33])
    repository.get_mission.return_value.planned_end_at = None

    with pytest.raises(MissingMissionWindow):
        service.check(7)


def test_mision_inexistente_se_rechaza() -> None:
    service, repository, _, _ = crear_servicio([11], [33])
    repository.get_mission.return_value = None

    with pytest.raises(MissionNotFound):
        service.check(7)


@pytest.mark.parametrize(
    ("falla_b", "falla_c"),
    [
        (ConnectionError("caído"), None),
        (TimeoutError("lento"), None),
        (None, ConnectionError("caído")),
        (None, TimeoutError("lento")),
    ],
)
def test_grupo_b_o_c_sin_respuesta_da_servicio_no_disponible(falla_b, falla_c) -> None:
    service, _, get_available_resources, get_eligible_responders = crear_servicio([11], [33])
    get_available_resources.side_effect = falla_b
    get_eligible_responders.side_effect = falla_c

    with pytest.raises(AvailabilityUnavailable):
        service.check(7)


def test_no_cuenta_dos_veces_el_mismo_recurso_entre_requisitos() -> None:
    dos_requisitos = [
        SimpleNamespace(id=1, resource_type="VEHICULO", quantity=1),
        SimpleNamespace(id=3, resource_type="VEHICULO", quantity=1),
    ]
    service, _, _, _ = crear_servicio([11], [33], resource_requirements=dos_requisitos)

    result = service.check(7)

    assert [r.is_available for r in result.requirements] == [True, False, True]
    assert result.reason == "No hay disponibilidad suficiente para: VEHICULO (requisito 3)."


def test_no_ofrece_lo_que_d_ya_usa_en_otra_mision() -> None:
    service, repository, _, _ = crear_servicio([11], [33])
    repository.resources_in_use.return_value = {11}
    repository.responders_busy.return_value = {33}

    result = service.check(7)

    assert [(r.available_quantity, r.is_available) for r in result.requirements] == [
        (0, False),
        (0, False),
    ]
    assert result.ready_to_reserve is False


def test_requisito_ya_cubierto_no_pregunta_a_grupo_b() -> None:
    service, repository, get_available_resources, _ = crear_servicio([11], [33])
    repository.active_resource_assignments.return_value = [SimpleNamespace(id=5)]

    result = service.check(7)

    assert [(r.available_quantity, r.is_available) for r in result.requirements] == [
        (1, True),
        (1, True),
    ]
    assert result.ready_to_reserve is True
    get_available_resources.assert_not_called()


@pytest.mark.parametrize("status", [MissionStatus.READY, MissionStatus.DISPATCHED])
def test_mision_fuera_de_planned_no_puede_reservarse(status) -> None:
    service, _, _, _ = crear_servicio([11], [33], status=status)

    result = service.check(7)

    assert result.ready_to_reserve is False
    assert result.reason == f"La misión está {status.value}; solo se reserva en PLANNED."


def requisito_de_recurso(required_quantity: int, available_quantity: int) -> dict:
    return {
        "type": "RESOURCE",
        "requirement_id": 11,
        "resource_type": "VEHICULO",
        "required_quantity": required_quantity,
        "available_quantity": available_quantity,
        "is_available": available_quantity >= required_quantity,
    }


def test_respuesta_distingue_requisitos_de_recurso_y_de_personal() -> None:
    personal = {
        "type": "PERSONNEL",
        "requirement_id": 12,
        "profile": "PARAMEDIC",
        "required_quantity": 1,
        "available_quantity": 1,
        "is_available": True,
    }

    response = MissionAvailabilityResponse.model_validate(
        {
            "mission_id": 7,
            "ready_to_reserve": False,
            "requirements": [requisito_de_recurso(2, 1), personal],
        }
    )

    data = response.model_dump(mode="json")
    assert data["requirements"][0]["resource_type"] == "VEHICULO"
    assert data["requirements"][1]["profile"] == "PARAMEDIC"
    assert data["ready_to_reserve"] is False


def test_respuesta_explica_una_mision_sin_requisitos() -> None:
    response = MissionAvailabilityResponse(
        mission_id=7,
        ready_to_reserve=False,
        reason="La misión no tiene requisitos.",
    )

    assert response.requirements == []
    assert response.reason == "La misión no tiene requisitos."


@pytest.mark.parametrize(
    ("required_quantity", "available_quantity"),
    [
        (1, -1),
        (0, 1),
    ],
)
def test_respuesta_rechaza_cantidades_invalidas(required_quantity, available_quantity) -> None:
    data = {
        "mission_id": 7,
        "ready_to_reserve": False,
        "requirements": [requisito_de_recurso(required_quantity, available_quantity)],
    }

    with pytest.raises(ValidationError):
        MissionAvailabilityResponse.model_validate(data)


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(MissionNotFound, 404), (MissingMissionWindow, 409), (AvailabilityUnavailable, 503)],
)
def test_disponibilidad_por_api_responde_el_codigo_de_cada_error(
    api_con_servicio, error, status_code
) -> None:
    client, service = api_con_servicio(get_availability_service)
    service.check.side_effect = error("No se pudo.")

    response = client.get("/api/v1/operations/missions/7/availability")

    assert response.status_code == status_code
    assert response.json() == {"detail": "No se pudo."}


def test_disponibilidad_por_api_devuelve_lo_que_responde_el_service(api_con_servicio) -> None:
    client, service = api_con_servicio(get_availability_service)
    service.check.return_value = MissionAvailabilityResponse(
        mission_id=7,
        ready_to_reserve=False,
        requirements=[],
        reason="La misión no tiene requisitos.",
    )

    response = client.get("/api/v1/operations/missions/7/availability")

    assert response.status_code == 200
    assert response.json() == {
        "mission_id": 7,
        "ready_to_reserve": False,
        "requirements": [],
        "reason": "La misión no tiene requisitos.",
    }
    service.check.assert_called_once_with(7)
