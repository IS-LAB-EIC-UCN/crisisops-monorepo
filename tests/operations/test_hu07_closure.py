"""Pruebas unitarias de HU-07: liberar recursos y personal al cancelar o completar."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from crisisops.modules.operations.dependencies import get_closure_service
from crisisops.modules.operations.exceptions import (
    CancellationReasonRequired,
    InvalidMissionState,
    MissionNotFound,
    ReleaseUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.service.hu07_closure import (
    MissionClosureService,
    validar_cancelacion,
    validar_estado,
)


def crear_servicio(
    status: MissionStatus, release_personnel: Mock, complete_personnel: Mock | None = None
) -> tuple:
    """Misión con un vehículo activo (11), uno ya liberado (12) y un conductor (asignación 33)."""
    vehiculo = SimpleNamespace(resource_id=11, status=AssignmentStatus.CONFIRMED, released_at=None)
    vehiculo_liberado = SimpleNamespace(
        resource_id=12, status=AssignmentStatus.RELEASED, released_at="antes"
    )
    conductor = SimpleNamespace(
        external_ref="33", status=AssignmentStatus.CONFIRMED, released_at=None
    )
    mission = SimpleNamespace(
        id=7,
        operation_id=3,
        status=status,
        resource_requirements=[SimpleNamespace(assignments=[vehiculo, vehiculo_liberado])],
        personnel_requirements=[SimpleNamespace(assignments=[conductor])],
    )
    repository = Mock()
    repository.get_mission.return_value = mission
    release_resource = Mock()
    service = MissionClosureService(
        repository, release_resource, release_personnel, complete_personnel or Mock()
    )
    return service, repository, mission, release_resource


def estados_de_asignaciones(mission) -> list[AssignmentStatus]:
    requisitos = mission.resource_requirements + mission.personnel_requirements
    return [a.status for r in requisitos for a in r.assignments]


@pytest.mark.parametrize(
    ("status", "reason", "expected_error"),
    [
        (None, None, MissionNotFound),
        (MissionStatus.COMPLETED, "Clima adverso", InvalidMissionState),
        (MissionStatus.DISPATCHED, None, CancellationReasonRequired),
    ],
)
def test_validar_cancelacion_rechaza_lo_que_no_se_puede_cancelar(
    status, reason, expected_error
) -> None:
    with pytest.raises(expected_error):
        validar_cancelacion(7, status, reason)


@pytest.mark.parametrize(
    ("status", "esperado", "expected_error"),
    [
        (MissionStatus.READY, MissionStatus.DISPATCHED, InvalidMissionState),
        (MissionStatus.DISPATCHED, MissionStatus.IN_PROGRESS, InvalidMissionState),
    ],
)
def test_validar_estado_rechaza_mision_en_otro_estado(status, esperado, expected_error) -> None:
    with pytest.raises(expected_error):
        validar_estado(7, status, esperado)


def test_cancelar_libera_vehiculo_y_conductor_y_confirma() -> None:
    release_personnel = Mock()
    complete_personnel = Mock()
    service, repository, mission, release_resource = crear_servicio(
        MissionStatus.READY, release_personnel, complete_personnel
    )

    result = service.cancel(7)

    assert result.status == MissionStatus.CANCELLED
    assert estados_de_asignaciones(mission) == [AssignmentStatus.RELEASED] * 3
    assert mission.personnel_requirements[0].assignments[0].released_at is not None
    release_resource.assert_called_once_with(11)
    release_personnel.assert_called_once_with(33)
    complete_personnel.assert_not_called()
    repository.commit.assert_called_once()


def test_iniciar_mision_despachada_la_deja_en_progreso_sin_liberar() -> None:
    release_personnel = Mock()
    service, repository, _, release_resource = crear_servicio(
        MissionStatus.DISPATCHED, release_personnel
    )

    result = service.start(7)

    assert result.status == MissionStatus.IN_PROGRESS
    release_resource.assert_not_called()
    release_personnel.assert_not_called()
    repository.commit.assert_called_once()


def test_completar_mision_en_progreso_libera_todo_y_cierra_al_conductor_en_c() -> None:
    release_personnel = Mock()
    complete_personnel = Mock()
    service, repository, mission, release_resource = crear_servicio(
        MissionStatus.IN_PROGRESS, release_personnel, complete_personnel
    )

    result = service.complete(7)

    assert result.status == MissionStatus.COMPLETED
    assert estados_de_asignaciones(mission) == [AssignmentStatus.RELEASED] * 3
    release_resource.assert_called_once_with(11)
    complete_personnel.assert_called_once_with(33)
    release_personnel.assert_not_called()
    repository.commit.assert_called_once()


@pytest.mark.parametrize(
    ("accion", "status"),
    [
        ("cancel", MissionStatus.READY),
        ("complete", MissionStatus.IN_PROGRESS),
    ],
)
def test_grupo_c_sin_respuesta_deja_la_mision_como_estaba(accion, status) -> None:
    grupo_c = Mock(side_effect=ConnectionError("caído"))
    service, repository, mission, _ = crear_servicio(status, grupo_c, grupo_c)

    with pytest.raises(ReleaseUnavailable):
        getattr(service, accion)(7)

    assert mission.status == status
    assert estados_de_asignaciones(mission) == [
        AssignmentStatus.CONFIRMED,
        AssignmentStatus.RELEASED,
        AssignmentStatus.CONFIRMED,
    ]
    repository.rollback.assert_called_once()
    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()


@pytest.mark.parametrize(
    ("accion", "argumentos", "status", "evento", "nuevo", "motivo"),
    [
        ("cancel", ["Humo"], MissionStatus.DISPATCHED, "MISSION_CANCELLED", "CANCELLED", "Humo"),
        ("complete", [], MissionStatus.IN_PROGRESS, "MISSION_COMPLETED", "COMPLETED", None),
    ],
)
def test_cada_cambio_de_estado_queda_en_la_bitacora(
    accion, argumentos, status, evento, nuevo, motivo
) -> None:
    service, repository, _, _ = crear_servicio(status, Mock())

    getattr(service, accion)(7, *argumentos)

    repository.add_log.assert_called_once_with(
        3, evento, mission_id=7, previous_status=status.value, new_status=nuevo, reason=motivo
    )


@pytest.mark.parametrize(
    ("accion", "error", "status_code"),
    [
        ("cancel", CancellationReasonRequired, 422),
        ("start", InvalidMissionState, 409),
        ("complete", ReleaseUnavailable, 503),
    ],
)
def test_cerrar_por_api_responde_el_codigo_de_cada_error(
    api_con_servicio, accion, error, status_code
) -> None:
    client, service = api_con_servicio(get_closure_service)
    getattr(service, accion).side_effect = error("No se pudo.")

    response = client.post(f"/api/v1/operations/missions/7/{accion}")

    assert response.status_code == status_code
    assert response.json() == {"detail": "No se pudo."}
