"""Pruebas unitarias de HU-04: reserva todo o nada de una misión (#4)."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from crisisops.modules.operations.dependencies import get_reservation_service
from crisisops.modules.operations.exceptions import (
    InvalidMissionState,
    MissingMissionWindow,
    MissionNotFound,
    NothingToReserve,
    ReservationRejected,
    ReservationServiceUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.schemas.assignment import AssignmentResponse
from crisisops.modules.operations.schemas.mission import MissionCreate
from crisisops.modules.operations.service.reservation import (
    ReservationService,
    elegir_candidatos,
    unidades_faltantes,
    validar_reservable,
)

START = datetime(2026, 12, 10, 8)
END = datetime(2026, 12, 10, 12)


@pytest.mark.parametrize(
    ("quantity", "active", "expected"),
    [
        (2, 0, 2),
        (2, 1, 1),
        (2, 2, 0),
        (1, 3, 0),
    ],
)
def test_unidades_faltantes_cuenta_lo_que_falta(quantity, active, expected) -> None:
    result = unidades_faltantes(quantity, active)

    assert result == expected


@pytest.mark.parametrize(
    ("available", "in_use", "missing", "expected"),
    [
        ([101, 102], [], 1, [101]),
        ([101, 102], [101], 1, [102]),
        ([101, 102], [], 2, [101, 102]),
        ([101, 102], [101, 102], 1, []),
        ([], [], 1, []),
    ],
)
def test_elegir_candidatos_omite_lo_que_d_ya_usa(available, in_use, missing, expected) -> None:
    result = elegir_candidatos(available, in_use, missing)

    assert result == expected


@pytest.mark.parametrize(
    ("status", "has_window", "missing", "expected_error"),
    [
        (None, True, [1], MissionNotFound),
        (MissionStatus.READY, True, [1], InvalidMissionState),
        (MissionStatus.COMPLETED, True, [1], InvalidMissionState),
        (MissionStatus.CANCELLED, True, [1], InvalidMissionState),
        (MissionStatus.PLANNED, False, [1], MissingMissionWindow),
        (MissionStatus.PLANNED, True, [], NothingToReserve),
        (MissionStatus.PLANNED, True, [0, 0], NothingToReserve),
    ],
)
def test_validar_reservable_rechaza_misiones_que_no_se_pueden_reservar(
    status, has_window, missing, expected_error
) -> None:
    with pytest.raises(expected_error):
        validar_reservable(7, status, has_window, missing)


def test_validar_reservable_acepta_mision_planned_con_algo_pendiente() -> None:
    missing = [1, 0]

    result = validar_reservable(7, MissionStatus.PLANNED, True, missing)

    assert result is None


@pytest.mark.parametrize(
    ("start", "end", "is_valid"),
    [
        (START, END, True),
        (None, None, True),
        (END, START, False),
        (START, START, False),
    ],
)
def test_horario_de_mision_debe_terminar_despues_de_empezar(start, end, is_valid) -> None:
    data = {"name": "Controlar foco norte", "priority": "HIGH"}
    data |= {"planned_start_at": start, "planned_end_at": end}

    try:
        MissionCreate(**data)
        created = True
    except ValidationError:
        created = False

    assert created is is_valid


def crear_servicio(create_assignment: Mock, release_resource: Mock) -> tuple:
    """Misión con 1 VEHICULO y 1 DRIVER; B ofrece 101 y 102, C ofrece 11 y 12."""
    mission = SimpleNamespace(
        id=7,
        operation_id=3,
        status=MissionStatus.PLANNED,
        planned_start_at=START,
        planned_end_at=END,
        resource_requirements=[SimpleNamespace(id=1, resource_type="VEHICULO", quantity=1)],
        personnel_requirements=[SimpleNamespace(id=2, profile="DRIVER", quantity=1)],
    )
    repository = Mock()
    repository.get_mission.return_value = mission
    repository.active_resource_assignments.return_value = []
    repository.active_personnel_assignments.return_value = []
    repository.resources_in_use.return_value = []
    repository.responders_busy.return_value = []
    repository.add_resource_assignment.return_value = SimpleNamespace(
        id=1, status=AssignmentStatus.RESERVED
    )
    repository.add_personnel_assignment.return_value = SimpleNamespace(
        id=2, status=AssignmentStatus.RESERVED
    )
    service = ReservationService(
        repository,
        get_available_resources=Mock(return_value=[101, 102]),
        reserve_resource=Mock(),
        release_resource=release_resource,
        get_eligible_responders=Mock(return_value=[11, 12]),
        create_assignment=create_assignment,
        release_assignment=Mock(),
    )
    return service, repository


def test_reservar_guarda_vehiculo_y_conductor_y_confirma() -> None:
    service, repository = crear_servicio(
        create_assignment=Mock(return_value=1), release_resource=Mock()
    )

    result = service.reserve(7)

    assert [(item.kind, item.item_id, item.external_ref) for item in result] == [
        ("RESOURCE", 101, "101"),
        ("PERSONNEL", 11, "1"),
    ]
    repository.add_log.assert_called_once_with(3, "MISSION_RESERVED", mission_id=7)
    repository.commit.assert_called_once()


def test_reservar_bloquea_antes_de_leer_la_mision_y_lo_ocupado() -> None:
    service, repository = crear_servicio(
        create_assignment=Mock(return_value=1), release_resource=Mock()
    )

    service.reserve(7)

    llamadas = [llamada[0] for llamada in repository.mock_calls]
    assert llamadas[0] == "bloquear_reservas"
    assert llamadas.index("bloquear_reservas") < llamadas.index("resources_in_use")


@pytest.mark.parametrize(
    ("group_c_error", "expected_error"),
    [
        (ReservationRejected("Grupo C rechazó al responder 11."), ReservationRejected),
        (ConnectionError("Grupo C no responde."), ReservationServiceUnavailable),
    ],
)
def test_falla_en_grupo_c_libera_el_vehiculo_y_no_guarda_nada(
    group_c_error, expected_error
) -> None:
    release_resource = Mock()
    service, repository = crear_servicio(
        create_assignment=Mock(side_effect=group_c_error), release_resource=release_resource
    )

    with pytest.raises(expected_error):
        service.reserve(7)

    release_resource.assert_called_once_with(101)
    repository.rollback.assert_called_once()
    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()


def test_falla_al_compensar_igual_lanza_el_error_original() -> None:
    service, repository = crear_servicio(
        create_assignment=Mock(side_effect=ReservationRejected("Grupo C rechazó al 11.")),
        release_resource=Mock(side_effect=ConnectionError("Grupo B no responde.")),
    )

    with pytest.raises(ReservationRejected):
        service.reserve(7)
    repository.commit.assert_not_called()


@pytest.mark.parametrize(
    ("error", "codigo"),
    [
        (MissionNotFound, 404),
        (InvalidMissionState, 409),
        (MissingMissionWindow, 409),
        (NothingToReserve, 409),
        (ReservationRejected, 409),
        (ReservationServiceUnavailable, 503),
    ],
)
def test_reservar_por_api_responde_el_codigo_de_cada_error(api_con_servicio, error, codigo) -> None:
    client, service = api_con_servicio(get_reservation_service)
    service.reserve.side_effect = error("No se pudo reservar.")

    response = client.post("/api/v1/operations/missions/7/reserve")

    assert response.status_code == codigo
    assert response.json() == {"detail": "No se pudo reservar."}


def test_reservar_por_api_devuelve_lo_reservado(api_con_servicio) -> None:
    client, service = api_con_servicio(get_reservation_service)
    service.reserve.return_value = [
        AssignmentResponse(
            id=1,
            requirement_id=1,
            kind="RESOURCE",
            item_id=101,
            external_ref="101",
            status=AssignmentStatus.RESERVED,
        )
    ]

    response = client.post("/api/v1/operations/missions/7/reserve")

    assert response.status_code == 201
    assert response.json()[0]["item_id"] == 101
    assert response.json()[0]["status"] == "RESERVED"
    service.reserve.assert_called_once_with(7)

