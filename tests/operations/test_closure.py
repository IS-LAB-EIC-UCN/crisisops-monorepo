"""Pruebas unitarias de HU-07: liberar recursos y personal al cancelar o completar (#76)."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from crisisops.modules.operations.dependencies import get_closure_service
from crisisops.modules.operations.exceptions import (
    CancellationReasonRequired,
    InvalidMissionState,
    MissionNotFound,
    ReleaseUnavailable,
)
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.schemas.mission import MissionCancel
from crisisops.modules.operations.service.closure import (
    MissionClosureService,
    validar_cancelacion,
    validar_estado,
)


def crear_servicio(status: MissionStatus, release_personnel: Mock) -> tuple:
    """Misión con un vehículo activo (11), uno ya liberado (12) y un conductor (asignación 33)."""
    vehiculo = SimpleNamespace(
        resource_id=11, status=AssignmentStatus.CONFIRMED, released_at=None
    )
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
    service = MissionClosureService(repository, release_resource, release_personnel)
    return service, repository, mission, release_resource


def estados_de_asignaciones(mission) -> list[AssignmentStatus]:
    requisitos = mission.resource_requirements + mission.personnel_requirements
    return [a.status for r in requisitos for a in r.assignments]


@pytest.mark.parametrize(
    ("status", "reason", "expected_error"),
    [
        (None, None, MissionNotFound),
        (MissionStatus.COMPLETED, "Clima adverso", InvalidMissionState),
        (MissionStatus.CANCELLED, "Clima adverso", InvalidMissionState),
        (MissionStatus.DISPATCHED, None, CancellationReasonRequired),
        (MissionStatus.DISPATCHED, "   ", CancellationReasonRequired),
        (MissionStatus.IN_PROGRESS, "", CancellationReasonRequired),
    ],
)
def test_validar_cancelacion_rechaza_lo_que_no_se_puede_cancelar(
    status, reason, expected_error
) -> None:
    with pytest.raises(expected_error):
        validar_cancelacion(7, status, reason)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (MissionStatus.PLANNED, None),
        (MissionStatus.READY, None),
        (MissionStatus.DISPATCHED, "Clima adverso"),
        (MissionStatus.IN_PROGRESS, "Clima adverso"),
    ],
)
def test_validar_cancelacion_acepta_mision_activa(status, reason) -> None:
    result = validar_cancelacion(7, status, reason)

    assert result is None


@pytest.mark.parametrize(
    ("status", "esperado", "expected_error"),
    [
        (None, MissionStatus.DISPATCHED, MissionNotFound),
        (MissionStatus.READY, MissionStatus.DISPATCHED, InvalidMissionState),
        (MissionStatus.IN_PROGRESS, MissionStatus.DISPATCHED, InvalidMissionState),
        (MissionStatus.DISPATCHED, MissionStatus.IN_PROGRESS, InvalidMissionState),
        (MissionStatus.COMPLETED, MissionStatus.IN_PROGRESS, InvalidMissionState),
    ],
)
def test_validar_estado_rechaza_mision_en_otro_estado(status, esperado, expected_error) -> None:
    with pytest.raises(expected_error):
        validar_estado(7, status, esperado)


def test_cancelar_libera_vehiculo_y_conductor_y_confirma() -> None:
    release_personnel = Mock()
    service, repository, mission, release_resource = crear_servicio(
        MissionStatus.READY, release_personnel
    )

    result = service.cancel(7)

    assert result.status == MissionStatus.CANCELLED
    assert estados_de_asignaciones(mission) == [AssignmentStatus.RELEASED] * 3
    assert mission.personnel_requirements[0].assignments[0].released_at is not None
    release_resource.assert_called_once_with(11)
    release_personnel.assert_called_once_with(33)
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


def test_completar_mision_en_progreso_libera_todo_y_confirma() -> None:
    release_personnel = Mock()
    service, repository, mission, release_resource = crear_servicio(
        MissionStatus.IN_PROGRESS, release_personnel
    )

    result = service.complete(7)

    assert result.status == MissionStatus.COMPLETED
    assert estados_de_asignaciones(mission) == [AssignmentStatus.RELEASED] * 3
    release_resource.assert_called_once_with(11)
    release_personnel.assert_called_once_with(33)
    repository.commit.assert_called_once()


@pytest.mark.parametrize(
    ("accion", "status"),
    [
        ("cancel", MissionStatus.READY),
        ("complete", MissionStatus.IN_PROGRESS),
    ],
)
@pytest.mark.parametrize("group_c_error", [ConnectionError("caído"), TimeoutError("lento")])
def test_grupo_c_sin_respuesta_deja_la_mision_como_estaba(accion, status, group_c_error) -> None:
    service, repository, mission, _ = crear_servicio(status, Mock(side_effect=group_c_error))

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
        ("cancel", [], MissionStatus.PLANNED, "MISSION_CANCELLED", "CANCELLED", None),
        ("cancel", [""], MissionStatus.PLANNED, "MISSION_CANCELLED", "CANCELLED", None),
        ("cancel", ["Lluvia"], MissionStatus.READY, "MISSION_CANCELLED", "CANCELLED", "Lluvia"),
        ("cancel", ["Humo"], MissionStatus.DISPATCHED, "MISSION_CANCELLED", "CANCELLED", "Humo"),
        ("start", [], MissionStatus.DISPATCHED, "MISSION_STARTED", "IN_PROGRESS", None),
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
    ("reason", "es_valido"),
    [(None, True), ("x" * 500, True), ("x" * 501, False)],
)
def test_motivo_de_cancelacion_tiene_un_largo_maximo(reason, es_valido) -> None:
    if es_valido:
        assert MissionCancel(reason=reason).reason == reason
    else:
        with pytest.raises(ValidationError):
            MissionCancel(reason=reason)


@pytest.mark.parametrize(
    ("accion", "error", "status_code"),
    [
        ("cancel", MissionNotFound, 404),
        ("cancel", InvalidMissionState, 409),
        ("cancel", CancellationReasonRequired, 422),
        ("cancel", ReleaseUnavailable, 503),
        ("start", MissionNotFound, 404),
        ("start", InvalidMissionState, 409),
        ("complete", InvalidMissionState, 409),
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


def test_cancelar_por_api_envia_el_motivo_sin_espacios(api_con_servicio, mision) -> None:
    client, service = api_con_servicio(get_closure_service)
    mision.status = MissionStatus.CANCELLED
    service.cancel.return_value = mision

    response = client.post(
        "/api/v1/operations/missions/7/cancel", json={"reason": "  Humo denso  "}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    service.cancel.assert_called_once_with(7, "Humo denso")


def test_cancelar_por_api_con_motivo_muy_largo_no_llega_al_service(api_con_servicio) -> None:
    client, service = api_con_servicio(get_closure_service)

    response = client.post("/api/v1/operations/missions/7/cancel", json={"reason": "x" * 501})

    assert response.status_code == 422
    service.cancel.assert_not_called()


@pytest.mark.parametrize(
    ("accion", "estado_final"),
    [("start", MissionStatus.IN_PROGRESS), ("complete", MissionStatus.COMPLETED)],
)
def test_iniciar_y_completar_por_api_devuelven_la_mision(
    api_con_servicio, mision, accion, estado_final
) -> None:
    client, service = api_con_servicio(get_closure_service)
    mision.status = estado_final
    getattr(service, accion).return_value = mision

    response = client.post(f"/api/v1/operations/missions/7/{accion}")

    assert response.status_code == 200
    assert response.json()["status"] == estado_final.value
    getattr(service, accion).assert_called_once_with(7)

