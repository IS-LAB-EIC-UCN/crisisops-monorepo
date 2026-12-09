"""Pruebas unitarias de HU-06: despachar una misión READY con compensación (#74)."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from crisisops.modules.operations.dependencies import get_dispatch_service
from crisisops.modules.operations.exceptions import (
    ConfirmationRejected,
    ConfirmationUnavailable,
    EmergencyNotActive,
    EmergencyUnavailable,
    InvalidMissionState,
    MissionNotFound,
)
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.service.dispatch import DispatchService, validar_despachable


def crear_servicio(
    get_emergency_status: Mock, confirm_personnel: Mock, undo_resource: Mock
) -> tuple:
    """Misión READY con un vehículo (recurso 11) y un conductor (asignación 33 en C)."""
    vehiculo = SimpleNamespace(resource_id=11, external_ref="11", status=AssignmentStatus.RESERVED)
    conductor = SimpleNamespace(
        responder_id=22, external_ref="33", status=AssignmentStatus.RESERVED
    )
    mission = SimpleNamespace(
        id=7,
        operation_id=3,
        status=MissionStatus.READY,
        operation=SimpleNamespace(emergency_id=1),
        resource_requirements=[SimpleNamespace(assignments=[vehiculo])],
        personnel_requirements=[SimpleNamespace(assignments=[conductor])],
    )
    repository = Mock()
    repository.get_mission.return_value = mission
    confirm_resource = Mock()
    service = DispatchService(
        repository,
        get_emergency_status,
        confirm_resource=confirm_resource,
        undo_resource=undo_resource,
        confirm_personnel=confirm_personnel,
        undo_personnel=Mock(),
    )
    return service, repository, mission, confirm_resource


@pytest.mark.parametrize(
    ("status", "expected_error"),
    [
        (None, MissionNotFound),
        (MissionStatus.PLANNED, InvalidMissionState),
        (MissionStatus.DISPATCHED, InvalidMissionState),
        (MissionStatus.IN_PROGRESS, InvalidMissionState),
        (MissionStatus.COMPLETED, InvalidMissionState),
        (MissionStatus.CANCELLED, InvalidMissionState),
    ],
)
def test_validar_despachable_rechaza_misiones_que_no_estan_ready(status, expected_error) -> None:
    with pytest.raises(expected_error):
        validar_despachable(7, status)


def test_validar_despachable_acepta_mision_ready() -> None:
    result = validar_despachable(7, MissionStatus.READY)

    assert result is None


def test_despachar_confirma_vehiculo_y_conductor_y_deja_la_mision_dispatched() -> None:
    confirm_personnel = Mock()
    service, repository, mission, confirm_resource = crear_servicio(
        Mock(return_value="ACTIVE"), confirm_personnel, undo_resource=Mock()
    )

    result = service.dispatch(7)

    assert result.status == MissionStatus.DISPATCHED
    assert [a.status for r in mission.resource_requirements for a in r.assignments] == [
        AssignmentStatus.CONFIRMED
    ]
    assert [a.status for r in mission.personnel_requirements for a in r.assignments] == [
        AssignmentStatus.CONFIRMED
    ]
    confirm_resource.assert_called_once_with(11)
    confirm_personnel.assert_called_once_with(33)
    repository.add_log.assert_called_once_with(
        3, "MISSION_DISPATCHED", mission_id=7, previous_status="READY", new_status="DISPATCHED"
    )
    repository.commit.assert_called_once()


@pytest.mark.parametrize(
    ("group_c_error", "expected_error"),
    [
        (ValueError("Grupo C rechazó la asignación 33."), ConfirmationRejected),
        (ConnectionError("Grupo C no responde."), ConfirmationUnavailable),
        (TimeoutError("Grupo C tardó demasiado."), ConfirmationUnavailable),
    ],
)
def test_falla_en_grupo_c_revierte_el_vehiculo_y_no_guarda_nada(
    group_c_error, expected_error
) -> None:
    undo_resource = Mock()
    service, repository, _, _ = crear_servicio(
        Mock(return_value="ACTIVE"), Mock(side_effect=group_c_error), undo_resource
    )

    with pytest.raises(expected_error):
        service.dispatch(7)

    undo_resource.assert_called_once_with(11)
    repository.rollback.assert_called_once()
    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()


def test_falla_al_revertir_igual_lanza_el_error_original() -> None:
    service, repository, _, _ = crear_servicio(
        Mock(return_value="ACTIVE"),
        Mock(side_effect=ValueError("Grupo C rechazó la asignación 33.")),
        undo_resource=Mock(side_effect=ConnectionError("Grupo B no responde.")),
    )

    with pytest.raises(ConfirmationRejected):
        service.dispatch(7)

    repository.commit.assert_not_called()


@pytest.mark.parametrize("emergency_status", [None, "CONTROLLED", "CLOSED", "CANCELLED"])
def test_emergencia_no_activa_no_confirma_nada(emergency_status) -> None:
    confirm_personnel = Mock()
    service, repository, _, confirm_resource = crear_servicio(
        Mock(return_value=emergency_status), confirm_personnel, undo_resource=Mock()
    )

    with pytest.raises(EmergencyNotActive):
        service.dispatch(7)

    confirm_resource.assert_not_called()
    confirm_personnel.assert_not_called()
    repository.commit.assert_not_called()


@pytest.mark.parametrize("group_a_error", [ConnectionError("caído"), TimeoutError("lento")])
def test_grupo_a_sin_respuesta_no_confirma_nada(group_a_error) -> None:
    confirm_personnel = Mock()
    service, _, _, confirm_resource = crear_servicio(
        Mock(side_effect=group_a_error), confirm_personnel, undo_resource=Mock()
    )

    with pytest.raises(EmergencyUnavailable):
        service.dispatch(7)

    confirm_resource.assert_not_called()
    confirm_personnel.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status_code"),
    [
        (MissionNotFound, 404),
        (InvalidMissionState, 409),
        (EmergencyNotActive, 409),
        (ConfirmationRejected, 409),
        (EmergencyUnavailable, 503),
        (ConfirmationUnavailable, 503),
    ],
)
def test_despachar_por_api_responde_el_codigo_de_cada_error(
    api_con_servicio, error, status_code
) -> None:
    client, service = api_con_servicio(get_dispatch_service)
    service.dispatch.side_effect = error("No se pudo despachar.")

    response = client.post("/api/v1/operations/missions/7/dispatch")

    assert response.status_code == status_code
    assert response.json() == {"detail": "No se pudo despachar."}


def test_despachar_por_api_devuelve_la_mision_dispatched(api_con_servicio, mision) -> None:
    client, service = api_con_servicio(get_dispatch_service)
    mision.status = MissionStatus.DISPATCHED
    service.dispatch.return_value = mision

    response = client.post("/api/v1/operations/missions/7/dispatch")

    assert response.status_code == 200
    assert response.json()["status"] == "DISPATCHED"
    service.dispatch.assert_called_once_with(7)
